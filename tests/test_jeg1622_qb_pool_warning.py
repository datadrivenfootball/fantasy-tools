"""JEG-1622: Settings warns when the lineup needs more QB starters than the NFL has teams (QB slots x teams > 32).

3 QB at 12 teams needs 36 and at 14 teams 42: the note shows with the count. 1 QB at 14, 2 QB at 14 (28) and
3 QB at 10 (30) show nothing. SUPERFLEX is not counted. The note never blocks Continue and never changes a value.

Values page (JEG-1622 part 2, PR #2694 Option A): the same rule and wording appears below the roster line in
the Values header. It shows/hides without a reload when settings change.
"""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import DIST, V2_SHELL_PAGE, V2_URL, serve
from tests import test_entry_settings_line_render as entry

ROOT = Path(__file__).resolve().parents[1]

SET = """([qb, teams]) => {
  const q = document.getElementById('lineup-qb'), t = document.getElementById('teams');
  t.value = String(teams); t.dispatchEvent(new Event('change', {bubbles: true}));
  q.value = String(qb); q.dispatchEvent(new Event('input', {bubbles: true}));
  const n = document.getElementById('qb-pool-note');
  return {hidden: !n.textContent, text: n.textContent, gate: document.getElementById('gate-reason').textContent, qb: q.value, teams: t.value};
}"""

# Apply league settings on the Values page and return the state of the QB pool note.
# Uses applyLinkLeague so the same leagueChange path as a user clicking Apply runs.
SET_VALUES = """([qb, teams]) => {
  const params = new URLSearchParams();
  params.set('teams', String(teams));
  params.set('roster', 'QB' + qb + '.RB2.WR2.TE1.FLEX1.BN7');
  window.TradeValueV2.applyLinkLeague(params);
  const el = document.getElementById('v2QbPoolNote');
  return {hidden: el.hidden, text: el.textContent};
}"""


def setUpModule():
    _render_env.ensure_built()


class QbPoolWarningTest(unittest.TestCase):
    def test_note_follows_qb_slots_times_teams(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        with serve(DIST) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable(pw))
            for width in (1280, 390):
                page = browser.new_page(viewport={"width": width, "height": 900})
                page.goto(f"{base}/settings.html", wait_until="load", timeout=60000)
                page.wait_for_selector("#qb-pool-note", state="attached")
                for qb, teams, shown in [(1, 12, False), (1, 14, False), (2, 14, False), (3, 10, False), (3, 12, True), (3, 14, True), (1, 12, False)]:
                    s = page.evaluate(SET, [qb, teams])
                    label = f"{qb} QB at {teams} teams @{width}"
                    self.assertEqual((s["qb"], s["teams"]), (str(qb), str(teams)), label)
                    self.assertEqual(not s["hidden"], shown, label)
                    if shown:
                        self.assertIn(str(qb * teams), s["text"], label)
                        self.assertIn("32", s["text"], label)
                        self.assertIn("does not change any values", s["text"], label)
                        self.assertEqual(s["gate"], "", f"{label}: the note must not block Continue")
                        self.assertTrue(page.is_visible("#qb-pool-note"), label)
                        self.assertLessEqual(page.evaluate("Math.max(document.body.scrollWidth, document.documentElement.scrollWidth)"), width + 1, label)
                self.assertFalse(page.is_visible("#qb-pool-sum"), "one note at a time")
                page.close()
            browser.close()


class QbPoolImportTest(entry.SettingsLineTest):
    """Review of #2694: a fully imported league shows a one-line summary and hides the form the note was in."""

    def test_imported_league_sees_the_note(self):
        rest = ["RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"] + ["BN"] * 5
        for qbs, shown in ((3, True), (2, False)):
            for width in (entry.PHONE, entry.DESKTOP):
                with self.subTest(qbs=qbs, width=width):
                    page = self.sleeper_to_settings(width, positions=["QB"] * qbs + rest)
                    self.assertTrue(page.is_visible("#settings-summary"))
                    self.assertTrue(page.is_hidden("#editor"))
                    text = page.text_content("#qb-pool-sum")
                    self.assertEqual("36 QB starters are needed" in text, shown, text)
                    self.assertEqual(page.is_visible("#qb-pool-sum") and bool(text), shown)
                    page.click("#settings-edit")
                    self.assertFalse(page.is_visible("#qb-pool-sum"), "one note at a time")
                    self.assertEqual(page.text_content("#qb-pool-note"), text)
                    self.assert_page_ok(page)


class QbPoolValuesHeaderTest(unittest.TestCase):
    """JEG-1622 Values page: the QB pool note appears in the header below the roster line."""

    @classmethod
    def _serve(cls):
        """Serve a temporary dist copy with the v2 shell at V2_URL."""
        if not (DIST / "index.html").exists():
            raise _render_env.unavailable("dist/index.html is not built")
        if not V2_SHELL_PAGE.exists():
            raise _render_env.unavailable("build/v2/index.html is not built")
        tmp = tempfile.mkdtemp()
        dist = Path(tmp) / "dist"
        shutil.copytree(DIST, dist)
        shutil.copy(V2_SHELL_PAGE, dist / V2_URL)
        return tmp, dist

    def test_values_header_note(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        import http.server, socketserver, threading, functools
        tmp, dist = self._serve()
        try:
            class Quiet(http.server.SimpleHTTPRequestHandler):
                def log_message(self, fmt, *args):
                    pass
            handler = functools.partial(Quiet, directory=str(dist))
            with socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler) as server:
                server.daemon_threads = True
                threading.Thread(target=server.serve_forever, daemon=True).start()
                base = f"http://127.0.0.1:{server.server_address[1]}"
                try:
                    with sync_playwright() as pw:
                        browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable(pw))
                        for width in (1280, 375):
                            page = browser.new_page(viewport={"width": width, "height": 900})
                            page.goto(f"{base}/{V2_URL}#player-values", wait_until="networkidle", timeout=60000)
                            page.wait_for_function("() => window.TradeValueV2 && window.TradeValueV2.view && window.TradeValueV2.view()", timeout=20000)
                            page.wait_for_selector("#v2QbPoolNote", state="attached", timeout=10000)
                            errors = []
                            page.on("pageerror", lambda e: errors.append(str(e)))
                            for qb, teams, shown in [(1, 12, False), (1, 14, False), (2, 12, False), (3, 12, True), (3, 14, True)]:
                                s = page.evaluate(SET_VALUES, [qb, teams])
                                label = f"{qb} QB at {teams} teams @{width}"
                                self.assertEqual(not s["hidden"], shown, label)
                                if shown:
                                    self.assertIn(str(qb * teams), s["text"], label)
                                    self.assertIn("32", s["text"], label)
                                    self.assertIn("does not change any values", s["text"], label)
                                    self.assertLessEqual(
                                        page.evaluate("Math.max(document.body.scrollWidth, document.documentElement.scrollWidth)"),
                                        width + 1, f"{label}: no overflow")
                                else:
                                    self.assertEqual(s["text"], "", label)
                            self.assertEqual(errors, [], f"@{width}: page errors: {errors}")
                            page.close()
                        browser.close()
                finally:
                    server.shutdown()
        finally:
            shutil.rmtree(tmp)


def load_tests(loader, tests, pattern):
    # QbPoolImportTest borrows the Sleeper import steps; the inherited tests already run in their own module.
    return unittest.TestSuite([QbPoolWarningTest("test_note_follows_qb_slots_times_teams"),
                               QbPoolImportTest("test_imported_league_sees_the_note"),
                               QbPoolValuesHeaderTest("test_values_header_note")])


if __name__ == "__main__":
    unittest.main()
