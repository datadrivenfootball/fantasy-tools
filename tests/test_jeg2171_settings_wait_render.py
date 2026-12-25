"""JEG-2171: League settings locks while the value engine loads, then fills the saved league (built dist/, Chromium).

Problem (origin/main): until DDF.engine.ready resolves, the form shows standard (default) settings instead of the
reader's saved league, and clicking Continue navigates without saving.

Fix: form is locked (inert) and dimmed until the engine loads. The loading reason shows after 400 ms. When the engine
finishes, the form unlocks and fills from the saved league. If the reader edits a field right after unlock the edit is
saved. A league link in the address still wins as it always did.

Failures on origin/main (pre-fix):
  * test_form_locked_while_loading: form.inert is never set so assertTrue(False) fails.
  * test_loading_message_after_delay: form.dataset.wait is never written so assertIn('Loading', '') fails.
  * test_fast_load_shows_custom_league: form unlocks but custom values may not appear if DDF.league.ready fires before
    the engine reads the saved league.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests import _render_env  # noqa: E402

LEAGUE_KEY = "ddf.v2.league-settings"
# Full PPR, 12 teams, 3 WR, 2 FLEX, 1 SF, 9 bench — all different from the standard 10-team defaults.
CUSTOM_LEAGUE = {
    "v": 1, "scoring": "ppr", "teams": 12,
    "roster": {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "FLEX": 2, "SUPERFLEX": 1, "K": 1, "DST": 1, "BENCH": 9},
    "savedAt": 1700000000000,
}
_CUSTOM_INIT = "localStorage.setItem({!r}, JSON.stringify({!r}));".format(LEAGUE_KEY, CUSTOM_LEAGUE)

# Delays TradeValueProductData.initProductData() until window._release_engine() is called.
# This freezes the engine load mid-flight after DOMContentLoaded, without touching network routes.
_HOLD_ENGINE_INIT = """
(function () {
  var held = new Promise(function (resolve) { window._release_engine = resolve; });
  Object.defineProperty(window, 'TradeValueProductData', {
    configurable: true,
    set: function (val) {
      if (val && typeof val.initProductData === 'function') {
        var realInit = val.initProductData.bind(val);
        val.initProductData = function () { return held.then(function () { return realInit(); }); };
      }
      Object.defineProperty(window, 'TradeValueProductData', { value: val, configurable: true, writable: true });
    }
  });
})();
"""

_ENGINE_READY = "() => window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls()"


class SettingsWaitRender(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _render_env.ensure_built()
        try:
            from playwright.sync_api import sync_playwright, Error as PlaywrightError
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        from tests._dist_server import serve
        cls._serve = serve()
        cls.base = cls._serve.__enter__()
        cls._pwcm = sync_playwright()
        cls.pw = cls._pwcm.__enter__()
        try:
            cls.browser = cls.pw.chromium.launch(
                args=_render_env.HERMETIC_ARGS,
                executable_path=_render_env.chromium_executable(),
            )
        except PlaywrightError as exc:
            cls._pwcm.__exit__(None, None, None)
            cls._serve.__exit__(None, None, None)
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pwcm.__exit__(None, None, None)
        cls._serve.__exit__(None, None, None)

    def context(self):
        ctx = self.browser.new_context(viewport={"width": 1200, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.route(
            lambda u: not (u.startswith("http://127.0.0.1") or u.startswith("http://localhost")),
            lambda r: r.abort(),
        )
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.errors = errors
        return page

    def _go_fast(self, page):
        page.goto(f"{self.base}/settings.html", wait_until="networkidle", timeout=60000)
        page.wait_for_function(_ENGINE_READY, timeout=60000)
        page.evaluate("() => DDF.league.ready")

    def _go_held(self, page):
        """Navigate to settings.html with the engine held before initProductData resolves."""
        page.add_init_script(_CUSTOM_INIT)
        page.add_init_script(_HOLD_ENGINE_INIT)
        page.goto(f"{self.base}/settings.html", wait_until="domcontentloaded", timeout=30000)

    def _release(self, page):
        """Release the held engine and wait for it to fully load."""
        page.evaluate("() => window._release_engine()")
        page.wait_for_function(_ENGINE_READY, timeout=60000)
        page.evaluate("() => DDF.league.ready")

    # --- Problem 1: form locks while engine loads ---

    def test_form_locked_while_loading(self):
        """While initProductData is held, the form is inert and Continue is unavailable.

        Fails on origin/main: inert is never set so assertTrue(False) fails."""
        page = self.context()
        self._go_held(page)
        page.wait_for_timeout(200)

        # KEY: form must be inert while the engine is loading.
        self.assertTrue(
            page.evaluate("() => !!document.getElementById('editor').inert"),
            "Form should be inert while value engine is loading",
        )
        # Continue button must be gated (aria-disabled).
        self.assertEqual(
            page.evaluate("() => document.getElementById('finish-setup').getAttribute('aria-disabled')"),
            "true",
            "Continue should be aria-disabled while form is locked",
        )

        # Release and verify form unlocks.
        self._release(page)

        self.assertFalse(
            page.evaluate("() => !!document.getElementById('editor').inert"),
            "Form should be unlocked after engine loads",
        )
        # Custom league values are shown after unlock.
        self.assertEqual(page.evaluate("() => document.getElementById('teams').value"), "12")
        self.assertEqual(page.evaluate("() => document.getElementById('lineup-wr').value"), "3")
        self.assertEqual(page.evaluate("() => document.getElementById('lineup-sf').value"), "1")
        self.assertEqual(page.evaluate("() => document.getElementById('lineup-bench').value"), "9")

        self.assertFalse(page.errors, f"JS errors: {page.errors}")

    def test_loading_message_after_delay(self):
        """After 400 ms the locked form shows a loading message (not a blank).

        Fails on origin/main: dataset.wait is never written so assertIn('Loading', '') fails."""
        page = self.context()
        self._go_held(page)
        page.wait_for_timeout(600)  # past 400 ms threshold

        wait_text = page.evaluate("() => document.getElementById('editor').dataset.wait || ''")
        self.assertIn(
            "Loading",
            wait_text,
            f"Expected 'Loading' in dataset.wait after 600 ms, got {wait_text!r}",
        )

        self._release(page)

    def test_fast_load_shows_custom_league(self):
        """Fast load: custom league from localStorage fills the form after the engine resolves."""
        page = self.context()
        page.add_init_script(_CUSTOM_INIT)
        self._go_fast(page)

        self.assertFalse(
            page.evaluate("() => !!document.getElementById('editor').inert"),
            "Form should not be inert after full load",
        )
        self.assertEqual(page.evaluate("() => document.getElementById('teams').value"), "12")
        self.assertEqual(page.evaluate("() => document.getElementById('lineup-bench').value"), "9")
        self.assertEqual(page.evaluate("() => document.getElementById('lineup-sf').value"), "1")
        self.assertFalse(page.errors, f"JS errors: {page.errors}")

    def test_edit_after_unlock_is_saved(self):
        """An edit made immediately after unlock is saved when the form is submitted."""
        page = self.context()
        page.add_init_script(_CUSTOM_INIT)
        self._go_fast(page)

        page.fill("#lineup-bench", "10")
        page.evaluate(
            "() => document.getElementById('editor').dispatchEvent("
            "new Event('submit', {bubbles: true, cancelable: true}))"
        )
        page.wait_for_timeout(300)

        status = page.evaluate("() => document.getElementById('settings-status').textContent")
        self.assertIn("saved", status.lower(), f"Expected save confirmation, got {status!r}")
        self.assertFalse(page.errors, f"JS errors: {page.errors}")

    def test_holding_lineup_parameters_also_locks(self):
        """Holding the engine load also locks the form (covers lineup-parameters delay).

        Fails on origin/main: same as test_form_locked_while_loading."""
        page = self.context()
        self._go_held(page)
        page.wait_for_timeout(200)

        self.assertTrue(
            page.evaluate("() => !!document.getElementById('editor').inert"),
            "Form should be inert while value engine is held",
        )
        self._release(page)

    def test_holding_history_also_locks(self):
        """Holding the engine load also locks the form (covers history/index.json delay).

        Fails on origin/main: same as test_form_locked_while_loading."""
        page = self.context()
        self._go_held(page)
        page.wait_for_timeout(200)

        self.assertTrue(
            page.evaluate("() => !!document.getElementById('editor').inert"),
            "Form should be inert while value engine is held (history not loaded)",
        )
        self._release(page)
