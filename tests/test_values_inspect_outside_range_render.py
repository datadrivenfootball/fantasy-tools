"""JEG-1807: Inspect on a riser or faller ranked outside the chart's range widens the chart to All and opens his card.

Before the fix the button scrolled to a chart that did not show the player (top 25 by default) and opened nothing.
Chromium via Playwright; skipped with a notice where it is missing, an error where RENDER_TESTS_REQUIRED=1.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import serve

LIVE = "() => document.body.classList.contains('values-live') && !!window.DDF && !!DDF.engine.player('2227')"


def setUpModule():
    _render_env.ensure_built()


class InspectOutsideRangeTest(unittest.TestCase):
    def test_inspect_widens_to_all_and_opens_the_card(self):
        try:
            from playwright.sync_api import Error as PlaywrightError, sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        with serve() as base, sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
            except PlaywrightError as exc:
                raise _render_env.unavailable(f"Chromium not available: {exc}") from exc
            try:
                ctx = browser.new_context(viewport={"width": 1440, "height": 900})
                ctx.route(lambda u: not u.startswith("http://127.0.0.1"), lambda r: r.abort())
                page = ctx.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(f"{base}/values.html", wait_until="domcontentloaded", timeout=90000)
                page.wait_for_function(LIVE, timeout=60000)
                # A player ranked 40th: read from the All list, then go back to the default 25.
                page.click('.segmented [data-count="All"]')
                deep = page.evaluate("() => { const r = document.querySelectorAll('#rows tr[data-i]'); return r.length > 40 ? r[39].querySelector('td').firstChild.textContent.trim() : null }")
                self.assertTrue(deep, "the All list has more than 40 players")
                page.click('.segmented [data-count="25"]')
                self.assertEqual("25", page.input_value("#player-count"))
                page.evaluate("""n => { const li = document.createElement('li'); const b = document.createElement('button');
                    b.type = 'button'; b.dataset.n = n; b.textContent = 'Inspect'; b.id = 'probe'; li.appendChild(b);
                    document.getElementById('fallers').appendChild(li) }""", deep)
                page.click("#probe")
                page.wait_for_function("() => !document.getElementById('values-card').hidden", timeout=5000)
                self.assertEqual("All", page.input_value("#player-count"))
                self.assertIn(deep, page.inner_text("#values-card"))
                self.assertEqual([], errors)
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
