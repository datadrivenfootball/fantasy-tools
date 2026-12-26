"""GAP-ALERT-CHANNEL: pipelines/monitor_alerts.py raises an alert only for real
failures and delivers each one once (one open `ops-alert` issue per key,
closed when it clears).

Each rule is negative-tested: the state it names must alert, the neighbouring
benign state must not, and a mutated rule (threshold removed, dedup removed)
must be caught by the same assertions.
"""
import contextlib
import io
import json
import tempfile
import unittest
import urllib.error
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from pipelines import monitor_alerts as ma

NOW = datetime(2026, 10, 8, 12, 0, tzinfo=timezone.utc)


def iso(dt):
    return dt.isoformat()


def summary(state="healthy", last_ok_hours=1.0, **extra):
    s = {"overall": "green", "evaluator_stale": False,
         "checks": [{"check_id": "rebuild_chain", "state": state, "reason": "r",
                     "last_ok_at": iso(NOW - timedelta(hours=last_ok_hours)) if last_ok_hours is not None else None}]}
    s.update(extra)
    return s


def health(**ages_days):
    return {"sources": {src: {"db_latest_arrived_at": iso(NOW - timedelta(days=d)), "content_vintage": "Week 5",
                              "status": "ok"} for src, d in ages_days.items()}}


def keys(alerts):
    return sorted(a.key for a in alerts)


class ConditionsTest(unittest.TestCase):
    def test_healthy_system_raises_nothing(self):
        self.assertEqual([], ma.evaluate(summary(), health(espn=1, cbs=6), NOW))

    def test_rebuild_chain_failing_for_hours_alerts(self):
        self.assertEqual(["rebuild-chain-failing"], keys(ma.evaluate(summary("error", 13), health(), NOW)))
        self.assertEqual(["rebuild-chain-failing"], keys(ma.evaluate(summary("missed", None), health(), NOW)))

    def test_one_red_run_between_green_ones_does_not_alert(self):
        # 2026-10-08 08:48-09:00: three red chain runs, green again at 09:50.
        self.assertEqual([], ma.evaluate(summary("error", 2), health(), NOW))

    def test_guard_catches_a_rule_without_the_publish_threshold(self):
        with mock.patch.object(ma, "REBUILD_STALE_HOURS", 0):
            self.assertEqual(["rebuild-chain-failing"],
                             keys(ma.evaluate(summary("error", 2), health(), NOW, stale_hours=ma.REBUILD_STALE_HOURS)))

    def test_source_stuck_past_threshold_alerts(self):
        self.assertEqual(["source-stuck-cbs"], keys(ma.evaluate(summary(), health(espn=1, cbs=11), NOW)))

    def test_recent_content_date_beats_an_old_landing_time(self):
        # ESPN upserts keep db_latest_arrived_at old while content moves on.
        h = {"sources": {"espn": {"db_latest_arrived_at": iso(NOW - timedelta(days=12)),
                                  "content_vintage": "2026-10-07"}}}
        self.assertEqual([], ma.evaluate(summary(), h, NOW))

    def test_source_with_no_timestamp_is_stuck_not_fine(self):
        h = {"sources": {"usatoday": {"content_vintage": "Week 5"}}}
        self.assertEqual(["source-stuck-usatoday"], keys(ma.evaluate(summary(), h, NOW)))

    def test_unreadable_monitor_alerts_and_suppresses_chain_guess(self):
        self.assertEqual(["monitor-unreadable"],
                         keys(ma.evaluate({"read_error": "HTTP 404", "checks": []}, health(), NOW)))
        self.assertEqual(["monitor-unreadable"], keys(ma.evaluate(summary(evaluator_stale=True), health(), NOW)))

    def test_security_regression_alerts_only_on_ok_false(self):
        bad = {"schema": "ddf-security-posture-v1", "ok": False, "tables_without_rls": 3}
        self.assertEqual(["security-regression"], keys(ma.evaluate(summary(security=bad), health(), NOW)))
        for fine in ({"ok": True}, {"read_error": "function does not exist"}, None):
            self.assertEqual([], ma.evaluate(summary(security=fine), health(), NOW), fine)

    def test_yellow_checks_and_holds_stay_warnings(self):
        s = summary()
        s["checks"] += [{"check_id": "rebuild_chain_source_held", "state": "error", "last_ok_at": None},
                        {"check_id": "usatoday_trade_chart_ingest", "state": "missed", "last_ok_at": None}]
        self.assertEqual([], ma.evaluate(s, health(), NOW))


