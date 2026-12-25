"""JEG-2205: a data file that hangs, stalls or crawls, on the built pages and a real server.

The site's limits, a tenth as long here (LIMITS; each must still be in the built files):
1. a file that hangs before its headers, or stops partway, once: every page loads its values with one new request, and never
   shows an error;
2. the same for the engine's smaller files (history index, lineup settings), which have no retry of their own;
3. a slow file that keeps arriving for longer than the engine's minute is never cut off or asked for twice;
4. a file that hangs every time: each page says so where it already did, and nothing is thrown;
5. an engine that comes after the error was shown: Values and Learn > Numbers drop the error and show the values.
"""
from __future__ import annotations

import contextlib
import functools
import http.server
import socketserver
import threading
import time
import unittest

from tests import _render_env
from tests._dist_server import DIST, chromium_executable

DETAIL = "assets/comparison-sources-data.json"
PAGES = ("values.html", "learn.html#numbers", "team.html", "find.html", "settings.html")
LIMITS = {
    ".html": [("STALLS = [15000, 30000, 60000]", "STALLS = [1500, 3000, 6000]"), ("LIMIT_MS = 180000;", "LIMIT_MS = 18000;")],
    "ddf-engine.js": [("limit = 60000;", "limit = 6000;"), ("waited + 15000)", "waited + 1500)")],
    "assets/product-data.js": [("FETCH_ATTEMPT_TIMEOUT_MS = 180000;", "FETCH_ATTEMPT_TIMEOUT_MS = 18000;")],
}
LATE = {
    ".html": [],
    "ddf-engine.js": [("limit = 60000;", "limit = 1000;"), ("waited + 15000)", "waited + 100)")],
    "assets/curve-widget.js": [("isReady: () => engineReady,", "isReady: () => engineReady && performance.now() > 3500,")],
}
# In, and not in: what a reader sees on each page.
READY = {
    "values.html": "document.body.classList.contains('values-live') && document.getElementById('values-error').hidden && document.getElementById('count').textContent !== ''",
    "learn.html#numbers": "document.getElementById('nx-loading').hidden && document.getElementById('nx-error').hidden && document.getElementById('nx-method').textContent !== ''",
    "team.html": "!!DDF.engine.controls() && !document.body.classList.contains('league-pending')",
    "find.html": "!!DDF.engine.controls() && !/did not load/.test(document.getElementById('search-status').textContent)",
    "settings.html": "!document.getElementById('editor').hasAttribute('inert')",
}
ERROR = {
    "values.html": "!document.getElementById('values-error').hidden",
    "learn.html#numbers": "!document.getElementById('nx-error').hidden",
    "find.html": "/did not load/.test(document.getElementById('search-status').textContent)",
    "settings.html": "/did not load/.test(document.getElementById('editor').dataset.wait || '')",
}
# Keeps the time an error was first seen, however short.
WATCH = """window.__errorAt = null; (function look() { try { if (%s) window.__errorAt = performance.now(); } catch (e) {}
  if (window.__errorAt === null) setTimeout(look, 50); })();"""


