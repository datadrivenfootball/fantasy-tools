"""JEG-2432: numbers scripts (numbers.js, audit-pie.js, audit-source.js) are not requested on the Writing tab;
they load on demand when the Numbers tab is opened or prefetched.

What we guard:
- dist/learn.html head no longer carries static <script> tags for numbers.js, audit-pie.js or audit-source.js;
- none of those files is requested before the Writing text appears (deferred scripts count: their startTime is early);
- clicking the Numbers tab before the idle prefetch fires starts loading the scripts (early-click guard);
- a script-load failure is retried on the next click or hashchange (cleared promise, not a stuck rejection);
- the Numbers tab still renders when the reader opens it directly (deep link to #numbers/pie) and by clicking from
  the Writing tab after the background load.

Tests that fail on 98bacf9d3 (the commit before early-click and retry fixes):
  test_numbers_tab_renders_when_clicked_before_scripts_load
  test_numbers_tab_retries_after_script_failure
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve

PAGE = DIST / "learn.html"

NUMBERS_SCRIPTS = ("learn/numbers/numbers.js", "v2/audit-pie.js", "v2/audit-source.js")


def setUpModule():
    _render_env.ensure_built()


class LearnNumbersLazyHtmlTest(unittest.TestCase):
    """Static checks on the built HTML (no browser needed)."""

    def test_numbers_scripts_absent_from_head(self):
        """numbers.js, audit-pie.js and audit-source.js must not appear as static <script> tags in the <head>."""
        if not PAGE.exists():
            raise _render_env.unavailable("dist/learn.html is not built")
        html = PAGE.read_text(encoding="utf-8")
        head_end = html.index("</head>")
        head = html[:head_end]
        for src in NUMBERS_SCRIPTS:
            self.assertNotIn(f'src="{src}', head,
                             f"{src} is a static <script> tag in <head>; it must load on demand")
            # Also check versioned form (src="...?v=...").
            self.assertNotRegex(head, rf'src="{src}\?',
                                f"{src}?v=... is a static <script> tag in <head>; it must load on demand")


class LearnNumbersLazyLoadTest(unittest.TestCase):
    """Browser tests: numbers scripts absent before Writing text, Numbers tab works on demand."""

    def _make_browser(self, pw):
        try:
            return pw.chromium.launch(args=_render_env.HERMETIC_ARGS,
                                      executable_path=_render_env.chromium_executable())
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc

    def test_numbers_scripts_not_requested_before_writing_text(self):
        """None of the three numbers scripts should be in the resource list before Writing text appears."""
        if not PAGE.exists():
            raise _render_env.unavailable("dist/learn.html is not built")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        with serve() as base, sync_playwright() as pw:
            browser = self._make_browser(pw)
            try:
                page = browser.new_page()
                page.add_init_script("""new MutationObserver((_, mo) => {
                    if (!document.querySelector('#learn-featured .feature-card')) return;
                    mo.disconnect();
                    window.__atText = {t: performance.now()};
                }).observe(document, {subtree: true, childList: true});""")
                page.goto(f"{base}/learn.html", wait_until="domcontentloaded")
                page.wait_for_function("() => window.__atText", timeout=30000)
                entries = page.evaluate("""() => performance.getEntriesByType('resource')
                    .map(e => [new URL(e.name).pathname, e.startTime])""")
                at = page.evaluate("() => window.__atText.t")
                early = [p for p, t in entries if t <= at]
                for src in NUMBERS_SCRIPTS:
                    hits = [p for p in early if p.endswith("/" + src) or p.endswith("/" + src.split("?")[0])]
                    self.assertEqual(hits, [],
                                     f"{src} was fetched before Writing text appeared "
                                     f"(startTime <= {at:.0f} ms); it must load on demand")
            finally:
                browser.close()

    def test_numbers_tab_renders_by_direct_link(self):
        """Opening learn.html#numbers/pie directly must eventually show a non-empty #pie-title."""
        if not PAGE.exists():
            raise _render_env.unavailable("dist/learn.html is not built")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        with serve() as base, sync_playwright() as pw:
            browser = self._make_browser(pw)
            try:
                page = browser.new_page()
                page.goto(f"{base}/learn.html#numbers/pie", wait_until="domcontentloaded")
                # numbers.js loads on demand; allow up to 60 s for the engine and the render.
                page.wait_for_selector("#pie-title:not(:empty)", timeout=60000)
            finally:
                browser.close()

    def test_numbers_tab_renders_by_click(self):
        """Clicking the Numbers tab after the Writing tab is up must show a non-empty #pie-title."""
        if not PAGE.exists():
            raise _render_env.unavailable("dist/learn.html is not built")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        with serve() as base, sync_playwright() as pw:
            browser = self._make_browser(pw)
            try:
                page = browser.new_page()
                page.goto(f"{base}/learn.html", wait_until="domcontentloaded")
                # Wait for Writing text (DDFNumbers.prefetch will fire on idle after this).
                page.wait_for_function(
                    "() => document.querySelector('#learn-featured .feature-card')", timeout=30000)
                # Wait for numbers.js to load and the engine snapshot to be ready.
                page.wait_for_function(
                    "() => window.DDFNumbers && DDFNumbers.snapshot()", timeout=60000)
                page.click("#tab-numbers")
                page.wait_for_selector("#pie-title:not(:empty)", timeout=5000)
            finally:
                browser.close()


