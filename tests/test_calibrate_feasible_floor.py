"""JEG-1780: a position whose feasible bench-share window tops out below 1%
must calibrate, not raise.

The 2026-12-01 ESPN pull (Weeks 13-18) put standard-scoring 10-team TE's
window at (0.00037, 0.0090): the five bench TEs sit within 0.1 ppg of the
waiver line, so they hold 0.90% of the above-waiver surplus, and that is the
highest share at which starter slices still out-pay bench slices. The
downward search started at 0.01, never found it, and the ESPN leg was HELD.
Jeremy 2026-12-02 ("Search down to ~0"): the search starts near 0; the rule
(highest feasible share <= requested) is unchanged.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))

import build_ddf_two_tier_leg as leg  # noqa: E402
import twotier_reference as ref  # noqa: E402

# Exact TE tier from build_position_tiers on the 20261201T181656Z ESPN
# artifact CSV, scoring=standard, teams=10.
TE_STANDARD_10_20261201 = {
    "rw": 4.736666666666666, "rs": 4.998333333333333, "tau": 0.06541666666666668,
    "a_bench": 0.2229851248901772, "b_bench": 0.008348208443159068,
    "a_start": 2.6234705881813833, "b_start": 22.848529411818614,
    "surplus": 25.70333333333333,
}
WINDOW_TOP = 0.0090  # bench exposure / total exposure, 4 dp


class TestFeasibleWindowBelowOnePercent(unittest.TestCase):
    def setUp(self):
        self.tier = dict(TE_STANDARD_10_20261201)
        self.pie = self.tier["surplus"]

    def test_fixture_window_is_below_the_old_floor(self):
        # Guards the fixture: the request and 0.01 both break the economics.
        for share in (0.15, 0.01):
            with self.assertRaisesRegex(ValueError, "does not exceed"):
                leg.calibrate_position(self.tier, self.pie, share)
        leg.calibrate_position(self.tier, self.pie, 0.008)  # inside the window

    def test_leg_builder_calibrates_at_the_window_top(self):
        share, cal, note = leg.calibrate_feasible(self.tier, self.pie, 0.15)
        self.assertLess(share, 0.01)
        self.assertAlmostEqual(share, WINDOW_TOP, places=4)
        self.assertGreater(cal["pb"], 0)
        self.assertGreater(cal["ps"], cal["pb"])
        self.assertIn("infeasible", note or "")
        # The pie split holds at the share used.
        self.assertAlmostEqual(cal["bench_raw"], share * self.pie, places=9)
        self.assertAlmostEqual(cal["starter_raw"], (1 - share) * self.pie, places=9)

    def test_reference_mirror_agrees(self):
        t = self.tier
        ref_tier = {"aBench": t["a_bench"], "bBench": t["b_bench"],
                    "aStart": t["a_start"], "bStart": t["b_start"],
                    "surplus": t["surplus"]}  # the reference's camelCase shape
        got = ref.calibrate_position_feasible(ref_tier, self.pie, 0.15)
        self.assertIsNotNone(got)
        self.assertFalse(got.get("invalid"), got.get("invalidReason"))
        share, _, _ = leg.calibrate_feasible(self.tier, self.pie, 0.15)
        self.assertLess(got["bench_share_used"], 0.01)
        self.assertGreater(got["ps"], got["pb"])
        self.assertAlmostEqual(got["bench_share_used"], share, places=6)

    def test_floors_in_lockstep(self):
        self.assertEqual(leg.FEASIBLE_SEARCH_FLOOR, ref.FEASIBLE_SEARCH_FLOOR)
        self.assertEqual(leg.FEASIBLE_SEARCH_START, ref.FEASIBLE_SEARCH_START)
        self.assertLess(leg.FEASIBLE_SEARCH_FLOOR, 0.001)

    def test_window_above_one_percent_keeps_the_first_pass_share(self):
        # A window the first pass finds must land on the share the pre-JEG-1780
        # single pass on [0.01, requested] found (byte-identical legs).
        def old_pass(tier, pie, requested):
            lo, hi, best = 0.01, requested, None
            for _ in range(20):
                mid = (lo + hi) / 2
                try:
                    leg.calibrate_position(tier, pie, mid)
                    best, lo = mid, mid
                except ValueError:
                    hi = mid
            return best
        tier = dict(self.tier)
        tier["a_bench"] *= 3.0  # widens the window top to ~0.027
        tier["b_bench"] *= 3.0
        share, _, _ = leg.calibrate_feasible(tier, tier["surplus"], 0.15)
        self.assertGreater(share, 0.01)
        self.assertEqual(share, old_pass(tier, tier["surplus"], 0.15))


if __name__ == "__main__":
    unittest.main()