@contextlib.contextmanager
def server(limits, how=None, times=0, file=DETAIL, seconds=0.0):
    """dist/ with `limits` applied. The first `times` requests for `file` hang ('hang'), stop partway ('stall') or arrive
    evenly over `seconds` ('slow'). Yields the base URL and the list of requests for `file`."""
    requests, done = [], threading.Event()

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = self.path.split("?")[0].lstrip("/")
            broken = False
            if path == file:
                requests.append(time.monotonic())
                broken = len(requests) <= times
                if broken and how == "hang":
                    done.wait(60)
                    return
            swaps = limits.get(".html" if path.endswith(".html") else path)
            if not swaps and not broken:
                return super().do_GET()
            body = (DIST / path).read_bytes()
            for old, new in swaps or []:
                if body.count(old.encode()) != 1:
                    self.send_error(500, f"{path}: {old} is not there once")
                    return
                body = body.replace(old.encode(), new.encode())
            self.send_response(200)
            self.send_header("Content-Type", self.guess_type(path))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            with contextlib.suppress(OSError):
                if broken and how == "stall":
                    self.wfile.write(body[: len(body) // 4])
                    self.wfile.flush()
                    done.wait(60)
                    self.close_connection = True
                elif broken and how == "slow":
                    step = len(body) // int(seconds * 5) + 1
                    for at in range(0, len(body), step):
                        self.wfile.write(body[at: at + step])
                        self.wfile.flush()
                        if done.wait(0.2):
                            return
                elif broken and how == "paused_body":
                    # Send body in 5 chunks with `seconds`-second gaps between each.
                    # 5 chunks × 2.2 s = 11 s total, within the shortened LIMIT_MS (18 s).
                    chunk_size = max(1, len(body) // 5)
                    for i in range(0, len(body), chunk_size):
                        self.wfile.write(body[i:i + chunk_size])
                        self.wfile.flush()
                        if done.wait(seconds):
                            return
                else:
                    self.wfile.write(body)

    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True

    with Server(("127.0.0.1", 0), functools.partial(Handler, directory=str(DIST))) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{httpd.server_address[1]}", requests
        finally:
            done.set()
            httpd.shutdown()


class HungDataFileTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = cls.playwright.chromium.launch(executable_path=chromium_executable(cls.playwright), args=_render_env.HERMETIC_ARGS)
        cls.addClassCleanup(cls.browser.close)

    def _open(self, stack, names, limits=None, **broken):
        """All pages at once, each on its own server: [(name, page, thrown errors, requests)]."""
        out = []
        for name in names:
            base, requests = stack.enter_context(server(limits or LIMITS, **broken))
            page, thrown = self.browser.new_page(), []
            stack.callback(page.close)
            page.on("pageerror", lambda e, thrown=thrown: thrown.append(str(e)))
            page.route(lambda u, base=base: not u.startswith(base), lambda r: r.abort())
            page.add_init_script(WATCH % ERROR.get(name, "false"))
            page.goto(f"{base}/{name}", wait_until="commit")
            out.append((name, page, thrown, requests))
        return out

    def _loads(self, names, requests_expected, **broken):
        with contextlib.ExitStack() as stack:
            for name, page, thrown, requests in self._open(stack, names, **broken):
                with self.subTest(page=name, **broken):
                    page.wait_for_function(f"() => {{ try {{ return {READY[name]}; }} catch (e) {{ return false; }} }}", timeout=15000)
                    self.assertIsNone(page.evaluate("() => window.__errorAt"), "an error was shown on the way")
                    self.assertEqual(len(requests), requests_expected)
                    self.assertEqual(thrown, [])

    def test_hangs_once_before_headers(self):
        self._loads(PAGES, 2, how="hang", times=1)

    def test_stops_partway_once(self):
        self._loads(PAGES, 2, how="stall", times=1)

    def test_small_engine_files_hang_once(self):
        for file in ("assets/lineup-parameters.json", "assets/history/index.json"):
            self._loads(("values.html",), 2, how="hang", times=1, file=file)

    def test_slow_but_steady_is_left_alone(self):
        self._loads(PAGES, 1, how="slow", times=9, seconds=9)

    def test_hangs_every_time(self):
        with contextlib.ExitStack() as stack:
            for name, page, thrown, requests in self._open(stack, PAGES, how="hang", times=99):
                with self.subTest(page=name):
                    if name in ERROR:
                        page.wait_for_function("() => window.__errorAt !== null", timeout=20000)
                        self.assertLess(page.evaluate("() => window.__errorAt"), 14000)
                    else:
                        page.wait_for_function("() => !document.body.classList.contains('league-pending')", timeout=15000)
                    page.wait_for_timeout(300)
                    self.assertEqual(len(requests), 3)
                    self.assertEqual(thrown, [])

    def test_engine_comes_after_the_error(self):
        with contextlib.ExitStack() as stack:
            for name, page, thrown, _ in self._open(stack, PAGES[:2], limits=LATE):
                with self.subTest(page=name):
                    page.wait_for_function("() => window.__errorAt !== null", timeout=15000)
                    page.wait_for_function(f"() => {READY[name]}", timeout=15000)
                    if name == "values.html":
                        page.click("#tab-bs")
                        self.assertGreater(page.locator("#panel-bs .bs-row").count(), 0, "Buy / Sell starts too")
                        page.click("#tab-ov")
                        self.assertTrue(page.evaluate("() => DDFValues.D.length > 0"))
                    self.assertEqual(thrown, [])

    def test_repeated_pauses_load(self):
        """A server that pauses 2.2 s between body chunks: attempt 1 stalls (1.5 s limit with LIMITS),
        attempt 2 succeeds (3 s limit covers each 2.2 s gap).

        Fails on 98c7b718c because all three attempts used the same STALL_MS (1.5 s shortened),
        so every inter-chunk pause exceeded all three stall limits."""
        with server(LIMITS, how="paused_body", times=99, file=DETAIL, seconds=2.2) as (base, requests):
            page = self.__class__.browser.new_page(viewport={"width": 1280, "height": 900})
            try:
                page.goto(base + "/values.html")
                page.wait_for_function(
                    f"() => {{ try {{ return {READY['values.html']}; }} catch (e) {{ return false; }} }}",
                    timeout=35000,
                )
            finally:
                page.close()
        self.assertGreaterEqual(len(requests), 2, "must have retried at least once")


if __name__ == "__main__":
    unittest.main()
