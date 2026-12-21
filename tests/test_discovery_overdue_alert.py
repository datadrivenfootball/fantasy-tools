"""JEG-1930: the Mac alert after 2 days of DISCOVERY_OVERDUE (pipelines/discovery_overdue_alert.py).

Jeremy, 2026-12-11 (A): "... and add a Mac alert after 2 days of missed articles." It stays quiet for a source
final for the season (config/source_season_end.json)."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))

import discovery_overdue_alert as A  # noqa: E402

T0 = datetime(2026, 12, 17, 18, 0, tzinfo=timezone.utc)
OVERDUE = "DISCOVERY_OVERDUE"


class FakeLinear:
    def __init__(self, existing=None, fail=False):
        self.existing, self.fail, self.calls, self.comments, self.created = existing, fail, [], [], []

    def __call__(self, query, variables):
        self.calls.append(query)
        if self.fail:
            raise RuntimeError("linear down")
        if "issues(" in query:
            # Linear applies the state filter: a closed issue is not found.
            closed = self.existing and self.existing.get("closed") and 'nin:["completed","canceled"]' in query
            return {"issues": {"nodes": [self.existing] if self.existing and not closed else []}}
        if "teams(" in query:
            return {"teams": {"nodes": [{"id": "team-1"}]}}
        if "issueLabels" in query:
            return {"issueLabels": {"nodes": [{"id": "label-claude"}]}}
        if "issueCreate" in query:
            self.created.append(variables["i"])
            self.existing = {"id": "new-1", "identifier": "JEG-9999"}
            return {"issueCreate": {"success": True, "issue": self.existing}}
        if "commentCreate" in query:
            self.comments.append(variables["i"])
            return {"commentCreate": {"success": True}}
        raise AssertionError(query)


def sent_notifier(log):
    def notifier(title, text):
        log.append((title, text))
        return "notify: sent"
    return notifier


def streak(days, source="usatoday", week=15):
    doc = {"schema": 1, "sources": {}}
    A.record(doc, source, False, OVERDUE, T0, week)
    return doc, T0 + timedelta(days=days)


class RecordTest(unittest.TestCase):
    def test_overdue_starts_and_extends_a_streak_and_success_clears_it(self):
        doc = {"schema": 1, "sources": {}}
        A.record(doc, "cbs", False, OVERDUE, T0, 15)
        A.record(doc, "cbs", False, OVERDUE, T0 + timedelta(days=1), 15)
        self.assertEqual(doc["sources"]["cbs"]["since"], A._ts(T0))
        self.assertEqual(doc["sources"]["cbs"]["last_overdue"], A._ts(T0 + timedelta(days=1)))
        A.record(doc, "cbs", True, None, T0 + timedelta(days=2), 15)
        self.assertNotIn("since", doc["sources"]["cbs"])
        self.assertEqual(A.due(doc, T0 + timedelta(days=5), {}), [])

    def test_other_failures_leave_the_streak_alone(self):
        doc, _ = streak(0)
        before = json.dumps(doc, sort_keys=True)
        for code in ("SOURCE_BLOCKED", "DISCOVERY_UNAVAILABLE", "INGEST_FAILED", None):
            A.record(doc, "usatoday", False, code, T0 + timedelta(days=1), 15)
        self.assertEqual(json.dumps(doc, sort_keys=True), before)

    def test_a_new_week_keeps_the_streak_start(self):
        doc, _ = streak(0, week=15)
        A.record(doc, "usatoday", False, OVERDUE, T0 + timedelta(days=6), 16)
        self.assertEqual(doc["sources"]["usatoday"]["since"], A._ts(T0))
        self.assertEqual(doc["sources"]["usatoday"]["week"], 16)


class DueTest(unittest.TestCase):
    def test_two_days_is_the_line(self):
        doc, _ = streak(0)
        self.assertEqual(A.due(doc, T0 + timedelta(days=2) - timedelta(seconds=1), {}), [])
        self.assertEqual([d["source"] for d in A.due(doc, T0 + timedelta(days=2), {})], ["usatoday"])

    def test_quiet_only_after_the_final_week(self):
        doc, now = streak(3, week=15)
        self.assertTrue(A.due(doc, now, {"usatoday": 12})[0]["quiet"])
        self.assertFalse(A.due(doc, now, {"usatoday": 15})[0]["quiet"], "the final week itself still alerts")
        self.assertFalse(A.due(doc, now, {"cbs": 13})[0]["quiet"], "another source's end does not silence this one")


class DeliverTest(unittest.TestCase):
    def test_alerts_once_per_source_week_on_both_channels(self):
        doc, now = streak(2.5)
        gql, shown = FakeLinear(), []
        out = A.deliver(doc, now, {}, True, "tok", gql=gql, notifier=sent_notifier(shown))
        self.assertEqual(len(shown), 1)
        self.assertIn("USA Today", shown[0][0])
        self.assertEqual(len(gql.comments), 1)
        self.assertIn("no Week 15 trade chart found", gql.comments[0]["body"])
        self.assertIn("config/source_season_end.json", gql.comments[0]["body"])
        self.assertEqual(gql.created[0]["title"], "Trade chart article discovery overdue [discovery-overdue:2026]")
        self.assertEqual(gql.created[0]["labelIds"], ["label-claude"])
        self.assertTrue(any("commented on JEG-9999" in line for line in out))
        # A later run (hourly check) sends nothing again for the same week...
        A.deliver(doc, now + timedelta(hours=5), {}, True, "tok", gql=gql, notifier=sent_notifier(shown))
        self.assertEqual((len(shown), len(gql.comments), len(gql.created)), (1, 1, 1))
        # ...but a new missed week alerts again, on the same season issue.
        A.record(doc, "usatoday", False, OVERDUE, now + timedelta(days=6), 16)
        A.deliver(doc, now + timedelta(days=6), {}, True, "tok", gql=gql, notifier=sent_notifier(shown))
        self.assertEqual((len(shown), len(gql.comments), len(gql.created)), (2, 2, 1))

    def test_quiet_for_a_source_final_for_the_season(self):
        doc, now = streak(5, week=15)
        gql, shown = FakeLinear(), []
        out = A.deliver(doc, now, {"usatoday": 12}, True, "tok", gql=gql, notifier=sent_notifier(shown))
        self.assertEqual((shown, gql.calls), ([], []))
        self.assertIn("quiet (final for the season)", out[0])

    def test_a_season_end_file_silences_its_enders_only(self):
        from week_state import season_end
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "config").mkdir()
            (Path(tmp) / "config" / "source_season_end.json").write_text(json.dumps(
                {"schema": 1, "season": 2026, "sources": {"usatoday": {"final_week": 12}, "cbs": {"final_week": 13}}}),
                encoding="utf-8")
            ends = season_end(repo=tmp, season=2026)
        for source, quiet in (("usatoday", True), ("cbs", True), ("fantasypros", False)):
            doc, now = streak(4, source=source, week=15)
            self.assertEqual(A.due(doc, now, ends)[0]["quiet"], quiet, source)

    def test_a_closed_season_issue_gets_a_new_one(self):
        doc, now = streak(3)
        gql = FakeLinear(existing={"id": "old", "identifier": "JEG-4000", "closed": True})
        out = A.deliver(doc, now, {}, True, "tok", gql=gql, notifier=sent_notifier([]))
        self.assertEqual(len(gql.created), 1)
        self.assertEqual(gql.comments[0]["issueId"], "new-1")
        self.assertTrue(any("JEG-9999" in line for line in out))

    def test_failed_delivery_is_retried_and_never_raises(self):
        doc, now = streak(3)
        down = FakeLinear(fail=True)

        def broken(title, text):
            raise OSError("no notification centre")
        out = A.deliver(doc, now, {}, True, "tok", gql=down, notifier=broken)
        self.assertTrue(any("notify NOT DELIVERED" in line for line in out))
        self.assertTrue(any("linear NOT DELIVERED" in line for line in out))
        gql, shown = FakeLinear(existing={"id": "i1", "identifier": "JEG-5000"}), []
        A.deliver(doc, now + timedelta(hours=1), {}, True, "tok", gql=gql, notifier=sent_notifier(shown))
        self.assertEqual((len(shown), len(gql.comments), gql.created), (1, 1, []))

    def test_dry_run_and_no_token_send_nothing(self):
        doc, now = streak(3)
        gql, shown = FakeLinear(), []
        out = A.deliver(doc, now, {}, False, "tok", gql=gql, notifier=sent_notifier(shown))
        self.assertEqual((shown, gql.calls), ([], []))
        self.assertIn("would alert for week 15", out[0])
        out = A.deliver(doc, now, {}, True, None, gql=gql, notifier=sent_notifier(shown))
        self.assertEqual(gql.calls, [])
        self.assertTrue(any("linear dry run" in line for line in out))
        self.assertNotIn("linear", doc["sources"]["usatoday"]["alerted"]["15"])


class CliTest(unittest.TestCase):
    def test_record_then_check_through_the_state_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "s" / "discovery-overdue.json"
            env = {"DDF_DISCOVERY_STATE": str(state), "LINEAR_API_KEY": "", "DDF_NOW": "2026-12-17T18:00:00Z"}
            with mock.patch.dict(os.environ, env):
                self.assertEqual(A.main(["record", "--source", "fantasypros", "--ok", "false", "--code", OVERDUE]), 0)
            doc = json.loads(state.read_text(encoding="utf-8"))
            self.assertEqual(doc["sources"]["fantasypros"]["since"], "2026-12-17T18:00:00+00:00")
            self.assertEqual(doc["sources"]["fantasypros"]["week"], 15)
            later = {**env, "DDF_NOW": "2026-12-20T18:00:00Z"}
            # Final at 12: quiet, no notification. Not final: notified.
            for ends, notified, said in (({"fantasypros": 12}, [], "quiet (final for the season)"),
                                         ({}, ["DDF: FantasyPros chart overdue"], "notify: sent")):
                calls = []
                with mock.patch.dict(os.environ, later), \
                        mock.patch.object(A, "season_end", return_value=ends), \
                        mock.patch.object(A, "notify", side_effect=lambda t, x: calls.append(t) or "notify: sent"), \
                        mock.patch("sys.stdout", new_callable=io.StringIO) as out:
                    self.assertEqual(A.main(["check", "--alert"]), 0)
                self.assertEqual(calls, notified)
                self.assertIn(said, out.getvalue())

    def test_a_backfill_of_another_week_leaves_the_streak_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "discovery-overdue.json"
            env = {"DDF_DISCOVERY_STATE": str(state), "LINEAR_API_KEY": "", "DDF_NOW": "2026-12-17T18:00:00Z"}
            with mock.patch.dict(os.environ, env):
                A.main(["record", "--source", "cbs", "--ok", "false", "--code", OVERDUE])
                A.main(["record", "--source", "cbs", "--ok", "true", "--week", "13"])
                self.assertEqual(json.loads(state.read_text(encoding="utf-8"))["sources"]["cbs"]["week"], 15)
                A.main(["record", "--source", "cbs", "--ok", "true", "--week", "15"])
            self.assertNotIn("since", json.loads(state.read_text(encoding="utf-8"))["sources"]["cbs"])

    def test_the_week_is_the_ingest_s_central_week(self):
        # Tuesday 00:30 New York is still Monday 23:30 Central: Week 15, not 16.
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "discovery-overdue.json"
            with mock.patch.dict(os.environ, {"DDF_DISCOVERY_STATE": str(state), "LINEAR_API_KEY": "",
                                              "DDF_NOW": "2026-12-22T05:30:00Z"}):
                A.main(["record", "--source", "cbs", "--ok", "false", "--code", OVERDUE])
            self.assertEqual(json.loads(state.read_text(encoding="utf-8"))["sources"]["cbs"]["week"], 15)

    def test_state_lives_in_the_real_home_not_HOME(self):
        with mock.patch.dict(os.environ, {"HOME": "/tmp/act-scratch", "DDF_DISCOVERY_STATE": ""}):
            path = A.state_path()
        self.assertFalse(str(path).startswith("/tmp/act-scratch"))
        self.assertEqual(path.parts[-3:], ("ddf-runner", "state", "discovery-overdue.json"))

    def test_a_broken_state_file_never_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "discovery-overdue.json"
            state.write_text("{not json", encoding="utf-8")
            with mock.patch.dict(os.environ, {"DDF_DISCOVERY_STATE": str(state), "LINEAR_API_KEY": ""}):
                self.assertEqual(A.main(["check"]), 0)


class WorkflowWiringTest(unittest.TestCase):
    def test_ingest_records_every_source_and_lateness_checks_hourly(self):
        ingest = (ROOT / ".github/workflows/trade-chart-ingest.yml").read_text(encoding="utf-8")
        self.assertIn("python3 pipelines/discovery_overdue_alert.py record --source ${{ matrix.source }}", ingest)
        step = ingest.split("name: Discovery overdue alert (JEG-1930)")[1].split("- name:")[0]
        self.assertNotIn("matrix.source != 'fantasypros'", step, "FantasyPros must be recorded too")
        self.assertIn("continue-on-error: true", step)
        lateness = (ROOT / ".github/workflows/source-lateness.yml").read_text(encoding="utf-8")
        self.assertIn("python3 pipelines/discovery_overdue_alert.py check", lateness)


if __name__ == "__main__":
    unittest.main()
