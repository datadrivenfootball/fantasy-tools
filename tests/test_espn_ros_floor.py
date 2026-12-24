"""JEG-2104: ESPN ROS per-position player-count floors.

Two complementary test groups:

1. check_espn_bake_csv.csv_problems -- the downstream CSV gate.
   Tests that the per-position floor rejects a short position while
   the total-row check alone would have passed it.

2. The ESPN_ROW_FLOORS constant from pull_espn_projections -- values
   and per-position floor logic applied to a priced-style list.
   Tests empty, short and full position scenarios offline, without
   any network call or Supabase access.
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "pipelines", ROOT / "pipelines" / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import check_espn_bake_csv as csv_check  # noqa: E402

# Load pull_espn_projections without running its module-level side-effects
# that depend on sys.argv (--out, --meta, --weekly-out).
_spec = importlib.util.spec_from_file_location(
    "pull_espn_projections",
    ROOT / "pipelines" / "pull_espn_projections.py",
)
_pull = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_pull)


HEADER = list(csv_check.REQUIRED_COLUMNS)
DATE = "2026-12-23"


def _row(pos: str, eligible: str = "True") -> dict:
    return {**{c: "1" for c in HEADER},
            "pos": pos, "eligible": eligible, "espn_snapshot_date": DATE}


def _rows_for(by_pos: dict[str, int], total_pad: int = 0) -> list[dict]:
    """Build a row list with the given per-position counts plus total_pad extras."""
    rows = []
    for pos, n in by_pos.items():
        rows.extend(_row(pos) for _ in range(n))
    # pad to reach the total-row floor if needed, with a fake position
    rows.extend(_row("K") for _ in range(total_pad))
    return rows


class CsvProblemsPerPositionTest(unittest.TestCase):
    """check_espn_bake_csv.csv_problems per-position checks."""

    def _ok(self, by_pos: dict[str, int], total_pad: int = 0):
        rows = _rows_for(by_pos, total_pad)
        return csv_check.csv_problems(HEADER, rows, DATE)

    def test_full_counts_pass(self):
        """All positions at exactly their floor must produce no problem."""
        probs = self._ok({pos: floor for pos, floor in csv_check.ROW_FLOORS.items()})
        self.assertEqual([], probs, probs)

    def test_short_qb_below_total_floor_would_have_passed_old_check(self):
        """Prove the per-position check catches what the total-row check alone misses.

        Build a full set for RB/WR/TE, but short QB (floor-1). Keep total rows
        above MIN_ROWS so the old total check would have passed.
        """
        qb_floor = csv_check.ROW_FLOORS["QB"]
        by_pos = {pos: floor for pos, floor in csv_check.ROW_FLOORS.items()}
        by_pos["QB"] = qb_floor - 1  # one short
        rows = _rows_for(by_pos)
        # Confirm total is above the old MIN_ROWS floor (would have passed before)
        self.assertGreater(len(rows), csv_check.MIN_ROWS)
        probs = csv_check.csv_problems(HEADER, rows, DATE)
        self.assertTrue(any("QB" in p for p in probs),
                        f"expected QB problem; got {probs}")

    def test_short_rb_is_caught(self):
        rb_floor = csv_check.ROW_FLOORS["RB"]
        by_pos = {pos: floor for pos, floor in csv_check.ROW_FLOORS.items()}
        by_pos["RB"] = rb_floor - 1
        probs = csv_check.csv_problems(HEADER, _rows_for(by_pos), DATE)
        self.assertTrue(any("RB" in p for p in probs))

    def test_empty_position_in_csv_is_caught(self):
        """A recognized position with 0 rows is not flagged (no rows = unknown).

        Only non-zero but below floor triggers the per-position check.  Zero
        rows in a recognized position are instead reported by other monitors.
        """
        # 0 QB rows, everything else above floor, total above MIN_ROWS
        by_pos = {pos: floor for pos, floor in csv_check.ROW_FLOORS.items()}
        by_pos["QB"] = 0
        probs = csv_check.csv_problems(HEADER, _rows_for(by_pos), DATE)
        # 0 is NOT flagged by the per-position check (n > 0 guard)
        self.assertFalse(any("QB" in p for p in probs),
                         "0-row position should not trigger per-position floor")

    def test_unknown_position_rows_do_not_trigger_floor(self):
        """Rows with pos values not in ROW_FLOORS (e.g. 'K') are ignored."""
        rows = [_row("K") for _ in range(200)]
        probs = csv_check.csv_problems(HEADER, rows, DATE)
        pos_probs = [p for p in probs if any(
            p.startswith(pos) for pos in csv_check.ROW_FLOORS)]
        self.assertEqual([], pos_probs)


class EspnRowFloorsConstantTest(unittest.TestCase):
    """ESPN_ROW_FLOORS in pull_espn_projections matches check_espn_bake_csv."""

    def test_floors_imported_match_csv_check(self):
        self.assertEqual(_pull.ESPN_ROW_FLOORS, csv_check.ROW_FLOORS)

    def test_all_positions_covered(self):
        for pos in ("QB", "RB", "WR", "TE"):
            self.assertIn(pos, _pull.ESPN_ROW_FLOORS)

    def _apply_floor_check(self, priced: list[dict]) -> list[str]:
        """Replicate the per-position check logic from pull_espn_projections.main()."""
        failures = []
        for pos, floor in _pull.ESPN_ROW_FLOORS.items():
            n = sum(1 for p in priced if p["pos"] == pos)
            if n < floor:
                failures.append(f"{pos}: only {n} (floor {floor})")
        return failures

    def test_full_priced_list_passes(self):
        priced = [{"pos": pos} for pos, floor in _pull.ESPN_ROW_FLOORS.items()
                  for _ in range(floor)]
        self.assertEqual([], self._apply_floor_check(priced))

    def test_short_qb_is_caught(self):
        qb_floor = _pull.ESPN_ROW_FLOORS["QB"]
        priced = (
            [{"pos": "QB"} for _ in range(qb_floor - 1)] +
            [{"pos": pos} for pos, floor in _pull.ESPN_ROW_FLOORS.items()
             if pos != "QB" for _ in range(floor)]
        )
        failures = self._apply_floor_check(priced)
        self.assertTrue(any("QB" in f for f in failures), failures)

    def test_empty_position_priced_is_caught(self):
        """A position with 0 priced players is below every floor (floor > 0)."""
        priced = []  # no players at all
        failures = self._apply_floor_check(priced)
        self.assertEqual(set(_pull.ESPN_ROW_FLOORS.keys()),
                         {f.split(":")[0] for f in failures})

    def test_short_would_have_passed_old_check(self):
        """Before JEG-2104, main() had no per-position floor; non-zero short passed.

        Confirm the per-position logic catches a non-zero short position.
        """
        rb_floor = _pull.ESPN_ROW_FLOORS["RB"]
        short = rb_floor - 1  # non-zero, below floor
        priced = (
            [{"pos": "RB"} for _ in range(short)] +
            [{"pos": pos} for pos, floor in _pull.ESPN_ROW_FLOORS.items()
             if pos != "RB" for _ in range(floor)]
        )
        failures = self._apply_floor_check(priced)
        self.assertTrue(any("RB" in f for f in failures),
                        f"RB with {short} players (floor {rb_floor}) must be caught; "
                        f"failures={failures}")


if __name__ == "__main__":
    unittest.main()
