"""Draft recompute speed check helper (JEG-2346).

Judges the typical recompute time (median and 90th percentile) against tight
limits derived from healthy measurements.  Rather than a fixed ms cap (which
a single OS pause can trip), the helper allows at most one sample >= 200 ms
in 40-sale suites (two in the 180-sale auction suite) and rejects any sample
>= 1000 ms.

Two limit profiles are used: "mac" on darwin, "linux" everywhere else.  The
Mac is the sharper check; Linux limits are wider because GitHub-hosted runners
are substantially slower and by a different ratio per suite.

Measured healthy timings (2026-12-31, Mac load avg 12-30):

  suite         p50     p90    max     n
  auction       16 ms   20 ms  24 ms  180
  nominations   10 ms   12 ms  14 ms   40
  tendencies    19 ms   24 ms  33 ms   40

GitHub runner healthy timings (2026-12-31, one run per suite):

  suite         p50      p90      max     n
  auction       52.7 ms  58.7 ms  71.2 ms 180
  nominations   57.0 ms  69.4 ms  86.6 ms  40
  tendencies    35.3 ms  39.6 ms  46.4 ms  40

The GitHub numbers come from ONE run per suite.  The tendencies 3x margin
on linux is only about 6 ms (3x p50=105.9 vs limit 100).  If linux flakes:
collect printed diagnostic lines from several runs first; raising the limit
is the last resort, not the first.

In-page proof (3x slowdown via performance.now wrapping; one 450 ms pause):

  suite / scenario        p50    p90    max    result
  nominations / 3x slow   29 ms  33 ms  59 ms  FAIL (p50 ≥ 25 ms, mac)
  nominations / one pause  10 ms  18 ms 461 ms  PASS
  tendencies  / 3x slow   56 ms  90 ms 133 ms  FAIL (p50 ≥ 40 ms, mac)
  tendencies  / one pause  20 ms  31 ms 480 ms  PASS
  auction     / 3x slow   49 ms  61 ms  99 ms  FAIL (p50 ≥ 40 ms, mac)
  auction     / one pause  16 ms  21 ms 471 ms  PASS

Mac limits (chosen so 3x slow fails and healthy loaded-Mac passes with margin):

  suite         p50 limit  p90 limit  max_pauses  abs_cap
  auction       40 ms      50 ms      2           1000 ms
  nominations   25 ms      30 ms      1           1000 ms
  tendencies    40 ms      55 ms      1           1000 ms

Linux limits (chosen so the measured GitHub healthy run passes and 3x fails;
tendencies margin is thin — ~6 ms — because it is the fastest suite on GitHub):

  suite         p50 limit  p90 limit  max_pauses  abs_cap
  auction       100 ms     140 ms     2           1000 ms
  nominations   100 ms     140 ms     1           1000 ms
  tendencies    100 ms     140 ms     1           1000 ms

check_speed always prints one diagnostic line to stdout so GitHub and local
gate logs capture the numbers for cross-machine comparison.  The line includes
the active profile name.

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
import sys
import unittest

# --- Per-suite limits (ms) ------------------------------------------------

_LIMITS_MAC: dict[str, dict] = {
    "auction": {
        "min_samples": 150,   # full 12-team draft yields 180
        "p50": 40,            # margin ≥ 2.5× healthy p50 (16 ms)
        "p90": 50,            # margin ≥ 2.5× healthy p90 (20 ms)
        "max_pauses": 2,      # samples ≥ 200 ms allowed in 180-sale suite
        "abs_cap": 1000,      # no sample may reach this
    },
    "nominations": {
        "min_samples": 30,
        "p50": 25,            # margin ≥ 2.5× healthy p50 (10 ms)
        "p90": 30,            # margin = 2.5× healthy p90 (12 ms)
        "max_pauses": 1,
        "abs_cap": 1000,
    },
    "tendencies": {
        "min_samples": 30,
        "p50": 40,            # margin ≥ 2.1× healthy p50 (19 ms)
        "p90": 55,            # margin ≥ 2.3× healthy p90 (24 ms)
        "max_pauses": 1,
        "abs_cap": 1000,
    },
}

# Linux limits are wider because GitHub runners are 2–6x slower than a Mac.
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
) -> None:
    """Assert that recompute timing samples meet the suite speed limits.

    Always prints one diagnostic line to stdout for gate and CI logs.

    Args:
        samples: list of recompute times in ms, one per commit() call
                 (DraftApp.app.lastMs read from the page after each sale).
        suite: "auction", "nominations", or "tendencies".
        test_case: optional TestCase for richer failure messages; uses plain
                   AssertionError when omitted.
        profile: "mac" or "linux"; defaults to sys.platform == "darwin" ?
                 "mac" : "linux".  Pass explicitly in unit tests so they
                 produce consistent results on both machines.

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

    # 1. Sample count — an empty or truncated run must not silently pass.
    if n < limits["min_samples"]:
        print(
            f"[draft_speed] {profile:5s}  {suite:12s}  n={n:3d}  "
            f"(too few — need \u2265 {limits['min_samples']})  FAIL",
            flush=True,
        )
        fail(
            f"{suite}: only {n} timing samples collected "
            f"(need \u2265 {limits['min_samples']}); "
            "an empty or truncated run would silently pass"
        )

    p50 = statistics.median(samples)
    sorted_s = sorted(samples)
    # p90: largest sample at or below the 90th percentile position.
    p90 = sorted_s[int(n * 0.9)]
    max_ms = max(samples)
    pause_count = sum(1 for t in samples if t >= 200)
    slowest3 = sorted_s[-3:][::-1]  # largest first

    # Diagnostic line — always printed before checks so it appears even on failure.
    status_parts = []
    if p50 >= limits["p50"]:
        status_parts.append(f"p50 {p50:.0f}>={limits['p50']}")
    if p90 >= limits["p90"]:
        status_parts.append(f"p90 {p90:.0f}>={limits['p90']}")
    if pause_count > limits["max_pauses"]:
        status_parts.append(f"pauses {pause_count}>{limits['max_pauses']}")
    if max_ms >= limits["abs_cap"]:
        status_parts.append(f"max {max_ms:.0f}>={limits['abs_cap']}")
    status = "FAIL[" + ",".join(status_parts) + "]" if status_parts else "PASS"

    print(
        f"[draft_speed] {profile:5s}  {suite:12s}  n={n:3d}  "
        f"p50={p50:.1f}ms  p90={p90:.1f}ms  max={max_ms:.1f}ms  "
        f"slowest3=[{', '.join(f'{t:.0f}' for t in slowest3)}]ms  "
        f"limits p50<{limits['p50']} p90<{limits['p90']} "
        f"pauses\u2264{limits['max_pauses']}@200ms abs_cap<{limits['abs_cap']}ms  "
        f"{status}",
        flush=True,
    )

    # 2. Tight p50 limit — catches a 3x slowdown of every recompute.
    if p50 >= limits["p50"]:
        fail(
            f"{suite} ({profile}): median recompute {p50:.1f} ms \u2265 limit "
            f"{limits['p50']} ms"
        )

    # 3. Tight p90 limit — catches a sustained slowdown even if p50 scraped by.
    if p90 >= limits["p90"]:
        fail(
            f"{suite} ({profile}): p90 recompute {p90:.1f} ms \u2265 limit "
            f"{limits['p90']} ms"
        )

    # 4. Pause count — at most max_pauses samples may reach 200 ms.
    if pause_count > limits["max_pauses"]:
        fail(
            f"{suite} ({profile}): {pause_count} sample(s) \u2265 200 ms "
            f"(limit is \u2264 {limits['max_pauses']}); "
            "more than one incidental pause signals a systematic problem"
        )

    # 5. Absolute cap — no single sample may reach abs_cap.
    if max_ms >= limits["abs_cap"]:
        fail(
            f"{suite} ({profile}): slowest recompute {max_ms:.1f} ms \u2265 "
            f"absolute cap {limits['abs_cap']} ms"
        )


