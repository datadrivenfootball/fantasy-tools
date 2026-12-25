"""JEG-2171: Every page works without JS errors when the browser blocks localStorage (built dist/, Chromium).

Problem (origin/main): ddf-engine.js calls readJSON(localStorage, key) where the localStorage property is evaluated
at the call site, before the try/catch inside readJSON can catch it. When the browser blocks storage, accessing the
localStorage property raises a SecurityError / DOMException, which propagates as an uncaught pageerror. The same bug
in ddf-league.js and site.js causes errors on setup.html and teams.html when only localStorage is blocked.

Fix: readJSON and writeJSON in ddf-engine.js use window[store] inside the try/catch; ddf-league.js and site.js add
the same guard before reading localStorage in savedLeague/fromSaved.

Failures on origin/main (pre-fix):
  * test_values_no_errors_all_blocked: pageerror from ddf-engine.js (localStorage evaluated at call site).
  * test_settings_no_errors_all_blocked: same.
  * test_settings_warns_storage_blocked: storage warning is never shown because storageWorks() is a no-op.
  * test_setup_no_errors_localstorage_blocked: pageerror from site.js savedLeague().
  * test_teams_no_errors_localstorage_blocked: same.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests import _render_env  # noqa: E402

# Injected as an init script: makes localStorage and sessionStorage throw SecurityError like a real block.
_BLOCK_ALL_STORAGE = """
(function () {
    function blocked() { throw Object.assign(new Error('Storage blocked by browser'), {name: 'SecurityError'}); }
    var proxy = { getItem: blocked, setItem: blocked, removeItem: blocked, clear: blocked, length: 0,
                  key: blocked };
    try { Object.defineProperty(window, 'localStorage', { get: blocked, configurable: false }); }
    catch (e) { /* property already non-configurable in this context */ }
    try { Object.defineProperty(window, 'sessionStorage', { get: blocked, configurable: false }); }
    catch (e) { /* same */ }
})();
"""

# Only localStorage is blocked (sessionStorage works): the ticket reports setup.html / teams.html fail in this case.
_BLOCK_LOCALSTORAGE_ONLY = """
(function () {
    function blocked() { throw Object.assign(new Error('localStorage blocked'), {name: 'SecurityError'}); }
    try { Object.defineProperty(window, 'localStorage', { get: blocked, configurable: false }); }
    catch (e) { /* already non-configurable */ }
})();
"""

_ENGINE_READY = "() => window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls()"


class StorageGuardRender(unittest.TestCase):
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

    def context(self, storage_script: str):
        ctx = self.browser.new_context(viewport={"width": 1200, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.route(
            lambda u: not (u.startswith("http://127.0.0.1") or u.startswith("http://localhost")),
            lambda r: r.abort(),
        )
        page.add_init_script(storage_script)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.errors = errors
        return page

    def _load_and_wait_engine(self, page, path, timeout=60000):
        page.goto(f"{self.base}/{path}", wait_until="networkidle", timeout=timeout)
        page.wait_for_function(_ENGINE_READY, timeout=timeout)

    # --- All storage blocked ---

    def test_values_no_errors_all_blocked(self):
        """values.html loads without script errors when all storage is blocked.

        Fails on origin/main: readJSON(localStorage, LEAGUE_KEY) at call site raises SecurityError → pageerror."""
        page = self.context(_BLOCK_ALL_STORAGE)
        self._load_and_wait_engine(page, "values.html")
        self.assertFalse(page.errors, f"JS errors on values.html (all storage blocked): {page.errors}")

    def test_settings_no_errors_all_blocked(self):
        """settings.html loads without script errors when all storage is blocked.

        Fails on origin/main: same as test_values_no_errors_all_blocked."""
        page = self.context(_BLOCK_ALL_STORAGE)
        page.goto(f"{self.base}/settings.html", wait_until="networkidle", timeout=60000)
        page.wait_for_function(_ENGINE_READY, timeout=60000)
        page.evaluate("() => DDF.league.ready")
        self.assertFalse(page.errors, f"JS errors on settings.html (all storage blocked): {page.errors}")

    def test_settings_warns_storage_blocked(self):
        """settings.html shows the storage-blocked warning when storage is unavailable.

        Fails on origin/main: NOT_KEPT and storageWorks() do not exist in the private build on main."""
        page = self.context(_BLOCK_ALL_STORAGE)
        page.goto(f"{self.base}/settings.html", wait_until="networkidle", timeout=60000)
        page.wait_for_function(_ENGINE_READY, timeout=60000)
        page.evaluate("() => DDF.league.ready")
        status = page.evaluate("() => document.getElementById('settings-status').textContent")
        self.assertIn(
            "storage",
            status.lower(),
            f"Expected storage-blocked warning on settings.html, got: {status!r}",
        )

    # --- Only localStorage blocked ---

    def test_setup_no_errors_localstorage_blocked(self):
        """setup.html loads without script errors when only localStorage is blocked.

        Fails on origin/main: site.js savedLeague() reads localStorage at call site → SecurityError → pageerror."""
        page = self.context(_BLOCK_LOCALSTORAGE_ONLY)
        page.goto(f"{self.base}/setup.html", wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(1000)
        self.assertFalse(page.errors, f"JS errors on setup.html (localStorage blocked): {page.errors}")

    def test_teams_no_errors_localstorage_blocked(self):
        """teams.html loads without script errors when only localStorage is blocked.

        Fails on origin/main: same as test_setup_no_errors_localstorage_blocked."""
        page = self.context(_BLOCK_LOCALSTORAGE_ONLY)
        page.goto(f"{self.base}/teams.html", wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(1000)
        self.assertFalse(page.errors, f"JS errors on teams.html (localStorage blocked): {page.errors}")
