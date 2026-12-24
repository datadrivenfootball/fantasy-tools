"""JEG-2175: the live site serves /settings, not /settings.html, and page-name checks must work on both.

What we guard, on a server that drops .html as the live site does, and on the plain local one:
- Confirming League settings records the settings (ddf:league, and ddf:link source "manual").
- The page you are on is marked aria-current in the main navigation and the More menu.
- Drift: with the .html ending required again, both checks fail on the live-style server.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_ddf_why import _launch
from tests.test_team_engine_parity import seed_script, seeded_league

CURRENT = """() => [...new Set([...document.querySelectorAll('header nav [aria-current="page"]')].map(a =>
  (a.getAttribute('href') || a.closest('.valwrap')?.querySelector('a')?.getAttribute('href') || '').split(/[#?]/)[0]))]"""
RULE = "return f.indexOf('.') < 0 ? f + '.html' : f;"


class CleanUrlPagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        if not (DIST / "settings.html").exists():
            raise _render_env.unavailable("dist/settings.html is not built")
        cls.sync_playwright = staticmethod(sync_playwright)

    def _page(self, browser, base, league):
        page = browser.new_context(viewport={"width": 1280, "height": 900}).new_page()
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(seed_script(league))
        return page

    def _confirmed(self, browser, base) -> list:
        """[has settings, link source] after League settings, "Looks right, continue"."""
        page = self._page(browser, base, None)
        page.goto(f"{base}/settings.html", wait_until="load", timeout=60000)
        page.wait_for_function("() => document.querySelector('#finish-setup') && window.DDF && DDF.engine && DDF.link", timeout=60000)
        page.evaluate("() => DDF.engine.ready.then(() => null)")
        out = page.evaluate("""() => { document.querySelector('#finish-setup').click();
          const j = k => JSON.parse(sessionStorage.getItem(k) || 'null') || {}; return [!!j('ddf:league').settings, j('ddf:link').source || null]; }""")
        page.context.close()
        return out

    def _current(self, browser, base, name) -> list:
        page = self._page(browser, base, seeded_league())
        page.goto(f"{base}/{name}.html", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function("() => document.documentElement.hasAttribute('data-league') && document.querySelector('.morewrap .menu a')", timeout=60000)
        out = page.evaluate(CURRENT)
        page.context.close()
        return out

    def test_both_address_forms(self):
        with self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for clean in (True, False):
                    with serve(DIST, clean_urls=clean) as base:
                        self.assertEqual(self._confirmed(browser, base), [True, "manual"], f"clean={clean}")
                        for name in ("team", "find", "build", "values"):
                            self.assertEqual(self._current(browser, base, name), [f"{name}.html"], f"{name} clean={clean}")
            finally:
                browser.close()

    def test_guard_fails_on_drift(self):
        src = (DIST / "site.js").read_text()
        self.assertIn(RULE, src)
        with serve(DIST, {"site.js": src.replace(RULE, "return f;").encode()}, clean_urls=True) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                self.assertEqual(self._confirmed(browser, base), [False, None], "the old check recording settings here means this server is not like the live site")
                self.assertEqual(self._current(browser, base, "team"), [])
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
