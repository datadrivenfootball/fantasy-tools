"""Draft pull health check tests (JEG-1956).

Covers: ok status, stale in each seasonal window, failed status, missing
source, Jan-May vs Jun-Dec boundary, and static migration checks.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "supabase" / "migrations" / "draft_pull_cadence_20261217.sql"
ROLLBACK = ROOT / "supabase" / "rollbacks" / "draft_pull_cadence_20261217.sql"
HEALTH = ROOT / "tools" / "draft_pull_health.mjs"


def _node():
    node = shutil.which("node")
    if node is None:
        raise unittest.SkipTest("node not installed")
    return node


def _run_health(rows, now_iso, *, expect_ok=True):
    """Run draft_pull_health.mjs with mock data and an injected clock.

    Returns (stdout, returncode).
    """
    with tempfile.NamedTemporaryFile(suffix=".json", mode="w", delete=False) as f:
        json.dump(rows, f)
        mock_path = f.name
    res = subprocess.run(
        [_node(), str(HEALTH), "--now", now_iso, "--mock-data", mock_path],
        capture_output=True, text=True, cwd=ROOT,
    )
    Path(mock_path).unlink(missing_ok=True)
    return res.stdout.strip(), res.returncode


def _ok_rows(*, now_iso, age_hours=1):
    """Generate an ok row per source, each pulled age_hours before now_iso."""
    from datetime import datetime, timezone, timedelta
    now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
    pulled_at = (now - timedelta(hours=age_hours)).isoformat()
    return [
        {"source": "fantasypros_ecr", "status": "ok", "rows": 100, "pulled_at": pulled_at},
        {"source": "espn", "status": "ok", "rows": 200, "pulled_at": pulled_at},
        {"source": "ffc_adp", "status": "ok", "rows": 1, "pulled_at": pulled_at},
    ]


# ---------------------------------------------------------------------------
# Node-based integration tests
# ---------------------------------------------------------------------------

class TestHealthOk(unittest.TestCase):
    def test_all_ok_june(self):
        rows = _ok_rows(now_iso="2026-07-01T12:00:00Z", age_hours=2)
        out, code = _run_health(rows, "2026-07-01T12:00:00Z")
        self.assertEqual(code, 0)
        self.assertIn("OK", out)
        self.assertIn("fantasypros_ecr ok", out)
        self.assertIn("espn ok", out)

    def test_all_ok_february(self):
        rows = _ok_rows(now_iso="2026-02-10T12:00:00Z", age_hours=24)
        out, code = _run_health(rows, "2026-02-10T12:00:00Z")
        self.assertEqual(code, 0)
        self.assertIn("OK", out)


class TestHealthStale(unittest.TestCase):
    def test_stale_june_dec_limit_36h(self):
        # June window: limit 36 h. Use 40 h age → should fail.
        rows = _ok_rows(now_iso="2026-07-15T12:00:00Z", age_hours=40)
        out, code = _run_health(rows, "2026-07-15T12:00:00Z")
        self.assertNotEqual(code, 0)
        self.assertIn("FAIL", out)
        self.assertIn("stale", out)
        self.assertIn("limit 36h", out)

    def test_stale_jan_may_limit_192h(self):
        # May window: limit 192 h (8 days). Use 200 h age → should fail.
        rows = _ok_rows(now_iso="2026-05-01T12:00:00Z", age_hours=200)
        out, code = _run_health(rows, "2026-05-01T12:00:00Z")
        self.assertNotEqual(code, 0)
        self.assertIn("FAIL", out)
        self.assertIn("stale", out)
        self.assertIn("limit 192h", out)

    def test_not_stale_jan_may_within_limit(self):
        # 7 days = 168 h < 192 h limit → ok.
        rows = _ok_rows(now_iso="2026-03-01T12:00:00Z", age_hours=168)
        out, code = _run_health(rows, "2026-03-01T12:00:00Z")
        self.assertEqual(code, 0)
        self.assertIn("OK", out)

    def test_not_stale_june_within_limit(self):
        # 35 h < 36 h limit → ok.
        rows = _ok_rows(now_iso="2026-08-10T12:00:00Z", age_hours=35)
        out, code = _run_health(rows, "2026-08-10T12:00:00Z")
        self.assertEqual(code, 0)
        self.assertIn("OK", out)


class TestHealthBoundary(unittest.TestCase):
    def test_may_to_june_boundary(self):
        # May 31: 192 h limit. 150 h age → ok.
        rows = _ok_rows(now_iso="2026-05-31T23:00:00Z", age_hours=150)
        out, code = _run_health(rows, "2026-05-31T23:00:00Z")
        self.assertEqual(code, 0, msg=out)

        # June 1: 36 h limit. Same 150 h age → stale.
        out2, code2 = _run_health(rows, "2026-06-01T01:00:00Z")
        self.assertNotEqual(code2, 0, msg=out2)
        self.assertIn("stale", out2)

    def test_december_uses_36h_limit(self):
        rows = _ok_rows(now_iso="2026-12-17T12:00:00Z", age_hours=40)
        out, code = _run_health(rows, "2026-12-17T12:00:00Z")
        self.assertNotEqual(code, 0)
        self.assertIn("limit 36h", out)

    def test_january_uses_192h_limit(self):
        rows = _ok_rows(now_iso="2027-01-05T12:00:00Z", age_hours=40)
        out, code = _run_health(rows, "2027-01-05T12:00:00Z")
        self.assertEqual(code, 0, msg=out)  # 40 h < 192 h limit


class TestHealthFailedStatus(unittest.TestCase):
    def test_failed_status_exits_nonzero(self):
        rows = [
            {"source": "fantasypros_ecr", "status": "failed", "rows": 0,
             "pulled_at": "2026-07-01T10:00:00Z"},
            {"source": "espn", "status": "ok", "rows": 200,
             "pulled_at": "2026-07-01T10:00:00Z"},
        ]
        out, code = _run_health(rows, "2026-07-01T12:00:00Z")
        self.assertNotEqual(code, 0)
        self.assertIn("FAIL", out)
        self.assertIn("fantasypros_ecr", out)
        self.assertIn("failed", out)

    def test_zero_rows_exits_nonzero(self):
        rows = [
            {"source": "fantasypros_ecr", "status": "ok", "rows": 0,
             "pulled_at": "2026-07-01T10:00:00Z"},
            {"source": "espn", "status": "ok", "rows": 200,
             "pulled_at": "2026-07-01T10:00:00Z"},
        ]
        out, code = _run_health(rows, "2026-07-01T12:00:00Z")
        self.assertNotEqual(code, 0)
        self.assertIn("FAIL", out)
        self.assertIn("empty", out)


class TestHealthMissingSource(unittest.TestCase):
    def test_missing_source_exits_nonzero(self):
        rows = [
            {"source": "espn", "status": "ok", "rows": 200,
             "pulled_at": "2026-07-01T10:00:00Z"},
        ]
        out, code = _run_health(rows, "2026-07-01T12:00:00Z")
        self.assertNotEqual(code, 0)
        self.assertIn("FAIL", out)
        self.assertIn("fantasypros_ecr", out)
        self.assertIn("missing", out)

    def test_missing_adp_exits_nonzero(self):
        # JEG-2156: ADP is watched like the other two.
        rows = _ok_rows(now_iso="2026-07-01T12:00:00Z")[:2]
        out, code = _run_health(rows, "2026-07-01T12:00:00Z")
        self.assertNotEqual(code, 0)
        self.assertIn("ffc_adp missing", out)

    def test_no_rows_at_all_exits_nonzero(self):
        out, code = _run_health([], "2026-07-01T12:00:00Z")
        self.assertNotEqual(code, 0)
        self.assertIn("FAIL", out)


# ---------------------------------------------------------------------------
# Static migration checks
# ---------------------------------------------------------------------------

class TestMigrationStatic(unittest.TestCase):
    def test_migration_exists(self):
        self.assertTrue(MIGRATION.exists(), f"Missing: {MIGRATION}")

    def test_rollback_exists(self):
        self.assertTrue(ROLLBACK.exists(), f"Missing: {ROLLBACK}")

    def test_migration_has_weekly_cron(self):
        text = MIGRATION.read_text()
        self.assertIn("15 11 * 1-5 1", text, "Missing weekly cron expression (Jan-May Mondays)")

    def test_migration_has_daily_cron(self):
        text = MIGRATION.read_text()
        self.assertIn("15 11 * 6-12 *", text, "Missing daily cron expression (Jun-Dec)")

    def test_migration_has_both_job_names(self):
        text = MIGRATION.read_text()
        self.assertIn("draft-pull-weekly", text)
        self.assertIn("draft-pull-daily", text)

    def test_migration_idempotent_guards(self):
        text = MIGRATION.read_text()
        # Both unschedule-if-exists guards must be present
        self.assertGreaterEqual(text.count("cron.unschedule"), 2)

    def test_rollback_restores_original_schedule(self):
        text = ROLLBACK.read_text()
        # Must re-create the original flat daily job
        self.assertIn("15 11 * * *", text, "Rollback must restore original '15 11 * * *' schedule")
        self.assertIn("draft-pull-daily", text)

    def test_rollback_removes_weekly_job(self):
        text = ROLLBACK.read_text()
        self.assertIn("draft-pull-weekly", text)
        # Should unschedule weekly
        self.assertIn("cron.unschedule", text)


if __name__ == "__main__":
    unittest.main()
