"""JEG-1767: dated exception for the ESPN week-12 Sunday capture missed on 2026-11-29
(GitHub Actions org outage, JEG-1749).

Pins:
  - The excepted gap (season=2026, espn, week, sunday, week 12) passes when season is passed.
  - A different missing capture (same season, week 13) still fails.
  - Omitting season= keeps the old behaviour: the same gap fails (backward compat).
  - The exception entry is documented with source, season, horizon, phase, week.
"""
import sys
import unittest
from datetime import timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))
sys.path.insert(0, str(ROOT / "pipelines"))

import projection_capture as pc  # noqa: E402


def _full_counts(cells):
    """All captures present at the minimum floor."""
    out = {s: {} for s in pc.SOURCES}
    for wk, ph in cells:
        for source, horizons in pc.REQUIRED_HORIZONS.items():
            for h in horizons:
                out[source][(wk, ph, h)] = pc.min_rows(source, h, wk)
    return out


class ExceptionTests(unittest.TestCase):
    # Content week 12 opens Tuesday 2026-11-24; sunday_due_pre_kickoff puts it due
    # from 2026-11-29T16:00 UTC.  Content week 13 opens 2026-12-01.
    # At 2026-11-30T12:00 UTC both week 12 sunday and week 13 midweek are due.
    # (week 13 midweek is due from wednesday 12:00 UTC = 2026-12-02T12:00 UTC, so
    # actually only week 12 is due at that point for sunday; week 13 midweek is not
    # due until 2026-12-02T12:00. Use 2026-12-02T14:00 to cover week 13 midweek.)
    CELLS_WK12_SUNDAY = [(12, "sunday")]
    CELLS_WK13_MIDWEEK = [(13, "midweek")]

    def _counts_missing_espn_sunday_12(self, cells=None):
        """Counts where espn week sunday week 12 is absent."""
        if cells is None:
            cells = self.CELLS_WK12_SUNDAY
        counts = _full_counts(cells)
        # Remove espn week sunday 12
        counts["espn"].pop((12, "sunday", "week"), None)
        return counts

    def test_excepted_gap_passes_with_season(self):
        """The JEG-1749 missed capture is silently skipped when season=2026 is given."""
        counts = self._counts_missing_espn_sunday_12()
        problems = pc.missing_captures(counts, self.CELLS_WK12_SUNDAY, season=2026)
        self.assertEqual(problems, [],
                         "Expected no problems: espn week 12 sunday is an excepted gap for 2026")

    def test_other_missing_capture_still_fails(self):
        """A different missing capture (espn week 13 midweek) still fails even with season=2026."""
        cells = [(13, "midweek")]
        counts = _full_counts(cells)
        counts["espn"].pop((13, "midweek", "week"), None)
        problems = pc.missing_captures(counts, cells, season=2026)
        self.assertIn("espn week midweek capture for content week 13: MISSING", problems)

    def test_excepted_gap_fails_without_season(self):
        """When season is omitted the old behaviour holds: the same gap fails."""
        counts = self._counts_missing_espn_sunday_12()
        problems = pc.missing_captures(counts, self.CELLS_WK12_SUNDAY)
        self.assertIn("espn week sunday capture for content week 12: MISSING", problems)

    def test_excepted_gap_fails_for_different_season(self):
        """The exception is season-specific: a 2027 run with the same gap fails."""
        counts = self._counts_missing_espn_sunday_12()
        problems = pc.missing_captures(counts, self.CELLS_WK12_SUNDAY, season=2027)
        self.assertIn("espn week sunday capture for content week 12: MISSING", problems)

    def test_excepted_gaps_entry_is_documented(self):
        """EXCEPTED_GAPS exists and contains the JEG-1749 entry with the right fields."""
        self.assertIn((2026, "espn", "week", "sunday", 12), pc.EXCEPTED_GAPS)


if __name__ == "__main__":
    unittest.main()
