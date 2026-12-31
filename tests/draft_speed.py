"""Draft recompute speed check helper (JEG-2346).

Judges the typical recompute time (median and 90th percentile) against tight
limits derived from healthy measurements.  Rather than a fixed ms cap (which
a single OS pause can trip), the helper allows at most one sample >= 200 ms
in 40-sale suites (two in the 180-sale auction suite) and rejects any sample
>= 1000 ms.

Two limit profiles are used: "mac" on darwin, "linux" everywhere else.

--- Mac profile: ratio check ---

A fixed raw ms limit is unreliable on Mac because the same recompute takes
~10 ms quiet and ~19 ms under load (1.9x swing), so no single limit can
comfortably catch a 3x slowdown without being tripped by a healthy busy run.

Instead, the Mac uses a *calibration ratio*: immediately after each sale the
test runs a fixed piece of JS+DOM work and records its elapsed time
(calibration_ms, using the real wall clock, unaffected by any performance.now
override).  ratio = median(recompute_ms) / median(calibration_ms) is stable
across load conditions because both numerator and denominator slow together.

Calibration work (CALIB_RUN_JS, defined in tests/draft_speed.py):
  plain JS (20k math iterations) + 10 DOM rows with forced layout.
  Takes ~0.5 ms on a quiet Mac (not 3-5 ms as originally estimated, but
  very consistent).

Healthy ratios measured 2026-12-31 (5 runs quiet, 5 runs loaded, 4 busy loops):

  suite         calib_p50  recompute_p50  ratio range   spread
  nominations   0.5 ms     10 ms          16.4-21.0     1.28x
  tendencies    0.6 ms     18.6 ms        29.9-32.4     1.08x
  auction       0.6 ms     16.6 ms        26.3-32.6     1.24x

All spreads < 1.6x -> ratio check approved.

Mac ratio limits (approx 2x healthy median ratio):

  suite         healthy median ratio  limit
  nominations   19.4                  38.8
  tendencies    31.0                  62.0
  auction       27.7                  55.4

In-page verification (2026-12-31): 3x slow fails under both quiet and loaded
conditions; one 450 ms pause passes.

  scenario                  suite         ratio   limit  result
  quiet  / 3x slow          nominations   57.3    38.8   FAIL (confirmed)
  quiet  / one pause        nominations   19.5    38.8   PASS (confirmed)
  loaded / 3x slow          nominations   57.3    38.8   FAIL (confirmed)
  loaded / one pause        nominations   20.0    38.8   PASS (confirmed)
  loaded / 3x slow          auction       87.3    55.4   FAIL (confirmed)
  loaded / one pause        auction       32.2    55.4   PASS (confirmed)

Also included in earlier runs (from previous nomination measurement, 2026-12-31):
  nominations: n=40 p50=19.0ms p90=26.8ms max=40.5ms (loaded Mac)

--- Linux profile: raw p50/p90 check ---

GitHub runners are 1.9-5.7x slower than a Mac.  Linux keeps the raw p50/p90
limits (p50 < 100 ms, p90 < 140 ms) for now.  The ratio is printed in the
diagnostic line so we can collect GitHub's ratios and decide later whether to
switch to ratio-only there too.

GitHub healthy timings (2026-12-31, one run per suite - treat with caution):

  suite         p50      p90      max
  auction       52.7 ms  58.7 ms  71.2 ms
  nominations   57.0 ms  69.4 ms  86.6 ms
  tendencies    35.3 ms  39.6 ms  46.4 ms

The tendencies 3x check on linux has only ~6 ms margin (3x35.3=105.9 vs 100).
If linux flakes: collect printed diagnostic lines from several runs first.
Raising the limit is the last resort, not the first.

--- Pause rule and abs cap ---

Both profiles: at most one sample >= 200 ms in 40-sale suites (two in the
180-sale auction suite); no sample may reach 1000 ms.

--- Usage in a test ---

    from tests.draft_speed import check_speed, CALIB_SETUP_JS, CALIB_RUN_JS

    # Install real-now reference BEFORE any performance.now override:
    page.evaluate(CALIB_SETUP_JS)

    timings = []
    calib_timings = []
    for i in range(40):
        self.sell_selected(page, ...)
        timings.append(page.evaluate("DraftApp.app.lastMs"))
        calib_timings.append(page.evaluate(CALIB_RUN_JS))
    check_speed(timings, "nominations", self, calib_samples=calib_timings)
"""
from __future__ import annotations

