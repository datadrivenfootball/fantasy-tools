"""Tests for pipelines/stopped_jobs_alert.py (JEG-2414).

Covers: stopped (>3 h), running (recent), exactly at the boundary, unreadable
with an open issue, resumed closes it, and the two scope directions
(stopped-jobs scope owns its key; health-artifacts default scope does not).
"""
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from pipelines import monitor_alerts as ma
from pipelines import stopped_jobs_alert as sja

NOW = datetime(2027, 1, 2, 0, 0, tzinfo=timezone.utc)
STALE = sja.DISPATCH_STALE_HOURS


def make_issue(key):
    """Minimal open issue with an ops-alert-key marker."""
    return {"number": 1, "title": f"[ops-alert] {key}", "state": "open",
            "body": f"<!-- ops-alert-key: {key} -->"}


class StoppedJobsAlertTest(unittest.TestCase):
    # ----------------------------------------------------------------- alert fn

    def test_no_alert_when_recent(self):
        newest_at = NOW - timedelta(hours=STALE - 0.5)
        self.assertIsNone(sja.stopped_jobs_alert(newest_at, NOW))

    def test_no_alert_at_boundary(self):
        newest_at = NOW - timedelta(hours=STALE)
        self.assertIsNone(sja.stopped_jobs_alert(newest_at, NOW))

    def test_alert_when_stopped_over_threshold(self):
        newest_at = NOW - timedelta(hours=STALE + 0.01)
        alert = sja.stopped_jobs_alert(newest_at, NOW)
        self.assertIsNotNone(alert)
        self.assertEqual(alert.key, sja.STOPPED_JOBS_KEY)
        self.assertIn("github_dispatch_token", alert.body)
        self.assertIn("pg_cron", alert.body)
        # must not print or reference the token value
        self.assertNotIn("ghp_", alert.body)
        self.assertNotIn("secret", alert.body.lower())

    def test_no_alert_when_unreadable(self):
        # None = unreadable; caller leaves open issue alone
        self.assertIsNone(sja.stopped_jobs_alert(None, NOW))

    # ----------------------------------------------------------------- scope

    def test_stopped_jobs_scope_owns_its_key(self):
        self.assertTrue(sja.in_stopped_jobs_scope(sja.STOPPED_JOBS_KEY))

    def test_stopped_jobs_scope_does_not_own_other_keys(self):
        for key in ("rebuild-chain-failing", "source-stuck-espn",
                    "fidelity-red-espn", "site-not-deployed", ""):
            self.assertFalse(sja.in_stopped_jobs_scope(key),
                             f"should not own: {key!r}")

    def test_health_artifacts_default_scope_does_not_own_stopped_jobs_key(self):
        # The default scope in plan/reconcile must exclude the stopped-jobs key
        # so health-artifacts.yml never closes the stopped-jobs issue.
        self.assertFalse(ma._default_scope(sja.STOPPED_JOBS_KEY))

    def test_health_artifacts_default_scope_owns_its_own_keys(self):
        for key in ("rebuild-chain-failing", "source-stuck-espn",
                    "monitor-unreadable", "security-regression"):
            self.assertTrue(ma._default_scope(key), f"should own: {key!r}")

    # ----------------------------------------------------------------- reconcile

    def _make_client(self, open_issues):
        client = mock.MagicMock()
        client.open_issues.return_value = open_issues
        client.create.return_value = {"number": 99}
        return client

    def test_stopped_opens_issue(self):
        newest_at = NOW - timedelta(hours=STALE + 1)
        alert = sja.stopped_jobs_alert(newest_at, NOW)
        client = self._make_client([])
        to_open, _, _ = ma.plan([alert], [], scope=sja.in_stopped_jobs_scope)
        self.assertEqual([alert], to_open)

    def test_resumed_closes_issue(self):
        # jobs running again: no alert; open issue should be closed
        newest_at = NOW - timedelta(hours=1)
        alert = sja.stopped_jobs_alert(newest_at, NOW)  # None
        self.assertIsNone(alert)
        open_issue = make_issue(sja.STOPPED_JOBS_KEY)
        to_open, to_update, to_close = ma.plan(
            [], [open_issue], scope=sja.in_stopped_jobs_scope)
        self.assertEqual([], to_open)
        self.assertEqual([open_issue], to_close)

    def test_health_artifacts_does_not_close_stopped_jobs_issue(self):
        # A stopped-jobs issue open while health-artifacts runs its own reconcile
        # must not be added to to_close.
        open_issue = make_issue(sja.STOPPED_JOBS_KEY)
        to_open, _, to_close = ma.plan(
            [], [open_issue], scope=ma._default_scope)
        self.assertEqual([], to_open)
        self.assertEqual([], to_close)

    # ----------------------------------------------------------------- main

    def test_main_dry_run_no_credentials(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            rc = sja.main(["--dry-run"])
        self.assertEqual(0, rc)

    def run_main(self, runs, args=(), issues=(), error=None):
        """main() with GitHub's run list answering `runs`; returns (rc, the issue client)."""
        client = mock.Mock()
        client.open_issues.return_value = list(issues)
        if error:
            client.ensure_label.side_effect = error
        answer = mock.MagicMock()
        answer.__enter__.return_value.read.return_value = json.dumps(runs).encode()
        with mock.patch.object(sja.urllib.request, "urlopen", return_value=answer), \
             mock.patch.object(sja, "GitHubIssues", return_value=client), \
             mock.patch.dict("os.environ", {"GITHUB_REPOSITORY": "org/repo", "GITHUB_TOKEN": "tok"}, clear=True):
            return sja.main(list(args)), client

    @staticmethod
    def started(hours_ago):
        at = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
        return {"workflow_runs": [{"created_at": at.strftime("%Y-%m-%dT%H:%M:%SZ")}]}

    def test_main_opens_one_issue_when_stopped(self):
        rc, client = self.run_main(self.started(5))
        self.assertEqual(0, rc)
        self.assertEqual(1, client.create.call_count)
        client.close.assert_not_called()

    def test_main_closes_the_issue_when_jobs_run_again(self):
        rc, client = self.run_main(self.started(0.5), issues=[make_issue(sja.STOPPED_JOBS_KEY)])
        self.assertEqual(0, rc)
        self.assertEqual(1, client.close.call_count)
        client.create.assert_not_called()

    def test_main_touches_nothing_when_the_list_is_unreadable(self):
        for runs in ({}, {"workflow_runs": []}, [], {"workflow_runs": [{}]},
                     {"workflow_runs": [{"created_at": "not a date"}]}):
            with self.subTest(runs=runs):
                rc, client = self.run_main(runs, issues=[make_issue(sja.STOPPED_JOBS_KEY)])
                self.assertEqual(0, rc)
                self.assertEqual([], client.method_calls)

    def test_main_dry_run_touches_nothing(self):
        rc, client = self.run_main(self.started(5), args=["--dry-run"])
        self.assertEqual(0, rc)
        self.assertEqual([], client.method_calls)

    def test_main_fails_when_the_alert_cannot_be_delivered(self):
        rc, _ = self.run_main(self.started(5), error=RuntimeError("GitHub said no"))
        self.assertEqual(1, rc)


if __name__ == "__main__":
    unittest.main()