# --- Unit tests (pure Python, no browser) --------------------------------

class TestDraftSpeedHelper(unittest.TestCase):
    """Verify check_speed logic with made-up sample lists (JEG-2346).

    Tests pass profile= explicitly so they produce the same results on both
    mac and linux.

    Made-up healthy pools (not actual measurements):
      _A: auction,     p50=16 ms, p90=20 ms, max=20 ms, n=180  (mac shape)
      _N: nominations, p50=10 ms, p90=12 ms, max=12 ms, n=40
      _T: tendencies,  p50=19 ms, p90=24 ms, max=24 ms, n=40

    Made-up GitHub-shaped pools (not actual measurements):
      _GA: auction,     p50=52.7 ms, n=180  (matches GitHub one-run measurement)
      _GN: nominations, p50=57.0 ms, n=40
      _GT: tendencies,  p50=35.3 ms, n=40
    """

    # Made-up healthy pools — Mac shape (not actual measurements)
    _A = [16.0] * 162 + [20.0] * 18   # auction n=180; p50=16, p90=20
    _N = [10.0] * 36 + [12.0] * 4    # nominations n=40; p50=10, p90=12
    _T = [19.0] * 36 + [24.0] * 4    # tendencies n=40; p50=19, p90=24

    # Made-up GitHub-shaped pools (not actual measurements; match one-run p50/p90)
    _GA = [52.7] * 162 + [58.7] * 18   # n=180; p50≈52.7, p90≈58.7
    _GN = [57.0] * 36 + [69.4] * 4    # n=40;  p50=57.0, p90=69.4
    _GT = [35.3] * 36 + [39.6] * 4    # n=40;  p50=35.3, p90=39.6

    # Healthy runs pass ------------------------------------------------
    def test_healthy_mac_auction_passes(self):
        check_speed(self._A, "auction", profile="mac")

    def test_healthy_mac_nominations_passes(self):
        check_speed(self._N, "nominations", profile="mac")

    def test_healthy_mac_tendencies_passes(self):
        check_speed(self._T, "tendencies", profile="mac")

    # GitHub measured p50/p90 pass on linux ----------------------------
    def test_github_linux_auction_passes(self):
        # Made-up list shaped from the one-run GitHub measurement
        check_speed(self._GA, "auction", profile="linux")

    def test_github_linux_nominations_passes(self):
        check_speed(self._GN, "nominations", profile="linux")

    def test_github_linux_tendencies_passes(self):
        check_speed(self._GT, "tendencies", profile="linux")

    # 3x slowdown fails on linux ---------------------------------------
    def test_3x_slowdown_linux_auction_fails(self):
        # 3x p50=52.7 → 158.1 >= 100 ms limit
        samples = [t * 3 for t in self._GA]
        with self.assertRaises(AssertionError):
            check_speed(samples, "auction", profile="linux")

    def test_3x_slowdown_linux_nominations_fails(self):
        # 3x p50=57.0 → 171.0 >= 100 ms limit
        samples = [t * 3 for t in self._GN]
        with self.assertRaises(AssertionError):
            check_speed(samples, "nominations", profile="linux")

    def test_3x_slowdown_linux_tendencies_fails(self):
        # 3x p50=35.3 → 105.9 >= 100 ms limit (margin ~6 ms — the thin one)
        samples = [t * 3 for t in self._GT]
        with self.assertRaises(AssertionError):
            check_speed(samples, "tendencies", profile="linux")

    # 3x slowdown fails on mac -----------------------------------------
    def test_3x_slowdown_mac_auction_fails(self):
        samples = [t * 3 for t in self._A]
        with self.assertRaises(AssertionError):
            check_speed(samples, "auction", profile="mac")

    def test_3x_slowdown_mac_nominations_fails(self):
        samples = [t * 3 for t in self._N]
        with self.assertRaises(AssertionError):
            check_speed(samples, "nominations", profile="mac")

    def test_3x_slowdown_mac_tendencies_fails(self):
        samples = [t * 3 for t in self._T]
        with self.assertRaises(AssertionError):
            check_speed(samples, "tendencies", profile="mac")

    # One 450 ms pause passes ------------------------------------------
    def test_one_pause_in_auction_passes(self):
        # 1 of 181 samples at 474 ms; p50/p90 unchanged; pause_count=1 ≤ 2
        samples = list(self._A) + [474.0]
        check_speed(samples, "auction", profile="mac")

    def test_one_pause_in_nominations_passes(self):
        samples = list(self._N) + [461.0]
        check_speed(samples, "nominations", profile="mac")

    def test_one_pause_in_tendencies_passes(self):
        samples = list(self._T) + [480.0]
        check_speed(samples, "tendencies", profile="mac")

    # Pause count boundary: at max_pauses passes, at max_pauses+1 fails -----
    def test_two_pauses_in_auction_passes(self):
        samples = list(self._A) + [300.0, 350.0]
        check_speed(samples, "auction", profile="mac")

    def test_three_pauses_in_auction_fails(self):
        samples = list(self._A) + [300.0, 350.0, 400.0]
        with self.assertRaises(AssertionError):
            check_speed(samples, "auction", profile="mac")

    def test_two_pauses_in_nominations_fails(self):
        samples = list(self._N) + [300.0, 350.0]
        with self.assertRaises(AssertionError):
            check_speed(samples, "nominations", profile="mac")

    # abs_cap boundary -------------------------------------------------
    def test_pause_at_999ms_passes(self):
        samples = list(self._N) + [999.0]
        check_speed(samples, "nominations", profile="mac")

    def test_pause_at_1000ms_fails(self):
        samples = list(self._N) + [1000.0]
        with self.assertRaises(AssertionError):
            check_speed(samples, "nominations", profile="mac")

    # Sample count guard -----------------------------------------------
    def test_empty_list_fails(self):
        with self.assertRaises(AssertionError):
            check_speed([], "auction", profile="mac")

    def test_too_few_samples_auction_fails(self):
        with self.assertRaises(AssertionError):
            check_speed([16.0] * 10, "auction", profile="mac")

    def test_too_few_samples_nominations_fails(self):
        with self.assertRaises(AssertionError):
            check_speed([10.0] * 5, "nominations", profile="mac")

    # Uniformly slow fails ---------------------------------------------
    def test_uniformly_slow_nominations_fails(self):
        samples = [250.0] * 40
        with self.assertRaises(AssertionError):
            check_speed(samples, "nominations", profile="mac")

    # Unknown profile raises ValueError --------------------------------
    def test_unknown_profile_raises(self):
        with self.assertRaises(ValueError):
            check_speed(self._N, "nominations", profile="windows")