import statistics
import sys
import unittest

# --- Calibration JS (exported for use in browser tests) ------------------

CALIB_SETUP_JS = """() => {
    // Save the real performance.now BEFORE any test-side override.
    // This means performance.now wrapping (3x slow injection) does NOT
    // affect calibration timing.
    if (!window._calibNow) {
        window._calibNow = performance.now.bind(performance);
    }
}"""

CALIB_RUN_JS = """() => {
    var now = window._calibNow;
    var t0 = now();

    // 1. Plain JS: 20k math iterations (~0.3 ms on a quiet Mac)
    var acc = 0;
    for (var i = 0; i < 20000; i++) { acc += Math.sqrt(i) * 1.1; }
    var s = acc.toFixed(6);

    // 2. DOM build: 10 rows of 5 spans + forced layout (~0.2 ms on a quiet Mac)
    var container = document.createElement('div');
    container.style.cssText = 'position:absolute;left:-9999px;top:0';
    document.body.appendChild(container);
    for (var j = 0; j < 10; j++) {
        var row = document.createElement('div');
        row.style.cssText = 'display:flex;width:300px';
        for (var k = 0; k < 5; k++) {
            var cell = document.createElement('span');
            cell.textContent = 'player-' + j + '-' + k + '-' + s.slice(0, 4);
            row.appendChild(cell);
        }
        container.appendChild(row);
    }
    var forced = container.getBoundingClientRect().width;  // force layout
    document.body.removeChild(container);

    return now() - t0;
}"""


# --- Per-suite limits (ms) ------------------------------------------------

_LIMITS_MAC: dict[str, dict] = {
    "auction": {
        "min_samples": 150,     # full 12-team draft yields 180
        "ratio": 55.4,          # approx 2x healthy median ratio (27.7)
        "max_pauses": 2,        # samples >= 200 ms allowed in 180-sale suite
        "abs_cap": 1000,        # no sample may reach this
    },
    "nominations": {
        "min_samples": 30,
        "ratio": 38.8,          # approx 2x healthy median ratio (19.4)
        "max_pauses": 1,
        "abs_cap": 1000,
    },
    "tendencies": {
        "min_samples": 30,
        "ratio": 62.0,          # approx 2x healthy median ratio (31.0)
        "max_pauses": 1,
        "abs_cap": 1000,
    },
}

# Linux limits are wider because GitHub runners are 2-6x slower than a Mac.
# Tendencies has the thinnest margin: 3x healthy p50 (35.3 ms) = 105.9 ms,
# only 6 ms above the 100 ms limit.  Mac is the sharper check.
# These numbers come from one run per suite (2026-12-31); if linux flakes,
# collect more printed diagnostic lines first before raising the limit.
_LIMITS_LINUX: dict[str, dict] = {
    "auction": {
        "min_samples": 150,
        "p50": 100,
        "p90": 140,
        "max_pauses": 2,
        "abs_cap": 1000,
    },
    "nominations": {
        "min_samples": 30,
        "p50": 100,
        "p90": 140,
        "max_pauses": 1,
        "abs_cap": 1000,
    },
    "tendencies": {
        "min_samples": 30,
        "p50": 100,   # 3x measured p50 (35.3 ms) = 105.9; margin ~6 ms
        "p90": 140,
        "max_pauses": 1,
        "abs_cap": 1000,
    },
}

_PROFILES = {"mac": _LIMITS_MAC, "linux": _LIMITS_LINUX}

_DEFAULT_PROFILE = "mac" if sys.platform == "darwin" else "linux"


