"""Chart views measured against Jeremy's invariants (views-audit/2, JEG-508).

Jeremy, 2026-10-08:
  * Indexed: "the positions and bench/starter have different weights but the
    total pies are the same."
  * VORP vs waivers: "the differences in deconstructed values of each player
    on the same exact scale."
  * Adjusted values: "the differences in value of each player, when their
    positional and bench/starter weights have been normalized."

JEG-508 (docs/methodology.md "Value Pipeline", VP-5 / VP-6.4) makes all three
exact for every source, with no anchor: the fixed league pie is
200 x teams (OC-1, JEG-1745 since 2026-12-09), and
  * VORP vs waivers: every source's values (charts and the projections'
    *_vorp series) total the pie;
  * Adjusted values: every source's values total the pie (less any budget a
    source cannot fund, which the page reports);
  * Indexed: each chart's values over the players it lists total their
    blended DDF Value.
Recomputed here from the plotted maps (window.TradeValueCurveHarness.
sourceMaps), the rows and the page's pipeline result, at the 3 scorings x
8/10/12/14 teams, a custom roster and bench shares of 30% and 5%, in all three
tabs; the page's own viewInvariants must agree (gatedHold).

Before JEG-508 the basis was the ESPN anchor's shared total and the published
charts were measured, not gated; that model is retired (VP-10).

Discrimination (test_guard_fails_on_broken_engines): a VORP vs waivers series
left unscaled (raw value above waivers) and an Adjusted value that pays the
starter slice at the bench rate must fail.
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from unittest import mock

from tests.test_published_league_settings_render import APP, _server
from tests import _render_env  # noqa: E402
from tests._week_view import own_week_reads  # noqa: E402


def setUpModule():
    # Build app/ and dist/ from the committed fixtures first, so the
    # test never reads a stale committed build (GAP-APP-ASSETS-LAG).
    _render_env.ensure_built()


PUBLISHED = ("cbs", "fantasypros", "usatoday", "fantasycalc")
RAW_VORP = ("espn_vorp", "cbsros_vorp", "razzball_vorp")
CUSTOM_ROSTER = {"RB": 3, "FLEX": 2, "BENCH": 8}
MIN_SHARED = 40
REL_TOL = 1e-6
VALUE_TOL = 1e-9
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

# (scoring, teams, roster overrides or None, bench share in PERCENT -- the
# TradeValueCurveControls.setBenchShare unit -- or None)
SETTINGS = [(s, t, None, None) for s in ("standard", "half_ppr", "ppr") for t in (8, 10, 12, 14)]
SETTINGS += [("ppr", 12, CUSTOM_ROSTER, None), ("ppr", 12, None, 30), ("half_ppr", 10, None, 5)]

READ = """() => {
  const H = window.TradeValueCurveHarness;
  const maps = H.sourceMaps();
  const d = window.TradeValueCurveDiagnostics || {};
  const result = H.pipeline();
  const listed = {};
  Object.entries(result.sources).forEach(([k, src]) => {
    listed[k] = Object.entries(src.players).filter(([, p]) => !p.estimated).map(([pk]) => Number(pk));
  });
  const ddf = {};
  window.TradeValueCurveControls.getAllRows().forEach(r => { ddf[r.player_key] = r.values.ddf_value; });
  const out = {maps: {}, viewInvariants: d.viewInvariants || null, viewMode: d.viewMode, pie: result.pie,
    listed, ddf, unpaid: Object.fromEntries(Object.entries(result.sources).map(([k, src]) =>
      [k, (src.unfundedGroups || []).reduce((t, g) => t + g.amount, 0)]))};
  maps.forEach((m, k) => { out.maps[k] = Object.fromEntries([...m.entries()]); });
  return out;
}"""
def _chromium(playwright):
    import os
    import shutil
    from pathlib import Path
    for candidate in (os.environ.get("CHROMIUM_PATH"), playwright.chromium.executable_path,
                      CHROME, shutil.which("chromium")):
        if candidate and Path(candidate).exists():
            return candidate
    return None


def _serve(body):
    def handler(route):
        route.fulfill(status=200, content_type="text/javascript", body=body)
    return handler


def _label(scoring, teams, roster, share):
    return f"{scoring}/{teams}" + ("/custom" if roster else "") + (f"/bench{share}pct" if share is not None else "")


def _read_setting(browser, url, setting, overrides, views, errors):
    """{label: {view: READ result}} for one setting, plus its lagging charts under "_lagging"."""
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    scoring, teams, roster, share = setting
    label, out = _label(*setting), {}
    page = browser.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    for pattern, body in (overrides or {}).items():
        page.route(pattern, _serve(body))
    page.goto(url, wait_until="networkidle")
    try:
        page.wait_for_function("() => window.TradeValueCurveHarness && window.TradeValueCurveDiagnostics", timeout=30000)
    except PlaywrightTimeout as exc:
        status = page.locator("#curve-status").text_content(timeout=2000) or ""
        if "unavailable" not in status:
            raise PlaywrightTimeout(f"chart never finished ({status[:160]})") from exc
        errors.append(f"{label}: chart never finished ({status[:160]})")  # the page answered: it refused to draw
        page.close()
        return {"_lagging": {}}
    page.evaluate("([s, t]) => { const c = window.TradeValueCurveControls; c.setScoring(s); c.setTeams(t); }",
                  [scoring, teams])
    for key, value in (roster or {}).items():
        page.evaluate("""([k, v]) => { const i = document.querySelector(`[data-roster-key="${k}"]`);
                          i.value = v; i.dispatchEvent(new Event('change')); }""", [key, value])
    if share is not None:
        page.evaluate("(s) => window.TradeValueCurveControls.setBenchShare(s)", share)

    def read_views(keys=None):
        got = {}
        for view in views:
            page.locator(f'#viewModeTabs [data-view-mode="{view}"]').click()
            res = page.evaluate(READ)
            if keys is not None:
                res["maps"] = {k: m for k, m in res["maps"].items() if k.replace("_vorp", "") in keys}
            got[view] = res
        return got

    out[label] = read_views()
    # JEG-1176 / JEG-1614: a chart serving an older week is left out
    # of the default week view. Read it in its own week's view
    # (tests/_week_view.py); with no view for its week it is lagging.
    vorp_maps = out[label].get("vorp", next(iter(out[label].values())))["maps"]
    absent = [k for k in PUBLISHED + PROJECTIONS
              if not vorp_maps.get(k) and not vorp_maps.get(f"{k}_vorp")]
    own = own_week_reads(page, absent, read_views, label, "view invariants not checked in the browser")
    for week, got in own["reads"].items():
        out[f"{label}/week{week}"] = got
    out["_lagging"] = {label: set(own["lagging"])}
    page.close()
    return out


def _sweep(settings, overrides=None, views=("indexed", "vorp", "adj")):
    """{label: {view: READ result}} for each setting.

    JEG-2310: on a busy Mac the browser can stop drawing, and a click then never returns although a view change takes
    0.2 s. A setting that times out is read once more in a new browser. Only a timeout is: what a page draws is judged
    in verify(), on the read that finished. Once a setting times out twice the page itself is broken, so the settings
    after it get one try."""
    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        raise _render_env.unavailable(f"Playwright is not available: {exc}") from exc
    out, errors = {"_lagging": {}}, []
    with _server() as url, sync_playwright() as playwright:
        browser, retry = _render_env.launch_chromium(playwright, _chromium(playwright)), True
        try:
            for setting in settings:
                for last in ((False, True) if retry else (True,)):
                    try:
                        got = _read_setting(browser, url, setting, overrides, views, errors)
                        break
                    except PlaywrightTimeout as exc:
                        why = str(exc).splitlines()[0]
                        browser.close()
                        # It started once, so a failure here fails the check: never a skip.
                        browser = playwright.chromium.launch(args=_render_env.HERMETIC_ARGS,
                                                             executable_path=_chromium(playwright))
                        if last:
                            retry, got = False, {"_lagging": {}}
                            errors.append(f"{_label(*setting)}: timed out: {why}")
                        else:
                            print(f"{_label(*setting)}: {why}; reading it again in a new browser", file=sys.stderr)
                out["_lagging"].update(got.pop("_lagging"))
                out.update(got)
        finally:
            browser.close()
    out["_errors"] = errors
    return out


PROJECTIONS = ("espn", "cbsros", "razzball")


def verify(swept):
    """(problems, measured): each tab's invariant recomputed from the plotted
    maps, the rows and the page's pipeline result."""
    problems, measured = [], {}
    problems += [f"page error: {e[:200]}" for e in swept.get("_errors", [])]
    for label, views in swept.items():
        if label.startswith("_"):
            continue
        parts = label.split("/")
        teams = int(parts[1])
        roster = CUSTOM_ROSTER if "custom" in parts else None
        pie = 200 * teams   # JEG-1745: $200 per team, any roster shape
        for view, res in views.items():
            maps = {k: {int(pk): v for pk, v in m.items()} for k, m in res["maps"].items()}
            vi = res["viewInvariants"]
            if not vi or vi.get("gatedHold") is not True:
                problems.append(f"{label} [{view} tab]: page viewInvariants do not hold")
            if abs(res["pie"] - pie) > 1e-9:
                problems.append(f"{label}: page pie {res['pie']}, want {pie}")

            def total_is_pie(name, values, unpaid=0.0):
                total = sum(values.values())
                measured[(label, view, name)] = round(total, 6)
                if abs(total - (pie - unpaid)) > REL_TOL * pie:
                    problems.append(f"{label} {view} {name}: total {total:.6f}, pie {pie} (unpaid {unpaid})")

            if view == "vorp":
                for key in PUBLISHED + RAW_VORP:
                    if maps.get(key):
                        total_is_pie(key, maps[key])
            elif view == "adj":
                for key in PUBLISHED + PROJECTIONS:
                    if maps.get(key):
                        total_is_pie(key, maps[key], res["unpaid"].get(key, 0.0))
            elif view == "indexed":
                for key in PUBLISHED:
                    values = maps.get(key)
                    if not values:
                        continue
                    shared = [k for k in res["listed"][key]
                              if isinstance(res["ddf"].get(str(k), res["ddf"].get(k)), (int, float))]
                    ddf_total = sum(res["ddf"].get(str(k), res["ddf"].get(k)) for k in shared)
                    idx_total = sum(values[k] for k in shared)
                    measured[(label, view, key)] = round(idx_total, 6)
                    if abs(idx_total - ddf_total) > REL_TOL * max(1.0, ddf_total):
                        problems.append(f"{label} indexed {key}: total {idx_total:.6f} vs DDF {ddf_total:.6f}")
    return problems, measured


