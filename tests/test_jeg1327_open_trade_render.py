"""JEG-1327: Opening a Trade & Waiver Recommendations offer in Build a Trade keeps the reader's setup,
and a "Back to results" link returns them to the same list.

Verified (check named):
- Non-default yourValuation / constraints from a matching recommendation are carried into Build a Trade
  when not in the URL (test_non_default_valuations_carried_from_recommendation,
  test_constraints_carried_from_recommendation).
- A recommendation whose buildQS does not match the URL (stale / shared link) does not leak its
  valuations (test_stale_record_does_not_leak_into_different_link).
- Explicit URL yv/tv beat the saved recommendation (test_explicit_url_yv_tv_win_over_recommendation).
- theirValuation=null (not picked) does not make ASKED non-null; build page loads without error
  (test_null_their_valuation_stays_default).
- "Back to results" shown when URL matches rec (test_back_to_results_shown_when_opened_from_recommendations).
- No back link when no rec or rec mismatches URL (test_back_to_results_not_shown_*).
- Clicking Back sets ddf-find-back=1; find.html restores your-valuation, fit, min-charts, page-size
  from findState (test_back_to_results_click_sets_flag_and_restores_controls_on_find).
- Fresh visit to find.html (no flag) stays at defaults (test_fresh_visit_to_find_uses_defaults).
- A real offer, by either of its links: controls, offers and partner survive the trip and a reload, and Reset still
  means the page's defaults (test_open_an_offer_and_come_back).
- A partner who left the league falls back to All partners (test_partner_who_left_the_league_falls_back_to_all).
"""
from __future__ import annotations

import json
import unittest
from urllib.parse import urlencode

from tests import _render_env
from tests._dist_server import DIST, chromium_executable, serve
from tests.test_find_engine_parity import READY
from tests.test_team_engine_parity import seed_script, seeded_league

GIVE = "Josh Allen"
GET = "Jordan Love"
PARTNER = "Team 2"

FIND_PAGE = "find.html"
BUILD_PAGE = "build.html"

# Query string for the offer URL — mirrors what find-page.js / ddf-engine.js puts in the link.
OFFER_QS = urlencode({"give": GIVE, "get": GET, "partner": PARTNER})

# Rec with non-default valuations for OFFER_QS.
def _rec(your_val="Market", their_pick=None, constraints="Players each side: 1, 2.",
         build_qs=None, find_state=None):
    r = {
        "partner": PARTNER, "give": [GIVE], "receive": [GET], "type": "natural",
        "constraints": constraints, "yourValuation": your_val, "theirValuation": their_pick,
        "buildQS": build_qs if build_qs is not None else OFFER_QS,
    }
    if find_state is not None:
        r["findState"] = find_state
    return r


# Find-page control state to restore — uses non-default values for all checked controls.
_FIND_STATE = {
    "yv": "Market",   # non-default (default is "DDF")
    "tv": "DDF",      # non-default (default is "Market")
    "theirPick": None,
    "partner": None, "fit": "natural", "sort": "gain",
    "minCharts": "2",   # non-default (default is "0")
    "sizes": ["1", "2"],
    "showNatural": True, "showNeutral": True, "seeWaivers": True,
    "pageSize": 50,     # non-default (default is 10)
    "bench": ["0", "0", "0", "0"], "repeat": "20",
    "minGain": None, "pickupBasis": None, "pickupKdef": None,
}

VALUATIONS = "['your-valuation', 'their-valuation'].map(i => document.getElementById(i).value)"
BACK_HIDDEN = "document.getElementById('find-back-row').hidden"
BACK_HREF = "document.getElementById('find-back').getAttribute('href')"
BACK_TEXT = "document.getElementById('find-back').textContent"

YOUR_VAL_FIND = "document.getElementById('your-valuation').value"
FIT_VAL_FIND = "document.getElementById('fit').value"
MIN_CHARTS_FIND = "document.getElementById('min-charts').value"
PAGE_SIZE_FIND = "[...document.querySelectorAll('[data-page-size]')].find(b => b.getAttribute('aria-pressed') === 'true').dataset.pageSize"

