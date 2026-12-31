"""Draft recompute speed check helper (JEG-2346).

Judges the typical recompute time (median and 90th percentile) against tight
limits derived from healthy loaded-Mac measurements.  A loose absolute cap
lets one accidental pause pass without failing the suite.

Measured healthy timings (2026-12-31, Mac load avg 12-30):

  suite         p50     p90    max     n
  auction       16 ms   20 ms  24 ms  180
  nominations   10 ms   12 ms  14 ms   40
  tendencies    19 ms   24 ms  33 ms   40

Limits are set at 2.5x the healthy p50/p90.  A 3x slowdown of every recompute
(e.g. auction p50=48 ms, p90=60 ms) violates both tight limits.  One 450 ms
pause leaves p50 and p90 unchanged; its contribution to max (up to ~469 ms)
stays below the loose 500 ms cap.

Usage in a test:

    from tests.draft_speed import check_speed

    timings = []
    for i in range(40):
        self.sell_selected(page, ...)
        timings.append(page.evaluate("DraftApp.app.lastMs"))
    check_speed(timings, "nominations", self)
"""
from __future__ import annotations

import statistics
import unittest

# --- Per-suite limits (ms) ------------------------------------------------

_LIMITS: dict[str, dict] = {
    "auction": {
        "min_samples": 150,   # full 12-team draft yields 180
        "p50": 40,            # 2.5× healthy p50 (16 ms)
        "p90": 50,            # 2.5× healthy p90 (20 ms)
        "max": 500,           # loose cap; one 450 ms pause ≈ 474 ms
    },
    "nominations": {
        "min_samples": 30,
        "p50": 25,            # 2.5× healthy p50 (10 ms)
        "p90": 30,            # 2.5× healthy p90 (12 ms)
        "max": 500,
    },
    "tendencies": {
        "min_samples": 30,
        "p50": 40,            # 2.5× healthy p50 (19 ms) ≈ 47 ms → rounded to 40
        "p90": 55,            # 2.5× healthy p90 (24 ms) ≈ 60 ms → tightened to 55
        "max": 500,
    },
}


def check_speed(
    samples: list[float],
    suite: str,
    test_case: unittest.TestCase | None = None,
) -> None:
    """Assert that recompute timing samples meet the suite speed limits.

    Args:
        samples: list of recompute times in ms, one per commit() call
                 (DraftApp.app.lastMs read from the page after each sale).
        suite: "auction", "nominations", or "tendencies".
        test_case: optional TestCase for richer failure messages; uses plain
                   AssertionError when omitted.

    Raises AssertionError on any violation so the test fails.
    """
    limits = _LIMITS[suite]
    n = len(samples)

    def fail(msg: str) -> None:
        if test_case is not None:
            test_case.fail(msg)
        raise AssertionError(msg)

    # 1. Sample count — an empty or truncated run must not silently pass.
    if n < limits["min_samples"]:
        fail(
            f"{suite}: only {n} timing samples collected "
            f"(need \u2265 {limits['min_samples']}); "
            "an empty or truncated run would silently pass"
        )

    # 2. Tight p50 limit — catches a 3\u00d7 slowdown of every recompute.
    p50 = statistics.median(samples)
    lim_p50 = limits["p50"]
    if p50 >= lim_p50:
        fail(
            f"{suite}: median recompute {p50:.1f} ms \u2265 limit {lim_p50} ms "
            f"(healthy p50 \u2248 10-19 ms; limit is 2.5\u00d7 healthy)"
        )

    # 3. Tight p90 limit — catches a sustained slowdown even if p50 scraped by.
    sorted_s = sorted(samples)
    p90 = sorted_s[int(n * 0.9)]
    lim_p90 = limits["p90"]
    if p90 >= lim_p90:
        fail(
            f"{suite}: p90 recompute {p90:.1f} ms \u2265 limit {lim_p90} ms "
            f"(healthy p90 \u2248 12-24 ms; limit is 2.5\u00d7 healthy)"
        )

    # 4. Loose absolute cap — one incidental pause (e.g. 450 ms GC spike) is
    #    tolerated; a catastrophic regression is not.
    max_ms = max(samples)
    lim_max = limits["max"]
    if max_ms >= lim_max:
        fail(
            f"{suite}: slowest recompute {max_ms:.1f} ms \u2265 loose cap {lim_max} ms "
            "(one incidental pause is tolerated, but this exceeds even the loose cap)"
        )


