"""JEG-1840: every render-test server listens with a backlog of 128, not Python's default 5.

With 5, a page's burst of script requests got ERR_CONNECTION_RESET on a quiet machine (load 3): in an interleaved
A/B of tests.test_injury_flag_render, backlog 5 failed 2 of 6 runs with resets on value-model.js and backlog 128
passed 5 of 5 with none. The setting lives in tests/__init__.py so the 77 modules that build their own server are
covered too. A plain loopback connect burst does not reproduce the resets (it passed at 5 too), so this checks
the setting itself; the A/B above is the evidence that the setting matters."""
import http.server
import socketserver
import unittest

from tests import _dist_server


class RenderServerBacklogTest(unittest.TestCase):
    def test_package_import_raises_the_default(self):
        self.assertEqual(socketserver.TCPServer.request_queue_size, 128)
        self.assertEqual(socketserver.ThreadingTCPServer.request_queue_size, 128)
        self.assertEqual(http.server.ThreadingHTTPServer.request_queue_size, 128)

    def test_shared_serve_uses_it(self):
        with _dist_server.serve() as base:
            self.assertTrue(base.startswith("http://127.0.0.1:"))
        self.assertEqual(socketserver.ThreadingTCPServer.request_queue_size, 128)


if __name__ == "__main__":
    unittest.main()