class FakeIssues:
    def __init__(self, open_issues=()):
        self.issues = {i["number"]: dict(i) for i in open_issues}
        self.created, self.updated, self.closed = [], [], []

    def ensure_label(self):
        pass

    def open_issues(self):
        return [i for i in self.issues.values() if i.get("state", "open") == "open"]

    def create(self, title, body):
        n = max(self.issues, default=0) + 1
        self.issues[n] = {"number": n, "title": title, "body": body, "state": "open"}
        self.created.append(n)
        return self.issues[n]

    def update(self, number, body):
        self.issues[number]["body"] = body
        self.updated.append(number)

    def close(self, number, comment):
        self.issues[number]["state"] = "closed"
        self.closed.append(number)


def chain_alert():
    return ma.evaluate(summary("error", 20), health(), NOW)


class DeliveryTest(unittest.TestCase):
    def run_once(self, client, alerts):
        ma.reconcile(alerts, client, NOW, mention="JB-barrel-droid", log=lambda *_: None)

    def test_opens_once_then_updates_silently_then_closes(self):
        gh = FakeIssues()
        self.run_once(gh, chain_alert())
        self.assertEqual([1], gh.created)
        self.assertIn("@JB-barrel-droid", gh.issues[1]["body"])
        self.assertIn("ops-alert-key: rebuild-chain-failing", gh.issues[1]["body"])
        self.run_once(gh, chain_alert())
        self.run_once(gh, chain_alert())
        self.assertEqual([1], gh.created, "a still-failing chain must not open a second issue")
        self.assertEqual([1, 1], gh.updated)
        self.run_once(gh, [])
        self.assertEqual([1], gh.closed)
        self.run_once(gh, chain_alert())
        self.assertEqual([1, 2], gh.created, "a new failure after it cleared opens a new issue")

    def test_guard_catches_delivery_without_dedup(self):
        gh = FakeIssues()
        with mock.patch.object(ma, "issue_key", lambda issue: None):  # the broken state: keys never match
            self.run_once(gh, chain_alert())
            self.run_once(gh, chain_alert())
        self.assertEqual(2, len(gh.created), "without the key marker every run re-opens: this guard must see it")

    def test_unrelated_open_issues_are_left_alone(self):
        gh = FakeIssues([{"number": 7, "title": "manual", "body": "no marker", "state": "open"}])
        self.run_once(gh, [])
        self.assertEqual([], gh.closed)

    def test_webhook_gets_transitions_only(self):
        gh, sent = FakeIssues(), []
        with mock.patch.object(ma, "post_webhook", lambda url, text: sent.append(text)):
            for alerts in (chain_alert(), chain_alert(), []):
                ma.reconcile(alerts, gh, NOW, webhook="https://hooks.example/x", log=lambda *_: None)
        self.assertEqual(2, len(sent))
        self.assertTrue(sent[0].startswith("ALERT") and sent[1].startswith("CLEARED"))

    def test_main_never_fails_the_run_and_dry_run_touches_nothing(self):
        with mock.patch.dict("os.environ", {"GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": "t"}), \
             mock.patch.object(ma.GitHubIssues, "ensure_label", side_effect=OSError("network down")):
            self.assertEqual(0, ma.main(["--summary", "/nonexistent.json", "--import-health", "/nonexistent.json"]))
        with mock.patch.object(ma, "reconcile") as rec:
            self.assertEqual(0, ma.main(["--summary", "/nonexistent.json", "--import-health", "/x", "--dry-run"]))
            rec.assert_not_called()


