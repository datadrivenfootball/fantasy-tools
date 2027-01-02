"""Page speed (JEG-1762, 2026-11-30): Learn's Writing tab loads without the value engine.

Jeremy, 2026-11-30: "This page took too long to load" (/learn). Measured on a cold load: learn.html carried the whole
value engine although only the How we get our numbers tab reads it: a 1.13 MB players-data island inline, the engine's
hidden page and its 5 deferred scripts, ddf-engine.js, and 5 head preloads of engine data (comparison-sources-data.json
alone 215 KB). On a throttled phone (1.6 Mbps, 150 ms RTT, 4x CPU) that was 620 KB compressed and 1.5 s of long tasks
before DOMContentLoaded, and the Writing script waited for DOMContentLoaded, so the text appeared at 4.1 s. Now the
engine waits inert in <template id="learn-engine"> and learn/numbers/learn-engine.js starts it when that tab needs a
number; Writing starts as soon as its markup and learn/render.js are in, and once its text is showing the page
starts the engine when the browser is idle (Jeremy chose that on 2026-11-30, option B), so the tab opens at once.

What we guard:
- dist/learn.html: before the engine template there is no engine data preload, no players-data island, no hidden
  engine page and no engine script; the template holds them (so the Numbers tab still has the engine);
- the Writing script does not wait for DOMContentLoaded, and render.js is not deferred;
- in a browser, the Writing tab renders its text with no engine file requested and under a byte budget;
- then (Jeremy, 2026-11-30, option B) the engine and the numbers load in the background with no tab interaction, and
  opening How we get our numbers shows the value pie without its "Working out the numbers" status; each engine
  script and data file is fetched once (the template's data preloads become shared fetches), the dataset health box
  fills, and there is no console error or unused-preload warning;
- if learn/render.js fails to load, the Writing tab shows its error box rather than staying blank.
"""
from __future__ import annotations

import re
import unittest

from tests import _render_env
from tests._dist_server import DIST, serve

PAGE = DIST / "learn.html"
TEMPLATE = '<template id="learn-engine">'
ENGINE_SCRIPTS = ("ddf-engine.js", "assets/value-model.js", "assets/consolidation-index.js", "assets/product-data.js",
                  "assets/curve-widget.js", "assets/comparison-dashboard.js",
                  "v2/audit-pie.js")  # the value pie's model, run with the engine (JEG-2432)
# Same-origin bytes (decoded) the Writing tab may request besides learn.html itself, by the time its text is shown.
# 2026-11-30 after the fix: about 330 KB (site.js 119 KB, numbers.js 78 KB, audit-pie.js 51 KB, ...). Before: 1.9 MB.
WRITING_BYTES_BUDGET = 450_000
# The status file every page reads is data, not page weight: each hourly chain run rewrites it with that run's messages
# (11 to 18 KB on 2026-12-23), so inside the budget it failed PRs that changed nothing here. It has its own limit.
STATUS_FILE = "/modules/comparison-chain-status.json"
STATUS_BYTES_BUDGET = 40_000
# learn.html up to the engine template (head, the Writing and Numbers markup, the Writing script): about 53 KB.
HTML_BEFORE_ENGINE_BUDGET = 90_000


def built_html() -> str:
    if not PAGE.exists():
        raise _render_env.unavailable("dist/learn.html is not built")
    return PAGE.read_text(encoding="utf-8")


def setUpModule():
    _render_env.ensure_built()


class LearnHtmlTest(unittest.TestCase):
    def test_engine_waits_in_the_template(self):
        html = built_html()
        self.assertEqual(html.count(TEMPLATE), 1)
        at = html.index(TEMPLATE)
        before, engine = html[:at], html[at:]
        self.assertLessEqual(len(before.encode("utf-8")), HTML_BEFORE_ENGINE_BUDGET)
        self.assertNotIn('rel="preload"', before, "an engine data preload is back in front of the Writing tab")
        self.assertNotIn('id="players-data"', before, "the players-data island is back in front of the Writing tab")
        self.assertNotIn('id="legacyEngine"', before)
        for src in ENGINE_SCRIPTS:
            self.assertNotRegex(before, r'src="' + re.escape(src), f"{src} loads with the Writing tab")
            self.assertRegex(engine, r'src="' + re.escape(src), f"{src} is missing from the engine template")
        for needle in ('id="players-data"', 'id="legacyEngine"', 'rel="preload" href="assets/comparison-sources-data.json"'):
            self.assertIn(needle, engine)

    def test_writing_does_not_wait_for_the_page(self):
        html = built_html()
        head = html[:html.index("</head>")]
        self.assertRegex(head, r'<script src="learn/render\.js[^"]*" async>')
        writing = html[html.index("</footer>"):html.index(TEMPLATE)]
        self.assertIn("startWriting", writing)
        self.assertNotIn("addEventListener('DOMContentLoaded'", writing)