# --- In-page proof tests (not registered in the gate) --------------------
#
# These use Playwright to verify that check_speed correctly catches a 3x
# slowdown and ignores one pause on the actual draft page.  Run manually:
#
#   python3.12 -m unittest tests.draft_speed.DraftSpeedProofTests
#
# Proof results recorded 2026-12-31 (Mac load avg 12-37):
#
#   nominations/3x slow   p50=29ms p90=33ms max=59ms  → FAIL (p50 ≥ 25ms) ✓
#   nominations/one pause p50=10ms p90=18ms max=461ms → PASS ✓
#   tendencies /3x slow   p50=56ms p90=90ms max=133ms → FAIL (p50 ≥ 40ms) ✓
#   tendencies /one pause p50=20ms p90=31ms max=480ms → PASS ✓
#   auction    /3x slow   p50=49ms p90=61ms max=99ms  → FAIL (p50 ≥ 40ms) ✓
#   auction    /one pause p50=16ms p90=21ms max=471ms → PASS ✓

class DraftSpeedProofTests(unittest.TestCase):
    """In-page proof: 3x slowdown fails; one 450 ms pause passes (JEG-2346).

    Not registered in the gate suite.  Uses performance.now wrapping so the
    page's own timer (DraftApp.app.lastMs) sees the slowdown.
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
        return page

    def _do_noms_sells(self, page, n=40):
        timings = []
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
        return timings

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
        timings = []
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
        return timings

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
        timings = []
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
            if ms is not None:
                timings.append(ms)
        return timings

    def test_nominations_3x_slowdown_fails(self):
        page = self._open("?beta=nominations")
        page.evaluate(self._SLOW3X_JS)
        timings = self._do_noms_sells(page)
        with self.assertRaises(AssertionError):
            check_speed(timings, "nominations", self)

    def test_tendencies_3x_slowdown_fails(self):
        page = self._open()
        page.evaluate(self._SLOW3X_JS)
        timings = self._do_tend_sells(page)
        with self.assertRaises(AssertionError):
            check_speed(timings, "tendencies", self)

    def test_auction_3x_slowdown_fails(self):
        page = self._open()
        page.evaluate(self._SLOW3X_JS)
        timings = self._do_auction_sells(page)
        with self.assertRaises(AssertionError):
            check_speed(timings, "auction", self)

    def test_nominations_one_pause_passes(self):
        page = self._open("?beta=nominations")
        page.evaluate(self._PAUSE450_JS)
        timings = self._do_noms_sells(page)
        check_speed(timings, "nominations", self)

    def test_tendencies_one_pause_passes(self):
        page = self._open()
        page.evaluate(self._PAUSE450_JS)
        timings = self._do_tend_sells(page)
        check_speed(timings, "tendencies", self)

    def test_auction_one_pause_passes(self):
        page = self._open()
        page.evaluate(self._PAUSE450_JS)
        timings = self._do_auction_sells(page)
        check_speed(timings, "auction", self)


if __name__ == "__main__":
    unittest.main()