class LearnNumbersEarlyClickTest(unittest.TestCase):
    """Browser tests: Numbers tab works even when clicked before the idle prefetch fires.

    Both tests here fail on 98bacf9d3 (the commit before early-click and retry fixes):
    - test_numbers_tab_renders_when_clicked_before_scripts_load: the stub had no click listener, so clicking
      before scripts loaded did nothing and #pie-title never filled.
    - test_numbers_tab_retries_after_script_failure: numbersLoading kept a rejected promise forever, so a
      second click replayed the rejection and never retried.
    """

    def _make_browser(self, pw):
        try:
            return pw.chromium.launch(args=_render_env.HERMETIC_ARGS,
                                      executable_path=_render_env.chromium_executable())
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc

    def test_numbers_tab_renders_when_clicked_before_scripts_load(self):
        """Holding the scripts back, click the Numbers tab right after Writing shows, release them,
        then expect #pie-title to fill.  On 98bacf9d3 the stub had no click listener so clicking did
        nothing and the test timed out.

        The scripts are blocked (route.fulfill deferred) until an event releases them, so a single
        click before the idle prefetch fires is the only trigger that starts the load.
        """
        if not PAGE.exists():
            raise _render_env.unavailable("dist/learn.html is not built")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        import threading
        release = threading.Event()
        with serve() as base, sync_playwright() as pw:
            browser = self._make_browser(pw)
            try:
                page = browser.new_page()
                # Intercept all three numbers scripts and block until release is set.
                def route_hold(route, request):
                    release.wait(timeout=90)   # wait until the test releases scripts
                    route.continue_()
                for src in NUMBERS_SCRIPTS:
                    page.route(f"**/{src}*", route_hold)
                page.goto(f"{base}/learn.html", wait_until="domcontentloaded")
                # Wait until Writing text is on screen.
                page.wait_for_function(
                    "() => document.querySelector('#learn-featured .feature-card')", timeout=30000)
                # Click the Numbers tab while scripts are still blocked.
                # The stub must start loading them (pointerenter/click listener from early-click fix).
                # On 98bacf9d3 there were no such listeners; clicking did nothing and #pie-title never filled.
                page.click("#tab-numbers")
                # Small pause so the click-triggered loadAll() fires its fetch before we release.
                page.wait_for_timeout(500)
                # Release: scripts now flow through and the engine starts.
                release.set()
                # Numbers tab must eventually show a player's value.
                page.wait_for_selector("#pie-title:not(:empty)", timeout=60000)
            finally:
                release.set()   # always unblock route thread on cleanup
                browser.close()

    def test_numbers_tab_retries_after_script_failure(self):
        """First numbers.js request returns a network error; a second tab click must retry and succeed.
        On 98bacf9d3 numbersLoading kept a rejected promise and the retry never happened."""
        if not PAGE.exists():
            raise _render_env.unavailable("dist/learn.html is not built")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        with serve() as base, sync_playwright() as pw:
            browser = self._make_browser(pw)
            try:
                page = browser.new_page()
                # Fail the first request for numbers.js, then allow subsequent ones.
                attempts = {"n": 0}
                def route_fail_once(route, request):
                    attempts["n"] += 1
                    if attempts["n"] == 1:
                        route.abort()
                    else:
                        route.continue_()
                page.route("**/learn/numbers/numbers.js*", route_fail_once)
                page.goto(f"{base}/learn.html", wait_until="domcontentloaded")
                # Wait for Writing text.
                page.wait_for_function(
                    "() => document.querySelector('#learn-featured .feature-card')", timeout=30000)
                # First click — numbers.js fails; the stub must clear numbersLoading.
                page.click("#tab-numbers")
                page.wait_for_timeout(1500)   # give time for the failure to propagate
                # Second click — must retry and succeed.
                page.click("#tab-numbers")
                page.wait_for_selector("#pie-title:not(:empty)", timeout=60000)
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
