"""JEG-1814: a player off the active roster with a DDF Value of 0.0 gets his status named on the Find a player card,
and the card says why players valued about the same aren't listed.

Chromium via Playwright; skipped with a notice where it is missing, an error where RENDER_TESTS_REQUIRED=1.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import serve

LIVE = "() => document.body.classList.contains('values-live') && !!(window.DDFValues && DDFValues.find && DDFValues.D.length)"
ZERO_OFF_ROSTER = ("() => { const p = DDFValues.D.find(p => p.rs && p.rs !== 'Free agent' && typeof p.ddf === 'number'"
                   " && Math.round(p.ddf * 10) === 0); return p ? {key: p.key, rs: p.rs} : null }")


def setUpModule():
    _render_env.ensure_built()


class ZeroValueCardTest(unittest.TestCase):
    def test_zero_value_card_names_status_and_lists_no_comparables(self):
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
                found = page.evaluate(ZERO_OFF_ROSTER)
                if not found:
                    self.skipTest("no player off the active roster at 0.0 in this data")
                page.evaluate("k => DDFValues.find.pick(k)", found["key"])
                page.wait_for_selector("#vfind-zero", timeout=5000)
                self.assertEqual(0, page.locator(".vfind-rows").count())
                self.assertIn(found["rs"], page.inner_text(".vfind-rs"))
                self.assertEqual([], errors)
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
