"""JEG-2201: FETCH_SHARE_SHIM retry behavior.

The first request for a file breaks and the next one works. A retry must make a new request after:
1. an HTTP 500;
2. a connection cut partway through the file (a 200 whose body never completes, with no abort at all);
3. a stall partway through the file, ended by the caller's timeout;
4. a hang before the headers, ended by the caller's timeout.
And a working file is still downloaded once for all callers, one caller's abort does not fail the others, and an
abort after the file arrived costs at most one more download.
JEG-2205: a file that sends nothing for STALL_MS is asked for again by the shim itself, for callers with no time limit
(tests/test_hung_data_file.py has the pages). One caller giving up does not break the others, and a file that hangs every
time ends in one error marked `stalled` after three requests.

2 to 4 use a real server: Playwright's route.fulfill cannot send half a file.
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
SHORT_STALL = "STALLS = [900, 1300, 1800]"


PAYLOAD = b'{"ok": true, "pad": "' + b"x" * 200_000 + b'"}'


@contextlib.contextmanager
def _serve_shim():
    """Serve PAGE_HTML and /cut.json, /stall.json and /hang.json, whose first request breaks that way, and
    /never.json, which always hangs, /slow.json which takes 3 s, and /delay2.json which always takes 2 s.
    /short is PAGE_HTML with shortened STALLS.

    Yields the base URL and the list of .json paths requested, in order."""
    requests: list[str] = []
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.split("?")[0]
            body, kind = PAGE_HTML, "text/html; charset=utf-8"
            if path == "/short":
                body = PAGE_HTML.replace(b"STALLS = [15000, 30000, 60000]", SHORT_STALL.encode())
            broken = None
            if path.endswith(".json"):
                broken = path.strip("/")[:-len(".json")] if path not in requests else None
                requests.append(path)
                body, kind = PAYLOAD, "application/json"
            if broken == "hang" or path == "/never.json":
                done.wait(30)
                return
            if path in ("/delay2.json", "/delay11.json"):
                # Always takes N s to its first byte (before headers).
                time.sleep(2.0 if path == "/delay2.json" else 1.1)
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if broken in ("cut", "stall"):
                self.wfile.write(body[: len(body) // 2])
                self.wfile.flush()
                if broken == "stall":
                    done.wait(30)
                self.close_connection = True
                return
            if path == "/slow.json":
                for at in range(0, len(body), len(body) // 15 + 1):
                    self.wfile.write(body[at: at + len(body) // 15 + 1])
                    self.wfile.flush()
                    time.sleep(0.2)
                return
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler) as server:
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{server.server_address[1]}", requests
        finally:
            done.set()
            server.shutdown()


# product-data.js fetchJSON in short: a time limit that covers the file too, then another attempt.
ATTEMPTS_JS = """async ([path, limit]) => {
    const once = () => new Promise((resolve, reject) => {
        const ctrl = new AbortController();
        const timer = setTimeout(() => { ctrl.abort(); reject(new Error("timed out")); }, limit);
        fetch(path, {signal: ctrl.signal}).then(r => r.json()).then(resolve, reject).finally(() => clearTimeout(timer));
    });
    const began = performance.now();
    let first = null;
    try { await once(); } catch (e) { first = e.name; }
    await new Promise(r => setTimeout(r, 100));
    let second = null;
    try { second = (await once()).ok; } catch (e) { second = e.name; }
    return {first, second, ms: performance.now() - began};
}"""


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
        with _serve_shim() as (base, _requests), self.sync_playwright() as p:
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

    def _retry_after(self, name, limit_ms):
        with _serve_shim() as (base, requests), self.sync_playwright() as p:
            browser = self._launch_browser(p)
            page = browser.new_page()
            page.goto(base + "/")
            result = page.evaluate(ATTEMPTS_JS, [f"/{name}.json", limit_ms])
            browser.close()
        self.assertIsNotNone(result["first"], "the first attempt must fail")
        self.assertIs(result["second"], True, f"the retry must load the file, got {result['second']}")
        self.assertEqual(requests, [f"/{name}.json"] * 2)
        return result["ms"]

    def test_connection_cut_partway_retries_fresh(self):
        self.assertLess(self._retry_after("cut", 5000), 4000, "the cut itself fails the attempt, not the time limit")

    def test_stall_partway_retries_fresh(self):
        # Well under the 20 s that Chrome holds a second request for the same address without cache: "reload".
        self.assertLess(self._retry_after("stall", 1500), 6000)

    def test_hang_before_headers_retries_fresh(self):
        self.assertLess(self._retry_after("hang", 1500), 6000)

    def _on_short_page(self, script):
        self.assertEqual(PAGE_HTML.count(b"STALLS = [15000, 30000, 60000]"), 1)
        with _serve_shim() as (base, requests), self.sync_playwright() as p:
            browser = self._launch_browser(p)
            page = browser.new_page()
            page.goto(base + "/short")
            result = page.evaluate(script)
            browser.close()
        return result, requests

    def test_the_shim_asks_again_and_a_caller_giving_up_breaks_nobody_else(self):
        for name in ("hang", "stall"):
            with self.subTest(name):
                result, requests = self._on_short_page("""async () => {
                    const ctrl = new AbortController();
                    const quitter = fetch("/%s.json", {signal: ctrl.signal}).then(r => r.json()).catch(e => e.name);
                    const two = [1, 2].map(() => fetch("/%s.json").then(r => r.json()).then(d => d.ok, e => e.name));
                    setTimeout(() => ctrl.abort(), 300);
                    const during = DDFFilesLoading();
                    return {quitter: await quitter, two: await Promise.all(two), during, after: DDFFilesLoading()};
                }""" % (name, name))
                self.assertEqual(result, {"quitter": "AbortError", "two": [True, True], "during": 1, "after": 0})
                self.assertEqual(requests, [f"/{name}.json"] * 2)

    def test_a_file_waiting_behind_a_slow_one_is_not_asked_for_again(self):
        result, requests = self._on_short_page("""async () => {
            const began = performance.now(), at = () => performance.now() - began;
            const slow = fetch("/slow.json").then(at), waiting = fetch("/hang.json").then(at);
            return {slow: await slow, waiting: await waiting};
        }""")
        self.assertGreater(result["slow"], 2500)   # well past the 1 s limit
        self.assertGreater(result["waiting"], result["slow"] + 800)
        self.assertEqual(sorted(requests), ["/hang.json"] * 2 + ["/slow.json"])

    def test_a_file_that_always_hangs_ends_in_a_marked_error(self):
        result, requests = self._on_short_page("""async () => {
            const began = performance.now();
            const error = await fetch("/never.json").then(() => null, e => e);
            return {stalled: error && error.stalled, ms: performance.now() - began, after: DDFFilesLoading()};
        }""")
        self.assertIs(result["stalled"], True)
        self.assertLess(result["ms"], 6000)
        self.assertEqual(result["after"], 0)
        self.assertEqual(requests, ["/never.json"] * 3)

    def test_abort_after_the_file_arrived_costs_one_download(self):
        with _serve_shim() as (base, requests), self.sync_playwright() as p:
            browser = self._launch_browser(p)
            page = browser.new_page()
            page.goto(base + "/")
            oks = page.evaluate("""async () => {
                const ctrl = new AbortController();
                const out = [(await (await fetch("/late.json", {signal: ctrl.signal})).json()).ok];
                ctrl.abort();
                for (let i = 0; i < 3; i++) out.push((await (await fetch("/late.json")).json()).ok);
                return out;
            }""")
            browser.close()
        self.assertEqual(oks, [True] * 4)
        self.assertLessEqual(len(requests), 2)

    def test_shared_download(self):
        """Several scripts fetching the same file cause exactly one network request."""
        with _serve_shim() as (base, _requests), self.sync_playwright() as p:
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
        with _serve_shim() as (base, _requests), self.sync_playwright() as p:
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


    def test_slow_to_first_byte_loads_on_second_attempt(self):
        """/delay11.json always takes 1.1 s to its first byte. On the short page (STALLS=[900,1300,1800]):
        attempt 1 stalls at 900 ms (900 ms < 1100 ms); attempt 2 succeeds (1300 ms > 1100 ms).

        Fails on 98c7b718c because all attempts use the same fixed stall: attempt 2 also stalls."""
        with _serve_shim() as (base, requests), self.sync_playwright() as p:
            browser = self._launch_browser(p)
            page = browser.new_page(viewport={"width": 1024, "height": 768})
            page.goto(base + "/short")
            result = page.evaluate("""async () => {
                const r = await fetch('/delay11.json');
                return (await r.json()).ok;
            }""")
            browser.close()
        self.assertTrue(result, "file must load on the second attempt")
        self.assertGreaterEqual(requests.count("/delay11.json"), 2, "must have retried")


if __name__ == "__main__":
    unittest.main()