def check_speed(
    samples: list[float],
    suite: str,
    test_case: unittest.TestCase | None = None,
    *,
    profile: str | None = None,
    calib_samples: list[float] | None = None,
) -> None:
    """Assert that recompute timing samples meet the suite speed limits.

    Always prints one diagnostic line to stdout for gate and CI logs.
    The line includes the active profile name and the calibration ratio
    (or '?' when calib_samples is not provided).

    Args:
        samples: list of recompute times in ms, one per commit() call
                 (DraftApp.app.lastMs read from the page after each sale).
        suite: "auction", "nominations", or "tendencies".
        test_case: optional TestCase for richer failure messages; uses plain
                   AssertionError when omitted.
        profile: "mac" or "linux"; defaults to sys.platform == "darwin" ?
                 "mac" : "linux".  Pass explicitly in unit tests so they
                 produce consistent results on both machines.
        calib_samples: list of calibration times (ms) from CALIB_RUN_JS,
                       one per sale, same length as samples.  Required on
                       mac to compute the ratio check.  On linux, printed
                       in the diagnostic line; raw p50/p90 is still checked.

    Raises AssertionError on any violation so the test fails.
    """
    if profile is None:
        profile = _DEFAULT_PROFILE
    if profile not in _PROFILES:
        raise ValueError(
            f"unknown profile {profile!r}; choose from {list(_PROFILES)}"
        )
    limits = _PROFILES[profile][suite]
    n = len(samples)

    def fail(msg: str) -> None:
        if test_case is not None:
            test_case.fail(msg)
        raise AssertionError(msg)

    # 1. Sample count - an empty or truncated run must not silently pass.
    if n < limits["min_samples"]:
        print(
            f"[draft_speed] {profile:5s}  {suite:12s}  n={n:3d}  "
            f"(too few - need >= {limits['min_samples']})  FAIL",
            flush=True,
        )
        fail(
            f"{suite}: only {n} timing samples collected "
            f"(need >= {limits['min_samples']}); "
            "an empty or truncated run would silently pass"
        )

    p50 = statistics.median(samples)
    sorted_s = sorted(samples)
    # p90: largest sample at or below the 90th percentile position.
    p90 = sorted_s[int(n * 0.9)]
    max_ms = max(samples)
    pause_count = sum(1 for t in samples if t >= 200)
    slowest3 = sorted_s[-3:][::-1]  # largest first

    # Calibration ratio
    if calib_samples and len(calib_samples) == n:
        p50_c = statistics.median(calib_samples)
        ratio = p50 / p50_c if p50_c > 0 else float("inf")
        ratio_str = f"{ratio:.2f}"
    else:
        ratio = None
        ratio_str = "?"

    # Build status
    status_parts = []
    if profile == "mac":
        ratio_limit = limits["ratio"]
        if ratio is not None and ratio >= ratio_limit:
            status_parts.append(f"ratio {ratio:.2f}>={ratio_limit}")
        elif ratio is None:
            status_parts.append("ratio=? (calib_samples missing)")
    else:
        if p50 >= limits["p50"]:
            status_parts.append(f"p50 {p50:.0f}>={limits['p50']}")
        if p90 >= limits["p90"]:
            status_parts.append(f"p90 {p90:.0f}>={limits['p90']}")
    if pause_count > limits["max_pauses"]:
        status_parts.append(f"pauses {pause_count}>{limits['max_pauses']}")
    if max_ms >= limits["abs_cap"]:
        status_parts.append(f"max {max_ms:.0f}>={limits['abs_cap']}")
    status = "FAIL[" + ",".join(status_parts) + "]" if status_parts else "PASS"

    if profile == "mac":
        limit_str = (f"ratio<{limits['ratio']} "
                     f"pauses<={limits['max_pauses']}@200ms abs_cap<{limits['abs_cap']}ms")
    else:
        limit_str = (f"p50<{limits['p50']} p90<{limits['p90']} "
                     f"pauses<={limits['max_pauses']}@200ms abs_cap<{limits['abs_cap']}ms")

    print(
        f"[draft_speed] {profile:5s}  {suite:12s}  n={n:3d}  "
        f"p50={p50:.1f}ms  p90={p90:.1f}ms  max={max_ms:.1f}ms  "
        f"slowest3=[{', '.join(f'{t:.0f}' for t in slowest3)}]ms  "
        f"ratio={ratio_str}  {limit_str}  {status}",
        flush=True,
    )

    # 2. Main check: ratio on mac, raw p50/p90 on linux.
    if profile == "mac":
        ratio_limit = limits["ratio"]
        if ratio is None:
            fail(
                f"{suite} (mac): calib_samples required for ratio check; "
                "pass calib_samples= to check_speed"
            )
        if ratio >= ratio_limit:
            fail(
                f"{suite} (mac): ratio {ratio:.2f} >= limit {ratio_limit} "
                f"(healthy median ratio approx 19-31; 3x slow approx 57-87)"
            )
    else:
        if p50 >= limits["p50"]:
            fail(
                f"{suite} (linux): median recompute {p50:.1f} ms >= limit "
                f"{limits['p50']} ms"
            )
        if p90 >= limits["p90"]:
            fail(
                f"{suite} (linux): p90 recompute {p90:.1f} ms >= limit "
                f"{limits['p90']} ms"
            )

    # 3. Pause count - at most max_pauses samples may reach 200 ms.
    if pause_count > limits["max_pauses"]:
        fail(
            f"{suite} ({profile}): {pause_count} sample(s) >= 200 ms "
            f"(limit is <= {limits['max_pauses']}); "
            "more than one incidental pause signals a systematic problem"
        )

    # 4. Absolute cap - no single sample may reach abs_cap.
    if max_ms >= limits["abs_cap"]:
        fail(
            f"{suite} ({profile}): slowest recompute {max_ms:.1f} ms >= "
            f"absolute cap {limits['abs_cap']} ms"
        )


