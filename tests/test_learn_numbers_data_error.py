"""JEG-1774: Learn > Numbers shows its error when one of the engine's data files fails to load.

Before the fix a blocked assets/comparison-sources-data.json left the engine unready, ddf-engine.js gave up only
after 60 seconds, and the pie sat empty with no message. The error box (#nx-error) must show within seconds.

Four cases:
1. Blocked on direct navigation to #numbers: the error box appears well inside 20 s.
2. Blocked while Writing tab is loaded first (prefetch path / JEG-1762 boot()): the error box appears when the
   user clicks Numbers, within 20 s of clicking the tab.
3. Successful load: data file loads normally; no error box shown.
4. Slow load (5 s delay): data file is delayed but eventually succeeds; no error box shown.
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
        """Direct navigation to #numbers with the data file blocked: error within 20 s."""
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

    def test_prefetch_failure_shows_error_on_numbers_tab(self):
        """Data file blocked during prefetch (Writing tab first / JEG-1762 boot path):
        error box appears within 20 s of clicking Numbers, not 60 s."""
        with serve() as base, self.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chromium_executable(p), args=_render_env.HERMETIC_ARGS)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.route("**/assets/comparison-sources-data.json*", lambda route: route.abort())
            # Land on Writing tab so the idle-callback prefetch (JEG-1762) starts and fails.
            page.goto(base + "/learn.html")
            # Wait until product-data has exhausted all fetch attempts (failed=true in loadStatus).
            page.wait_for_function(
                """() => {
                    var pd = window.TradeValueProductData;
                    if (!pd) return false;
                    var st = pd.getLoadStatus();
                    return !!(st && st.assets && st.assets.detail && st.assets.detail.failed);
                }""",
                timeout=20000,
            )
            # Now click the Numbers tab: detailFailed is already rejected so error shows immediately.
            page.click("#tab-numbers")
            page.wait_for_function(
                "() => { var e = document.getElementById('nx-error'); return !!e && !e.hidden; }",
                timeout=10000,
            )
            text = page.inner_text("#nx-error")
            loading_hidden = page.evaluate("() => document.getElementById('nx-loading').hidden")
            browser.close()
        self.assertIn("could not be loaded", text)
        self.assertTrue(loading_hidden, "the loading note should not stay up beside the error")

    def test_successful_load_does_not_show_error(self):
        """Normal load with no network error: no error box shown after Numbers tab renders."""
        with serve() as base, self.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chromium_executable(p), args=_render_env.HERMETIC_ARGS)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto(base + "/learn.html#numbers")
            # Wait for the loading indicator to disappear (engine loaded or errored out).
            page.wait_for_function(
                "() => document.getElementById('nx-loading') && document.getElementById('nx-loading').hidden",
                timeout=90000,
            )
            error_visible = page.evaluate(
                "() => { var e = document.getElementById('nx-error'); return !!e && !e.hidden; }"
            )
            browser.close()
        self.assertFalse(error_visible, "a successful load must not show the error box")

    def test_slow_data_file_does_not_show_error(self):
        """Data file loads after a 5-second delay: the error box must not appear once the page renders."""
        import time as _time

        with serve() as base, self.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chromium_executable(p), args=_render_env.HERMETIC_ARGS)
            page = browser.new_page(viewport={"width": 1280, "height": 900})

            def delay_response(route):
                # Fetch the real file from the test server then hold it for 5 s.
                response = route.fetch()
                _time.sleep(5)
                route.fulfill(response=response)

            page.route("**/assets/comparison-sources-data.json*", delay_response)
            page.goto(base + "/learn.html#numbers")
            # Wait for the loading indicator to disappear (engine fully loaded).
            page.wait_for_function(
                "() => document.getElementById('nx-loading') && document.getElementById('nx-loading').hidden",
                timeout=90000,
            )
            error_visible = page.evaluate(
                "() => { var e = document.getElementById('nx-error'); return !!e && !e.hidden; }"
            )
            browser.close()
        self.assertFalse(error_visible, "a slow but successful load must not show the error box")


if __name__ == "__main__":
    unittest.main()
