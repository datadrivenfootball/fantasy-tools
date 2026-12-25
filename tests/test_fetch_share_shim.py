"""JEG-2201: FETCH_SHARE_SHIM retry behavior.

Five cases:
1. 500 then success: a retry after an HTTP error gets a fresh request and succeeds.
2. Hang then success: a retry after the caller aborts (pre-headers hang) gets a fresh request and succeeds.
3. Body-stall abort: abort fires after headers arrive (done=true inside shim); entry must still be cleared
   so the retry makes a new request. This is the likeliest real hang for a 2.3 MB file.
4. Shared download: several scripts requesting the same file cause exactly one network request.
5. Abort isolation: a caller whose signal aborts does not cause other waiters to fail.
"""
from __future__ import annotations

import contextlib
import http.server
import socketserver
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipelines"))
import build_v2_page  # for FETCH_SHARE_SHIM

from tests import _render_env
from tests._dist_server import chromium_executable

SHIM_SCRIPT = build_v2_page.FETCH_SHARE_SHIM.strip()
PAGE_HTML = (
    f"<!doctype html><html><head>{SHIM_SCRIPT}</head><body></body></html>"
).encode()


@contextlib.contextmanager
def _serve_shim():
    """Serve PAGE_HTML on a random localhost port; yield the base URL."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(PAGE_HTML)))
            self.end_headers()
            self.wfile.write(PAGE_HTML)

        def log_message(self, *args):
            pass

    server = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()


class FetchShareShimTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            if _render_env.required():
                raise
            raise unittest.SkipTest("playwright not installed")
        cls.sync_playwright = staticmethod(sync_playwright)

    def _launch_browser(self, p):
        return p.chromium.launch(
            executable_path=chromium_executable(p),
            args=_render_env.HERMETIC_ARGS,
        )

    def test_http_error_then_success_retries_fresh(self):
        """A 500 then a success: the retry makes a new request and gets the data."""
        with _serve_shim() as base, self.sync_playwright() as p:
            browser = self._launch_browser(p)
            page = browser.new_page(viewport={"width": 1024, "height": 768})
            call_count = []

            def handler(route):
                call_count.append(1)
                if len(call_count) == 1:
                    route.fulfill(status=500, body="error")
                else:
                    route.fulfill(status=200, content_type="application/json", body='{"ok":true}')

            page.route("**/test.json*", handler)
            page.goto(base + "/")

            ok1 = page.evaluate("""async () => {
                var r = await fetch('/test.json');
                return r.ok;
            }""")
            self.assertFalse(ok1, "first call should get the 500")

            ok2 = page.evaluate("""async () => {
                var r = await fetch('/test.json');
                return r.ok;
            }""")
            self.assertTrue(ok2, "second call should get the fresh 200")
            self.assertEqual(len(call_count), 2, "must have made 2 network requests")
            browser.close()

    def test_abort_then_success_retries_fresh(self):
        """Caller aborts before headers arrive; retry makes a new request and succeeds.

        The route handler blocks on a threading.Event, which is safe because Playwright
        calls route handlers on a background thread separate from page.evaluate().
        """
        with _serve_shim() as base, self.sync_playwright() as p:
            browser = self._launch_browser(p)
            page = browser.new_page(viewport={"width": 1024, "height": 768})
            call_count = []
            released = threading.Event()

            def handler(route):
                call_count.append(1)
                if len(call_count) == 1:
                    # Hold the first request until released (simulates a hang).
                    released.wait(timeout=10)
                    route.fulfill(status=200, content_type="application/json", body='{"first":true}')
                else:
                    route.fulfill(status=200, content_type="application/json", body='{"second":true}')

            page.route("**/hang.json*", handler)
            page.goto(base + "/")

            # Fetch with an AbortController; abort after the request is in-flight.
            aborted = page.evaluate("""async () => {
                var ctrl = new AbortController();
                var fetchPromise = fetch('/hang.json', { signal: ctrl.signal });
                await new Promise(r => setTimeout(r, 150));
                ctrl.abort();
                try { await fetchPromise; return false; } catch(e) { return e.name === 'AbortError'; }
            }""")
            released.set()  # unblock the route handler thread

            self.assertTrue(aborted, "first call should be aborted")

            # Retry: shared entry was deleted by the abort, so a new request is made.
            result = page.evaluate("""async () => {
                var r = await fetch('/hang.json');
                return await r.json();
            }""")
            self.assertIn("second", result, "retry should get a fresh response")
            self.assertGreaterEqual(len(call_count), 2, "must have made at least 2 network requests")
            browser.close()

    def test_body_stall_abort_clears_entry(self):
        """Abort fires after headers arrive (done=true); entry must still be deleted.

        Sequence: fetch resolves (outer Promise settles, done=true), then ctrl.abort()
        fires synchronously. Without the fix the abort handler returns early (done guard)
        and the shared entry is kept; the retry gets the same (stalled) response clone.
        With the fix the delete runs before the done guard.
        """
        with _serve_shim() as base, self.sync_playwright() as p:
            browser = self._launch_browser(p)
            page = browser.new_page(viewport={"width": 1024, "height": 768})
            call_count = []

            def handler(route):
                call_count.append(1)
                route.fulfill(status=200, content_type="application/json", body='{"n":' + str(len(call_count)) + '}')

            page.route("**/bstall.json*", handler)
            page.goto(base + "/")

            result = page.evaluate("""async () => {
                var ctrl = new AbortController();
                // Await the response — by the time this resumes, done=true inside the shim.
                var r1 = await fetch('/bstall.json', { signal: ctrl.signal });
                // Abort post-headers (simulating a body-read timeout).
                ctrl.abort();
                // Let any pending microtasks settle.
                await new Promise(res => setTimeout(res, 10));
                // Retry: must make a new network request.
                var r2 = await fetch('/bstall.json');
                return await r2.json();
            }""")
            self.assertEqual(len(call_count), 2, "retry after post-headers abort must make a new network request")
            browser.close()

    def test_shared_download(self):
        """Several scripts fetching the same file cause exactly one network request."""
        with _serve_shim() as base, self.sync_playwright() as p:
            browser = self._launch_browser(p)
            page = browser.new_page(viewport={"width": 1024, "height": 768})
            call_count = []

            def handler(route):
                call_count.append(1)
                route.fulfill(status=200, content_type="application/json", body='{"shared":true}')

            page.route("**/shared.json*", handler)
            page.goto(base + "/")

            results = page.evaluate("""async () => {
                var [a, b, c] = await Promise.all([
                    fetch('/shared.json').then(r => r.json()),
                    fetch('/shared.json').then(r => r.json()),
                    fetch('/shared.json').then(r => r.json()),
                ]);
                return [a, b, c];
            }""")
            self.assertEqual(len(call_count), 1, "must only make one network request")
            for result in results:
                self.assertTrue(result.get("shared"), "all callers must get the data")
            browser.close()

    def test_abort_does_not_fail_other_waiters(self):
        """A caller that aborts does not cause other callers waiting on the same request to fail."""
        with _serve_shim() as base, self.sync_playwright() as p:
            browser = self._launch_browser(p)
            page = browser.new_page(viewport={"width": 1024, "height": 768})

            def handler(route):
                time.sleep(0.1)
                route.fulfill(status=200, content_type="application/json", body='{"data":42}')

            page.route("**/shared2.json*", handler)
            page.goto(base + "/")

            result = page.evaluate("""async () => {
                var ctrl = new AbortController();
                var slow = fetch('/shared2.json', { signal: ctrl.signal });
                var steady = fetch('/shared2.json');
                ctrl.abort();
                var aborted = false;
                try { await slow; } catch(e) { aborted = e.name === 'AbortError'; }
                var r = await steady;
                var data = await r.json();
                return { aborted: aborted, data: data };
            }""")
            self.assertTrue(result["aborted"], "aborted caller should get AbortError")
            self.assertEqual(result["data"]["data"], 42, "other waiter must still get the data")
            browser.close()


if __name__ == "__main__":
    unittest.main()