# --- Unit tests (pure Python, no browser) --------------------------------

class TestDraftSpeedHelper(unittest.TestCase):
    """Verify check_speed logic with made-up sample lists (JEG-2346).

    Tests pass profile= explicitly so they produce the same results on both
    mac and linux.

    Made-up healthy pools (not actual measurements):
      _A/_CA: auction,     p50=16ms, calib_p50=0.6ms, ratio=26.7, n=180
      _N/_CN: nominations, p50=10ms, calib_p50=0.5ms, ratio=20.0, n=40
      _T/_CT: tendencies,  p50=19ms, calib_p50=0.6ms, ratio=31.7, n=40

    Made-up GitHub-shaped pools (not actual measurements; match one-run p50/p90):
      _GA: auction p50=52.7ms, _GN: nominations p50=57.0ms, _GT: tendencies p50=35.3ms
    """

    # Made-up healthy pools - Mac shape (not actual measurements)
    _A  = [16.0] * 162 + [20.0] * 18    # auction  n=180; p50=16, p90=20
    _CA = [0.6]  * 180                   # auction calib; median=0.6; ratio=16/0.6~26.7
    _N  = [10.0] * 36 + [12.0] * 4      # nominations n=40; p50=10, p90=12
    _CN = [0.5]  * 40                    # nominations calib; ratio=10/0.5=20.0
    _T  = [19.0] * 36 + [24.0] * 4      # tendencies n=40; p50=19, p90=24
    _CT = [0.6]  * 40                    # tendencies calib; ratio=19/0.6~31.7

    # Made-up GitHub-shaped pools (not actual measurements)
    _GA = [52.7] * 162 + [58.7] * 18    # n=180; p50=52.7, p90=58.7
    _GN = [57.0] * 36 + [69.4] * 4      # n=40;  p50=57.0, p90=69.4
    _GT = [35.3] * 36 + [39.6] * 4      # n=40;  p50=35.3, p90=39.6
    # Illustrative calib pools for GitHub (not measured)
    _GCA = [2.0] * 180
    _GCN = [3.0] * 40
    _GCT = [1.1] * 40

    # Healthy mac runs pass ------------------------------------------------
    def test_healthy_mac_auction_passes(self):
        check_speed(self._A, "auction", profile="mac", calib_samples=self._CA)

    def test_healthy_mac_nominations_passes(self):
        check_speed(self._N, "nominations", profile="mac", calib_samples=self._CN)

    def test_healthy_mac_tendencies_passes(self):
        check_speed(self._T, "tendencies", profile="mac", calib_samples=self._CT)

    # Healthy linux (GitHub measured values) passes ------------------------
    def test_github_linux_auction_passes(self):
        check_speed(self._GA, "auction", profile="linux", calib_samples=self._GCA)

    def test_github_linux_nominations_passes(self):
        check_speed(self._GN, "nominations", profile="linux", calib_samples=self._GCN)

    def test_github_linux_tendencies_passes(self):
        check_speed(self._GT, "tendencies", profile="linux", calib_samples=self._GCT)

    # 3x slowdown fails on mac (ratio check) --------------------------------
    def test_3x_slowdown_mac_auction_fails(self):
        # 3x recompute: p50=48; calib unchanged (real wall clock); ratio~80 >= 55.4
        samples_3x = [t * 3 for t in self._A]
        with self.assertRaises(AssertionError):
            check_speed(samples_3x, "auction", profile="mac", calib_samples=self._CA)

    def test_3x_slowdown_mac_nominations_fails(self):
        # 3x: p50=30; ratio=30/0.5=60 >= 38.8
        samples_3x = [t * 3 for t in self._N]
        with self.assertRaises(AssertionError):
            check_speed(samples_3x, "nominations", profile="mac", calib_samples=self._CN)

    def test_3x_slowdown_mac_tendencies_fails(self):
        # 3x: p50=57; ratio=57/0.6=95 >= 62.0
        samples_3x = [t * 3 for t in self._T]
        with self.assertRaises(AssertionError):
            check_speed(samples_3x, "tendencies", profile="mac", calib_samples=self._CT)

    # 3x slowdown fails on linux (raw p50 check) ---------------------------
    def test_3x_slowdown_linux_auction_fails(self):
        samples = [t * 3 for t in self._GA]  # p50=158 >= 100
        with self.assertRaises(AssertionError):
            check_speed(samples, "auction", profile="linux")

    def test_3x_slowdown_linux_nominations_fails(self):
        samples = [t * 3 for t in self._GN]  # p50=171 >= 100
        with self.assertRaises(AssertionError):
            check_speed(samples, "nominations", profile="linux")

    def test_3x_slowdown_linux_tendencies_fails(self):
        # 3x p50=35.3 -> 105.9 >= 100 (margin ~6 ms - the thin one)
        samples = [t * 3 for t in self._GT]
        with self.assertRaises(AssertionError):
            check_speed(samples, "tendencies", profile="linux")

    # One 450 ms pause passes ----------------------------------------------
    def test_one_pause_in_auction_passes(self):
        samples = list(self._A) + [474.0]
        calib = list(self._CA) + [0.6]
        check_speed(samples, "auction", profile="mac", calib_samples=calib)

    def test_one_pause_in_nominations_passes(self):
        samples = list(self._N) + [461.0]
        calib = list(self._CN) + [0.5]
        check_speed(samples, "nominations", profile="mac", calib_samples=calib)

    def test_one_pause_in_tendencies_passes(self):
        samples = list(self._T) + [480.0]
        calib = list(self._CT) + [0.6]
        check_speed(samples, "tendencies", profile="mac", calib_samples=calib)

    # Pause count boundary -------------------------------------------------
    def test_two_pauses_in_auction_passes(self):
        samples = list(self._A) + [300.0, 350.0]
        calib = list(self._CA) + [0.6, 0.6]
        check_speed(samples, "auction", profile="mac", calib_samples=calib)

    def test_three_pauses_in_auction_fails(self):
        samples = list(self._A) + [300.0, 350.0, 400.0]
        calib = list(self._CA) + [0.6, 0.6, 0.6]
        with self.assertRaises(AssertionError):
            check_speed(samples, "auction", profile="mac", calib_samples=calib)

    def test_two_pauses_in_nominations_fails(self):
        samples = list(self._N) + [300.0, 350.0]
        calib = list(self._CN) + [0.5, 0.5]
        with self.assertRaises(AssertionError):
            check_speed(samples, "nominations", profile="mac", calib_samples=calib)

    # abs_cap boundary -----------------------------------------------------
    def test_pause_at_999ms_passes(self):
        samples = list(self._N) + [999.0]
        calib = list(self._CN) + [0.5]
        check_speed(samples, "nominations", profile="mac", calib_samples=calib)

    def test_pause_at_1000ms_fails(self):
        samples = list(self._N) + [1000.0]
        calib = list(self._CN) + [0.5]
        with self.assertRaises(AssertionError):
            check_speed(samples, "nominations", profile="mac", calib_samples=calib)

    # Sample count guard ---------------------------------------------------
    def test_empty_list_fails(self):
        with self.assertRaises(AssertionError):
            check_speed([], "auction", profile="mac", calib_samples=[])

    def test_too_few_samples_auction_fails(self):
        with self.assertRaises(AssertionError):
            check_speed([16.0] * 10, "auction", profile="mac", calib_samples=[0.6] * 10)

    def test_too_few_samples_nominations_fails(self):
        with self.assertRaises(AssertionError):
            check_speed([10.0] * 5, "nominations", profile="mac", calib_samples=[0.5] * 5)

    # Uniformly slow fails on mac ------------------------------------------
    def test_uniformly_slow_nominations_fails(self):
        # p50=250; ratio=250/0.5=500 >= 38.8
        samples = [250.0] * 40
        calib = [0.5] * 40
        with self.assertRaises(AssertionError):
            check_speed(samples, "nominations", profile="mac", calib_samples=calib)

    # Missing calib_samples on mac raises ----------------------------------
    def test_mac_without_calib_raises(self):
        with self.assertRaises(AssertionError):
            check_speed(self._N, "nominations", profile="mac")

    # Unknown profile raises ValueError ------------------------------------
    def test_unknown_profile_raises(self):
        with self.assertRaises(ValueError):
            check_speed(self._N, "nominations", profile="windows")


