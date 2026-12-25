"""Draft pull health check tests (JEG-1956, JEG-2054).

Covers: ok status, stale in each seasonal window, failed status, missing
source, Jan-May vs Jun-Dec boundary, static migration checks, and
content-age checks (JEG-2054): both sides of each window boundary,
off-season informational-only, null/unknown source date.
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
    """Generate an ok row per source, each pulled age_hours before now_iso.

    fantasypros_ecr gets a fresh source_updated_at (1 h ago) so the
    content-age check does not fail when the test runs in the Jun–Sep window.
    """
    from datetime import datetime, timezone, timedelta
    now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
    pulled_at = (now - timedelta(hours=age_hours)).isoformat()
    return [
        {"source": "fantasypros_ecr", "status": "ok", "rows": 100,
         "pulled_at": pulled_at, "source_updated_at": pulled_at},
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


# ---------------------------------------------------------------------------
# Content-age checks (JEG-2054)
# ---------------------------------------------------------------------------

def _ok_rows_with_content(*, now_iso, pull_age_hours=1, content_age_days,
                           source="fantasypros_ecr"):
    """Single ok row for `source` with pull_age_hours old pull and
    source_updated_at set content_age_days before now_iso.
    For espn/ffc_adp pass content_age_days=None to omit source_updated_at.
    """
    from datetime import datetime, timezone, timedelta
    now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
    pulled_at = (now - timedelta(hours=pull_age_hours)).isoformat()
    row = {"source": source, "status": "ok", "rows": 100, "pulled_at": pulled_at}
    if content_age_days is not None:
        src_updated = (now - timedelta(days=content_age_days)).isoformat()
        row["source_updated_at"] = src_updated
    # Always fill the other two sources with fresh, known-good rows.
    other_sources = [s for s in ["fantasypros_ecr", "espn", "ffc_adp"] if s != source]
    rows = [row]
    for s in other_sources:
        rows.append({"source": s, "status": "ok", "rows": 50, "pulled_at": pulled_at})
    return rows


class TestContentAgePreDraftWindow(unittest.TestCase):
    """Jun 1 – Jul 31: 7-day limit, failing=True."""

    NOW_JUN = "2026-06-15T12:00:00Z"
    NOW_JUL = "2026-07-15T12:00:00Z"

    def test_fresh_content_ok_june(self):
        rows = _ok_rows_with_content(now_iso=self.NOW_JUN, content_age_days=5)
        out, code = _run_health(rows, self.NOW_JUN)
        self.assertEqual(code, 0, msg=out)
        self.assertIn("OK", out)
        self.assertIn("content 5", out)

    def test_old_content_fails_june(self):
        rows = _ok_rows_with_content(now_iso=self.NOW_JUN, content_age_days=8)
        out, code = _run_health(rows, self.NOW_JUN)
        self.assertNotEqual(code, 0, msg=out)
        self.assertIn("FAIL", out)
        self.assertIn("content_old" if False else "content", out)
        self.assertIn("limit 7d", out)

    def test_exactly_at_limit_ok_june(self):
        # Exactly 7 days is not over limit → ok.
        rows = _ok_rows_with_content(now_iso=self.NOW_JUN, content_age_days=7)
        out, code = _run_health(rows, self.NOW_JUN)
        self.assertEqual(code, 0, msg=out)

    def test_fresh_content_ok_july(self):
        rows = _ok_rows_with_content(now_iso=self.NOW_JUL, content_age_days=3)
        out, code = _run_health(rows, self.NOW_JUL)
        self.assertEqual(code, 0, msg=out)

    def test_old_content_fails_july(self):
        rows = _ok_rows_with_content(now_iso=self.NOW_JUL, content_age_days=10)
        out, code = _run_health(rows, self.NOW_JUL)
        self.assertNotEqual(code, 0, msg=out)
        self.assertIn("limit 7d", out)


class TestContentAgeActiveDraftWindow(unittest.TestCase):
    """Aug 1 – Sep 9: 3-day limit, failing=True."""

    NOW_AUG = "2026-08-15T12:00:00Z"
    NOW_SEP8 = "2026-09-08T12:00:00Z"

    def test_fresh_content_ok_august(self):
        rows = _ok_rows_with_content(now_iso=self.NOW_AUG, content_age_days=2)
        out, code = _run_health(rows, self.NOW_AUG)
        self.assertEqual(code, 0, msg=out)

    def test_old_content_fails_august(self):
        rows = _ok_rows_with_content(now_iso=self.NOW_AUG, content_age_days=4)
        out, code = _run_health(rows, self.NOW_AUG)
        self.assertNotEqual(code, 0, msg=out)
        self.assertIn("limit 3d", out)

    def test_fresh_content_ok_sep8(self):
        rows = _ok_rows_with_content(now_iso=self.NOW_SEP8, content_age_days=2)
        out, code = _run_health(rows, self.NOW_SEP8)
        self.assertEqual(code, 0, msg=out)

    def test_old_content_fails_sep8(self):
        rows = _ok_rows_with_content(now_iso=self.NOW_SEP8, content_age_days=5)
        out, code = _run_health(rows, self.NOW_SEP8)
        self.assertNotEqual(code, 0, msg=out)
        self.assertIn("limit 3d", out)


class TestContentAgeOffSeason(unittest.TestCase):
    """Sep 10 – May 31: informational only, exits 0 regardless of content age."""

    def test_old_content_exits_0_sep10(self):
        # Sep 10 is the first off-season day.
        rows = _ok_rows_with_content(now_iso="2026-09-10T12:00:00Z",
                                     content_age_days=30)
        out, code = _run_health(rows, "2026-09-10T12:00:00Z")
        self.assertEqual(code, 0, msg=out)
        self.assertIn("OK", out)

    def test_old_content_exits_0_december(self):
        # Dec 25: deep off-season, fantasypros_ecr is 106 days old → still 0.
        rows = _ok_rows_with_content(now_iso="2026-12-25T12:00:00Z",
                                     content_age_days=106)
        out, code = _run_health(rows, "2026-12-25T12:00:00Z")
        self.assertEqual(code, 0, msg=out)
        self.assertIn("OK", out)

    def test_old_content_exits_0_may31(self):
        rows = _ok_rows_with_content(now_iso="2027-05-31T12:00:00Z",
                                     content_age_days=200)
        out, code = _run_health(rows, "2027-05-31T12:00:00Z")
        self.assertEqual(code, 0, msg=out)


class TestContentAgeWindowBoundaries(unittest.TestCase):
    """Exact boundary dates: Jun 1, Aug 1, Sep 9/10."""

    # test_may31_informational_old_content_exits_0 removed: duplicate of
    # TestContentAgeOffSeason.test_old_content_exits_0_may31.

    def test_jun1_window_starts_old_content_fails(self):
        # Jun 1: pre-draft window opens, limit 7d. 10 days → fail.
        rows = _ok_rows_with_content(now_iso="2027-06-01T01:00:00Z",
                                     content_age_days=10)
        out, code = _run_health(rows, "2027-06-01T01:00:00Z")
        self.assertNotEqual(code, 0, msg=out)
        self.assertIn("limit 7d", out)

    def test_aug1_tightens_to_3d_limit(self):
        # Aug 1: active draft window, limit drops to 3d. 5 days → fail.
        rows = _ok_rows_with_content(now_iso="2026-08-01T00:00:00Z",
                                     content_age_days=5)
        out, code = _run_health(rows, "2026-08-01T00:00:00Z")
        self.assertNotEqual(code, 0, msg=out)
        self.assertIn("limit 3d", out)

    def test_sep9_still_in_window(self):
        # Sep 9 is the last failing day. 5 days → fail.
        rows = _ok_rows_with_content(now_iso="2026-09-09T23:00:00Z",
                                     content_age_days=5)
        out, code = _run_health(rows, "2026-09-09T23:00:00Z")
        self.assertNotEqual(code, 0, msg=out)

    def test_sep10_first_off_season_day(self):
        # Sep 10: window ends. Same 5-day-old content → 0.
        rows = _ok_rows_with_content(now_iso="2026-09-10T00:00:00Z",
                                     content_age_days=5)
        out, code = _run_health(rows, "2026-09-10T00:00:00Z")
        self.assertEqual(code, 0, msg=out)


class TestContentAgeNullDate(unittest.TestCase):
    """Null / missing source_updated_at behaviour by source type."""

    def test_espn_null_date_shown_as_unknown_year_round(self):
        # espn never records a source date; "content unknown" should appear
        # in the output at all times (not only in-window).
        from datetime import datetime, timezone, timedelta
        for now_iso in ("2026-07-01T12:00:00Z", "2026-12-25T12:00:00Z"):
            now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
            pulled_at = (now - timedelta(hours=1)).isoformat()
            rows = [
                {"source": "fantasypros_ecr", "status": "ok", "rows": 100,
                 "pulled_at": pulled_at, "source_updated_at": pulled_at},
                {"source": "espn", "status": "ok", "rows": 50,
                 "pulled_at": pulled_at},  # no source_updated_at → unknown
                {"source": "ffc_adp", "status": "ok", "rows": 20,
                 "pulled_at": pulled_at},
            ]
            out, code = _run_health(rows, now_iso)
            self.assertIn("espn ok", out, msg=f"{now_iso}: {out}")
            self.assertIn("content unknown", out, msg=f"{now_iso}: {out}")

    def test_ffc_adp_no_key_shown_as_unknown_year_round(self):
        # ffc_adp has no source_updated_at column; "content unknown" year-round.
        from datetime import datetime, timezone, timedelta
        for now_iso in ("2026-08-01T12:00:00Z", "2026-11-01T12:00:00Z"):
            now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
            pulled_at = (now - timedelta(hours=1)).isoformat()
            rows = [
                {"source": "fantasypros_ecr", "status": "ok", "rows": 100,
                 "pulled_at": pulled_at, "source_updated_at": pulled_at},
                {"source": "espn", "status": "ok", "rows": 50,
                 "pulled_at": pulled_at, "source_updated_at": None},
                {"source": "ffc_adp", "status": "ok", "rows": 20,
                 "pulled_at": pulled_at},  # no key
            ]
            out, code = _run_health(rows, now_iso)
            self.assertIn("ffc_adp ok", out, msg=f"{now_iso}: {out}")
            self.assertIn("content unknown", out, msg=f"{now_iso}: {out}")

    def test_null_date_no_fail_outside_window_even_for_sources_with_date(self):
        # Off-season: fantasypros_ecr null exits 0 (window not active).
        rows = _ok_rows_with_content(now_iso="2026-12-25T12:00:00Z",
                                     content_age_days=None)
        rows[0]["source_updated_at"] = None
        out, code = _run_health(rows, "2026-12-25T12:00:00Z")
        self.assertEqual(code, 0, msg=out)


# ---------------------------------------------------------------------------
# Fix-1: SOURCES_WITH_DATE null/missing fails in-window (JEG-2054 review)
# ---------------------------------------------------------------------------

class TestSourcesWithDateNullInWindow(unittest.TestCase):
    """fantasypros_ecr null, absent, or unparseable source date → FAIL in window."""

    NOW_JUN = "2026-07-01T12:00:00Z"

    def _base_rows(self, now_iso):
        from datetime import datetime, timezone, timedelta
        now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
        pulled = (now - timedelta(hours=1)).isoformat()
        return [
            {"source": "espn", "status": "ok", "rows": 50, "pulled_at": pulled},
            {"source": "ffc_adp", "status": "ok", "rows": 20, "pulled_at": pulled},
        ]

    def test_null_source_updated_at_fails_in_window(self):
        # Fix 1: fantasypros_ecr null → FAIL ("content date missing").
        from datetime import datetime, timezone, timedelta
        now = datetime.fromisoformat(self.NOW_JUN.replace("Z", "+00:00"))
        pulled = (now - timedelta(hours=1)).isoformat()
        rows = self._base_rows(self.NOW_JUN) + [
            {"source": "fantasypros_ecr", "status": "ok", "rows": 100,
             "pulled_at": pulled, "source_updated_at": None},
        ]
        out, code = _run_health(rows, self.NOW_JUN)
        self.assertNotEqual(code, 0, msg=out)
        self.assertIn("content date missing", out)

    def test_absent_key_fails_in_window(self):
        # Fix 1: missing key (no source_updated_at) → FAIL.
        from datetime import datetime, timezone, timedelta
        now = datetime.fromisoformat(self.NOW_JUN.replace("Z", "+00:00"))
        pulled = (now - timedelta(hours=1)).isoformat()
        rows = self._base_rows(self.NOW_JUN) + [
            {"source": "fantasypros_ecr", "status": "ok", "rows": 100,
             "pulled_at": pulled},  # key absent
        ]
        out, code = _run_health(rows, self.NOW_JUN)
        self.assertNotEqual(code, 0, msg=out)
        self.assertIn("content date missing", out)

    def test_espn_null_still_exits_0_in_window(self):
        # Fix 1: espn is NOT in SOURCES_WITH_DATE → null never fails.
        from datetime import datetime, timezone, timedelta
        now = datetime.fromisoformat(self.NOW_JUN.replace("Z", "+00:00"))
        pulled = (now - timedelta(hours=1)).isoformat()
        rows = [
            {"source": "fantasypros_ecr", "status": "ok", "rows": 100,
             "pulled_at": pulled, "source_updated_at": pulled},
            {"source": "espn", "status": "ok", "rows": 50,
             "pulled_at": pulled, "source_updated_at": None},
            {"source": "ffc_adp", "status": "ok", "rows": 20, "pulled_at": pulled},
        ]
        out, code = _run_health(rows, self.NOW_JUN)
        self.assertEqual(code, 0, msg=out)
        self.assertIn("content unknown", out)

    def test_null_source_date_exits_0_off_season(self):
        # Fix 1: off-season null still exits 0.
        from datetime import datetime, timezone, timedelta
        now_iso = "2026-10-01T12:00:00Z"
        now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
        pulled = (now - timedelta(hours=1)).isoformat()
        rows = self._base_rows(now_iso) + [
            {"source": "fantasypros_ecr", "status": "ok", "rows": 100,
             "pulled_at": pulled, "source_updated_at": None},
        ]
        out, code = _run_health(rows, now_iso)
        self.assertEqual(code, 0, msg=out)


# ---------------------------------------------------------------------------
# Fix-3: raw ms comparison (JEG-2054 review)
# ---------------------------------------------------------------------------

class TestContentAgeMsComparison(unittest.TestCase):
    """Limit is compared in raw ms; a fractional excess that rounds away must fail."""

    def test_7days_plus_1_hour_fails_7day_limit(self):
        # 7 days + 1 h = 169 h = 7.04d which rounds to 7.0 — old code passed it.
        # Raw ms check: 7*864e5 + 3600000 > 7*864e5 → must fail.
        from datetime import datetime, timezone, timedelta
        now_iso = "2026-07-01T12:00:00Z"
        now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
        pulled = (now - timedelta(hours=1)).isoformat()
        src_updated = (now - timedelta(days=7, hours=1)).isoformat()
        rows = [
            {"source": "fantasypros_ecr", "status": "ok", "rows": 100,
             "pulled_at": pulled, "source_updated_at": src_updated},
            {"source": "espn", "status": "ok", "rows": 50, "pulled_at": pulled},
            {"source": "ffc_adp", "status": "ok", "rows": 20, "pulled_at": pulled},
        ]
        out, code = _run_health(rows, now_iso)
        self.assertNotEqual(code, 0, msg=out)
        self.assertIn("limit 7d", out)

    def test_exactly_7_days_ok(self):
        # Exactly 7*864e5 ms is NOT over the limit → ok.
        from datetime import datetime, timezone, timedelta
        now_iso = "2026-07-01T12:00:00Z"
        now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
        pulled = (now - timedelta(hours=1)).isoformat()
        src_updated = (now - timedelta(days=7)).isoformat()
        rows = [
            {"source": "fantasypros_ecr", "status": "ok", "rows": 100,
             "pulled_at": pulled, "source_updated_at": src_updated},
            {"source": "espn", "status": "ok", "rows": 50, "pulled_at": pulled},
            {"source": "ffc_adp", "status": "ok", "rows": 20, "pulled_at": pulled},
        ]
        out, code = _run_health(rows, now_iso)
        self.assertEqual(code, 0, msg=out)


# ---------------------------------------------------------------------------
# Fix-4: unparseable date treated as missing (JEG-2054 review)
# ---------------------------------------------------------------------------

class TestUnparseableSourceDate(unittest.TestCase):
    """An unparseable source_updated_at must behave like null (missing)."""

    def test_unparseable_date_fails_in_window_for_sources_with_date(self):
        # Fix 4: "not-a-date" → NaN → treated as absent → FAIL for fantasypros_ecr.
        from datetime import datetime, timezone, timedelta
        now_iso = "2026-07-15T12:00:00Z"
        now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
        pulled = (now - timedelta(hours=1)).isoformat()
        rows = [
            {"source": "fantasypros_ecr", "status": "ok", "rows": 100,
             "pulled_at": pulled, "source_updated_at": "not-a-date"},
            {"source": "espn", "status": "ok", "rows": 50, "pulled_at": pulled},
            {"source": "ffc_adp", "status": "ok", "rows": 20, "pulled_at": pulled},
        ]
        out, code = _run_health(rows, now_iso)
        self.assertNotEqual(code, 0, msg=out)
        self.assertIn("content date missing", out)

    def test_unparseable_date_exits_0_off_season(self):
        # Fix 4: off-season unparseable → exits 0 (window not active).
        from datetime import datetime, timezone, timedelta
        now_iso = "2026-11-01T12:00:00Z"
        now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
        pulled = (now - timedelta(hours=1)).isoformat()
        rows = [
            {"source": "fantasypros_ecr", "status": "ok", "rows": 100,
             "pulled_at": pulled, "source_updated_at": "not-a-date"},
            {"source": "espn", "status": "ok", "rows": 50, "pulled_at": pulled},
            {"source": "ffc_adp", "status": "ok", "rows": 20, "pulled_at": pulled},
        ]
        out, code = _run_health(rows, now_iso)
        self.assertEqual(code, 0, msg=out)


if __name__ == "__main__":
    unittest.main()
