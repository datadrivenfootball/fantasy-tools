"""JEG-1765: Waivers and Trade & Waiver Recommendations, one at a time.

Jeremy, 2026-11-30: "waivers can show if no league has been set up, but once a league is set up, get rid of waivers as an
independent option. Without a league set up, trade & waiver recommendations doesn't populate anything beyond what waivers
does, and it can be hidden. So only one of those two screens should show at a time".

What we guard (values.html, desktop): with no league, the More menu offers Waivers, and no header, menu or footer link to
find.html shows. With a pasted league, it is the other way round. Drift: putting Waivers back in the league menu is caught.
JEG-1869: Pick trading partners links to waiver pickups on find.html with a league, and to Waivers without one. That link lands on
the pickups section even when waiver pickups were switched off earlier in the visit.
Settings confirmed with no rosters are not a league here: Waivers stays (review of #1625, 2026-12-24). At 390 and 1280 wide.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_ddf_why import _launch
from tests.test_team_engine_parity import seed_script, seeded_league

LINKS = r"""() => {
  const shown = href => [...document.querySelectorAll(`header a[href="${href}"], footer a[href="${href}"], .menu a[href="${href}"]`)]
    .filter(a => a.getClientRects().length > 0 && getComputedStyle(a).visibility !== 'hidden').length;   // rendered, not just the attribute
  return {league: document.documentElement.getAttribute('data-league'), waivers: shown('waivers.html'), find: shown('find.html'),
    menuWaivers: [...document.querySelectorAll('.morewrap .menu a[href="waivers.html"]')].filter(a => !a.hidden && a.style.display !== 'none').length,
    footer: [...document.querySelectorAll('footer a[href="waivers.html"], footer a[href="find.html"]')].filter(a => a.getClientRects().length > 0).map(a => a.getAttribute('href'))};
}"""


def link_errors(page, loaded: bool, nav: str | None = None) -> list[str]:
    r = page.evaluate(LINKS)
    errors = []
    if r["league"] != (nav or ("loaded" if loaded else "none")):
        errors.append(f"league state: {r['league']}")
    if r["footer"] != (["find.html"] if loaded else ["waivers.html"]):
        errors.append(f"footer links shown: {r['footer']}")
    if loaded and (r["waivers"] or r["menuWaivers"] or not r["find"]):
        errors.append(f"with a league, Waivers must not show and Recommendations must: {r}")
    if not loaded and (not r["menuWaivers"] or r["find"]):
        errors.append(f"without a league, the menu offers Waivers and no Recommendations link shows: {r}")
    return errors


class WaiversOneScreenTest(unittest.TestCase):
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

    def _page(self, browser, base, league, path="values.html", width=1280):
        page = browser.new_page(viewport={"width": width, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(seed_script(league))
        page.goto(f"{base}/{path}", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function("() => document.documentElement.hasAttribute('data-league') && document.querySelector('.morewrap .menu a')", timeout=60000)
        return page, errors

    def test_one_of_the_two_at_a_time(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for width in (390, 1280):
                    for loaded, path in ((False, "values.html"), (True, "values.html"), (True, "team.html"), (True, "find.html")):
                        page, errors = self._page(browser, base, seeded_league() if loaded else None, path, width)
                        found = link_errors(page, loaded)
                        self.assertEqual(found, [], f"{path} {width}: " + "\n".join(found))
                        self.assertEqual(errors, [])
                        page.close()
            finally:
                browser.close()

    def _settings_only(self, browser, base):
        """The reader's own steps: no league, League settings, "Looks right, continue", then other pages."""
        page, errors = self._page(browser, base, None)
        page.goto(f"{base}/settings.html", wait_until="load", timeout=60000)
        # The button is locked until the league settings have loaded (JEG-2194); a click before that is ignored.
        page.wait_for_function("() => document.querySelector('#finish-setup') && window.DDF && DDF.link && !document.querySelector('#finish-setup').hasAttribute('aria-disabled')", timeout=60000)
        page.evaluate("() => document.querySelector('#finish-setup').click()")
        page.wait_for_function("() => (JSON.parse(sessionStorage.getItem('ddf:league') || '{}')).settings", timeout=60000)
        return page, errors

    def test_settings_without_rosters_keep_waivers(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._settings_only(browser, base)
                for path in ("values.html", "find.html", "waivers.html"):   # without and with ddf-league.js on the page
                    page.goto(f"{base}/{path}", wait_until="load", timeout=60000)
                    page.wait_for_function("() => document.querySelector('.morewrap .menu a')", timeout=60000)
                    if path != "values.html":
                        page.evaluate("() => DDF.league.ready.then(() => null)")
                    found = link_errors(page, False, page.evaluate("() => document.documentElement.getAttribute('data-league')"))
                    self.assertEqual(found, [], path + ": " + "\n".join(found))
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_pickups_offer_the_entry_box(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, seeded_league(), "find.html", 390)
                page.wait_for_function("() => !document.querySelector('#pickup-edit').hidden", timeout=120000)
                self.assertEqual(page.text_content("#pickup-edit"), "Enter your available players")
                page.click("#pickup-edit")
                page.wait_for_function("() => /waivers(\\.html)?#entry$/.test(location.href) && document.querySelector('#entry').open", timeout=60000)
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_other_links_reach_the_pickups(self):
        for name in ("team.html", "build-trade.js"):
            text = (DIST / name).read_text()
            self.assertIn('<a href="find.html#sec-waivers">See waiver pickups</a>', text, name)

    def test_partners_link_follows_the_league(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for league, want in ((None, ["waivers.html", "Review available players"]), (seeded_league(), ["find.html#sec-waivers", "See waiver pickups"])):
                    page, errors = self._page(browser, base, league, "partners.html")
                    page.wait_for_function("() => document.querySelector(DDF.league.current() ? '.pt-row' : '#no-league:not([hidden])')", timeout=60000)
                    self.assertEqual(page.evaluate("() => { const a = document.querySelector('#waivers-link'); return [a.getAttribute('href'), a.textContent]; }"), want)
                    self.assertEqual(errors, [])
                    page.close()
            finally:
                browser.close()

    def test_pickups_link_shows_the_section_when_switched_off(self):
        ready = "() => window.DDF && DDF.findPage && DDF.findPage.state.pickups && !document.querySelector('#sec-natural').hidden"
        state = """() => { const s = document.querySelector('#sec-waivers'), t = s.getBoundingClientRect().top;
          return {rendered: s.getClientRects().length > 0, checked: document.querySelector('#see-waivers').checked, inView: t >= -5 && t < innerHeight}; }"""
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for path, shown in (("find.html#sec-waivers", True), ("find.html", False)):   # a plain visit keeps the switch off
                    page = browser.new_page(viewport={"width": 390, "height": 900})
                    page.route(lambda u: not u.startswith(base), lambda r: r.abort())
                    page.add_init_script(seed_script(seeded_league()))
                    page.add_init_script("sessionStorage.setItem('ddf:waivers', '0')")
                    page.goto(f"{base}/{path}", wait_until="domcontentloaded", timeout=60000)
                    page.wait_for_function(ready, timeout=120000)
                    if shown:
                        page.wait_for_function(f"() => ({state})().inView", timeout=15000)
                    s = page.evaluate(state)
                    self.assertEqual([s["rendered"], s["checked"]], [shown, shown], path)
                    if shown:   # switched off by hand here: a reload keeps it off
                        page.uncheck("#see-waivers")
                        page.reload(wait_until="domcontentloaded")
                        page.wait_for_function(ready, timeout=120000)
                        self.assertFalse(page.evaluate(state)["checked"], "a reload undid the reader's own choice")
                    page.close()
            finally:
                browser.close()

    def test_guard_fails_on_drift(self):
        src = (DIST / "site.js").read_text()
        hook = "a.hidden = teams; a.style.display = teams ? 'none' : ''; });"
        self.assertIn(hook, src)
        bad = src.replace(hook, "a.hidden = teams; });")   # the attribute alone: the footer link still shows
        with serve(DIST, {"site.js": bad.encode()}) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, _ = self._page(browser, base, seeded_league())
                self.assertTrue(link_errors(page, True), "a Waivers link showing with a league was not caught")
            finally:
                browser.close()
        rule = "var teams = leagueHasTeams();"
        self.assertIn(rule, src)
        with serve(DIST, {"site.js": src.replace(rule, "var teams = loaded;").encode()}) as base, self.sync_playwright() as pw:   # settings alone count
            browser = _launch(pw)
            try:
                page, _ = self._settings_only(browser, base)
                page.goto(f"{base}/values.html", wait_until="load", timeout=60000)
                self.assertTrue(link_errors(page, False, "loaded"), "settings with no rosters hiding Waivers was not caught")
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
