"""JEG-2432: numbers scripts (numbers.js, audit-pie.js, audit-source.js) are not requested on the Writing tab;
they load on demand when the Numbers tab is opened or prefetched.

What we guard:
- dist/learn.html head no longer carries static <script> tags for numbers.js, audit-pie.js or audit-source.js;
- none of those files is requested before the Writing text appears (deferred scripts count: their startTime is early);
- the Numbers tab still renders when the reader opens it directly (deep link to #numbers/pie) and by clicking from
  the Writing tab, so removing the scripts from the head does not break navigation.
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


if __name__ == "__main__":
    unittest.main()