# --- In-page proof tests (not registered in the gate) --------------------
#
# Not registered in gate suite.  Run manually:
#   python3.12 -m unittest tests.draft_speed.DraftSpeedProofTests
#
# Proof results recorded 2026-12-31 (Mac load avg 12-37):
#   nominations/3x slow   ratio=57.3 (limit 38.8) -> FAIL (confirmed)
#   nominations/one pause ratio=19.5 (limit 38.8) -> PASS (confirmed)
#   tendencies /3x slow   (expected ratio~93 >= 62.0)
#   tendencies /one pause (expected ratio~31 < 62.0)
#   auction    /3x slow   ratio=87.3 (limit 55.4) -> FAIL (confirmed)
#   auction    /one pause ratio=32.2 (limit 55.4) -> PASS (confirmed)

class DraftSpeedProofTests(unittest.TestCase):
    """In-page proof: 3x slowdown fails; one 450 ms pause passes (JEG-2346).

    Not registered in the gate suite.  Uses performance.now wrapping so the
    page's own timer (DraftApp.app.lastMs) sees the slowdown.  Calibration
    is unaffected because CALIB_SETUP_JS saves the real performance.now
    before any test override installs.
    """

    _SLOW3X_JS = """() => {
        var origNow = performance.now.bind(performance);
        var base = origNow();
        performance.now = function() { return base + (origNow() - base) * 3; };
    }"""

    _PAUSE450_JS = """() => {
        var _orig = DraftApp.sell;
        var _done = false;
        DraftApp.sell = function(team) {
            if (!_done) {
                _done = true;
                var origNow = performance.now.bind(performance);
                var calls = 0;
                performance.now = function() {
                    return calls++ === 0 ? origNow() : origNow() + 450;
                };
                var r = _orig.apply(this, arguments);
                performance.now = origNow;
                return r;
            }
            return _orig.apply(this, arguments);
        };
    }"""

    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
            from tests import _render_env
            from tests._dist_server import serve
            from tests.draft_app_fixture import PULLED_AT, bundle
            from pathlib import Path
            import json
        except ImportError as e:
            raise unittest.SkipTest(f"dependency not available: {e}")

        cls._ROOT = Path(__file__).resolve().parents[1]
        cls._LINEUP = json.loads(
            (cls._ROOT / "config" / "lineup_parameters.json").read_text()
        )
        cls._PULL_MS = "Date.parse(%s)" % json.dumps(PULLED_AT)
        cls._bundle = bundle()
        cls._render_env = _render_env

        cls._server = serve(cls._ROOT)
        cls.base = cls._server.__enter__()
        cls._pwcm = sync_playwright()
        cls.pw = cls._pwcm.__enter__()
        try:
            cls.browser = cls.pw.chromium.launch(
                args=_render_env.HERMETIC_ARGS,
                executable_path=_render_env.chromium_executable(),
            )
        except Exception as exc:
            cls._pwcm.__exit__(None, None, None)
            cls._server.__exit__(None, None, None)
            raise unittest.SkipTest(f"chromium could not start: {exc}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pwcm.__exit__(None, None, None)
        cls._server.__exit__(None, None, None)

    def _preview_script(self) -> str:
        import json
        return (
            "window.DRAFT_PREVIEW = { bundle: %s, lineup: %s, now: %s + 2 * 3600000 };"
            % (json.dumps(self._bundle), json.dumps(self._LINEUP), self._PULL_MS)
        )

    def _open(self, fragment: str = ""):
        ctx = self.browser.new_context(viewport={"width": 1280, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.on("dialog", lambda d: d.accept())
        page.add_init_script(self._preview_script())
        page.goto(self.base.rstrip("/") + "/app/draft/index.html" + fragment)
        page.wait_for_function(
            "() => window.DraftApp && DraftApp.app.calc && "
            "document.querySelector('#app[data-view]')"
        )
        page.evaluate(CALIB_SETUP_JS)
        return page

    def _do_noms_sells(self, page, n=40):
        timings, calib = [], []
        for i in range(n):
            team_idx = ord("abcefghijkl"[i % 11]) - ord("a")
            price = 1 + i % 5
            picks = page.evaluate("DraftApp.app.state.picks.length")
            page.evaluate(
                "function(a){ if (!DraftApp.app.sel) DraftApp.select("
                "DraftApp.app.calc.derived.available[0]); "
                "DraftApp.setBid(String(a[0])); DraftApp.sell(a[1]); }",
                [price, team_idx],
            )
            page.wait_for_function(
                "(n) => DraftApp.app.state.picks.length === n + 1 && DraftApp.app.token",
                arg=picks,
            )
            timings.append(page.evaluate("DraftApp.app.lastMs"))
            calib.append(page.evaluate(CALIB_RUN_JS))
        return timings, calib

    def _do_tend_sells(self, page, n=40):
        from pathlib import Path
        ROOT = Path(__file__).resolve().parents[1]
        uso = (ROOT / "tests" / "fixtures" / "draft_auction_paste" / "uso_xviii_2026_raw.txt").read_text()
        league = (ROOT / "tests" / "fixtures" / "draft_league" / "yahoo_settings_paste-real.txt").read_text()
        page.keyboard.press("l")
        page.fill("#tend-paste", uso)
        page.click("[data-act=tend-read]")
        page.wait_for_selector("#tend-table")
        page.fill("#league-paste", league)
        page.click("[data-act=read-paste]")
        page.keyboard.press("b")
        timings, calib = [], []
        for i in range(n):
            pos = ("RB", "WR", "QB", "TE")[i % 4]
            team_idx = ord("BCDEFGHIJKL"[i % 11]) - ord("A")
            picks = page.evaluate("DraftApp.app.state.picks.length")
            page.evaluate(
                "function(a){ var pos=a[0],team=a[1],price=a[2];"
                "var avail=DraftApp.app.calc.derived.available; var k=null;"
                "for(var i=0;i<avail.length;i++){"
                "if(DraftApp.app.model.pos[avail[i]]===pos){k=avail[i];break;}}"
                "if(k) DraftApp.select(k);"
                "DraftApp.setBid(String(price)); DraftApp.sell(team); }",
                [pos, team_idx, 3],
            )
            page.wait_for_function(
                "(n) => DraftApp.app.state.picks.length === n + 1", arg=picks
            )
            timings.append(page.evaluate("DraftApp.app.lastMs"))
            calib.append(page.evaluate(CALIB_RUN_JS))
        return timings, calib

    _WANT_ORDER = ["QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX", "K", "DST", "BN"]
    _FITS = {"FLEX": ("RB","WR","TE"), "SUPERFLEX": ("QB","RB","WR","TE"),
             "BN": ("QB","RB","WR","TE")}
    _STATE_JS = (
        "() => { const a=DraftApp.app,d=a.calc.derived;"
        "return { picks:a.state.picks.length,"
        "teams:d.teams.map(t=>({open:t.open,left:t.budgetLeft,max:a.calc.board.maxBids[t.id]})),"
        "avail:d.available.slice(0,260).map(k=>({k,pos:a.model.pos[k],"
        "market:a.calc.rows[k].marketInflated})) }; }"
    )

    def _do_auction_sells(self, page, n=180):
        page.keyboard.press("b")
        timings, calib = [], []
        for _ in range(n):
            st = page.evaluate(self._STATE_JS)
            buyer = max(range(12), key=lambda i: (sum(st["teams"][i]["open"].values()), -i))
            team = st["teams"][buyer]
            slot = next(s for s in self._WANT_ORDER if team["open"][s] > 0)
            fits = self._FITS.get(slot, (slot,))
            target = next(p for p in st["avail"] if p["pos"] in fits)
            price = max(1, min(team["max"], round((target["market"] or 1) * 0.9)))
            page.evaluate("k => DraftApp.select(k)", target["k"])
            page.evaluate("p => DraftApp.setBid(String(p))", price)
            page.evaluate("b => DraftApp.sell(b)", buyer)
            ms = page.evaluate("DraftApp.app.lastMs")
            c = page.evaluate(CALIB_RUN_JS)
            if ms is not None:
                timings.append(ms)
                calib.append(c)
        return timings, calib

    def test_nominations_3x_slowdown_fails(self):
        page = self._open("?beta=nominations")
        page.evaluate(self._SLOW3X_JS)
        timings, calib = self._do_noms_sells(page)
        with self.assertRaises(AssertionError):
            check_speed(timings, "nominations", self, calib_samples=calib)

    def test_tendencies_3x_slowdown_fails(self):
        page = self._open()
        page.evaluate(self._SLOW3X_JS)
        timings, calib = self._do_tend_sells(page)
        with self.assertRaises(AssertionError):
            check_speed(timings, "tendencies", self, calib_samples=calib)

    def test_auction_3x_slowdown_fails(self):
        page = self._open()
        page.evaluate(self._SLOW3X_JS)
        timings, calib = self._do_auction_sells(page)
        with self.assertRaises(AssertionError):
            check_speed(timings, "auction", self, calib_samples=calib)

    def test_nominations_one_pause_passes(self):
        page = self._open("?beta=nominations")
        page.evaluate(self._PAUSE450_JS)
        timings, calib = self._do_noms_sells(page)
        check_speed(timings, "nominations", self, calib_samples=calib)

    def test_tendencies_one_pause_passes(self):
        page = self._open()
        page.evaluate(self._PAUSE450_JS)
        timings, calib = self._do_tend_sells(page)
        check_speed(timings, "tendencies", self, calib_samples=calib)

    def test_auction_one_pause_passes(self):
        page = self._open()
        page.evaluate(self._PAUSE450_JS)
        timings, calib = self._do_auction_sells(page)
        check_speed(timings, "auction", self, calib_samples=calib)


if __name__ == "__main__":
    unittest.main()
