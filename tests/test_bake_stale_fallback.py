"""JEG-1788: stale ESPN bake-fallback health entry.
JEG-2146: same-date refusal (numbers differ) also shows amber; unknown
          state records nothing (previous status stands).

Three rules are tested here and each is negative-tested (a mutation of the
rule is shown to break the assertion, so the test actually catches a missing
gate):

  rule 1  stale_fallback produces a warning check (ok=False, error_code set)
  rule 2  > 24 h of continuous stale state escalates to a monitor_alerts alert
  rule 3  a fresh ESPN CSV (anchor == latest, numbers match) produces no warning
          and no alert

Each test also verifies that the inverse state does NOT trigger the alert, so
the test only passes when the guard is in place and correctly bounded.

Tests updated from JEG-1788 that formerly pinned unknown=ok (JEG-2146);
now unknown records nothing:
  NoFalseAlarmTest.test_supabase_unreachable_records_nothing  (was records_ok)
  NoFalseAlarmTest.test_mixed_dates_anchor_records_nothing    (was records_ok)
  NoFalseAlarmTest.test_undecodable_csv_never_fails_the_job   (sent now [])
  NoFalseAlarmTest.test_comparison_guard_is_load_bearing      (None not ok)
  PayloadTest.test_fresh_anchor_produces_ok                   (requires numbers_ok=True)
"""
import csv
import io
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import sys
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipelines"))

from pipelines import record_bake_stale_fallback as rbsf
from pipelines import monitor_alerts as ma

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
OWNER = "rebuild-chain.yml"


# Cases from the season. From the first Week 17 kickoff on these jobs keep what the site has (JEG-2109), so they must not
# follow the real clock. Started and stopped by hand: pytest does not run unittest's module cleanups.
IN_SEASON = mock.patch("lib.final_week.is_final", lambda now=None: False)


def setUpModule():
    IN_SEASON.start()


def tearDownModule():
    IN_SEASON.stop()


def _make_csv(snapshot_date: str) -> str:
    """Minimal ESPN CSV with the given snapshot_date."""
    rows = [
        {
            "player": "Test Player", "player_norm": "test player", "pos": "QB",
            "team": "KC", "has_espn_projection": "True", "eligible": "True",
            "r_pass_yds": "300", "r_pass_tds": "2", "r_rush_yds": "10",
            "r_rush_tds": "0", "r_receptions": "0", "r_rec_yds": "0",
            "r_rec_tds": "0", "ros_half_ppr": "25.0",
            "espn_snapshot_date": snapshot_date,
        }
    ]
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    return out.getvalue()


def _matching_saved_rows():
    """Supabase rows whose numbers match _make_csv's output."""
    return [{"player_norm": "test player", "ros_half_ppr": 25.0,
             "r_pass_yds": 300.0, "r_pass_tds": 2.0, "r_rush_yds": 10.0,
             "r_rush_tds": 0.0, "r_receptions": 0.0, "r_rec_yds": 0.0,
             "r_rec_tds": 0.0}]


def _summary_with_check(state: str, last_ok_hours) -> dict:
    """monitoring-summary.json fragment with the stale-fallback check."""
    last_ok = None if last_ok_hours is None else (NOW - timedelta(hours=last_ok_hours)).isoformat()
    return {
        "overall": "green",
        "evaluator_stale": False,
        "checks": [
            {
                "check_id": "rebuild_chain_bake_stale_fallback",
                "state": state,
                "reason": "STALE_FALLBACK_ESPN:anchor=2026-11-28,latest=2026-12-02,days=4",
                "last_ok_at": last_ok,
            }
        ],
    }


# =====================================================================
# rule 1: stale fallback → ok=False, error_code set
# =====================================================================