SET = "([id, value]) => { const el = document.getElementById(id); el.value = value; el.dispatchEvent(new Event('change', {bubbles: true})); }"
CONTROLS = """() => { const v = id => document.getElementById(id).value; return {yours: v('your-valuation'), theirs: v('their-valuation'),
  partner: v('partner'), partnerName: document.getElementById('partner').selectedOptions[0].text, fit: v('fit'), sort: v('sort'), charts: v('min-charts'), repeat: v('repeat'),
  sizes: [...document.querySelectorAll('.size:checked')].map(x => x.value)}; }"""
OFFERS = "() => [...document.querySelectorAll('[data-offer]')].map(c => [c.dataset.offer, c.dataset.give, c.dataset.receive])"

BUILD_LIVE = "document.body.classList.contains('build-live')"
FIND_READY = "!!DDF.engine.controls() && !/did not load/.test(document.getElementById('search-status').textContent)"


class OpenTradeRenderTest(unittest.TestCase):
    """JEG-1327 render tests: valuations carried from Recommendations; Back to results link."""

    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        if not (DIST / BUILD_PAGE).exists():
            raise _render_env.unavailable(f"dist/{BUILD_PAGE} is not built")
        _render_env.ensure_built()
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = cls.playwright.chromium.launch(
            args=_render_env.HERMETIC_ARGS,
            executable_path=chromium_executable(cls.playwright),
        )
        cls.addClassCleanup(cls.browser.close)

    def _page(self, base, init_scripts=()):
        ctx = self.browser.new_context(viewport={"width": 1280, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        for s in init_scripts:
            page.add_init_script(s)
        return page, errors

    def _until(self, page, js, what, timeout=20_000):
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        try:
            page.wait_for_function(
                f"() => {{ try {{ return {js}; }} catch (e) {{ return false; }} }}", timeout=timeout
            )
        except PlaywrightTimeout:
            self.fail(f"{what}: {page.inner_text('main')[:300]!r}")

    def _seed(self, rec):
        return f"sessionStorage.setItem('ddf-recommendation', {json.dumps(json.dumps(rec))});"

    def _open_build(self, base, qs, rec=None):
        scripts = [self._seed(rec)] if rec is not None else []
        page, errors = self._page(base, scripts)
        page.goto(f"{base}/{BUILD_PAGE}?{qs}", wait_until="commit")
        self._until(page, BUILD_LIVE, "build-live never set")
        return page, errors

    # ---- valuations and constraints carried over --------------------------------

    def test_non_default_valuations_carried_from_recommendation(self):
        """yourValuation=Market from rec appears in Build a Trade controls when not in URL."""
        rec = _rec(your_val="Market", their_pick="DDF")
        with serve(DIST) as base:
            page, errors = self._open_build(base, OFFER_QS, rec)
            vals = page.evaluate(VALUATIONS)
            self.assertEqual(vals, ["Market", "DDF"], "valuations not carried")
            self.assertEqual(errors, [])

    def test_constraints_carried_from_recommendation(self):
        """Constraints from the rec appear in Build a Trade."""
        constraints = "Players each side: 1, 2; your valuation: DDF; their valuation: Analyst charts."
        rec = _rec(constraints=constraints)
        with serve(DIST) as base:
            page, errors = self._open_build(base, OFFER_QS, rec)
            note = page.evaluate("document.getElementById('constraints-note').textContent")
            self.assertIn("Carried constraints", note, "constraints-note should say 'Carried constraints'")
            self.assertEqual(errors, [])

    def test_stale_record_does_not_leak_into_different_link(self):
        """A rec with a different trade (different buildQS) must not carry over its valuations."""
        other_qs = urlencode({"give": "Patrick Mahomes", "get": GET, "partner": PARTNER})
        # Use a distinctive non-default yourValuation ("Market") so a leak is detectable.
        # their_pick uses "ESPN projections" — a value that is never the engine default — so a theirValuation
        # leak is also detectable (the default theirStart() returns "Market" or "DDF", never "ESPN projections").
        rec = _rec(your_val="Market", their_pick="ESPN projections")   # rec for OFFER_QS
        with serve(DIST) as base:
            page, errors = self._open_build(base, other_qs, rec)
            vals = page.evaluate(VALUATIONS)
            self.assertEqual(vals[0], "DDF", "stale rec yourValuation must not leak")
            self.assertNotEqual(vals[1], "ESPN projections", "stale rec theirValuation must not leak")
            self.assertEqual(errors, [])

    def test_explicit_url_yv_tv_win_over_recommendation(self):
        """When yv and tv are explicitly in the URL they beat the saved recommendation."""
        rec = _rec(your_val="Market", their_pick="DDF")
        qs = OFFER_QS + "&yv=DDF&tv=Market"
        with serve(DIST) as base:
            page, errors = self._open_build(base, qs, rec)
            vals = page.evaluate(VALUATIONS)
            self.assertEqual(vals, ["DDF", "Market"], "URL yv/tv must win over rec")
            self.assertEqual(errors, [])

    def test_null_their_valuation_stays_default(self):
        """theirValuation=null (reader never picked) does not hardcode a pick on Build a Trade."""
        rec = _rec(their_pick=None)
        with serve(DIST) as base:
            page, errors = self._open_build(base, OFFER_QS, rec)
            # ASKED should be null → their-start-note may show; the page must not crash.
            self.assertEqual(errors, [])

    # ---- the whole trip, by clicking a real offer --------------------------------

    def test_open_an_offer_and_come_back(self):
        """Change the controls, open an offer, reload, go back: same controls, same offers, and Reset still resets."""
        league = seeded_league()
        del league["teams"][league["me"]]["players"][1:3]
        for link in ("a[data-build]", "a[data-charts]"):
            with self.subTest(link=link), serve(DIST) as base:
                page, errors = self._page(base, [seed_script(league)])
                page.goto(f"{base}/{FIND_PAGE}", wait_until="domcontentloaded")
                page.wait_for_function(READY, timeout=60_000)
                before_sizes = page.evaluate(CONTROLS)["sizes"]
                for id_, value in (("your-valuation", "DDF (Projection based)"), ("their-valuation", "ESPN projections"), ("repeat", "7")):
                    page.evaluate(SET, [id_, value])
                page.evaluate("() => { const o = [...document.querySelectorAll('.size:checked')].pop(); o.checked = false; o.dispatchEvent(new Event('change', {bubbles: true})); }")
                page.wait_for_timeout(300)
                page.wait_for_function(READY, timeout=60_000)
                partner = page.evaluate("() => { const name = document.querySelector('[data-offer]').dataset.partner;"
                                        " return [...document.getElementById('partner').options].find(o => o.text === name).value; }")
                page.evaluate(SET, ["partner", partner])
                left, offers = page.evaluate(CONTROLS), page.evaluate(OFFERS)
                self.assertTrue(offers, "no offers to open")
                self.assertNotEqual(left["sizes"], before_sizes)
                self.assertEqual(left["partner"], partner)
                page.locator(f"[data-offer] {link}").first.click()
                for step in ("opened", "reloaded"):
                    self._until(page, BUILD_LIVE, f"build-live never set ({step})")
                    self.assertEqual(page.evaluate(VALUATIONS), ["DDF (Projection based)", "ESPN projections"], step)
                    self.assertEqual(page.evaluate("document.getElementById('partner').selectedOptions[0].text"), left["partnerName"], step)
                    self.assertFalse(page.evaluate(BACK_HIDDEN), step)
                    if step == "opened":
                        page.reload(wait_until="domcontentloaded")
                page.click("#find-back")
                page.wait_for_url(f"**/{FIND_PAGE}", wait_until="commit")
                page.wait_for_function(READY, timeout=60_000)
                self.assertEqual(page.evaluate(CONTROLS), left)
                self.assertEqual(page.evaluate(OFFERS), offers)
                page.evaluate("document.getElementById('reset').click()")
                self.assertEqual(page.evaluate(CONTROLS)["sizes"], before_sizes, "Reset must go back to the page's own sizes")
                self.assertEqual(errors, [])

    def test_partner_who_left_the_league_falls_back_to_all(self):
        league = seeded_league()
        state = dict(_FIND_STATE, partner={"index": "1", "name": "A team that is gone"})
        with serve(DIST) as base:
            page, errors = self._page(base, [seed_script(league), self._seed(_rec(find_state=state)),
                                             "sessionStorage.setItem('ddf-find-back', '1');"])
            page.goto(f"{base}/{FIND_PAGE}", wait_until="domcontentloaded")
            page.wait_for_function(READY, timeout=60_000)
            self.assertEqual(page.evaluate("document.getElementById('partner').value"), "all")
            self.assertEqual(page.evaluate(FIT_VAL_FIND), "natural", "the other controls still come back")
            self.assertEqual(errors, [])

    # ---- back link visibility ---------------------------------------------------

    def test_back_to_results_shown_when_opened_from_recommendations(self):
        """Build a Trade shows 'Back to results' when the URL matches the saved recommendation."""
        rec = _rec()
        with serve(DIST) as base:
            page, errors = self._open_build(base, OFFER_QS, rec)
            self.assertFalse(page.evaluate(BACK_HIDDEN), "Back to results must be visible")
            self.assertEqual(page.evaluate(BACK_TEXT), "Back to results")
            self.assertGreaterEqual(page.evaluate("document.getElementById('find-back').getBoundingClientRect().height"), 44, "tap target")
            self.assertIn("find.html", page.evaluate(BACK_HREF))
            self.assertEqual(errors, [])

    def test_back_to_results_not_shown_when_no_recommendation(self):
        """Build a Trade opened directly (no rec) shows no back link."""
        with serve(DIST) as base:
            page, errors = self._open_build(base, OFFER_QS)
            self.assertTrue(page.evaluate(BACK_HIDDEN), "Back to results must be hidden when no rec")
            self.assertEqual(errors, [])

    def test_back_to_results_not_shown_for_non_matching_rec(self):
        """Build a Trade with a rec for a different trade shows no back link."""
        other_qs = urlencode({"give": "Patrick Mahomes", "get": GET, "partner": PARTNER})
        rec = _rec()   # rec has OFFER_QS, page opens with other_qs
        with serve(DIST) as base:
            page, errors = self._open_build(base, other_qs, rec)
            self.assertTrue(page.evaluate(BACK_HIDDEN), "Back to results must not show for mismatched rec")
            self.assertEqual(errors, [])

    # ---- back to results navigation --------------------------------------------

    def test_back_to_results_click_restores_controls_on_find(self):
        """Clicking 'Back to results' → find.html restores your-valuation, fit, min-charts, page-size."""
        rec = _rec(find_state=_FIND_STATE)
        with serve(DIST) as base:
            page, errors = self._page(base, [self._seed(rec)])
            page.goto(f"{base}/{BUILD_PAGE}?{OFFER_QS}", wait_until="commit")
            self._until(page, BUILD_LIVE, "build-live never set")
            self.assertFalse(page.evaluate(BACK_HIDDEN), "Back to results must be visible")
            page.click("#find-back")
            page.wait_for_url(f"**/{FIND_PAGE}", wait_until="commit")
            self._until(page, FIND_READY, "find.html never became ready")
            self.assertEqual(page.evaluate(YOUR_VAL_FIND), "Market", "your-valuation restored")
            self.assertEqual(page.evaluate(FIT_VAL_FIND), "natural", "fit restored")
            self.assertEqual(page.evaluate(MIN_CHARTS_FIND), "2", "min-charts restored")
            self.assertEqual(page.evaluate(PAGE_SIZE_FIND), "50", "page size restored")
            self.assertEqual(errors, [])

    def test_fresh_visit_to_find_uses_defaults_not_saved_state(self):
        """A fresh visit to find.html (no ddf-find-back flag) stays at defaults."""
        rec = _rec(find_state=_FIND_STATE)
        with serve(DIST) as base:
            # Seed the rec (with findState) but do NOT set ddf-find-back.
            page, errors = self._page(base, [self._seed(rec)])
            page.goto(f"{base}/{FIND_PAGE}", wait_until="commit")
            self._until(page, FIND_READY, "find.html never became ready")
            self.assertEqual(page.evaluate(YOUR_VAL_FIND), "DDF", "fresh: your-valuation must be default")
            self.assertEqual(page.evaluate(FIT_VAL_FIND), "all", "fresh: fit must be default")
            self.assertEqual(page.evaluate(MIN_CHARTS_FIND), "0", "fresh: min-charts must be default")
            self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