class FakeResponse:
    def __init__(self, payload):
        self.raw = json.dumps(payload).encode()

    def read(self):
        return self.raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_github(has_issues):
    """urlopen stand-in for a repo with Issues on/off. With Issues off GitHub
    still answers GET /issues with 200 [] and rejects the create with 410
    (observed on JB-barrel-droid/fantasy-tools, 2026-10-08)."""
    calls = []

    def urlopen(req, timeout=None):
        method, url = req.get_method(), req.full_url
        calls.append((method, url))
        if method == "GET" and url.endswith("/repos/o/r"):
            return FakeResponse({"has_issues": has_issues})
        if method == "GET":
            return FakeResponse([])
        if method == "POST" and url.endswith("/labels"):
            return FakeResponse({})
        if method == "POST" and url.endswith("/issues") and not has_issues:
            raise urllib.error.HTTPError(url, 410, "Issues has been disabled in this repository.", {}, None)
        return FakeResponse({"number": 1, "html_url": "u"})
    return urlopen, calls


class IssuesDisabledTest(unittest.TestCase):
    """2026-10-08: the repo has GitHub Issues disabled, so the default
    channel cannot open an ops-alert issue. A firing alert must still be
    visible: a named warning and the alert in the job summary."""

    def run_main(self, urlopen, td):
        out = io.StringIO()
        summary_path = Path(td) / "summary.md"
        summary_file = Path(td) / "monitoring-summary.json"
        summary_file.write_text(json.dumps(summary("error", 20)))
        health_file = Path(td) / "health.json"
        health_file.write_text(json.dumps(health()))
        env = {"GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": "t", "GITHUB_STEP_SUMMARY": str(summary_path)}
        with mock.patch.dict("os.environ", env), \
             mock.patch.object(ma.urllib.request, "urlopen", urlopen), \
             contextlib.redirect_stdout(out):
            rc = ma.main(["--summary", str(summary_file), "--import-health", str(health_file)])
        text = summary_path.read_text(encoding="utf-8") if summary_path.exists() else ""
        return rc, out.getvalue(), text

    def test_disabled_issues_put_the_alert_in_the_job_summary(self):
        urlopen, calls = fake_github(has_issues=False)
        with tempfile.TemporaryDirectory() as td:
            rc, out, text = self.run_main(urlopen, td)
        self.assertEqual(0, rc, "alert delivery never fails the run")
        self.assertIn("GitHub Issues are disabled", out)
        self.assertIn("Rebuild chain is failing", text)
        self.assertIn("GitHub Issues are disabled", text)
        self.assertFalse(any(m == "POST" and u.endswith("/issues") for m, u in calls),
                         "with has_issues=false no create is attempted")

    def test_a_410_on_create_is_named_not_swallowed(self):
        # The repo flag can lag the API; the 410 itself must map to the same
        # visible fallback, not a generic "delivery failed".
        urlopen, _ = fake_github(has_issues=False)

        def flag_says_on(req, timeout=None):
            if req.get_method() == "GET" and req.full_url.endswith("/repos/o/r"):
                return FakeResponse({"has_issues": True})
            return urlopen(req, timeout)
        with tempfile.TemporaryDirectory() as td:
            rc, out, text = self.run_main(flag_says_on, td)
        self.assertEqual(0, rc)
        self.assertIn("HTTP 410", out)
        self.assertIn("Rebuild chain is failing", text)

    def test_enabled_issues_still_open_the_issue(self):
        urlopen, calls = fake_github(has_issues=True)
        with tempfile.TemporaryDirectory() as td:
            rc, out, text = self.run_main(urlopen, td)
        self.assertEqual(0, rc)
        self.assertTrue(any(m == "POST" and u.endswith("/issues") for m, u in calls))
        self.assertNotIn("disabled", out)
        self.assertIn("Rebuild chain is failing", text)