# --- Unit tests (pure Python, no browser) --------------------------------

class TestDraftSpeedHelper(unittest.TestCase):
    """Verify check_speed logic with fixed sample lists (JEG-2346).

    Realistic synthetic data:
      healthy_auction:     p50=16 ms, p90=20 ms, n=180
      healthy_nominations: p50=10 ms, p90=12 ms, n=40
      healthy_tendencies:  p50=19 ms, p90=24 ms, n=40

    One-pause samples: same pool plus one 460-469 ms outlier.
    Three-x samples: every sample multiplied by 3.
    """

    # Realistic healthy pools
    _A = [16.0] * 162 + [20.0] * 18   # auction n=180; p50=16, p90=20
    _N = [10.0] * 36 + [12.0] * 4    # nominations n=40; p50=10, p90=12
    _T = [19.0] * 36 + [24.0] * 4    # tendencies n=40; p50=19, p90=24

    # Healthy runs pass ------------------------------------------------
    def test_healthy_auction_passes(self):
        check_speed(self._A, "auction")

    def test_healthy_nominations_passes(self):
        check_speed(self._N, "nominations")

    def test_healthy_tendencies_passes(self):
        check_speed(self._T, "tendencies")

    # One 450 ms pause passes ------------------------------------------
    def test_one_pause_in_auction_passes(self):
        # One sample at 450 + max_healthy(24) = 474 ms; p50/p90 unchanged.
        samples = list(self._A) + [474.0]
        check_speed(samples, "auction")

    def test_one_pause_in_nominations_passes(self):
        samples = list(self._N) + [461.0]   # 450 + 11
        check_speed(samples, "nominations")

    def test_one_pause_in_tendencies_passes(self):
        samples = list(self._T) + [469.0]   # 450 + 19
        check_speed(samples, "tendencies")

    # 3x slowdown fails -----------------------------------------------
    def test_3x_slowdown_auction_fails(self):
        # p50=48 ms > 40 ms limit; p90=60 ms > 50 ms limit
        samples = [t * 3 for t in self._A]
        with self.assertRaises(AssertionError):
            check_speed(samples, "auction")

    def test_3x_slowdown_nominations_fails(self):
        # p50=30 ms > 25 ms limit; p90=36 ms > 30 ms limit
        samples = [t * 3 for t in self._N]
        with self.assertRaises(AssertionError):
            check_speed(samples, "nominations")

    def test_3x_slowdown_tendencies_fails(self):
        # p50=57 ms > 40 ms limit; p90=72 ms > 55 ms limit
        samples = [t * 3 for t in self._T]
        with self.assertRaises(AssertionError):
            check_speed(samples, "tendencies")

    # Sample count guard -----------------------------------------------
    def test_empty_list_fails(self):
        with self.assertRaises(AssertionError):
            check_speed([], "auction")

    def test_too_few_samples_auction_fails(self):
        with self.assertRaises(AssertionError):
            check_speed([16.0] * 10, "auction")   # 10 < min 150

    def test_too_few_samples_nominations_fails(self):
        with self.assertRaises(AssertionError):
            check_speed([10.0] * 5, "nominations")  # 5 < min 30

    # Uniformly slow (not a one-off pause) fails -----------------------
    def test_uniformly_slow_nominations_fails(self):
        samples = [250.0] * 40   # p50=250 >> 25 ms limit
        with self.assertRaises(AssertionError):
            check_speed(samples, "nominations")


if __name__ == "__main__":
    unittest.main()
