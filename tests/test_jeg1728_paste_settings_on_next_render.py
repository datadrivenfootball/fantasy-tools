"""JEG-1728: settings read from a pasted rosters page reach the league on Next, not when the paste is read (built dist/,
Chromium).

Editing a league (Edit league -> connect.html?edit=1), a paste used to change the league's settings (team count, lineup
slots, bench, K and DEF guessed from the paste) as soon as it was read, and "Keep my league" did not put them back.
#1536 fixed this for the picked scoring and #1548/#1549/#1550 for Sleeper and ESPN (applyImported). The paste's settings
now stay on the league record (ddf:pasted.pasteSettings) and are applied on Next (connect-entry.js applyPasted).

Pinned here with tests/fixtures/paste_defaults (a saved 14-team league from sleeper-14team.txt, then espn-10team.txt,
which shows 10 teams and 6 bench):
  * editing, a paste read changes nothing; Keep my league leaves the settings exactly as they were;
  * editing, a paste then Next: the engine runs the paste's 10 teams and 6 bench, and League settings marks every read
    value "From your paste".
The pattern is test_entry_espn_load_render.py saved_league(); apply-on-Next for a first league is in
test_jeg1689_paste_settings_render.py.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests import _render_env  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "paste_defaults"
FIELDS = ["teams", "QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX", "K", "DST", "BENCH"]
ENGINE_LOADED = "() => !!(window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls())"
PHONE = 375


class PasteSettingsOnNext(unittest.TestCase):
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
            cls.browser = cls.pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
        except PlaywrightError as exc:
            cls._pwcm.__exit__(None, None, None)
            cls._serve.__exit__(None, None, None)
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pwcm.__exit__(None, None, None)
        cls._serve.__exit__(None, None, None)

    def page(self):
        ctx = self.browser.new_context(viewport={"width": PHONE, "height": 812}, is_mobile=True, has_touch=True)
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.route(lambda u: not (u.startswith("http://127.0.0.1") or u.startswith("http://localhost")), lambda r: r.abort())
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        return page

    def go(self, page, path):
        page.goto(f"{self.base}/{path}", wait_until="networkidle", timeout=60000)
        page.wait_for_function(ENGINE_LOADED, timeout=60000)
        page.evaluate("() => DDF.engine.ready")

    def settings(self, page):
        return page.evaluate("() => DDF.engine.settings()")

    def shape(self, s):
        return dict({"teams": s["teams"]}, **{k: s["roster"].get(k) for k in ("QB", "RB", "WR", "TE", "FLEX", "K", "DST", "BENCH")})

    def read(self, page, fixture):
        """The rosters box gets the paste and the read card shows, with the scoring and the first team picked."""
        page.fill("#rosters", (FIX / fixture).read_text(encoding="utf-8"))
        page.evaluate("() => DDF.connectEntry.check(false, false)")
        page.wait_for_selector("#recognized:not([hidden])", timeout=30000)
        if page.is_visible("#scoring-pick"):
            page.click("#scoring-pick [data-scoring=ppr]")
        page.locator("#team-pick-list .team-pick-option").first.click()

    def next_to(self, page, url):
        page.click(".ddf-actionbar__next")
        page.wait_for_url(f"**/{url}", timeout=30000)
        page.wait_for_function(ENGINE_LOADED, timeout=60000)
        page.wait_for_timeout(300)

    def markers(self, page):
        return page.evaluate(f"() => {FIELDS!r}.filter(f => {{ const m = document.getElementById('from-' + f); return m && !m.hidden && m.offsetParent !== null; }})")

    def saved_league(self, page):
        """A saved 14-team league (sleeper-14team.txt, confirmed on League settings), then Edit league."""
        self.go(page, "connect.html")
        self.read(page, "sleeper-14team.txt")
        self.next_to(page, "settings.html")
        page.evaluate("() => DDF.league.ready")
        if page.is_visible("#settings-edit") and page.is_hidden("#editor"):
            page.click("#settings-edit")
        self.next_to(page, "team.html")
        before = self.settings(page)
        self.assertEqual(before["teams"], 14, "the saved league is the 14-team paste")
        self.assertNotEqual(before["roster"].get("BENCH"), 6, "the saved league's bench differs from the new paste's")
        self.go(page, "connect.html?edit=1")
        page.wait_for_selector("#entry-keep:not([hidden])", timeout=10000)
        return before

    def test_editing_a_paste_then_keep_my_league_leaves_the_settings_as_they_were(self):
        page = self.page()
        before = self.saved_league(page)
        self.read(page, "espn-10team.txt")
        self.assertEqual(page.evaluate("() => DDF.state.get('pasted').pasteSettings.teams"), 10, "the paste's settings are kept on the league record")
        self.assertEqual(self.settings(page), before, "reading the paste changes nothing yet")
        page.click("#entry-keep")
        page.wait_for_url("**/team.html", timeout=30000)
        page.wait_for_function(ENGINE_LOADED, timeout=60000)
        self.assertEqual(self.settings(page), before, "Keep my league: the settings are as they were")
        self.assertEqual(page.errors, [])

    def test_editing_a_paste_then_next_uses_the_paste_settings(self):
        page = self.page()
        self.saved_league(page)
        self.read(page, "espn-10team.txt")
        self.next_to(page, "settings.html")
        page.evaluate("() => DDF.league.ready")
        self.assertEqual(self.shape(self.settings(page)),
                         {"teams": 10, "QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "K": 1, "DST": 1, "BENCH": 6})
        if page.is_visible("#settings-edit") and page.is_hidden("#editor"):
            page.click("#settings-edit")
        self.assertEqual(page.input_value("#teams"), "10")
        self.assertEqual(page.input_value("#lineup-bench"), "6")
        self.assertEqual(self.markers(page), FIELDS, "League settings marks every value the paste set")
        self.assertEqual(page.errors, [])


if __name__ == "__main__":
    unittest.main()
