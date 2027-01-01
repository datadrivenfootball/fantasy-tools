"""JEG-1728: a pasted league's settings never end up out of step with its rosters (built dist/, Chromium).

Editing a league (Edit league -> connect.html?edit=1), a paste used to change the league's settings (team count, lineup
slots, bench, K and DEF guessed from the paste) as soon as it was read, and "Keep my league" did not put them back.
Applying them only on Next fixed that and broke two other ways out: leaving Add your league without Next, or reloading it
first, kept the pasted rosters without their settings, and League settings then said "We set the team count to 12" for a
10-team paste. So (connect-entry.js keepPaste, applyPasted):
  * a first league takes the paste's settings when it is read, as it takes the rosters;
  * while editing they wait on the league record (ddf:pasted.settingsWait) for Next. Next applies them even after a
    reload hid the read card; Keep my league puts back the rosters and the settings, after a reload too;
  * League settings reached another way before that Next (the menu, the team page) shows them in the form, marked "From
    your paste". Looks right saves them, as Next does; opening the page alone stores nothing.

Fixtures: tests/fixtures/paste_defaults. The saved league is sleeper-14team.txt (14 teams); the new paste is
espn-10team.txt, which shows 10 teams and 6 bench. Each way out runs for both readers: the rosters box (check) and "fix
the team names and read again" (readAgain). Waits are for page states, never for a fixed time.
"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests import _render_env  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "paste_defaults"
PASTE = {"teams": 10, "QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 0, "K": 1, "DST": 1, "BENCH": 6}
WE_SET = "We set the team count to 10"
FIELDS = ["teams", "QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX", "K", "DST", "BENCH"]
INPUTS = list(zip(FIELDS, ["teams"] + ["lineup-" + k for k in ("qb", "rb", "wr", "te", "flex", "sf", "k", "def", "bench")]))
ENGINE_LOADED = "() => !!(window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls())"
PHONE = 375


class Browser(unittest.TestCase):
    how = "check"   # how the paste is read: the rosters box, or readAgain (the team names fixed)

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
        return dict({"teams": s["teams"]}, **{k: s["roster"].get(k) for k in FIELDS[1:]})

    def read(self, page, fixture, how="check", scoring="ppr"):
        """The rosters box gets the paste and the read card shows, with the scoring and the first team picked."""
        text = (FIX / fixture).read_text(encoding="utf-8")
        page.fill("#rosters", text)
        if how == "check":
            page.evaluate("() => DDF.connectEntry.check(false, false)")
        else:
            # the names box alone, so this paste's first read is readAgain's own
            names = re.findall(r"^(.+) \(\d+-\d+-\d+\)$", text, re.M)
            page.evaluate("""n => {
                document.getElementById('edit-names-input').value = n;
                document.getElementById('edit-names-go').click();
            }""", "\n".join(names))
        page.wait_for_selector("#recognized:not([hidden])", timeout=30000)
        if page.is_visible("#scoring-pick"):
            page.click(f"#scoring-pick [data-scoring={scoring}]")
        page.locator("#team-pick-list .team-pick-option").first.click()
        page.wait_for_function("() => /settings\\.html$/.test(document.getElementById('connect-next').getAttribute('href') || '')", timeout=10000)

    def loaded(self, page):
        page.wait_for_function(ENGINE_LOADED, timeout=60000)
        page.evaluate("() => DDF.engine.ready")
        if page.url.endswith("settings.html"):
            page.wait_for_function("() => !document.getElementById('editor').inert", timeout=60000)   # the form is filled

    def next_to(self, page, url):
        page.click(".ddf-actionbar__next")
        page.wait_for_url(f"**/{url}", timeout=30000)
        if url != "setup.html":   # the team page does not load the engine
            self.loaded(page)

    def reload(self, page):
        """Reload Add your league before Next: the rosters stay, the box is empty and the read card is gone."""
        page.reload(wait_until="networkidle", timeout=60000)
        self.loaded(page)
        self.assertTrue(page.is_hidden("#recognized"), "the read card is gone after the reload")

    def record(self, page):
        return page.evaluate("() => sessionStorage.getItem('ddf:pasted')")

    def notice(self, page):
        return page.inner_text("#paste-notice") if page.is_visible("#paste-notice") else ""

    def open_form(self, page):
        if page.is_visible("#settings-edit") and page.is_hidden("#editor"):
            page.click("#settings-edit")

    def from_paste(self, page):
        """The settings the kept paste shows. check reads them all. readAgain reads the team count but not this page's
        lineup (it counts a kicker's two lines as two players), so the lineup stays as it was, as the notice says."""
        ps = page.evaluate("() => DDF.state.get('pasted').pasteSettings")
        got = {f: v for f, v in dict(ps["roster"], teams=ps["teams"]).items() if v is not None}
        self.assertEqual(got["teams"], 10)
        if self.how == "check":
            self.assertEqual(got, PASTE)
        return got

    def assert_paste_settings_in_use(self, page, before):
        want = dict(self.shape(before), **self.from_paste(page))
        self.assertNotEqual(want, self.shape(before), "the paste changes something")
        self.assertEqual(self.shape(self.settings(page)), want)
        return want

    def assert_paste_settings_shown(self, page, before, scoring="PPR"):
        """League settings, with the paste's settings in use: every value it gave is marked and the notice says so."""
        self.assert_paste_settings_in_use(page, before)
        self.assert_paste_form(page, before, scoring)

    def assert_paste_form(self, page, before, scoring="PPR"):
        want, got = dict(self.shape(before), **self.from_paste(page)), self.from_paste(page)
        self.open_form(page)
        self.assertEqual(page.evaluate("ids => Object.fromEntries(ids.map(([f, id]) => [f, Number(document.getElementById(id).value)]))", INPUTS), want)
        self.assertEqual(page.input_value("#scoring"), scoring)
        self.assertEqual(self.markers(page), [f for f in FIELDS if f in got], "League settings marks every value the paste set")
        self.assertIn(WE_SET, self.notice(page))

    def markers(self, page):
        return page.evaluate(f"() => {FIELDS!r}.filter(f => {{ const m = document.getElementById('from-' + f); return m && !m.hidden && m.offsetParent !== null; }})")

    def saved_league(self, page):
        """A saved 14-team league (sleeper-14team.txt, confirmed on League settings), then Edit league.
        -> its settings and its league record"""
        self.go(page, "connect.html")
        self.read(page, "sleeper-14team.txt")
        self.next_to(page, "settings.html")
        self.open_form(page)
        self.next_to(page, "team.html")
        before = self.settings(page)
        self.assertEqual(before["teams"], 14, "the saved league is the 14-team paste")
        self.assertNotEqual(before["roster"].get("BENCH"), 6, "the saved league's bench differs from the new paste's")
        record = self.record(page)
        self.edit(page)
        return before, record

    def menu(self, page, href):
        """The site menu, as a reader opens it: the button, then the link."""
        page.click(".morewrap > button")
        page.click(f'.morewrap .menu a[href="{href}"]')
        page.wait_for_url(f"**/{href}", timeout=30000)
        if href != "setup.html":
            self.loaded(page)

    def leave_by_the_wordmark(self, page):
        page.click("a.entry-wordmark")
        page.wait_for_url(re.compile(r"/(index\.html)?$"), timeout=30000)
        page.wait_for_selector('.morewrap .menu a[href="setup.html"]', state="attached", timeout=60000)   # the menu of a kept league

    def stored(self, page):
        """Everything a league is kept in: the settings, the saved league, this tab's league and the one being edited."""
        return page.evaluate("""() => [localStorage.getItem('ddf.v2.league-settings'), localStorage.getItem('ddf.v2.workspaces'),
            sessionStorage.getItem('ddf:pasted'), sessionStorage.getItem('ddf:editwas')]""")

    def looks_right(self, page, before, scoring="ppr"):
        """Looks right on the paste's settings: they are in use, and the edit is over."""
        self.next_to(page, "team.html")
        self.assert_paste_settings_in_use(page, before)
        self.assertEqual(self.settings(page)["scoring"], scoring)
        saved = self.record(page)
        self.assertNotIn("settingsWait", json.loads(saved))
        self.edit(page)
        self.keep(page)
        self.assertEqual(self.record(page), saved, "Keep my league keeps the league just saved, not the one before it")
        self.assert_paste_settings_in_use(page, before)

    def edit(self, page):
        self.go(page, "connect.html?edit=1")
        page.wait_for_selector("#entry-keep:not([hidden])", timeout=10000)

    def keep(self, page):
        page.click("#entry-keep")
        page.wait_for_url("**/team.html", timeout=30000)
        self.loaded(page)


class WaysOut:
    """Every way out of Add your league, for each reader (self.how)."""

    # ---- a first league: the settings come with the rosters ----
    def test_first_league_left_without_next_has_the_paste_settings(self):
        page = self.page()
        self.go(page, "connect.html")
        before = self.settings(page)
        self.read(page, "espn-10team.txt", self.how)
        self.assert_paste_settings_in_use(page, before)
        self.go(page, "team.html")
        self.assert_paste_settings_in_use(page, before)
        self.go(page, "settings.html")
        self.loaded(page)
        self.assert_paste_settings_shown(page, before)
        self.assertEqual(page.errors, [])

    def test_first_league_reloaded_before_next_has_the_paste_settings(self):
        page = self.page()
        self.go(page, "connect.html")
        before = self.settings(page)
        self.read(page, "espn-10team.txt", self.how)
        self.reload(page)
        self.assert_paste_settings_in_use(page, before)
        self.next_to(page, "setup.html")
        self.next_to(page, "settings.html")
        self.assert_paste_settings_shown(page, before)
        self.assertEqual(page.errors, [])

    # ---- editing: they wait for Next ----
    def test_editing_a_paste_then_keep_my_league_leaves_the_settings_as_they_were(self):
        page = self.page()
        before, record = self.saved_league(page)
        self.read(page, "espn-10team.txt", self.how)
        self.assertEqual(page.evaluate("() => DDF.state.get('pasted').pasteSettings.teams"), 10, "the paste's settings are kept on the league record")
        self.assertEqual(self.settings(page), before, "reading the paste changes nothing yet")
        self.keep(page)
        self.assertEqual(self.settings(page), before, "Keep my league: the settings are as they were")
        self.assertEqual(self.record(page), record, "and so are the rosters")
        self.assertEqual(page.errors, [])

    def test_editing_a_paste_then_next_uses_the_paste_settings(self):
        page = self.page()
        before, _ = self.saved_league(page)
        self.read(page, "espn-10team.txt", self.how)
        self.next_to(page, "settings.html")
        self.assert_paste_settings_shown(page, before)
        self.assertEqual(page.evaluate("() => JSON.parse(localStorage['ddf.v2.workspaces']).workspaces[0].rosterRead.BENCH"), self.from_paste(page).get("BENCH"),
                         "the saved league knows whether its roster size came from the paste")
        self.assertEqual(page.errors, [])

    def test_editing_left_without_next_then_keep_my_league_restores_everything(self):
        page = self.page()
        before, record = self.saved_league(page)
        self.read(page, "espn-10team.txt", self.how)
        stored = self.stored(page)
        self.go(page, "settings.html")
        self.loaded(page)
        self.assert_paste_form(page, before)
        self.assertEqual(self.settings(page), before, "shown to check, not in use yet")
        self.assertEqual(self.stored(page), stored, "opening League settings stores nothing")
        self.edit(page)
        self.keep(page)
        self.assertEqual((self.settings(page), self.record(page)), (before, record), "Keep my league: the league from before the paste")
        self.assertEqual(page.errors, [])

    def test_editing_left_by_the_menu_then_your_team_and_looks_right_uses_the_paste_settings(self):
        """The wordmark, Menu > Your team, Next, Looks right: visible links only, never Next on Add your league."""
        page = self.page()
        before, _ = self.saved_league(page)
        self.read(page, "espn-10team.txt", self.how, scoring="standard")
        self.leave_by_the_wordmark(page)
        self.menu(page, "setup.html")
        page.locator(".setup-option").nth(1).click()
        self.next_to(page, "settings.html")
        self.assert_paste_form(page, before, scoring="Standard")
        self.assertEqual(self.settings(page), before, "shown to check, not in use yet")
        self.looks_right(page, before, scoring="standard")
        self.assertEqual(page.evaluate("() => JSON.parse(localStorage['ddf.v2.workspaces']).workspaces[0].rosterRead.BENCH"), self.from_paste(page).get("BENCH"),
                         "the saved league knows whether its roster size came from the paste")
        self.assertEqual(page.errors, [])

    def test_editing_left_by_the_menu_then_league_settings_and_looks_right_uses_the_paste_settings(self):
        """The wordmark, Menu > League settings, Looks right: the team page is skipped too."""
        page = self.page()
        before, _ = self.saved_league(page)
        self.read(page, "espn-10team.txt", self.how, scoring="standard")
        self.leave_by_the_wordmark(page)
        stored = self.stored(page)
        self.menu(page, "settings.html")
        self.assert_paste_form(page, before, scoring="Standard")
        self.assertEqual((self.settings(page), self.stored(page)), (before, stored), "opening League settings stores nothing")
        self.looks_right(page, before, scoring="standard")
        self.assertEqual(page.errors, [])

    def test_editing_reloaded_then_next_uses_the_paste_settings_and_the_picked_scoring(self):
        page = self.page()
        before, _ = self.saved_league(page)
        self.read(page, "espn-10team.txt", self.how, scoring="standard")
        self.reload(page)
        self.assertEqual(self.settings(page), before, "still waiting for Next")
        self.next_to(page, "setup.html")
        self.next_to(page, "settings.html")
        self.assert_paste_settings_shown(page, before, scoring="Standard")
        self.assertEqual(self.settings(page)["scoring"], "standard")
        self.assertEqual(page.errors, [])

    def test_editing_reloaded_then_keep_my_league_restores_everything(self):
        page = self.page()
        before, record = self.saved_league(page)
        self.read(page, "espn-10team.txt", self.how)
        self.reload(page)
        self.keep(page)
        self.assertEqual((self.settings(page), self.record(page)), (before, record))
        self.assertEqual(page.errors, [])


class ReadFromTheBox(WaysOut, Browser):
    how = "check"

    def test_saving_league_settings_before_next_keeps_the_readers_settings(self):
        """A value the reader changes on League settings while the paste's settings wait: that choice stands."""
        page = self.page()
        self.saved_league(page)
        self.read(page, "espn-10team.txt")
        self.go(page, "settings.html")
        self.loaded(page)
        self.open_form(page)
        page.fill("#lineup-bench", "8")
        self.next_to(page, "team.html")
        saved = self.settings(page)
        self.assertEqual(self.shape(saved), dict(PASTE, BENCH=8), "the paste's settings, with the reader's bench")
        self.edit(page)
        self.read(page, "espn-10team.txt")
        self.next_to(page, "settings.html")
        self.assertEqual(self.settings(page), saved, "the same paste again does not reset what the reader saved")
        self.assertEqual(page.errors, [])

    def test_reading_the_applied_paste_again_leaves_it_applied(self):
        """Back from League settings reads the box again: those settings are in use already, so nothing waits."""
        page = self.page()
        before, _ = self.saved_league(page)
        self.read(page, "espn-10team.txt")
        self.next_to(page, "settings.html")
        self.edit(page)
        self.read(page, "espn-10team.txt")
        self.go(page, "settings.html")
        self.loaded(page)
        self.assert_paste_settings_shown(page, before)
        self.assertEqual(page.errors, [])

    def test_back_after_next_then_keep_my_league_keeps_the_new_league(self):
        """Back to this page as the browser kept it (no reload, as phones do): Next ended that edit, so Keep my league is the
        league Next set, never the old rosters with the new settings. The test browser has no such cache: Next is held on
        the page and the event the cache sends is sent by hand."""
        page = self.page()
        before, _ = self.saved_league(page)
        self.read(page, "espn-10team.txt")
        page.evaluate("""() => {
            document.getElementById('connect-next').addEventListener('click', e => e.preventDefault(), {once: true});
            document.getElementById('connect-next').click();
            window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}));
        }""")
        applied = self.record(page)
        self.assert_paste_settings_in_use(page, before)
        self.keep(page)
        self.assertEqual(self.record(page), applied)
        self.assert_paste_settings_in_use(page, before)
        self.assertEqual(page.errors, [])


class ReadWithFixedNames(WaysOut, Browser):
    how = "readAgain"


if __name__ == "__main__":
    unittest.main()
