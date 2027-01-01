"""JEG-1764: "Skip to trades" in the setup sticky bar, and Pick players / Pick trading partners marked optional.

Jeremy, 2026-11-30: "when setting up a league, in the sticky bar at the bottom, make a button to skip picking players and
trading partners, and position those as optional paths along the menu. Many may want to just get to the trades and default
to including all options."

What we guard, on the built pages (dist/, the seeded 12-team league):
- Skip to trades (href find.html) is in the sticky bar on team.html and explore.html. partners.html has none: its Next
  already goes to Trade & Waiver Recommendations. find.html and build.html have none.
- The step rows on explore, partners, find and build mark Pick players and Pick trading partners Optional.
- Skip follows Next's gate: when Next is disabled, Skip is disabled and does not navigate.
- Phone, 375 wide: the bar stays two rows (no taller than the same bar without Skip), Skip is a 44x44 tap target,
  and Next stays on one line.
- The real flow: skip a partner on partners.html, hold a player on explore.html, press Skip to trades, and find.html lists
  offers with neither that player given nor that team as partner (both chosen from find.html's own offers first, so the
  check can fail). With no picks, Skip lands on offers from every team.
- In phone landscape (640 to 700 wide) Skip does not make the bar taller either.
- The Optional marks are small readable badges: contrast at least 4.5 and under 24px tall, in a 44px step strip.
- No sideways scroll at 390 and 1280.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_ddf_why import _launch
from tests.test_team_engine_parity import seed_script, seeded_league

LEAGUE_READY = "() => window.DDF && DDF.league && DDF.league.current && DDF.league.current() !== null"
OFFERS_READY = ("() => window.DDF && DDF.league && DDF.league.current && DDF.league.current() !== null"
                " && document.querySelectorAll('[data-offer]').length > 0")
OFFERS = "() => [...document.querySelectorAll('[data-offer]')].map(o => [o.dataset.give, o.dataset.partner])"
OVERFLOW = "() => document.documentElement.scrollWidth > innerWidth + 1"
BAR = """() => { const b = document.querySelector('.ddf-actionbar'), r = e => e ? e.getBoundingClientRect() : null;
  const s = r(b.querySelector('.ddf-actionbar__skip')), n = r(b.querySelector('.ddf-actionbar__next'));
  const out = {bar: r(b).height, skip: s && [s.width, s.height], next: n && n.height};
  const k = b.querySelector('.ddf-actionbar__skip'); const after = k.nextSibling; k.remove(); out.plain = r(b).height; after.before(k); return out; }"""

MARKS = """() => { const lum = c => { const v = c.match(/[0-9.]+/g).slice(0, 3).map(x => { x /= 255; return x <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4; });
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
  return [...document.querySelectorAll('.ws-opt')].filter(e => e.getClientRects().length).map(e => { const c = getComputedStyle(e), a = lum(c.color), b = lum(c.backgroundColor);
    return [(Math.max(a, b) + .05) / (Math.min(a, b) + .05), e.getBoundingClientRect().height, e.closest('.ws-steps').getBoundingClientRect().height]; }); }"""

class SkipToTradesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        for page in ("team.html", "explore.html", "partners.html", "find.html", "build.html"):
            if not (DIST / page).exists():
                raise _render_env.unavailable(f"dist/{page} is not built")
        cls.sync_playwright = staticmethod(sync_playwright)

    def _page(self, browser, base, url, width=1280, height=900, league=True):
        page = browser.new_page(viewport={"width": width, "height": height})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(seed_script(seeded_league() if league else None))
        page.goto(f"{base}/{url}", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function(LEAGUE_READY, timeout=120000)
        return page, errors

    def test_skip_where_and_optional_marks(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for url, has_skip in (("team.html", True), ("explore.html", True), ("partners.html", False), ("find.html", False), ("build.html", False)):
                    page, errors = self._page(browser, base, url)
                    page.wait_for_timeout(500)
                    skip = page.query_selector(".ddf-actionbar__skip")
                    if has_skip:
                        self.assertIsNotNone(skip, f"{url}: no Skip to trades")
                        self.assertEqual(skip.get_attribute("href"), "find.html", url)
                        self.assertEqual(" ".join(skip.text_content().split()), "Skip to trades", url)
                        # as drawn: the words "Skip" and "to trades" stand apart (a flex button drops a leading space)
                        apart = page.evaluate("""() => { const s = document.querySelector('.ddf-actionbar__skip'), r = document.createRange();
                          r.selectNodeContents(s.firstChild); const a = r.getBoundingClientRect(), b = s.querySelector('.ddf-actionbar__skip-more').getBoundingClientRect();
                          return b.left - a.right; }""")
                        self.assertGreater(apart, 2, f"{url}: the Skip label runs together: {apart}px")
                    else:
                        self.assertIsNone(skip, f"{url}: Skip to trades should not be here")
                    if url != "team.html":
                        opt = page.eval_on_selector_all(".ws-opt", "els => els.filter(e => e.getClientRects().length).map(e => e.parentElement.textContent)")
                        self.assertGreaterEqual(len(opt), 2, f"{url}: Pick players and Pick trading partners should both read Optional: {opt}")
                        self.assertTrue(any("Pick players" in t for t in opt) and any("trading partners" in t for t in opt), f"{url}: {opt}")
                    self.assertEqual(errors, [], url)
                    page.close()
            finally:
                browser.close()

    def test_skip_follows_the_next_gate(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "explore.html")
                page.wait_for_selector(".ddf-actionbar__skip", timeout=10000)
                page.evaluate("() => DDF.actionBar.setDisabled(true, 'Pick at least one player to continue')")
                skip = page.query_selector(".ddf-actionbar__skip")
                self.assertEqual(skip.get_attribute("aria-disabled"), "true")
                self.assertIsNone(skip.get_attribute("href"), "a disabled Skip must not link anywhere")
                before = page.url
                page.dispatch_event(".ddf-actionbar__skip", "click")
                page.wait_for_timeout(500)
                self.assertEqual(page.url, before, "a disabled Skip navigated")
                page.evaluate("() => DDF.actionBar.setDisabled(false)")
                self.assertEqual(page.query_selector(".ddf-actionbar__skip").get_attribute("href"), "find.html")
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_phone_bar_two_rows_and_tap_target(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for url in ("team.html", "explore.html"):
                    page, errors = self._page(browser, base, url, width=375, height=812)
                    page.wait_for_selector(".ddf-actionbar.is-ready, .ddf-actionbar", timeout=10000)
                    page.wait_for_timeout(1500)
                    m = page.evaluate(BAR)
                    # against the same bar without Skip, in the same font: a wide fallback font wraps the summary with or without it
                    self.assertLessEqual(m["bar"], m["plain"] + 1, f"{url}: Skip makes the bar taller: {m}")
                    self.assertGreaterEqual(min(m["skip"]), 44, f"{url}: Skip is under the 44px tap target: {m}")
                    self.assertLessEqual(m["next"], 46, f"{url}: Next wraps beside Skip: {m}")
                    self.assertFalse(page.evaluate(OVERFLOW), url)
                    self.assertEqual(errors, [], url)
                    page.close()
            finally:
                browser.close()

    def test_landscape_bar_is_not_taller(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "explore.html", width=640, height=360)
                page.wait_for_selector(".ddf-actionbar__skip", timeout=10000)
                page.wait_for_timeout(1500)
                for width in (640, 667, 700):
                    page.set_viewport_size({"width": width, "height": 360})
                    m = page.evaluate(BAR)
                    self.assertLessEqual(m["bar"], m["plain"] + 1, f"{width}: Skip makes the bar taller: {m}")
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_optional_marks_are_readable(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for width in (375, 1280):
                    for url in ("explore.html", "partners.html", "find.html", "build.html"):
                        page, _ = self._page(browser, base, url, width=width)
                        page.wait_for_selector(".ws-opt", state="attached", timeout=10000)
                        marks = page.evaluate(MARKS)
                        self.assertGreaterEqual(len(marks), 2, url)
                        for contrast, height, strip in marks:
                            self.assertGreaterEqual(contrast, 4.5, f"{url} {width}: {marks}")
                            self.assertLess(height, 24, f"{url} {width}: {marks}")
                            self.assertLessEqual(strip, 45, f"{url} {width}: {marks}")
                        page.close()
            finally:
                browser.close()

    def test_no_sideways_scroll(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for width in (390, 1280):
                    for url in ("team.html", "explore.html", "partners.html"):
                        page, _ = self._page(browser, base, url, width=width)
                        page.wait_for_timeout(500)
                        self.assertFalse(page.evaluate(OVERFLOW), f"{url} scrolls sideways at {width}")
                        page.close()
            finally:
                browser.close()

    def test_real_flow_hold_skip_partner_then_skip_to_trades(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                # 1. With no picks, find.html lists offers; choose a player I give and a partner from them, so the
                #    checks after the skip can fail.
                page, errors = self._page(browser, base, "find.html")
                page.wait_for_function(OFFERS_READY, timeout=180000)
                before = page.evaluate(OFFERS)
                gives = [k for g, _ in before for k in g.split(",") if k]
                partners = [p for _, p in before]
                self.assertTrue(gives and len(set(partners)) >= 2, f"the seeded league lists too few offers: {before[:5]}")
                hold_key = max(set(gives), key=gives.count)
                skip_team = max(set(partners), key=partners.count)

                # 2. Skip that team on partners.html (its switch, clicked).
                page.goto(f"{base}/partners.html", wait_until="domcontentloaded", timeout=60000)
                page.wait_for_function(LEAGUE_READY, timeout=120000)
                sw = page.locator(f'.sw[role=switch][aria-label="Include {skip_team} in the search"]')
                sw.click()
                self.assertIn(skip_team, page.evaluate("() => DDF.league.skipped()"))

                # 3. Hold that player on explore.html (his switch, clicked), then press Skip to trades.
                page.goto(f"{base}/explore.html", wait_until="domcontentloaded", timeout=60000)
                page.wait_for_function(LEAGUE_READY, timeout=120000)
                page.wait_for_selector(f'#roster-rows tr[data-key="{hold_key}"] .sw input', state="attached", timeout=30000)
                page.locator(f'#roster-rows tr[data-key="{hold_key}"] .sw input').click(force=True)
                self.assertIn(hold_key, [str(k) for k in page.evaluate("() => DDF.league.held()")])
                with page.expect_navigation(timeout=30000):
                    page.click(".ddf-actionbar__skip")
                self.assertTrue(page.url.endswith("/find.html"), page.url)

                # 4. find.html, as shown: offers, none giving the held player, none with the skipped team.
                page.wait_for_function(OFFERS_READY, timeout=180000)
                after = page.evaluate(OFFERS)
                self.assertTrue(after, "no offers after the skip")
                self.assertEqual([o for o in after if hold_key in o[0].split(",")], [], f"the held player is still given: {hold_key}")
                self.assertEqual([o for o in after if o[1] == skip_team], [], f"the skipped team is still a partner: {skip_team}")
                self.assertEqual(errors, [])
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
