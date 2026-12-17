"""JEG-1774: Learn > Numbers shows its error when one of the engine's data files fails to load.

Before the fix a blocked assets/comparison-sources-data.json left the engine unready, ddf-engine.js gave up only
after 60 seconds, and the pie sat empty with no message. The error box (#nx-error) must show within seconds.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import serve, chromium_executable


def setUpModule():
    _render_env.ensure_built()


class NumbersDataFileError(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            if _render_env.required():
                raise
            raise unittest.SkipTest("playwright not installed")
        cls.sync_playwright = staticmethod(sync_playwright)

    def test_blocked_data_file_shows_the_error(self):
        with serve() as base, self.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chromium_executable(p), args=_render_env.HERMETIC_ARGS)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.route("**/assets/comparison-sources-data.json*", lambda route: route.abort())
            page.goto(base + "/learn.html#numbers")
            # Well inside ddf-engine.js's 60 s give-up, so only the data-file path can satisfy this.
            page.wait_for_function("() => { const e = document.getElementById('nx-error'); return !!e && !e.hidden; }", timeout=20000)
            text = page.inner_text("#nx-error")
            loading_hidden = page.evaluate("() => document.getElementById('nx-loading').hidden")
            browser.close()
        self.assertIn("could not be loaded", text)
        self.assertTrue(loading_hidden, "the loading note should not stay up beside the error")


if __name__ == "__main__":
    unittest.main()