class LearnLoadTest(unittest.TestCase):
    def test_writing_first_then_engine_in_background(self):
        built_html()
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        with serve() as base, sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
            except Exception as exc:  # noqa: BLE001
                raise _render_env.unavailable(f"Chromium not available: {exc}") from exc
            try:
                page = browser.new_page()
                console = []
                page.on("console", lambda m: console.append(m.text) if m.type == "error" or "preload" in m.text.lower() else None)
                page.on("pageerror", lambda e: console.append(str(e)))
                # When the Writing text first shows: whether the engine was in the page and which files had been asked for.
                page.add_init_script("""new MutationObserver((_, mo) => {
                    if (!document.querySelector('#learn-featured .feature-card')) return;
                    mo.disconnect();
                    window.__atText = {t: performance.now(), island: !!document.getElementById('players-data'),
                      engine: !!(window.DDF && DDF.engine)};
                  }).observe(document, {subtree: true, childList: true});""")
                page.goto(f"{base}/learn.html", wait_until="domcontentloaded")
                page.wait_for_function("() => window.__atText", timeout=30000)
                first = page.evaluate("""() => ({at: window.__atText,
                    res: performance.getEntriesByType('resource').map(e => [new URL(e.name).pathname, e.decodedBodySize, e.startTime])})""")
                self.assertFalse(first["at"]["island"], "the players-data island was in the document before the Writing text")
                self.assertFalse(first["at"]["engine"], "the engine started before the Writing text")
                local = [(p, n) for p, n, t in first["res"] if not p.startswith("http") and t <= first["at"]["t"]]
                engine_hits = [p for p, _ in local if p.startswith("/assets/") or p.endswith("/ddf-engine.js")]
                self.assertEqual(engine_hits, [], "engine files requested before the Writing text was shown")
                status = sum(n for p, n in local if p == STATUS_FILE)
                self.assertLessEqual(status, STATUS_BYTES_BUDGET, f"{STATUS_FILE} is {status} bytes")
                total = sum(n for _, n in local) - status
                self.assertLessEqual(total, WRITING_BYTES_BUDGET, f"Writing tab requested {total} bytes: {local}")

                # Jeremy, 2026-11-30 (B): with no tab interaction, the engine and the numbers load in the background.
                page.wait_for_function("() => window.DDFNumbers && DDFNumbers.snapshot()", timeout=60000)
                self.assertTrue(page.is_visible("#learn-index"), "the background load left the Writing tab")
                self.assertTrue(page.evaluate("() => !!document.getElementById('players-data') && !document.getElementById('learn-engine')"))

                # Opening the tab then shows numbers at once: the "Working out the numbers" status never appears.
                page.evaluate("""() => { window.__busy = false; const el = document.getElementById('nx-loading');
                    new MutationObserver(() => { if (!el.hidden) window.__busy = true; }).observe(el, {attributes: true}); }""")
                page.click("#tab-numbers")
                page.wait_for_selector("#pie-title:not(:empty)", timeout=2000)
                self.assertFalse(page.evaluate("() => window.__busy"), "Numbers showed its loading status after the background load")

                # The engine's inline scripts run after the engine scripts before them, as when the parser ran them:
                # its dataset health reads TradeValueProductData once DOMContentLoaded would have passed, and fills.
                page.wait_for_function("() => /curves/.test(document.getElementById('dataHealthCounts').textContent)", timeout=30000)
                self.assertNotIn("Unavailable", page.text_content("#dataHealthCounts"))
                page.wait_for_timeout(3500)   # Chrome reports an unused preload a few seconds after it lands
                # The template's data preloads became shared fetches (no preload left to go unused, JEG-1762 review).
                self.assertEqual(page.evaluate("() => document.querySelectorAll('link[rel=preload]').length"), 0)
                entries = page.evaluate("() => performance.getEntriesByType('resource').map(e => [new URL(e.name).pathname, e.initiatorType])")
                html = built_html()
                engine = html[html.index(TEMPLATE):]
                for href in re.findall(r'<link rel="preload" href="([^"]+)" as="fetch" crossorigin>', engine):
                    hits = [kind for path, kind in entries if path.endswith("/" + href)]
                    self.assertEqual(len(hits), 1, f"{href} was fetched {len(hits)} times: {hits}")
                for src in ENGINE_SCRIPTS:
                    hits = [path for path, _ in entries if path.endswith("/" + src)]
                    self.assertEqual(len(hits), 1, f"{src} was fetched {len(hits)} times (one load)")
                self.assertEqual([c for c in console if "Failed to load resource" not in c], [])
            finally:
                browser.close()

    def test_render_js_failure_shows_the_error(self):
        """JEG-1762 review: render.js is async, so its error can fire before the Writing script listens. The Writing tab
        must still show "Writing could not be loaded." (as before), not stay blank."""
        built_html()
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        with serve() as base, sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
            except Exception as exc:  # noqa: BLE001
                raise _render_env.unavailable(f"Chromium not available: {exc}") from exc
            try:
                page = browser.new_page()
                page.route("**/learn/render.js*", lambda route: route.abort())
                page.goto(f"{base}/learn.html", wait_until="load")
                page.wait_for_selector("#learn-error:not([hidden])", timeout=10000)
                self.assertTrue(page.is_hidden("#learn-index"))
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
