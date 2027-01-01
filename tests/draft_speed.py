"""Speed check for the draft page's recompute tests (JEG-2346).

The old rule failed a gate when the slowest single recompute took 200 ms, so
one pause on a busy Mac blocked a merge. This judges the typical recompute
against a much tighter limit and tolerates a rare pause.

Limits, in ms. Healthy numbers are from the real tests, 2026-12-31:

  machine         healthy median  healthy p90   median limit  p90 limit
  mac             16.2 to 19.9    19.2 to 29.1  40            65
  linux (GitHub)  35.3 to 57.0    39.6 to 69.4  100           140

A 3x slowdown of the fastest healthy median still fails on both (48.6 on the
Mac, 105.9 on GitHub). The GitHub numbers are one run per suite and that margin
is thin, so the Mac is the sharper check. If GitHub fails with nothing slower,
collect more of the printed lines before changing a limit.

Take healthy numbers from the real tests, never from a separate script: a
script that sold players its own way read 10 ms where the real test reads 18.
"""
from __future__ import annotations

import statistics
import sys
import unittest

LIMITS = {
    "mac": {"p50": 40, "p90": 65},
    "linux": {"p50": 100, "p90": 140},
}
PAUSE_MS = 200         # the old limit: a rare sample may reach it...
SAMPLES_PER_PAUSE = 90  # ...one, plus one for each further 90 sales
CAP_MS = 1000          # no sample may reach this


def machine() -> str:
    return "mac" if sys.platform == "darwin" else "linux"


def check_speed(samples: list[float], suite: str, expected: int, profile: str | None = None) -> None:
    """Fail unless `samples` (DraftApp.app.lastMs after each sale) are fast enough.

    `expected` is the number of sales timed, so a missing sample can't pass.
    Prints one line either way, so gate and GitHub logs collect real numbers.
    """
    profile = profile or machine()
    limits = LIMITS[profile]
    if expected < 30 or len(samples) != expected:
        raise AssertionError("%s: %d timings for %d sales (at least 30 needed)" % (suite, len(samples), expected))
    ordered = sorted(samples)
    p50, p90, slowest = statistics.median(ordered), ordered[int(len(ordered) * 0.9)], ordered[-1]
    pauses, allowed = sum(ms >= PAUSE_MS for ms in ordered), max(1, expected // SAMPLES_PER_PAUSE)
    problems = []
    if p50 >= limits["p50"]:
        problems.append("median %.1f ms, limit %d" % (p50, limits["p50"]))
    if p90 >= limits["p90"]:
        problems.append("90th percentile %.1f ms, limit %d" % (p90, limits["p90"]))
    if pauses > allowed:
        problems.append("%d sales took %d ms or more, %d allowed" % (pauses, PAUSE_MS, allowed))
    if slowest >= CAP_MS:
        problems.append("slowest %.1f ms, limit %d" % (slowest, CAP_MS))
    print("[draft_speed] %s %s n=%d p50=%.1f p90=%.1f slowest=%s %s" % (
        profile, suite, len(ordered), p50, p90, "/".join("%.0f" % ms for ms in ordered[:-4:-1]),
        "FAIL" if problems else "PASS"), flush=True)
    if problems:
        raise AssertionError("%s recompute too slow: %s" % (suite, "; ".join(problems)))


class CheckSpeed(unittest.TestCase):
    """Made-up lists; the limits themselves were proven in the real tests."""

    def ok(self, samples, profile="mac"):
        check_speed(samples, "unit", len(samples), profile)

    def bad(self, samples, words, profile="mac"):
        with self.assertRaisesRegex(AssertionError, words):
            check_speed(samples, "unit", len(samples), profile)

    def test_measured_medians_pass_and_three_times_slower_fails(self):
        for profile, medians in (("mac", (16.2, 19.9)), ("linux", (35.3, 57.0))):
            for ms in medians:
                self.ok([ms] * 40, profile)
                self.bad([ms * 3] * 40, "median", profile)

    def test_slow_tail_fails_on_the_90th_percentile(self):
        self.bad([18] * 34 + [70] * 6, "90th")

    def test_rare_pause_passes_and_a_second_one_fails(self):
        self.ok([18] * 39 + [999])
        self.ok([18] * 178 + [470, 470])
        self.bad([18] * 38 + [200, 200], "2 sales")
        self.bad([18] * 177 + [200] * 3, "3 sales")

    def test_one_second_always_fails(self):
        self.bad([18] * 39 + [1000], "slowest")

    def test_missing_timings_fail(self):
        for samples, expected in (([], 0), ([18] * 5, 5), ([18] * 39, 40)):
            with self.assertRaisesRegex(AssertionError, "timings"):
                check_speed(samples, "unit", expected, "mac")


if __name__ == "__main__":
    unittest.main()