class HiddenIssuesTest(unittest.TestCase):
    """JEG-2234: from 2026-11-29 to 12-11 GitHub's issue list answered 200 [] for this repo while the issues were open
    (JEG-1772; the search still found them). Every run took that for "nothing is open": 632 issues opened, none closed."""

    class Api:
        def __init__(self, n_open, listed=True, search=True, fails_at=None, incomplete=False):
            self.listed, self.search, self.calls, self.closed = listed, search, [], []
            self.fails_at, self.incomplete = fails_at, incomplete
            self.issues = [{"number": n, "title": "t", "state": "open", "body": f"<!-- ops-alert-key: old-{n} -->"}
                           for n in range(2, n_open + 1)]
            self.issues.insert(0, {"number": 1, "title": "t", "state": "open",
                                   "body": "<!-- ops-alert-key: rebuild-chain-failing -->"})

        def urlopen(self, req, timeout=None):
            method, url = req.get_method(), urllib.parse.urlsplit(req.full_url)
            query = dict(urllib.parse.parse_qsl(url.query))
            self.calls.append((method, url.path))
            newest_first = self.issues[::-1]
            at = (int(query.get("page", 1)) - 1) * 100
            if method == "GET" and "page" in query and (at // 100 + 1 == self.fails_at or url.path == "/search/issues" and at >= 1000):
                raise urllib.error.HTTPError(req.full_url, 422, "Only the first 1000 search results are available", {}, None)
            if url.path == "/search/issues":
                if not self.search:
                    raise urllib.error.HTTPError(req.full_url, 503, "down", {}, None)
                assert query["q"] == "repo:o/r is:issue is:open label:ops-alert" and query["sort"] == "created", query
                return FakeResponse({"total_count": len(newest_first), "incomplete_results": self.incomplete,
                                     "items": [] if self.incomplete else newest_first[at:at + 100]})
            if method == "GET" and url.path.endswith("/issues"):
                return FakeResponse(newest_first[at:at + 100] if self.listed else [])
            return FakeResponse({"number": 999, "has_issues": True})

        def opened(self):
            return self.calls.count(("POST", "/repos/o/r/issues"))

    def reconcile(self, api, alerts):
        out = []
        with mock.patch.object(ma.urllib.request, "urlopen", api.urlopen), \
                contextlib.redirect_stdout(io.StringIO()) as printed:
            _, updated, closed = ma.reconcile(alerts, ma.GitHubIssues("o/r", "t"), NOW, log=out.append)
        return [i["number"] for i, _ in updated], [i["number"] for i in closed], printed.getvalue()

    def test_an_empty_list_is_checked_with_the_search_before_anything_opens(self):
        api = self.Api(1, listed=False)
        updated, _, printed = self.reconcile(api, chain_alert())
        self.assertEqual((0, [1]), (api.opened(), updated))
        self.assertIn("issue list is empty but the search finds 1", printed)
        self.assertEqual([1], self.reconcile(self.Api(1, listed=False), [])[1], "and a cleared alert closes")

    def test_a_failed_search_does_not_hold_the_alert_back(self):
        api = self.Api(1, listed=False, search=False)
        printed = self.reconcile(api, chain_alert())[2]
        self.assertEqual(1, api.opened(), "a copy is better than an alert nobody gets")
        self.assertIn("search failed", printed)

    def test_an_incomplete_search_says_so(self):
        api = self.Api(1, listed=False, incomplete=True)
        self.assertIn("search was incomplete", self.reconcile(api, chain_alert())[2])
        self.assertEqual(1, api.opened())

    def test_a_cut_off_read_keeps_the_newest_and_touches_no_wrong_issue(self):
        """GitHub's search ends at 1,000; a later page can fail; the list is read up to 5,000. Newest come first, so what
        is missing is old. An alert whose only issue is missing opens again, once: then its issue is the newest."""
        def alerts(*keys_):
            return [ma.Alert(k, "t", "b") for k in keys_]
        for name, n, options, oldest_read in (("search limit", 1200, {"listed": False}, 201),
                                              ("search page 3 fails", 450, {"listed": False, "fails_at": 3}, 251),
                                              ("list page 3 fails", 450, {"fails_at": 3}, 251),
                                              ("list limit", 5100, {}, 101)):
            with self.subTest(cut=name):
                api = self.Api(n, **options)
                copy_of_newest = f"<!-- ops-alert-key: old-{n} -->"
                api.issues[oldest_read]["body"] = api.issues[1]["body"] = copy_of_newest   # older copies, read and not read
                keep = [f"old-{i}" for i in range(oldest_read, n) if i != oldest_read + 1]
                updated, closed, printed = self.reconcile(api, alerts(f"old-{n}", *keep))
                self.assertEqual((n, 0, []), (updated[0], api.opened(), closed), "the newest copy is the one kept up to date")
                self.assertIn("may open again", printed)
                closed = self.reconcile(api, alerts(*keep))[1]
                self.assertEqual([n], closed, "a cleared alert closes its newest copy and nothing else")
                self.reconcile(api, alerts("old-3", f"old-{n}", *keep))
                self.assertEqual(1, api.opened(), "an alert whose issue was not read still goes out")

    def test_a_list_that_cannot_be_read_at_all_opens_nothing(self):
        api = self.Api(1, fails_at=1)
        with self.assertRaises(urllib.error.HTTPError):
            self.reconcile(api, chain_alert())
        self.assertEqual(0, api.opened())

    def test_an_issue_past_the_first_page_is_found(self):
        for n in (100, 101, 250):
            with self.subTest(open=n):
                api = self.Api(n)
                self.assertEqual([1], self.reconcile(api, chain_alert())[0])
                self.assertEqual(0, api.opened())
                self.assertNotIn(("GET", "/search/issues"), api.calls)


def pulse(**statuses):
    return {"checked_at": "2026-10-08T23:00:00Z", "sources": [
        {"source": s, "label": s.upper(), "status": st, "stored_week": 5, "chart_week": 5,
         "stages": {"stored_vs_chart": {"status": st, "summary": f"{s} {st}"}},
         "worst_examples": [{"stage": "stored_vs_chart", "grain": "half|1", "name": "Jahmyr Gibbs",
                             "left": 74.0, "right": 74.5, "type": "value_mismatch"}]} for s, st in statuses.items()]}


class FidelityPulseAlertsTest(unittest.TestCase):
    """JEG-480: a red fidelity source opens one fidelity-red-<source> issue; the
    pulse run and the health-artifacts run never close each other's issues."""

    def test_red_source_alerts_amber_does_not(self):
        alerts = ma.pulse_alerts(pulse(cbs="red", usatoday="amber", fantasypros="green"))
        self.assertEqual(["fidelity-red-cbs"], [a.key for a in alerts])
        self.assertIn("Jahmyr Gibbs", alerts[0].body)
        self.assertEqual([], ma.pulse_alerts({"read_error": "x"}))

    def test_runs_own_disjoint_keys(self):
        gh = FakeIssues()
        ma.reconcile(chain_alert(), gh, NOW, log=lambda *_: None)
        ma.reconcile(ma.pulse_alerts(pulse(cbs="red")), gh, NOW, log=lambda *_: None,
                     scope=ma.in_pulse_scope, source="fidelity-pulse.yml")
        self.assertEqual([1, 2], gh.created)
        self.assertIn("by fidelity-pulse.yml", gh.issues[2]["body"])
        # health run with nothing failing must not close the pulse issue ...
        ma.reconcile([], gh, NOW, log=lambda *_: None)
        self.assertEqual([1], gh.closed)
        # ... and a green pulse closes only its own
        ma.reconcile(ma.pulse_alerts(pulse(cbs="green")), gh, NOW, log=lambda *_: None,
                     scope=ma.in_pulse_scope, source="fidelity-pulse.yml")
        self.assertEqual([1, 2], gh.closed)

    def test_unreadable_pulse_leaves_issues_untouched(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict("os.environ", {"GITHUB_REPOSITORY": "o/r",
                                                                              "GITHUB_TOKEN": "t"}), \
                mock.patch.object(ma, "reconcile") as rec, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, ma.main(["--pulse", str(Path(d) / "missing.json")]))
            rec.assert_not_called()



class FakeRepo:
    """GitHub for one repo, behind urlopen: main's data commits and the issues."""

    def __init__(self, *commits):
        self.commits = [{"sha": f"{i:040d}", "at": at, "built": built} for i, (at, built) in enumerate(commits, 1)]
        self.issues, self.calls, self.data_error = {}, [], None

    def urlopen(self, req, timeout=None):
        method, url = req.get_method(), urllib.parse.urlsplit(req.full_url)
        path, query = url.path.removeprefix("/repos/o/r"), dict(urllib.parse.parse_qsl(url.query))
        self.calls.append((method, path))
        body = json.loads(req.data) if req.data else None
        if path.startswith(("/commits", "/contents")) and self.data_error:
            raise self.data_error
        if path == "/commits":
            assert (query["sha"], query["path"]) == ("main", ma.DATA_FILE), query
            hit = [c for c in self.commits if c["at"] <= query["until"]][-1:]
            return FakeResponse([{"sha": c["sha"], "commit": {"committer": {"date": c["at"]}}} for c in hit])
        if path.startswith("/contents/"):
            return FakeResponse({"built_at": next(c["built"] for c in self.commits if c["sha"] == query["ref"])})
        if path == "/issues" and method == "GET":
            return FakeResponse([i for i in self.issues.values() if i["state"] == "open"])
        if path == "/issues":
            n = len(self.issues) + 1
            self.issues[n] = {"number": n, "state": "open", **body}
        elif method == "PATCH":
            self.issues[int(path.split("/")[2])].update(body)
        return FakeResponse(self.issues if path == "/issues" else {"has_issues": True})

    def state(self):
        return [(ma.issue_key(i), i["state"]) for i in self.issues.values()]


class SiteNotDeployedTest(unittest.TestCase):
    """JEG-1725: the live site must serve the data main had 2 hours earlier. From 2026-12-17 19:02 to 12-20 the site
    stayed on the 12-17 17:04 build while main got new data all day, and nothing said so."""

    LIVE = "2026-12-17T17:04:44.368898+00:00"
    COMMITS = (("2026-12-17T17:18:00Z", LIVE), ("2026-12-17T19:02:10Z", "2026-12-17T18:43:00+00:00"),
               ("2026-12-17T20:05:32Z", "2026-12-17T19:48:00+00:00"), ("2026-12-17T21:18:26Z", "2026-12-17T21:00:00+00:00"))

    def pulse(self, checked, live=LIVE, error=None, **statuses):
        return {**pulse(**statuses), "checked_at": checked, "site": {"url": "u", "built_at": live, "error": error}}

    def run_main(self, repo, doc, *args):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(out), \
                mock.patch.dict("os.environ", {"GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": "t"}), \
                mock.patch.dict("os.environ", {"ALERT_WEBHOOK_URL": "", "GITHUB_STEP_SUMMARY": ""}), \
                mock.patch.object(ma.urllib.request, "urlopen", repo.urlopen):
            (Path(d) / "p.json").write_text(json.dumps(doc))
            self.assertEqual(0, ma.main(["--pulse", str(Path(d) / "p.json"), *args]))
        return out.getvalue()

    def test_opens_once_while_new_data_keeps_landing_and_closes_after_the_deploy(self):
        repo = FakeRepo(*self.COMMITS)
        self.run_main(repo, self.pulse("2026-12-17T18:40:00Z"))
        self.assertEqual([], repo.state())
        for checked in ("2026-12-17T21:40:00Z", "2026-12-18T00:40:00Z", "2026-12-18T03:40:00Z"):
            self.run_main(repo, self.pulse(checked))
            self.assertEqual([("site-not-deployed", "open")], repo.state(), checked)
        self.run_main(repo, self.pulse("2026-12-18T06:40:00Z", live=self.COMMITS[-1][1]))
        self.assertEqual([("site-not-deployed", "closed")], repo.state())

    def test_data_under_two_hours_old_is_still_deploying(self):
        for checked, opened in (("2026-12-17T21:02:09Z", 0), ("2026-12-17T21:02:10Z", 1)):
            with self.subTest(checked=checked):
                repo = FakeRepo(*self.COMMITS)
                self.run_main(repo, self.pulse(checked))
                self.assertEqual(opened, len(repo.issues))

    def test_no_new_data_is_not_a_stall_however_old_the_build(self):
        """A code-only commit does not touch the data file (FakeRepo checks the path asked for); one that edits the file
        without a new build is not new data either."""
        repo = FakeRepo(self.COMMITS[0], ("2026-12-17T19:00:00Z", self.LIVE))
        self.run_main(repo, self.pulse("2026-12-19T12:40:00Z"))
        self.assertEqual([], repo.state())
        repo.commits.append({"sha": "f" * 40, "at": "2026-12-19T13:00:00Z", "built": "2026-12-19T12:45:00+00:00"})
        self.run_main(repo, self.pulse("2026-12-19T15:40:00Z"))
        self.assertEqual([("site-not-deployed", "open")], repo.state(), "real data two hours later does count")

    def test_a_site_ahead_of_the_data_due_is_up_to_date(self):
        repo = FakeRepo(*self.COMMITS)
        self.run_main(repo, self.pulse("2026-12-17T21:40:00Z"))
        self.run_main(repo, self.pulse("2026-12-17T21:50:00Z", live=self.COMMITS[-1][1]))
        self.assertEqual([("site-not-deployed", "closed")], repo.state())

    def test_an_unreadable_site_or_main_opens_nothing_and_closes_nothing(self):
        """Unknown is neither stalled nor up to date. The run's other alerts still go out."""
        down = OSError("down")
        for name, doc, error in (
                ("site", {"live": None, "error": "timed out"}, None), ("no build time", {"live": None}, None),
                ("stale copy with an error", {"error": "timed out"}, None), ("main", {}, down)):
            with self.subTest(unknown=name):
                repo = FakeRepo(*self.COMMITS)
                repo.data_error = error
                out = self.run_main(repo, self.pulse("2026-12-17T21:40:00Z", **doc, cbs="red"))
                self.assertEqual([("fidelity-red-cbs", "open")], repo.state())
                self.assertIn("live site deploy unknown", out)
                repo.data_error = None
                self.run_main(repo, self.pulse("2026-12-18T00:40:00Z"))
                repo.data_error = error
                self.run_main(repo, self.pulse("2026-12-18T03:40:00Z", **doc))
                self.assertEqual([("fidelity-red-cbs", "closed"), ("site-not-deployed", "open")], repo.state())

    def test_main_without_data_that_old_is_unknown(self):
        repo = FakeRepo(self.COMMITS[-1])
        self.assertIn("live site deploy unknown", self.run_main(repo, self.pulse("2026-12-17T21:40:00Z")))
        self.assertEqual([], repo.state())

    def test_the_health_run_does_not_close_it(self):
        gh = FakeIssues()
        alert = ma.site_deploy_alert(self.pulse("2026-12-17T21:40:00Z"), lambda before: {
            "sha": "a" * 40, "committed_at": self.COMMITS[1][0], "built_at": self.COMMITS[1][1]})
        ma.reconcile([alert], gh, NOW, log=lambda *_: None, scope=ma.in_pulse_scope)
        ma.reconcile([], gh, NOW, log=lambda *_: None)
        self.assertEqual(([1], []), (gh.created, gh.closed))
        self.assertIn("The Mac publishes the site unless", alert.body)

    def test_the_check_only_reads_and_a_dry_run_opens_nothing(self):
        repo = FakeRepo(*self.COMMITS)
        self.assertIn("site-not-deployed", self.run_main(repo, self.pulse("2026-12-17T21:40:00Z"), "--dry-run"))
        self.assertEqual({"GET"}, {method for method, _ in repo.calls})


if __name__ == "__main__":
    unittest.main()
