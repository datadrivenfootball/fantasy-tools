"""JEG-2173, JEG-2257: broken or consumed chat links must not switch the nav to league mode; current-page marks
work for waivers and build?mode=any without a league; manual-confirmed settings lose to newer saved settings.

What we guard:
- A broken (errored) #s= link keeps Waivers in the nav (data-league = 'none').
- A used (consumed) link after Start fresh keeps Waivers in the nav.
- Without a league, waivers.html marks itself aria-current in the More menu.
- Without a league, build.html?mode=any marks itself aria-current in the nav.
- JEG-2257: when ddf:league was written by a manual confirm (source 'manual') but localStorage has
  newer saved settings (savedAt > ddf:link.at), the engine uses the newer settings.
- The same with two real tabs on League settings, including a second tab that picks the defaults (PPR), which the
  engine does not save as a record.
- A real chat link's settings (#s= with teams) are never overridden by this rule.
"""
from __future__ import annotations

import json
import time
import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_ddf_why import _launch
from tests.test_team_engine_parity import seed_script, seeded_league

# Returns the href bases of every aria-current link in the main nav.
CURRENT_HREFS = """() => [...new Set([...document.querySelectorAll('header nav [aria-current="page"]')].map(a =>
  (a.getAttribute('href') || a.closest('.valwrap')?.querySelector('a')?.getAttribute('href') || '').split(/[#?]/)[0]))]"""

# Broken (invalid) chat link: a real #s= token but with garbage content so decode fails.
BROKEN_LINK = "#s=ZZZbrokenZZZbrokenZZZbroken"


class MenuNavTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        if not (DIST / "values.html").exists():
            raise _render_env.unavailable("dist/values.html is not built")
        cls.sync_playwright = staticmethod(sync_playwright)

    def _page(self, browser, base, league=None):
        page = browser.new_context(viewport={"width": 1280, "height": 900}).new_page()
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(seed_script(league))
        return page

    def _data_league(self, page):
        page.wait_for_function("() => document.documentElement.hasAttribute('data-league')", timeout=10000)
        return page.evaluate("() => document.documentElement.getAttribute('data-league')")

    # ---- JEG-2173: broken link does not count as a league ----

    def test_broken_link_shows_no_league_nav(self):
        """A cut-short or corrupted #s= chat link must not switch the menus to Trade & Waiver Recommendations."""
        with self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for clean in (True, False):
                    with serve(DIST, clean_urls=clean) as base:
                        page = self._page(browser, base, None)
                        page.goto(f"{base}/values.html{BROKEN_LINK}", wait_until="domcontentloaded", timeout=60000)
                        page.wait_for_function(
                            "() => document.documentElement.hasAttribute('data-league') && window.DDF && DDF.link",
                            timeout=15000)
                        # Wait for the link decode to settle (error or success).
                        page.wait_for_function("() => DDF.link.error() !== null || !DDF.link.hasState()", timeout=15000)
                        page.wait_for_timeout(200)
                        attr = self._data_league(page)
                        self.assertEqual(attr, "none", f"broken link counts as league (clean={clean})")
                        page.context.close()
            finally:
                browser.close()

    # ---- JEG-2173: Start fresh then Back does not count as a league ----

    def test_consumed_link_shows_no_league_nav(self):
        """After Start fresh marks a link consumed, restoring the hash (as Back would) must not switch the nav."""
        with self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for clean in (True, False):
                    with serve(DIST, clean_urls=clean) as base:
                        page = self._page(browser, base, None)
                        # Load with a broken link (error + token in hash).
                        page.goto(f"{base}/values.html{BROKEN_LINK}", wait_until="domcontentloaded", timeout=60000)
                        page.wait_for_function(
                            "() => document.documentElement.hasAttribute('data-league') && window.DDF && DDF.link",
                            timeout=15000)
                        # Wait for the link decode to settle (error for broken link).
                        page.wait_for_function("() => DDF.link.error() !== null || !DDF.link.hasState()", timeout=10000)
                        # Mark the current hash token as consumed (as DDF.link.markConsumed / Start fresh would do),
                        # then restore the hash to simulate pressing Back after Start fresh.
                        page.evaluate("""(hash) => {
                            DDF.link.markConsumed();  // writes to ddf:wipedlink so hasState() returns false
                            history.replaceState(null, '', location.pathname + hash);
                            if(DDF.refreshNav) DDF.refreshNav();
                        }""", BROKEN_LINK)
                        page.wait_for_timeout(200)
                        attr = self._data_league(page)
                        self.assertEqual(attr, "none", f"consumed link counts as league (clean={clean})")
                        page.context.close()
            finally:
                browser.close()

    # ---- JEG-2173: current-page marks without a league ----

    def test_no_league_waivers_is_current(self):
        """Without a league, waivers.html marks itself aria-current in the More menu."""
        with self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for clean in (True, False):
                    with serve(DIST, clean_urls=clean) as base:
                        page = self._page(browser, base, None)
                        page.goto(f"{base}/waivers.html", wait_until="domcontentloaded", timeout=60000)
                        page.wait_for_function(
                            "() => document.documentElement.getAttribute('data-league') === 'none'"
                            " && document.querySelector('.morewrap .menu a')",
                            timeout=15000)
                        current = page.evaluate(CURRENT_HREFS)
                        self.assertIn("waivers.html", current, f"waivers not current without league (clean={clean})")
                        page.context.close()
            finally:
                browser.close()

    def test_no_league_build_any_is_current(self):
        """Without a league, build.html?mode=any marks itself aria-current in the nav."""
        with self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for clean in (True, False):
                    with serve(DIST, clean_urls=clean) as base:
                        page = self._page(browser, base, None)
                        page.goto(f"{base}/build.html?mode=any", wait_until="domcontentloaded", timeout=60000)
                        page.wait_for_function(
                            "() => document.documentElement.getAttribute('data-league') === 'none'",
                            timeout=15000)
                        current = page.evaluate(CURRENT_HREFS)
                        self.assertIn("build.html", current, f"build?mode=any not current without league (clean={clean})")
                        page.context.close()
            finally:
                browser.close()

    # ---- JEG-2257: manual-confirmed settings lose to newer saved settings ----

    def test_newer_saved_settings_win_over_manual_confirm(self):
        """When ddf:league source is 'manual' and localStorage has newer savedAt, the engine uses localStorage."""
        with self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                with serve(DIST, clean_urls=True) as base:
                    for (manual_scoring, saved_scoring) in [("half_ppr", "standard"), ("ppr", "half_ppr")]:
                        page = self._page(browser, base, None)
                        page.goto(f"{base}/values.html", wait_until="domcontentloaded", timeout=60000)
                        page.wait_for_function(
                            "() => window.DDF && DDF.engine && DDF.engine.ready",
                            timeout=30000)
                        # Set sessionStorage with an older manual confirm.
                        t1 = int(time.time() * 1000) - 5000   # 5 seconds ago
                        t2 = int(time.time() * 1000)           # now (newer)
                        slots = [1, 2, 3, 1, 1, 6]
                        page.evaluate("""([ms, ss, t1, t2, slots]) => {
                          sessionStorage.setItem('ddf:league', JSON.stringify({
                            v: 1, settings: {scoring: ms, teams: 12, superflex: false, slots: slots}
                          }));
                          sessionStorage.setItem('ddf:link', JSON.stringify({source: 'manual', at: t1}));
                          localStorage.setItem('ddf.v2.league-settings', JSON.stringify({
                            v: 1, scoring: ss, teams: 12, roster: {QB:1,RB:2,WR:3,TE:1,FLEX:1,BENCH:6,SUPERFLEX:0,K:1,DST:1},
                            savedAt: t2
                          }));
                        }""", [manual_scoring, saved_scoring, t1, t2, slots])
                        page.reload(wait_until="domcontentloaded", timeout=60000)
                        page.wait_for_function(
                            "() => window.DDF && DDF.engine && DDF.engine.ready",
                            timeout=30000)
                        page.evaluate("() => DDF.engine.ready")
                        scoring = page.evaluate("() => DDF.engine.settings().scoring")
                        self.assertEqual(scoring, saved_scoring,
                                         f"manual {manual_scoring} should yield to newer {saved_scoring}")
                        page.context.close()
            finally:
                browser.close()

    def _confirm_scoring(self, page, base, label):
        """Pick a scoring on League settings and press "Looks right, continue", as a reader does."""
        self._engine_page(page, f"{base}/settings.html")
        page.wait_for_function("() => { const e = document.getElementById('editor'); return e && !e.inert; }", timeout=15000)
        page.evaluate("""v => { const s = document.getElementById('scoring'); s.value = v;
          s.dispatchEvent(new Event('input', {bubbles: true})); s.dispatchEvent(new Event('change', {bubbles: true})); }""", label)
        page.wait_for_timeout(300)
        page.evaluate("() => document.getElementById('finish-setup').click()")
        page.wait_for_function("() => (JSON.parse(sessionStorage.getItem('ddf:link') || '{}')).source === 'manual'", timeout=10000)
        page.wait_for_timeout(300)

    def _engine_page(self, page, url):
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function("() => window.DDF && DDF.engine && DDF.engine.ready", timeout=30000)
        page.evaluate("() => DDF.engine.ready.then(() => 1)")

    def test_two_tabs_use_the_newest_confirmed_settings(self):
        """Confirm in tab A, then in tab B: after a reload both tabs price with tab B's settings."""
        with self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                with serve(DIST, clean_urls=True) as base:
                    for first, second, want in (("Half PPR", "Standard", "standard"), ("Standard", "PPR", "ppr")):
                        context = browser.new_context(viewport={"width": 1280, "height": 900})
                        context.route(lambda u: not u.startswith(base), lambda r: r.abort())
                        tab_a, tab_b = context.new_page(), context.new_page()
                        self._confirm_scoring(tab_a, base, first)
                        self._confirm_scoring(tab_b, base, second)
                        for name, tab in (("A", tab_a), ("B", tab_b)):
                            self._engine_page(tab, f"{base}/values.html")
                            self.assertEqual(tab.evaluate("() => DDF.engine.settings().scoring"), want,
                                             f"tab {name} after A={first}, B={second}")
                        context.close()
            finally:
                browser.close()

    def test_real_chat_link_settings_not_overridden(self):
        """A real chat link (source not 'manual') always keeps its own settings regardless of localStorage age."""
        with self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                with serve(DIST, clean_urls=True) as base:
                    page = self._page(browser, base, None)
                    page.goto(f"{base}/values.html", wait_until="domcontentloaded", timeout=60000)
                    page.wait_for_function(
                        "() => window.DDF && DDF.engine && DDF.engine.ready",
                        timeout=30000)
                    t1 = int(time.time() * 1000) - 5000
                    t2 = int(time.time() * 1000)
                    slots = [1, 2, 3, 1, 1, 6]
                    page.evaluate("""([t1, t2, slots]) => {
                      sessionStorage.setItem('ddf:league', JSON.stringify({
                        v: 1, settings: {scoring: 'ppr', teams: 12, superflex: false, slots: slots}
                      }));
                      // source is 'chat' (not 'manual') — real link, must not be overridden
                      sessionStorage.setItem('ddf:link', JSON.stringify({source: 'chat', at: t1}));
                      localStorage.setItem('ddf.v2.league-settings', JSON.stringify({
                        v: 1, scoring: 'standard', teams: 12,
                        roster: {QB:1,RB:2,WR:3,TE:1,FLEX:1,BENCH:6,SUPERFLEX:0,K:1,DST:1},
                        savedAt: t2
                      }));
                    }""", [t1, t2, slots])
                    page.reload(wait_until="domcontentloaded", timeout=60000)
                    page.wait_for_function(
                        "() => window.DDF && DDF.engine && DDF.engine.ready",
                        timeout=30000)
                    page.evaluate("() => DDF.engine.ready")
                    scoring = page.evaluate("() => DDF.engine.settings().scoring")
                    self.assertEqual(scoring, "ppr", "real chat link scoring should not be overridden by localStorage")
                    page.context.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