def _widget():
    return (APP / "assets" / "curve-widget.js").read_text(encoding="utf-8")


class ViewInvariants(unittest.TestCase):
    """JEG-1628 (Jeremy, 2026-11-12): the data gate runs only
    test_every_view_holds_its_invariant, whose assertions hold for any week:
    every measured view totals its pie, and every setting is measured in the
    VORP and Adjusted tabs (the projections and the charts both draw there).
    The per-series coverage minimum (test_every_unheld_series_is_measured) is
    computed from the week's holds and lagging charts, and that accounting
    held Week 10 for 9 hours on Tuesday 2026-11-10 (150 of 225 measured,
    problems=0), so it is a code test in test-core."""

    @classmethod
    def setUpClass(cls):
        cls.swept = _sweep(SETTINGS)
        cls.problems, cls.measured = verify(cls.swept)
        print(f"\n[views-audit/2] settings={len(SETTINGS)} checks={len(cls.measured)} problems={len(cls.problems)}")

    def test_every_view_holds_its_invariant(self):
        # Week-agnostic: no measured view breaks its invariant, and no setting
        # went unmeasured in the VORP or Adjusted tab (a page that drew nothing
        # would otherwise pass). A lagging chart counts under "<label>/week<N>".
        self.assertEqual(self.problems, [], "\n".join(self.problems[:25]))
        unmeasured = [f"{_label(*s)} [{tab}]" for s in SETTINGS for tab in ("vorp", "adj")
                      if not any((label == _label(*s) or label.startswith(_label(*s) + "/week")) and view == tab
                                 for label, view, _name in self.measured)]
        self.assertEqual(unmeasured, [], "settings with no measured series in a tab")

    def test_every_unheld_series_is_measured(self):
        # JEG-569 part 2: a held source (validationHold in the fixture) is absent from the output, so its
        # views are not measured; count only the sources the fixture does not hold.
        sources = json.loads((_render_env.ROOT / "data/fixtures/current/comparison-sources-data.json").read_text(encoding="utf-8"))["sources"]
        # The page hides a section on either hold field unless the hold is amber (JEG-726).
        held = {k for k, v in sources.items() if isinstance(v, dict)
                and any(isinstance(v.get(f), dict) and v[f].get("hold_level", "red") != "amber"
                        for f in ("validationHold", "promotionHold"))}
        # JEG-1614: a lagging chart is measured in its own week's view (counted under that
        # view's label); only one whose week has no view is left out, noted on stderr.
        lagging = self.swept.get("_lagging", {})
        expected = 0
        for setting in SETTINGS:
            skip = held | lagging.get(_label(*setting), set())
            live = lambda keys: sum(1 for k in keys if k.replace("_vorp", "") not in skip)
            expected += live(PUBLISHED) * 3 + live(RAW_VORP) + live(PROJECTIONS)
        self.assertGreaterEqual(len(self.measured), expected)

    def test_a_stalled_browser_gets_one_more_try(self):
        from playwright.sync_api import Locator
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        stall, click, setting = PlaywrightTimeout("Locator.click: Timeout 30000ms exceeded."), Locator.click, SETTINGS[0]
        clicks = []

        def stalls_once(locator, *args, **kwargs):
            clicks.append(locator)
            if len(clicks) == 2:  # part way through the setting
                raise stall
            return click(locator, *args, **kwargs)

        with mock.patch.object(Locator, "click", stalls_once):
            swept = _sweep([setting])
        self.assertEqual(swept["_errors"], [])
        self.assertEqual(swept[_label(*setting)], self.swept[_label(*setting)])
        # Two stalls fail the setting, and the settings after it get one try each. Every retry has its own browser, and
        # a page error from the read that stalled still counts.
        a, b, c = (_label(*s) for s in SETTINGS[:3])
        browsers = []

        def read(browser, _url, setting, _overrides, _views, errors):
            browsers.append(browser)
            if setting == SETTINGS[2]:
                return {c: {}, "_lagging": {}}
            errors.append(f"script error {len(browsers)}")
            raise stall

        with mock.patch(f"{__name__}._read_setting", read):
            swept = _sweep(SETTINGS[:3])
        self.assertEqual(swept["_errors"], ["script error 1", "script error 2", f"{a}: timed out: {stall}",
                                            "script error 3", f"{b}: timed out: {stall}"])
        self.assertEqual((len(browsers), len({id(x) for x in browsers}), c in swept), (4, 4, True))

    def test_only_a_timeout_is_read_again(self):
        from playwright.sync_api import Error as PlaywrightError
        with mock.patch(f"{__name__}._read_setting", side_effect=PlaywrightError("page crashed")) as reads:
            with self.assertRaisesRegex(PlaywrightError, "page crashed"):
                _sweep(SETTINGS[:1])
        self.assertEqual(reads.call_count, 1)

    def test_a_browser_that_does_not_come_back_fails_and_never_skips(self):
        from playwright.sync_api import BrowserType
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        launch, launches = BrowserType.launch, []

        def once(browser_type, *args, **kwargs):
            launches.append(1)
            if len(launches) > 1:
                raise PlaywrightError("BrowserType.launch: failed")
            return launch(browser_type, *args, **kwargs)

        with mock.patch.dict(os.environ), mock.patch.object(BrowserType, "launch", once), \
                mock.patch(f"{__name__}._read_setting", side_effect=PlaywrightTimeout("stalled")):
            os.environ.pop("RENDER_TESTS_REQUIRED", None)
            try:
                _sweep(SETTINGS[:1])
            except PlaywrightError as exc:
                self.assertIn("BrowserType.launch: failed", str(exc))
            except unittest.SkipTest:
                self.fail("the publish gate would pass with nothing checked")
            else:
                self.fail("a browser that did not come back went unnoticed")

    def test_guard_fails_on_broken_engines(self):
        from tests.test_published_league_settings_render import APP as _APP
        model = (_APP / "assets" / "value-model.js").read_text(encoding="utf-8")
        broken = {
            # VORP vs waivers left as raw value above waivers (no pie factor).
            "vorp-unscaled": model.replace("r.vorpDisplay = r.vorp * vorpFactor;", "r.vorpDisplay = r.vorp;"),
            # The starter slice paid at the bench rate.
            "starter-at-bench-rate": model.replace(
                'r.adjusted = rbench * r.benchSlice + rstarter * r.starterSlice;',
                'r.adjusted = rbench * r.benchSlice + rbench * r.starterSlice;'),
        }
        settings = [("ppr", 12, None, None), ("standard", 10, None, None)]
        for name, body in broken.items():
            self.assertNotEqual(body, model, f"mutation anchor for {name} moved")
            with mock.patch(f"{__name__}._read_setting", wraps=_read_setting) as reads:
                problems, _ = verify(_sweep(settings, {"**/assets/value-model.js*": body}))
            self.assertEqual(reads.call_count, len(settings), "a page that refuses to draw is not read again")
            print(f"\n[views-audit negative test] {name}: {len(problems)} problems, e.g. {problems[:1]}")
            self.assertGreater(len(problems), 0, f"broken engine {name} was NOT caught")


if __name__ == "__main__":
    unittest.main()
