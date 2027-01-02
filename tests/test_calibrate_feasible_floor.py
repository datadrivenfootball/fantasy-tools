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



def _ref_shape(tier):
    """The reference's camelCase tier shape."""
    return {"aBench": tier["a_bench"], "bBench": tier["b_bench"],
            "aStart": tier["a_start"], "bStart": tier["b_start"],
            "surplus": tier["surplus"]}


def _tier_with_window(lo, hi, a_start=2.6234705881813833, b_start=22.848529411818614):
    """A tier whose closed-form window is exactly (lo, hi):
    b_bench / (b_bench + b_start) = lo and (a_bench + b_bench) / total = hi."""
    b_bench = lo * b_start / (1 - lo)
    bench_total = hi * (a_start + b_start) / (1 - hi)
    a_bench = bench_total - b_bench
    surplus = a_bench + b_bench + a_start + b_start
    return {"rw": 0.0, "rs": 1.0, "tau": 0.25, "a_bench": a_bench, "b_bench": b_bench,
            "a_start": a_start, "b_start": b_start, "surplus": surplus}


def _pre_jeg1790_search(tier, pie, requested):
    """The JEG-1780 two-pass bisection as it stood before JEG-1790: every
    failure reads as "too high". Returns the share it found, or None."""
    best = None
    for lo, hi in ((leg.FEASIBLE_SEARCH_START, requested),
                   (leg.FEASIBLE_SEARCH_FLOOR, leg.FEASIBLE_SEARCH_START)):
        for _ in range(20):
            mid = (lo + hi) / 2
            try:
                leg.calibrate_position(tier, pie, mid)
                best, lo = mid, mid
            except ValueError:
                hi = mid
        if best is not None:
            return best
    return None


