"""JEG-2044: a CBS ROS snapshot is dated by the New York day, never UTC.

The content week flips on Tuesday in New York (pipelines/nfl_week.py), and
save_cbsros_references files a snapshot under current_nfl_week(vintage). The
workflows passed `--date "$(date -u +%F)"`, so the pull at 2026-12-22 03:26 UTC
(Monday 22:26 ET, during Monday Night Football) was saved as 2026-12-22, Week
16. It matched the Week 15 capture taken four hours earlier (353 of 354 ppg),
and post-rebuild validation failed every chain run with "cbsros_vorp: prior
week identical to the served values" (JEG-2026).
"""
from __future__ import annotations

import re
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "pipelines", ROOT / "pipelines" / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import nfl_week  # noqa: E402
import pull_cbs_ros_projections as pull  # noqa: E402
import save_cbsros_references as save_cbs  # noqa: E402
import save_razzball_references as save_rz  # noqa: E402

MONDAY_NIGHT = datetime(2026, 12, 22, 3, 26, tzinfo=timezone.utc)  # Mon 22:26 ET
TUESDAY_FLIP = datetime(2026, 12, 22, 5, 30, tzinfo=timezone.utc)  # Tue 00:30 ET
WORKFLOWS = ROOT / ".github" / "workflows"


class DefaultVintage(unittest.TestCase):
    def tearDown(self):
        nfl_week.set_clock(None)

    def test_monday_night_pull_stays_in_the_week_being_played(self):
        nfl_week.set_clock(MONDAY_NIGHT)
        vintage = pull.default_vintage()
        self.assertEqual(vintage, "2026-12-21")
        self.assertEqual(nfl_week.current_nfl_week(datetime.fromisoformat(vintage).date()), 15)

    def test_the_utc_date_would_have_filed_it_as_the_next_week(self):
        """The broken state: the UTC day of the same moment is Week 16."""
        self.assertEqual(nfl_week.current_nfl_week(MONDAY_NIGHT.date()), 16)

    def test_after_the_new_york_flip_it_is_the_new_week(self):
        nfl_week.set_clock(TUESDAY_FLIP)
        vintage = pull.default_vintage()
        self.assertEqual(vintage, "2026-12-22")
        self.assertEqual(nfl_week.current_nfl_week(datetime.fromisoformat(vintage).date()), 16)


class CapturesFileUnderTheNewYorkWeek(unittest.TestCase):
    """source_projection_captures rows from both savers (they run in the same
    capture pass, capture_projections_only.py) use the New York week."""

    def test_monday_night_capture_is_the_week_being_played(self):
        for saver in (save_cbs, save_rz):
            with self.subTest(saver=saver.__name__):
                self.assertEqual(saver.capture_calendar(MONDAY_NIGHT), (2026, 15))

    def test_after_the_flip_capture_is_the_new_week(self):
        for saver in (save_cbs, save_rz):
            with self.subTest(saver=saver.__name__):
                self.assertEqual(saver.capture_calendar(TUESDAY_FLIP), (2026, 16))


class WorkflowsDoNotPassUtcDates(unittest.TestCase):
    def test_no_cbs_ros_pull_is_dated_by_the_utc_clock(self):
        calls = []
        for wf in sorted(WORKFLOWS.glob("*.yml")):
            for n, line in enumerate(wf.read_text(encoding="utf-8").splitlines(), 1):
                if "pull_cbs_ros_projections.py" in line:
                    calls.append((wf.name, n, line))
        self.assertGreaterEqual(len(calls), 3, "the three CBS ROS pull call sites moved; re-check this guard")
        # Any --date from a shell clock is UTC on the runners (date -u, TZ=UTC,
        # or a bare date); the puller's default is the New York day.
        bad = [c for c in calls if re.search(r"--date\b", c[2])]
        self.assertEqual(bad, [], "a CBS ROS pull passes --date; let the puller default (New York day)")

    def test_the_scrape_summary_reports_the_snapshot_vintage(self):
        text = (WORKFLOWS / "cbsros-supabase-sync.yml").read_text(encoding="utf-8")
        self.assertNotIn("vintage=$(date -u +%F)", text)
        self.assertIn("['vintage_date']", text)


if __name__ == "__main__":
    unittest.main()