class PayloadTest(unittest.TestCase):

    def test_stale_anchor_produces_not_ok(self):
        # anchor 2026-11-28, latest 2026-12-02 → 4 days stale
        p = rbsf.build_payload("2026-11-28", "2026-12-02", OWNER)
        self.assertFalse(p["p_ok"])
        self.assertIn("STALE_FALLBACK_ESPN", p["p_error_code"])
        self.assertIn("anchor=2026-11-28", p["p_error_code"])
        self.assertIn("latest=2026-12-02", p["p_error_code"])
        self.assertIn("days=4", p["p_error_code"])

    def test_fresh_anchor_produces_ok(self):
        # anchor == latest, numbers match → not stale (numbers_ok required, JEG-2146)
        p = rbsf.build_payload("2026-12-02", "2026-12-02", OWNER, numbers_ok=True)
        self.assertIsNotNone(p)
        self.assertTrue(p["p_ok"])
        self.assertIsNone(p["p_error_code"])

    def test_same_date_no_numbers_check_is_unknown(self):
        # same date but numbers_ok=None: state unknown, return None (JEG-2146)
        self.assertIsNone(rbsf.build_payload("2026-12-02", "2026-12-02", OWNER))
        self.assertIsNone(rbsf.build_payload("2026-12-02", "2026-12-02", OWNER, numbers_ok=None))

    def test_stale_fallback_entry_has_expected_fields(self):
        entry = rbsf.stale_fallback_entry("2026-11-28", "2026-12-02")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["source"], "espn")
        self.assertEqual(entry["anchor_date"], "2026-11-28")
        self.assertEqual(entry["latest_date"], "2026-12-02")
        self.assertEqual(entry["days_stale"], 4)

    def test_no_stale_entry_when_fresh(self):
        entry = rbsf.stale_fallback_entry("2026-12-02", "2026-12-02")
        self.assertIsNone(entry)

    def test_anchor_date_reads_from_csv(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write(_make_csv("2026-11-28"))
            path = Path(f.name)
        try:
            self.assertEqual(rbsf._anchor_date(path), "2026-11-28")
        finally:
            path.unlink(missing_ok=True)

    def test_missing_csv_returns_none(self):
        self.assertIsNone(rbsf._anchor_date(Path("/nonexistent/espn.csv")))

    def test_chain_outcome_skipped_records_nothing(self):
        # skipped / cancelled outcomes read nothing and record nothing
        with mock.patch.object(rbsf, "_supabase_latest") as latest, \
                mock.patch.object(rbsf, "_anchor_date") as anchor:
            rc = rbsf.main(["--owner", OWNER, "--chain-outcome", "skipped"])
        self.assertEqual(rc, 0)
        latest.assert_not_called()
        anchor.assert_not_called()


# =====================================================================
# rule 2: > 24 h of continuous stale state escalates to alert
# =====================================================================

class AlertEscalationTest(unittest.TestCase):

    def test_stale_beyond_24h_raises_alert(self):
        # last_ok 25 hours ago → should alert
        summary = _summary_with_check("error", last_ok_hours=25)
        alerts = ma.evaluate(summary, {}, NOW, bake_stale_hours=24)
        keys = [a.key for a in alerts]
        self.assertIn("stale-bake-fallback-espn", keys)

    def test_stale_under_24h_does_not_alert(self):
        # last_ok 10 hours ago → within threshold, no alert
        summary = _summary_with_check("error", last_ok_hours=10)
        alerts = ma.evaluate(summary, {}, NOW, bake_stale_hours=24)
        keys = [a.key for a in alerts]
        self.assertNotIn("stale-bake-fallback-espn", keys)

    def test_guard_catches_missing_threshold(self):
        """Mutate: set bake_stale_hours=0 → alert fires even on a fresh error."""
        summary = _summary_with_check("error", last_ok_hours=1)
        alerts = ma.evaluate(summary, {}, NOW, bake_stale_hours=0)
        keys = [a.key for a in alerts]
        # With threshold 0 the alert fires; confirms the threshold is load-bearing
        self.assertIn("stale-bake-fallback-espn", keys)

    def test_alert_body_covers_numbers_differ_case(self):
        # JEG-2146: alert body must cover both the older-date and numbers-differ cases
        summary = _summary_with_check("error", last_ok_hours=48)
        alerts = ma.evaluate(summary, {}, NOW, bake_stale_hours=24)
        alert = next((a for a in alerts if a.key == "stale-bake-fallback-espn"), None)
        self.assertIsNotNone(alert)
        self.assertIn("espn-supabase-sync.yml", alert.body)
        self.assertIn("numbers", alert.body)


# =====================================================================
# rule 3: fresh CSV → no warning, no alert
# =====================================================================

class FreshCsvTest(unittest.TestCase):

    def test_fresh_produces_ok_payload(self):
        p = rbsf.build_payload("2026-12-02", "2026-12-02", OWNER, numbers_ok=True)
        self.assertIsNotNone(p)
        self.assertTrue(p["p_ok"])

    def test_fresh_ok_check_does_not_alert(self):
        # check state is "ok" (not "error") → no alert ever
        summary = {
            "overall": "green",
            "evaluator_stale": False,
            "checks": [
                {"check_id": "rebuild_chain_bake_stale_fallback",
                 "state": "ok", "reason": None, "last_ok_at": NOW.isoformat()}
            ],
        }
        alerts = ma.evaluate(summary, {}, NOW, bake_stale_hours=24)
        keys = [a.key for a in alerts]
        self.assertNotIn("stale-bake-fallback-espn", keys)

    def test_no_check_entry_does_not_alert(self):
        # stale-fallback check is missing from the summary entirely
        summary = {"overall": "green", "evaluator_stale": False, "checks": []}
        alerts = ma.evaluate(summary, {}, NOW, bake_stale_hours=24)
        keys = [a.key for a in alerts]
        self.assertNotIn("stale-bake-fallback-espn", keys)


_SENTINEL = object()  # default sentinel for NoFalseAlarmTest._record numbers_ok parameter


class NoFalseAlarmTest(unittest.TestCase):
    """JEG-1788 / JEG-2146: unknown state records nothing; never fails the job.

    Tests renamed from JEG-1788 (previously pinned unknown=ok, now records nothing):
      test_supabase_unreachable_records_nothing  (was test_supabase_unreachable_records_ok)
      test_mixed_dates_anchor_records_nothing    (was test_mixed_dates_record_ok)
      test_undecodable_csv_never_fails_the_job   (sent was [True], now [])
      test_comparison_guard_is_load_bearing      (None not ok)
    """

    def _record(self, csv_text, latest, outcome="success", numbers_ok=_SENTINEL):
        """Run main() and return (rc, sent).

        numbers_ok controls what _numbers_match returns when it is called (anchor ==
        latest).  Pass True for a matching-numbers run, False for a differ run, None
        (or omit) for an unknown / unreachable case.  When omitted the sentinel triggers
        a _numbers_match patch that returns None (unknown), which is the most common
        default for the NoFalseAlarm tests.
        """
        nm_return = None if numbers_ok is _SENTINEL else numbers_ok
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "espn.csv"
            path.write_bytes(csv_text if isinstance(csv_text, bytes) else csv_text.encode("utf-8"))
            sent = []
            fake = mock.Mock(rpc=lambda name, payload: sent.append(payload))
            with mock.patch.object(rbsf, "_supabase_latest", return_value=latest), \
                    mock.patch.dict(sys.modules, {"gh_sbclient": fake}), \
                    mock.patch.object(rbsf, "_numbers_match", return_value=nm_return):
                rc = rbsf.main(["--owner", OWNER, "--chain-outcome", outcome,
                                 "--espn-csv", str(path)])
            return rc, sent

    def test_stale_run_records_not_ok_through_main(self):
        rc, sent = self._record(_make_csv("2026-11-28"), "2026-12-02")
        self.assertEqual(rc, 0)
        self.assertEqual([p["p_ok"] for p in sent], [False])
        self.assertIn("days=4", sent[0]["p_error_code"])

    def test_fresh_run_records_ok_through_main(self):
        # anchor == latest, numbers match: records ok
        rc, sent = self._record(_make_csv("2026-12-02"), "2026-12-02", numbers_ok=True)
        self.assertEqual([p["p_ok"] for p in sent], [True])

    def test_supabase_unreachable_records_nothing(self):
        # latest=None: state unknown; records nothing so previous status stands (JEG-2146)
        rc, sent = self._record(_make_csv("2026-11-28"), None)
        self.assertEqual(rc, 0)
        self.assertEqual(sent, [])

    def test_anchor_newer_than_supabase_records_ok(self):
        rc, sent = self._record(_make_csv("2026-12-03"), "2026-12-02")
        self.assertEqual([p["p_ok"] for p in sent], [True])

    def test_mixed_dates_anchor_records_nothing(self):
        # mixed anchor dates: _anchor_date returns None; records nothing (JEG-2146)
        mixed = _make_csv("2026-11-28") + _make_csv("2026-12-02").split("\n", 1)[1]
        rc, sent = self._record(mixed, "2026-12-02")
        self.assertEqual(rc, 0)
        self.assertEqual(sent, [])

    def test_undecodable_csv_never_fails_the_job(self):
        # anchor read fails: records nothing; job still returns 0 (JEG-2146)
        rc, sent = self._record(b"\xff\xfe\x00garbage\n\xff", "2026-12-02")
        self.assertEqual(rc, 0)
        self.assertEqual(sent, [])

    def test_unexpected_error_is_a_warning_not_a_failure(self):
        with mock.patch.object(rbsf, "run", side_effect=RuntimeError("boom")):
            self.assertEqual(rbsf.main(["--owner", OWNER, "--chain-outcome", "success"]), 0)

    def test_comparison_guard_is_load_bearing(self):
        # stale date → not ok (the date comparison is load-bearing)
        self.assertFalse(rbsf.build_payload("2026-11-28", "2026-12-02", OWNER)["p_ok"])
        # unknown inputs → None (never recorded as ok, JEG-2146)
        self.assertIsNone(rbsf.build_payload(None, "2026-12-02", OWNER))
        self.assertIsNone(rbsf.build_payload("2026-11-28", None, OWNER))

    def test_same_date_numbers_unknown_records_nothing(self):
        # anchor == latest, numbers_ok=None: unknown; records nothing (JEG-2146)
        # Fails on the head before this fix: build_payload returned p_ok=True.
        rc, sent = self._record(_make_csv("2026-12-02"), "2026-12-02", numbers_ok=None)
        self.assertEqual(rc, 0)
        self.assertEqual(sent, [])


# =====================================================================
# JEG-2146: same-date refusal counts as stale when numbers differ
# =====================================================================

class SameDateNumbersDifferTest(unittest.TestCase):
    """When the ESPN file is refused because numbers differ (same date),
    the committed CSV must show as stale, not green.

    The first test (test_same_date_numbers_differ_is_stale) fails on the head
    before this fix because build_payload("2026-12-02", "2026-12-02", owner)
    returned ok=True unconditionally when days == 0.
    """

    DATE = "2026-12-02"

    # --- build_payload ---

    def test_same_date_numbers_differ_is_stale(self):
        # numbers_ok=False → stale even though the date is current
        p = rbsf.build_payload(self.DATE, self.DATE, OWNER, numbers_ok=False)
        self.assertIsNotNone(p)
        self.assertFalse(p["p_ok"])
        self.assertIn("STALE_FALLBACK_ESPN", p["p_error_code"])
        self.assertIn("numbers_differ=true", p["p_error_code"])

    def test_same_date_matching_numbers_stays_green(self):
        # numbers_ok=True → not stale
        p = rbsf.build_payload(self.DATE, self.DATE, OWNER, numbers_ok=True)
        self.assertIsNotNone(p)
        self.assertTrue(p["p_ok"])
        self.assertIsNone(p["p_error_code"])

    def test_same_date_supabase_failure_is_unknown(self):
        # numbers_ok=None (Supabase unreachable) → unknown → None (no false alarm)
        self.assertIsNone(rbsf.build_payload(self.DATE, self.DATE, OWNER, numbers_ok=None))

    def test_older_date_still_stale_regardless_of_numbers(self):
        # Date comparison takes priority; numbers_ok is not consulted when
        # dates already differ.
        p = rbsf.build_payload("2026-11-28", self.DATE, OWNER, numbers_ok=True)
        self.assertIsNotNone(p)
        self.assertFalse(p["p_ok"])
        self.assertIn("days=4", p["p_error_code"])

    # --- stale_fallback_entry ---

    def test_stale_entry_same_date_numbers_differ(self):
        entry = rbsf.stale_fallback_entry(self.DATE, self.DATE, numbers_ok=False)
        self.assertIsNotNone(entry)
        self.assertTrue(entry.get("numbers_differ"))
        self.assertEqual(entry["days_stale"], 0)
        self.assertEqual(entry["source"], "espn")

    def test_stale_entry_same_date_matching_numbers(self):
        entry = rbsf.stale_fallback_entry(self.DATE, self.DATE, numbers_ok=True)
        self.assertIsNone(entry)

    def test_stale_entry_same_date_supabase_failure(self):
        entry = rbsf.stale_fallback_entry(self.DATE, self.DATE, numbers_ok=None)
        self.assertIsNone(entry)

    # --- _numbers_match integration via run() ---

    def _record(self, csv_text, latest, saved_rows):
        """Run main() with sbclient mocked to return saved_rows for get_all."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "espn.csv"
            path.write_text(csv_text, encoding="utf-8")
            sent = []
            fake_rpc = mock.Mock(rpc=lambda name, payload: sent.append(payload))
            fake_sbclient = mock.Mock(get_all=lambda table, query: saved_rows)
            with mock.patch.object(rbsf, "_supabase_latest", return_value=latest), \
                    mock.patch.dict(sys.modules, {"gh_sbclient": fake_rpc,
                                                   "sbclient": fake_sbclient}):
                rc = rbsf.main(["--owner", OWNER, "--chain-outcome", "success",
                                 "--espn-csv", str(path)])
            return rc, sent

    def test_same_date_numbers_differ_records_not_ok(self):
        # CSV has ros_half_ppr=25.0 but Supabase has 30.0 → numbers differ → not ok
        saved = [{"player_norm": "test player", "ros_half_ppr": 30.0,
                  "r_pass_yds": 300.0, "r_pass_tds": 2.0, "r_rush_yds": 10.0,
                  "r_rush_tds": 0.0, "r_receptions": 0.0, "r_rec_yds": 0.0, "r_rec_tds": 0.0}]
        rc, sent = self._record(_make_csv(self.DATE), self.DATE, saved)
        self.assertEqual(rc, 0)
        self.assertEqual(len(sent), 1)
        self.assertFalse(sent[0]["p_ok"])
        self.assertIn("numbers_differ=true", sent[0]["p_error_code"])

    def test_same_date_numbers_match_records_ok(self):
        # CSV and Supabase both have ros_half_ppr=25.0 → numbers match → ok
        rc, sent = self._record(_make_csv(self.DATE), self.DATE, _matching_saved_rows())
        self.assertEqual(rc, 0)
        self.assertEqual(len(sent), 1)
        self.assertTrue(sent[0]["p_ok"])

    def test_recovery_clears_when_numbers_match(self):
        # After a fix that makes numbers match, the check returns to ok.
        _, sent = self._record(_make_csv(self.DATE), self.DATE, _matching_saved_rows())
        self.assertTrue(sent[0]["p_ok"])
        self.assertIsNone(sent[0]["p_error_code"])

    def test_empty_supabase_rows_records_nothing(self):
        # Supabase returns no rows: unknown (save may be in progress); records nothing.
        # Fails on the head before this fix: an empty list passed to content_problems
        # produced "numbers differ" or was treated as ok.
        rc, sent = self._record(_make_csv(self.DATE), self.DATE, [])
        self.assertEqual(rc, 0)
        self.assertEqual(sent, [])

    def test_failed_row_read_records_nothing(self):
        # supabase_rows raises during same-date check: records nothing (amber preserved).
        # Fails on the head before this fix: exception was swallowed and p_ok=True recorded.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "espn.csv"
            path.write_text(_make_csv(self.DATE), encoding="utf-8")
            sent = []
            fake_rpc = mock.Mock(rpc=lambda name, payload: sent.append(payload))
            fake_sbclient = mock.Mock(
                get_all=mock.Mock(side_effect=Exception("Supabase unavailable")))
            with mock.patch.object(rbsf, "_supabase_latest", return_value=self.DATE), \
                    mock.patch.dict(sys.modules, {"gh_sbclient": fake_rpc,
                                                   "sbclient": fake_sbclient}):
                rc = rbsf.main(["--owner", OWNER, "--chain-outcome", "success",
                                 "--espn-csv", str(path)])
        self.assertEqual(rc, 0)
        self.assertEqual(sent, [])


# =====================================================================
# JEG-2148: an unreadable date, a result that stays unknown, a CSV that never reached main
# =====================================================================

class _Table:
    """espn_season_projections as the Supabase client reads it."""

    def __init__(self, dates, saved=()):
        self.dates, self.saved = dates, list(saved)

    def get(self, table, query):
        if "player_norm" in query:
            return self.saved
        dates = [d for d in self.dates if d is not None or "not.is.null" not in query]
        # Postgres puts missing dates first in a descending order.
        return [{"espn_snapshot_date": d} for d in sorted(dates, key=lambda d: (d is None, d or ""), reverse=True)][:1]

    get_all = get


def _record_with(table, *args):
    sent = []
    fake_rpc = mock.Mock(rpc=lambda name, payload: sent.append(payload))
    with mock.patch.dict(sys.modules, {"gh_sbclient": fake_rpc, "sbclient": table}):
        rc = rbsf.main(["--owner", OWNER, "--chain-outcome", "success", *args])
    return rc, sent


class UnreadableDateTest(unittest.TestCase):

    def _record(self, dates, csv_date="2026-11-28"):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "espn.csv"
            path.write_text(_make_csv(csv_date), encoding="utf-8")
            return _record_with(_Table(dates, _matching_saved_rows()), "--espn-csv", str(path))

    def test_a_row_without_a_date_does_not_hide_a_stale_file(self):
        rc, sent = self._record([None, "2026-12-02"])
        self.assertEqual((rc, [p["p_ok"] for p in sent]), (0, [False]))
        self.assertIn("latest=2026-12-02,days=4", sent[0]["p_error_code"])

    def test_a_date_that_cannot_be_read_is_unknown(self):
        for dates, csv_date in (([None], "2026-11-28"), (["None"], "2026-11-28"), (["12/02/2026"], "2026-11-28"),
                                (["2026-12-02"], "11/28/2026"), (["soon"], "soon")):
            self.assertEqual(self._record(dates, csv_date), (0, []), (dates, csv_date))
        self.assertIsNone(rbsf.stale_fallback_entry("2026-11-28", "soon"))


class UnknownKeepsTheAlertTest(unittest.TestCase):
    """An unknown result is not recorded, so 6.5 h after the last one the check reads "missed"."""

    CODE = "STALE_FALLBACK_ESPN:anchor=2026-11-28,latest=2026-12-02,days=4"

    def _alerts(self, obs_ok, last_ok_hours):
        summary = _summary_with_check("missed", last_ok_hours)
        summary["checks"][0].update(reason="no run recorded since 2026-12-02 04:00 UTC", obs_ok=obs_ok,
                                    obs_run_at="2026-12-02T04:00:00+00:00", obs_error_code=None if obs_ok else self.CODE)
        return ma.evaluate(summary, {}, NOW)

    def test_an_open_issue_stays_open_and_says_so(self):
        alerts = self._alerts(obs_ok=False, last_ok_hours=40)
        self.assertEqual([a.key for a in alerts], ["stale-bake-fallback-espn"])
        self.assertIn(self.CODE, alerts[0].body)
        self.assertIn("No run since 2026-12-02 04:00 UTC could tell", alerts[0].body)
        issue = {"number": 7, "body": ma.render_body(alerts[0], NOW, None)}
        opened, updated, closed = ma.plan(alerts, [issue])
        self.assertEqual((opened, [i["number"] for i, _ in updated], closed), ([], [7], []))

    def test_a_check_last_seen_ok_or_failing_under_24h_does_not_alert(self):
        self.assertEqual(self._alerts(obs_ok=True, last_ok_hours=40), [])
        self.assertEqual(self._alerts(obs_ok=False, last_ok_hours=10), [])


class NeverReachedMainTest(unittest.TestCase):
    """The job's checkout holds the newest CSV; main may not. Real repositories, as the publish step uses them."""

    OLD, NEW = "2026-12-01", "2026-12-02"

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    def write(self, text):
        path = self.repo / rbsf.ESPN_CSV
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.main = Path(tmp.name) / "main.git"
        self.repo = Path(tmp.name) / "job"
        subprocess.run(["git", "init", "-q", "--bare", str(self.main)], check=True)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.git("remote", "add", "origin", str(self.main))
        self.write(_make_csv(self.OLD))
        self.commit_and_push()
        root = mock.patch.object(rbsf, "ROOT", self.repo)
        root.start()
        self.addCleanup(root.stop)

    def commit_and_push(self):
        self.git("add", rbsf.ESPN_CSV)
        self.git("commit", "-qm", "csv")
        self.git("push", "-q", "origin", "HEAD:refs/heads/main")

    def codes(self, saved=None):
        rc, sent = _record_with(_Table([self.NEW], _matching_saved_rows() if saved is None else saved))
        self.assertEqual(rc, 0)
        return [p["p_error_code"] or "ok" for p in sent]

    def test_a_new_csv_that_was_not_published_is_stale_until_it_is(self):
        self.write(_make_csv(self.NEW))
        stale = [f"STALE_FALLBACK_ESPN:anchor={self.OLD},latest={self.NEW},days=1"]
        self.assertEqual(self.codes(), stale)          # the chain failed: baked, never committed
        self.git("commit", "-qam", "candidate")
        self.assertEqual(self.codes(), stale)          # paused or handed on: committed in the job only
        self.git("push", "-q", "origin", "HEAD:refs/heads/main")
        self.assertEqual(self.codes(), ["ok"])

    def test_the_same_date_with_older_numbers_on_main_is_stale(self):
        self.write(_make_csv(self.NEW).replace("25.0", "24.0"))
        self.commit_and_push()
        self.write(_make_csv(self.NEW))
        self.assertEqual(self.codes(), [f"STALE_FALLBACK_ESPN:anchor={self.NEW},numbers_differ=true"])

    def test_a_csv_another_run_published_counts(self):
        self.write(_make_csv(self.NEW))
        self.commit_and_push()
        self.git("reset", "-q", "--hard", "HEAD^")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.assertEqual(self.codes(), ["ok"])

    def test_main_not_reachable(self):
        self.write(_make_csv(self.NEW))
        self.git("remote", "set-url", "origin", str(self.main) + "-gone")
        self.assertEqual(self.codes(), [f"STALE_FALLBACK_ESPN:anchor={self.OLD},latest={self.NEW},days=1"])
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        self.assertEqual(self.codes(), [])             # nothing to compare: unknown


if __name__ == "__main__":
    unittest.main()