class TestFeasibleWindowComputedDirectly(unittest.TestCase):
    """JEG-1790: the search is steered by the closed-form window, so a window
    that starts above a pass's first low midpoint is found, not missed."""

    def assert_found_inside(self, lo, hi, requested=0.15):
        tier = _tier_with_window(lo, hi)
        pie = tier["surplus"]
        win = leg.feasible_window(tier)
        self.assertIsNotNone(win)
        self.assertAlmostEqual(win[0], lo, places=12)
        self.assertAlmostEqual(win[1], hi, places=12)
        # The fixture really is a window the pre-JEG-1790 search misses.
        self.assertIsNone(_pre_jeg1790_search(tier, pie, requested))
        share, cal, note = leg.calibrate_feasible(tier, pie, requested)
        self.assertGreater(share, lo)
        self.assertLess(share, hi)
        self.assertAlmostEqual(share, hi, places=6)  # highest feasible share
        self.assertGreater(cal["pb"], 0)
        self.assertGreater(cal["ps"], cal["pb"])
        self.assertIn("infeasible", note or "")
        return tier, pie, share

    def test_second_pass_window_above_half_a_percent_is_found(self):
        # The ticket's case: starts above ~0.005, tops out below 0.01.
        self.assert_found_inside(0.006, 0.009)

    def test_first_pass_window_above_its_first_low_midpoint_is_found(self):
        # Same gap in the first pass: mids 0.08 (above) then 0.045 (below).
        self.assert_found_inside(0.06, 0.07)

    def test_reference_twin_agrees_on_the_missed_windows(self):
        for lo, hi in ((0.006, 0.009), (0.06, 0.07)):
            tier, pie, share = self.assert_found_inside(lo, hi)
            self.assertEqual(ref.feasible_window(_ref_shape(tier)), leg.feasible_window(tier))
            got = ref.calibrate_position_feasible(_ref_shape(tier), pie, 0.15)
            self.assertFalse(got.get("invalid"), got.get("invalidReason"))
            self.assertEqual(got["bench_share_used"], share)

    def test_nothing_feasible_down_to_the_floor_still_raises_and_names_it(self):
        tier = _tier_with_window(2e-5, 8e-5)  # entirely below FEASIBLE_SEARCH_FLOOR
        pie = tier["surplus"]
        with self.assertRaises(ValueError) as cm:
            leg.calibrate_feasible(tier, pie, 0.15)
        msg = str(cm.exception)
        self.assertIn("does not exceed", msg)
        self.assertIn("search floor", msg)
        self.assertIn(f"FEASIBLE_SEARCH_FLOOR={leg.FEASIBLE_SEARCH_FLOOR:g}", msg)
        got = ref.calibrate_position_feasible(_ref_shape(tier), pie, 0.15)
        self.assertTrue(got.get("invalid"))
        self.assertIn(f"FEASIBLE_SEARCH_FLOOR={ref.FEASIBLE_SEARCH_FLOOR:g}",
                      got["invalidReason"])

    def test_negative_determinant_flips_the_window_edges(self):
        # det < 0: shares below the ps = pb edge break the economics and
        # shares above the pb = 0 edge have no positive bench rate.
        tier = dict(TE_STANDARD_10_20261201, a_bench=0.0, b_bench=1.0)
        lo, hi = leg.feasible_window(tier)
        pie = tier["surplus"]
        leg.calibrate_position(tier, pie, (lo + hi) / 2)
        with self.assertRaisesRegex(ValueError, "does not exceed"):
            leg.calibrate_position(tier, pie, lo * 0.99)
        with self.assertRaisesRegex(ValueError, "not positive"):
            leg.calibrate_position(tier, pie, hi * 1.01)
        self.assertEqual(ref.feasible_window(_ref_shape(tier)), (lo, hi))

    def test_closed_form_matches_the_solver_on_the_real_te_tier(self):
        tier = dict(TE_STANDARD_10_20261201)
        lo, hi = leg.feasible_window(tier)
        self.assertAlmostEqual(hi, WINDOW_TOP, places=4)
        pie = tier["surplus"]
        leg.calibrate_position(tier, pie, (lo + hi) / 2)
        with self.assertRaisesRegex(ValueError, "not positive"):
            leg.calibrate_position(tier, pie, lo * 0.99)
        with self.assertRaisesRegex(ValueError, "does not exceed"):
            leg.calibrate_position(tier, pie, hi * 1.01)

    def test_every_share_the_old_search_found_is_unchanged(self):
        # Published values must not move: wherever the pre-JEG-1790 search
        # found a share, the steered search finds the very same float.
        import random
        rng = random.Random(1790)
        found = 0
        for _ in range(3000):
            lo = 10 ** rng.uniform(-4.5, -0.7)
            hi = lo + 10 ** rng.uniform(-4, -0.5)
            if hi >= 0.6:
                continue
            tier = _tier_with_window(lo, hi, a_start=rng.uniform(0.5, 10),
                                     b_start=rng.uniform(5, 60))
            pie = tier["surplus"]
            requested = rng.choice((0.15, 0.10, 0.20))
            try:
                leg.calibrate_position(tier, pie, requested)
                continue  # calibrates directly: no search
            except ValueError as e:
                if "does not exceed" not in str(e):
                    continue
            old = _pre_jeg1790_search(tier, pie, requested)
            if old is None:
                continue
            found += 1
            share, _, _ = leg.calibrate_feasible(tier, pie, requested)
            self.assertEqual(share, old, (lo, hi, requested))
            got = ref.calibrate_position_feasible(_ref_shape(tier), pie, requested)
            self.assertEqual(got["bench_share_used"], old)
        self.assertGreater(found, 500)  # the property was really exercised
        # The real TE tier keeps its JEG-1780 share bit for bit.
        tier = dict(TE_STANDARD_10_20261201)
        share, _, _ = leg.calibrate_feasible(tier, tier["surplus"], 0.15)
        self.assertEqual(share, _pre_jeg1790_search(tier, tier["surplus"], 0.15))


if __name__ == "__main__":
    unittest.main()
