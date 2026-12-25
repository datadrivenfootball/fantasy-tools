"""JEG-2211: Team shows the right message when values fail to load.

When the player values cannot load (data file hangs every time) and the reader
has a league saved, team.html must show the values-fail note ("The values did
not load. Reload the page to try again.") and hide the add-your-league section.

Without a saved league, team.html still shows the add-your-league section.

Discrimination: without renderValuesFailed() and the DDF.engine.league() check,
test_team_values_fail_with_league fails because renderEmpty() runs and shows
the no-league section instead of values-fail-note.
"""
from __future__ import annotations

import contextlib
import functools
import http.server
import socketserver
import threading
import unittest

from tests import _render_env
from tests._dist_server import DIST, chromium_executable
from tests.test_hung_data_file import LIMITS

DETAIL = "assets/comparison-sources-data.json"

# A minimal valid workspace: one league, one team, no players.
_SEED_LEAGUE = (
    'localStorage.setItem("ddf.v2.workspaces", JSON.stringify({'
    'v:1,workspaces:[{id:"j2211",name:"Test League",'
    'teams:[{id:"1",name:"My Team",entries:[]}]}],activeId:"j2211"}));'
)


@contextlib.contextmanager
def _hang_server():
    """Serve dist/ with shortened limits; the detail file hangs on every request."""
    done = threading.Event()

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = self.path.split("?")[0].lstrip("/")
            if path == DETAIL:
                done.wait(60)
                return
            swaps = LIMITS.get(".html" if path.endswith(".html") else path)
            if not swaps:
                return super().do_GET()
            body = (DIST / path).read_bytes()
            for old, new in swaps:
                if body.count(old.encode()) != 1:
                    self.send_error(500, f"{path}: {old!r} not found once")
                    return
                body = body.replace(old.encode(), new.encode())
            self.send_response(200)
            self.send_header("Content-Type", self.guess_type(path))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True

    with Server(("127.0.0.1", 0), functools.partial(Handler, directory=str(DIST))) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{httpd.server_address[1]}"
        finally:
            done.set()
            httpd.shutdown()


class TeamValuesFailRenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = cls.playwright.chromium.launch(
            executable_path=chromium_executable(cls.playwright),
            args=_render_env.HERMETIC_ARGS,
        )
        cls.addClassCleanup(cls.browser.close)

    def _page_on_team_with_hung_values(self, seed_league: bool):
        """Navigate to team.html on a server where the detail file hangs.

        Returns (page, base_url). The caller must close the page."""
        with _hang_server() as base:
            page = self.browser.new_page(viewport={"width": 1280, "height": 900})
            if seed_league:
                page.add_init_script(_SEED_LEAGUE)
            page.route(
                lambda u, b=base: not u.startswith(b), lambda r: r.abort()
            )
            page.goto(f"{base}/team.html", wait_until="commit")
            # Wait for the league-pending class to be removed (page settled).
            page.wait_for_function(
                "() => !document.body.classList.contains('league-pending')",
                timeout=20000,
            )
            return page, base

    @staticmethod
    def _wait_for_settled(page):
        """Wait for the page to initialise and then finish rendering.

        team.html adds the 'league-pending' body class in a deferred module
        script.  With wait_until="commit" the page commits before that script
        runs, so polling for the class's *absence* returns immediately (it was
        never added yet).  We wait in two steps: first for the class to appear
        (the module script ran and started rendering), then for it to disappear
        (rendering finished and done() was called).
        """
        page.wait_for_function(
            "() => document.body && document.body.classList.contains('league-pending')",
            timeout=20000,
        )
        page.wait_for_function(
            "() => !document.body.classList.contains('league-pending')",
            timeout=25000,
        )

    def test_team_values_fail_with_league(self):
        """With a saved league, the values-fail note is shown and the no-league section is hidden."""
        with _hang_server() as base:
            page = self.browser.new_page(viewport={"width": 1280, "height": 900})
            try:
                page.add_init_script(_SEED_LEAGUE)
                page.route(lambda u, b=base: not u.startswith(b), lambda r: r.abort())
                page.goto(f"{base}/team.html", wait_until="commit")
                self._wait_for_settled(page)
                fail_note = page.evaluate(
                    "() => { const el = document.getElementById('values-fail-note'); return !el || el.hidden; }"
                )
                self.assertFalse(fail_note, "values-fail-note should be visible with a saved league")
                self.assertTrue(
                    page.evaluate("() => document.getElementById('no-league').hidden"),
                    "no-league section should be hidden",
                )
            finally:
                page.close()

    def test_team_no_league_still_shows_add_league(self):
        """Without a saved league, the no-league section is shown as before."""
        with _hang_server() as base:
            page = self.browser.new_page(viewport={"width": 1280, "height": 900})
            try:
                page.route(lambda u, b=base: not u.startswith(b), lambda r: r.abort())
                page.goto(f"{base}/team.html", wait_until="commit")
                self._wait_for_settled(page)
                self.assertFalse(
                    page.evaluate("() => document.getElementById('no-league').hidden"),
                    "no-league section should be visible with no league",
                )
                values_fail_hidden = page.evaluate(
                    "() => { const el = document.getElementById('values-fail-note'); return !el || el.hidden; }"
                )
                self.assertTrue(values_fail_hidden, "values-fail-note should be hidden with no league")
            finally:
                page.close()
