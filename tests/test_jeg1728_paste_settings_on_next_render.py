"""JEG-1728: a pasted league's settings never end up out of step with its rosters (built dist/, Chromium).

One rule: at every moment the saved copy (localStorage: the league and its settings) and the tab (ddf:pasted and the engine)
each hold rosters and settings from the SAME league.
  * A first league takes the paste's settings when it is read, as it takes the rosters.
  * While editing (connect.html?edit=1), a league read is this tab's alone until Next on Add your league or Looks right on
    League settings: its settings wait on its record (ddf:pasted.settingsWait), the engine uses them in this tab and saves
    nothing. Next or Looks right then saves rosters and settings together (setup-entry.js useWaiting).
  * Keep my league, or closing the tab, gives back the whole old league.
OneLeagueAtATime checks that as a table, start x exit x end. WaysOut runs the ways out for both readers: the rosters box
(check) and "fix the team names and read again" (readAgain). League settings marks the paste's values "From your paste".

Fixtures: tests/fixtures/paste_defaults. The saved league is sleeper-14team.txt (14 teams); the new paste is
espn-10team.txt, which shows 10 teams and 6 bench. Waits are for page states, never for a fixed time.

tests/test_jeg1728_public_render.py runs all of this again on the public build (dist-public, the public engine).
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
ESPN = ROOT / "tests" / "fixtures" / "espn"
ESPN_DATA = json.dumps(dict(json.loads((ESPN / "settings.json").read_text()), **json.loads((ESPN / "teams.json").read_text())))   # "Use what I copied"


SLEEPER = ROOT / "tests" / "fixtures" / "sleeper"
SLEEPER_ID = "100000000000000001"   # 4 teams (valued at 8), Half PPR, one SUPERFLEX
SLEEPER_FILES = {f"league/{SLEEPER_ID}": "league.json", f"league/{SLEEPER_ID}/users": "users.json", f"league/{SLEEPER_ID}/rosters": "rosters.json",
                 "state/nfl": "state.json"}


class Browser(unittest.TestCase):
    @classmethod
    def site(cls):
        """The built site to serve. test_jeg1728_public_render.py gives the public one."""
        _render_env.ensure_built()
        return ROOT / "dist"

    how = "check"   # how the paste is read: the rosters box, or readAgain (the team names fixed)

    @classmethod
    def setUpClass(cls):
        site = cls.site()
        try:
            from playwright.sync_api import sync_playwright, Error as PlaywrightError
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        from tests._dist_server import serve
        cls._serve = serve(site)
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
        page.route("https://api.sleeper.app/v1/**", self.sleeper)
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        return page

    @staticmethod
    def sleeper(route):
        name = SLEEPER_FILES.get(route.request.url.split("/v1/", 1)[1])
        route.fulfill(status=200 if name else 404, body=(SLEEPER / name).read_text() if name else "null", content_type="application/json",
                      headers={"Access-Control-Allow-Origin": "*"})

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
        page.wait_for_function("() => /(settings|setup)\\.html$/.test(document.getElementById('connect-next').getAttribute('href') || '')", timeout=10000)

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

    def saved_copy(self, page):
        return self.stored(page)[:2]

    def assert_waiting(self, page, before, saved):
        """Before Next: the tab runs on the paste's settings, with its rosters; the saved league has not moved."""
        self.assert_paste_settings_in_use(page, before)
        self.assertEqual(self.saved_copy(page), saved, "the saved league stays the old one, rosters and settings")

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
        saved = self.saved_copy(page)
        self.read(page, "espn-10team.txt", self.how)
        self.assertEqual(page.evaluate("() => DDF.state.get('pasted').pasteSettings.teams"), 10, "the paste's settings are kept on the league record")
        self.assert_waiting(page, before, saved)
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
        self.assert_paste_settings_shown(page, before)
        self.assertEqual(self.stored(page), stored, "opening League settings stores nothing")
        self.edit(page)
        self.keep(page)
        self.assertEqual((self.settings(page), self.record(page)), (before, record), "Keep my league: the league from before the paste")
        self.assertEqual(page.errors, [])

    def test_editing_left_by_the_menu_then_your_team_and_looks_right_uses_the_paste_settings(self):
        """The wordmark, Menu > Your team, Next, Looks right: visible links only, never Next on Add your league."""
        page = self.page()
        before, _ = self.saved_league(page)
        saved = self.saved_copy(page)
        self.read(page, "espn-10team.txt", self.how, scoring="standard")
        self.leave_by_the_wordmark(page)
        self.menu(page, "setup.html")
        page.locator(".setup-option").nth(1).click()
        self.next_to(page, "settings.html")
        self.assert_paste_form(page, before, scoring="Standard")
        self.assert_waiting(page, before, saved)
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
        self.assertEqual(self.stored(page), stored, "opening League settings stores nothing")
        self.looks_right(page, before, scoring="standard")
        self.assertEqual(page.errors, [])

    def test_editing_reloaded_then_next_uses_the_paste_settings_and_the_picked_scoring(self):
        page = self.page()
        before, _ = self.saved_league(page)
        saved = self.saved_copy(page)
        self.read(page, "espn-10team.txt", self.how, scoring="standard")
        self.reload(page)
        self.assert_waiting(page, before, saved)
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


ROSTERS = """t => Object.fromEntries(t.map(x => [x.name, (x.entries || x.players.concat((x.unmatched || []).filter(u => u.reason === 'kdef' && u.key)))
    .map(p => String(p.key)).sort()]))"""
SAVED = f"""() => {{
    const ws = JSON.parse(localStorage['ddf.v2.workspaces']).workspaces, s = JSON.parse(localStorage['ddf.v2.league-settings']);
    return {{rosters: ({ROSTERS})(ws[0].teams), scoring: s.scoring, teams: s.teams, roster: s.roster}};
}}"""
TAB = f"""() => {{
    const ws = JSON.parse(localStorage['ddf.v2.workspaces']).workspaces, p = DDF.pastedLeague(), s = DDF.engine.settings();
    return {{rosters: ({ROSTERS})((p || ws[0]).teams), scoring: s.scoring, teams: s.teams, roster: s.roster}};
}}"""


class TwoLeagues(Browser):
    """A browser with the old league saved (14 teams, Half PPR), and the new one pasted (10 teams, 6 bench, Standard)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        me = cls("make_the_saved_league")
        try:
            me.make_the_saved_league()
        except BaseException:
            me.doCleanups()
            cls.tearDownClass()   # unittest does not, and an open browser keeps the run from ending
            raise
        me.doCleanups()

    def make_the_saved_league(self):
        page = self.page()
        self.go(page, "connect.html")
        self.read(page, "sleeper-14team.txt", scoring="half_ppr")
        self.next_to(page, "settings.html")
        self.next_to(page, "team.html")
        cls = type(self)
        cls.local = page.evaluate("() => Object.assign({}, localStorage)")
        cls.session = page.evaluate("() => Object.assign({}, sessionStorage)")
        cls.old = page.evaluate(SAVED)
        self.assertEqual(page.evaluate(TAB), cls.old)
        self.assertEqual((len(cls.old["rosters"]), cls.old["teams"], cls.old["scoring"]), (14, 14, "half_ppr"))
        self.assertNotEqual(cls.old["roster"]["BENCH"], PASTE["BENCH"])

    def start(self, tab):
        """A browser with the saved league, on Edit league in the tab that saved it or in a new one."""
        page = self.page()
        page.goto(f"{self.base}/setup.html", wait_until="domcontentloaded", timeout=60000)
        page.evaluate("""([l, s]) => { localStorage.clear(); sessionStorage.clear(); Object.assign(localStorage, l); Object.assign(sessionStorage, s); }""",
                      [self.local, self.session if tab == "same tab" else {}])
        self.edit(page)
        self.assert_league(page, self.old, self.old)
        return page

    def open_a_chat_league(self, page):
        token = page.evaluate("""() => DDF.link.encodeToken({v: 1, view: 'team', settings: {scoring: 'ppr', teams: 8, superflex: false, slots: [1, 2, 3, 1, 1, 4]},
            me: 0, teams: [{name: 'Chat One', players: ['Josh Allen']}, {name: 'Chat Two', players: ['Lamar Jackson']}]})""")
        self.go(page, f"team.html#s={token}")
        page.wait_for_function("() => DDF.engine.settings().teams === 8")

    def read_new(self, page):
        self.read(page, "espn-10team.txt", scoring="standard")
        teams = page.evaluate("() => DDF.state.get('pasted').teams")
        self.assertEqual(len(teams), 10)
        self.new = {"rosters": page.evaluate(ROSTERS, teams), "scoring": "standard", "teams": 10, "roster": {k: v for k, v in PASTE.items() if k != "teams"}}
        self.assertFalse([t for t, held in self.new["rosters"].items() if held == self.old["rosters"].get(t)], "the same team names, never the same rosters")

    def assert_league(self, page, saved, tab):
        """The saved copy, this tab, and what a tab opened now gets."""
        self.assertEqual(page.evaluate(SAVED), saved, "the saved copy")
        if saved is self.old:
            self.assertEqual(page.evaluate("() => localStorage['ddf.v2.workspaces']"), self.local["ddf.v2.workspaces"], "the saved league, untouched")
        if page.evaluate(ENGINE_LOADED):
            self.assertEqual(page.evaluate(TAB), tab, "this tab")

    def assert_come_back(self, page, want):
        """Close the tab and come back in a new one."""
        back = page.context.new_page()
        self.go(back, "team.html")
        self.assertEqual(back.evaluate(TAB), want, "a new tab")
        back.close()


class OneLeagueAtATime(TwoLeagues):
    """The table. Start: the tab the league was saved in, or a new tab that has only the saved copy. Exit from Add your
    league with the paste read. End. At each step the saved copy, this tab and a tab opened now ("come back in a new tab")
    are each one whole league: the old one (14 teams, Half PPR) or the new one (10 teams, 6 bench, Standard)."""

    # ---- exits: -> the league the reader has after it ----
    def exit_next(self, page):
        self.next_to(page, "settings.html")
        return self.new

    def exit_your_team(self, page):
        self.leave_by_the_wordmark(page)
        self.menu(page, "setup.html")
        page.locator(".setup-option").nth(1).click()
        self.assert_league(page, self.old, self.new)
        self.next_to(page, "settings.html")
        return self.old

    def exit_league_settings(self, page):
        self.leave_by_the_wordmark(page)
        self.assert_league(page, self.old, self.new)
        self.menu(page, "settings.html")
        return self.old

    def exit_reload(self, page):
        self.reload(page)
        return self.old

    def after(self, tab, leave):
        page = self.start(tab)
        self.read_new(page)
        self.assert_league(page, self.old, self.new)
        saved = getattr(self, leave)(page)
        self.assert_league(page, saved, self.new)
        self.assert_come_back(page, saved)
        return page, saved

    def looks_right_row(self, tab, leave):
        page, saved = self.after(tab, leave)
        if leave == "exit_reload":   # still on Add your league: Next, which goes by the team page
            self.next_to(page, "setup.html")
            self.assert_league(page, self.new, self.new)
            self.assert_come_back(page, self.new)
            self.next_to(page, "settings.html")
        self.next_to(page, "team.html")
        self.assert_league(page, self.new, self.new)
        self.assert_come_back(page, self.new)
        self.assertEqual(page.errors, [])

    def keep_row(self, tab, leave):
        page, saved = self.after(tab, leave)
        self.edit(page)
        self.keep(page)
        self.assert_league(page, saved, saved)   # after Next the new league is the reader's league
        self.assert_come_back(page, saved)
        self.assertEqual(page.errors, [])


def _rows():
    for tab in ("same tab", "new tab"):
        for leave in ("exit_next", "exit_your_team", "exit_league_settings", "exit_reload"):
            for end in ("looks_right_row", "keep_row"):
                def row(self, tab=tab, leave=leave, end=end):
                    getattr(self, end)(tab, leave)
                row.__doc__ = f"{tab}, {leave}, {end}"
                setattr(OneLeagueAtATime, f"test_{tab.replace(' ', '_')}_{leave}_{end}", row)
        # Close the tab: only "come back in a new tab" can follow (the paste, Keep my league and Looks right went with it).
        def close(self, tab=tab):
            page = self.start(tab)
            self.read_new(page)
            other = page.context.new_page()
            page.close()
            self.go(other, "team.html")
            self.assert_league(other, self.old, self.old)
        setattr(OneLeagueAtATime, f"test_{tab.replace(' ', '_')}_close", close)


_rows()


class OtherWritersWhileItWaits(TwoLeagues):
    """Everything else that changes a league or its settings, used before Next: it stays in this tab too."""

    def paste(self):
        page = self.start("same tab")
        self.read_new(page)
        return page

    def test_settings_team_in_view_and_rosters_changed_before_next_stay_in_this_tab(self):
        page = self.paste()
        self.go(page, "values.html")
        page.evaluate("""() => { const s = document.getElementById('set-scoring'); s.value = 'ppr'; s.dispatchEvent(new Event('change', {bubbles: true})); }""")
        page.wait_for_function("() => DDF.engine.settings().scoring === 'ppr'")
        tab = dict(self.new, scoring="ppr")
        self.assert_league(page, self.old, tab)
        self.assertTrue(page.evaluate("() => DDF.viewAs.set(3)"))
        self.assertEqual(page.evaluate("() => DDF.state.get('pasted').me"), 3)
        self.go(page, "teams.html")
        self.assert_league(page, self.old, tab)
        name = page.evaluate("() => DDF.state.get('pasted').teams[0].name")
        page.evaluate("""() => { const p = DDF.pastedLeague(); p.teams[0].name = 'Renamed'; DDF.state.set('pasted', p); DDF.setupEntry.bridge(p, {replace: true}); }""")
        tab = dict(tab, rosters={("Renamed" if k == name else k): v for k, v in tab["rosters"].items()})
        self.assert_league(page, self.old, tab)
        self.assert_come_back(page, self.old)
        self.edit(page)   # Next takes this tab's league as it stands now
        self.next_to(page, "setup.html")
        self.assert_league(page, tab, tab)
        self.assert_come_back(page, tab)
        self.assertEqual(page.errors, [])

    def test_settings_changed_in_another_tab_do_not_reach_the_waiting_league(self):
        page = self.start("new tab")
        self.read_new(page)
        page.evaluate("() => addEventListener('storage', e => { if (e.key === 'ddf.v2.league-settings') window.heard = true; })")   # after the engine's own
        other = page.context.new_page()
        self.go(other, "values.html")
        other.evaluate("() => DDF.engine.apply({teams: 12})")
        page.wait_for_function("() => window.heard")
        self.assertEqual(page.evaluate(TAB), self.new, "this tab: the paste's rosters and settings")
        self.keep(page)
        self.assertEqual(page.evaluate(TAB), dict(self.old, teams=12), "Keep my league: the saved league as it is now")
        self.assertEqual(page.errors, [])

    def test_a_league_from_espn_waits_the_same_way(self):
        for end in ("keep", "looks right"):
            with self.subTest(end=end):
                page = self.start("new tab")
                page.fill("#rosters", ESPN_DATA)
                page.evaluate("() => DDF.connectEntry.check(false, false)")
                page.wait_for_function("() => (DDF.state.get('pasted', null) || {}).source === 'espn'", timeout=30000)
                new = page.evaluate(TAB)
                self.assertEqual((len(new["rosters"]), new["teams"]), (12, 12))
                self.assertNotEqual(new["roster"], self.old["roster"])
                self.assert_league(page, self.old, new)
                self.leave_by_the_wordmark(page)
                self.menu(page, "setup.html")
                page.locator(".setup-option").nth(1).click()
                self.next_to(page, "settings.html")
                self.assert_league(page, self.old, new)
                self.assert_come_back(page, self.old)
                if end == "keep":
                    self.edit(page)
                    self.keep(page)
                    self.assert_league(page, self.old, self.old)
                else:
                    self.next_to(page, "team.html")
                    self.assert_league(page, new, new)
                    self.assert_come_back(page, new)
                self.assertEqual(page.errors, [])

    def test_editing_a_league_from_a_chat_link_leaves_the_saved_league_alone(self):
        page = self.start("new tab")
        self.open_a_chat_league(page)
        chat = [page.evaluate("() => sessionStorage.getItem('ddf:league')"), self.settings(page)]
        self.edit(page)
        self.read_new(page)
        self.assert_league(page, self.old, self.new)
        self.assert_come_back(page, self.old)
        self.keep(page)
        self.assertEqual([page.evaluate("() => sessionStorage.getItem('ddf:league')"), self.settings(page)], chat, "the chat league, rosters and settings")
        self.assertEqual(page.evaluate(SAVED), self.old)
        self.assertEqual(page.errors, [])

    def test_a_browser_that_cannot_keep_the_rosters_keeps_the_old_league_whole(self):
        page = self.paste()
        page.evaluate("""() => { const set = Storage.prototype.setItem;
            Storage.prototype.setItem = function (k, v) { if (k === 'ddf.v2.workspaces') throw new DOMException('full', 'QuotaExceededError'); return set.call(this, k, v); }; }""")
        self.next_to(page, "settings.html")
        self.assert_league(page, self.old, self.new)
        self.assert_come_back(page, self.old)
        self.assertEqual(page.errors, [])


class EveryWayToRead(TwoLeagues):
    """Which league's settings a read starts from, for each way to read a league, while another one waits. What the read shows
    goes on top of them. Editing and "Paste my league" start from the old league; "Paste rosters again" from the waiting one.
    Never from a league that was only read: the waiting one has 8 or 12 teams, and no other league here has them."""
    WAYS = ("paste", "paste that shows no settings", "team names fixed", "sleeper", "espn", "typed")

    def box(self, page, text):
        """The rosters box as if pasted, whichever platform is picked (its own steps may hide the box)."""
        page.evaluate("t => { const b = document.getElementById('rosters'); b.value = t; b.dispatchEvent(new Event('input', {bubbles: true})); }", text)

    def fail_to_read(self, page):
        """A copy of ESPN's data that is cut off: the league read before it is dropped."""
        self.box(page, ESPN_DATA[: len(ESPN_DATA) // 2])
        page.evaluate("() => DDF.connectEntry.check(false, false)")
        page.wait_for_function("() => !DDF.state.get('pasted', null)")

    def read_by(self, page, way):
        """-> the record"""
        stamp = "DDF.state.set('pasted', Object.assign(DDF.state.get('pasted', null) || {teams: []}, {seen: 1}))"
        if page.evaluate("() => !!DDF.state.get('pasted', null)"):
            page.evaluate(f"() => {{ {stamp}; }}")
        new = "() => { const p = DDF.state.get('pasted', null); return !!p && !p.seen && p.teams.length > 1 && p.source === %s; }"
        if way == "sleeper":
            page.click("[data-provider=sleeper]")
            page.fill("#league-ref", "")
            page.fill("#league-ref", SLEEPER_ID)
            page.click("#get-link")
            page.wait_for_function(new % "'sleeper'", timeout=30000)
        elif way == "typed":
            page.evaluate("() => { const t = document.getElementById('manual-toggle'); if (t.getAttribute('aria-expanded') !== 'true') t.click(); }")
            page.evaluate("""() => { const n = document.getElementById('manual-names'); n.value = 'Typed One\\nTyped Two'; n.dispatchEvent(new Event('input', {bubbles: true})); }""")
            page.wait_for_function("() => document.getElementById('manual-team').options.length === 2")
            for i, name in enumerate(("Josh Allen", "Lamar Jackson")):
                page.evaluate("""([i, name]) => { document.getElementById('manual-team').value = String(i); document.getElementById('find-player').value = name;
                    document.getElementById('manual-add').click(); }""", [i, name])
            page.wait_for_function("() => { const p = DDF.state.get('pasted', null); return !!p && p.source === 'manual' && p.teams.length === 2 && p.teams.every(t => t.players.length); }")
        elif way == "team names fixed":
            text = (FIX / "espn-10team.txt").read_text(encoding="utf-8")
            self.box(page, text)
            page.evaluate("""n => { document.getElementById('edit-names-input').value = n; document.getElementById('edit-names-go').click(); }""",
                          "\n".join(re.findall(r"^(.+) \(\d+-\d+-\d+\)$", text, re.M)))
            page.wait_for_function(new % "'paste'", timeout=30000)
        else:
            self.box(page, ESPN_DATA if way == "espn" else (FIX / {"paste": "espn-10team.txt", "yahoo": "yahoo-12team-superflex.txt"}.get(way, "espn-10team-partial.txt")).read_text(encoding="utf-8"))
            page.evaluate("() => DDF.connectEntry.check(false, false)")
            page.wait_for_function(new % ("'espn'" if way == "espn" else "'paste'"), timeout=30000)
        return json.loads(self.record(page))

    def wait_with(self, page, way):
        """Another league, read and waiting: Sleeper's, or one the next read can follow (names are fixed over a paste only)."""
        rec = self.read_by(page, {"sleeper": "espn", "team names fixed": "yahoo"}.get(way, "sleeper"))
        self.assertIn(rec["settingsWait"]["teams"], (8, 12))
        return rec["settingsWait"]

    def on_top_of(self, base, rec):
        """base, with what the league itself shows"""
        shown = rec.get("importSettings") or {}
        roster = dict(base["roster"], **(shown.get("roster") or {}))
        if shown:
            roster["SUPERFLEX"] = 1 if shown.get("superflex") else 0
        ps = rec.get("pasteSettings") or {}
        roster.update({k: v for k, v in (ps.get("roster") or {}).items() if v is not None})
        return {"scoring": shown.get("scoring") or base["scoring"], "teams": shown.get("teams") or ps.get("teams") or base["teams"], "roster": roster}

    def assert_settings(self, page, want):
        self.assertEqual(self.settings(page), want, "this tab")
        self.assertEqual(json.loads(self.record(page))["settingsWait"], want, "the waiting record")
        self.assertEqual(page.evaluate(SAVED), self.old, "the saved copy")

    def old_settings(self):
        return {k: self.old[k] for k in ("scoring", "teams", "roster")}

    def from_the_old_league(self, page):
        for way in self.WAYS:
            with self.subTest(way=way):
                self.wait_with(page, way)
                self.assert_settings(page, self.on_top_of(self.old_settings(), self.read_by(page, way)))
        self.assertEqual(page.errors, [])

    def test_editing_starts_from_the_league_being_replaced(self):
        self.from_the_old_league(self.start("new tab"))

    def test_paste_my_league_starts_from_the_saved_league(self):
        page = self.start("new tab")
        self.go(page, "connect.html")
        self.from_the_old_league(page)

    def again(self, page):
        """Edit teams > Paste rosters again, by its button."""
        self.go(page, "teams.html")
        page.click("#tm-again")
        page.wait_for_url("**/connect.html?edit=1&again=1", timeout=30000)
        self.loaded(page)

    def test_paste_again_starts_from_the_waiting_league(self):
        for way in self.WAYS:
            with self.subTest(way=way):
                page = self.start("new tab")
                waiting = self.wait_with(page, way)
                self.again(page)
                self.read_by(page, way)
                self.assert_settings(page, waiting)
                self.assertEqual(page.errors, [])

    def test_a_wrong_league_read_first_leaves_nothing_for_paste_again(self):
        page = self.start("new tab")
        self.read_by(page, "paste")
        waiting = self.settings(page)
        self.assertEqual(waiting["teams"], 10)
        self.again(page)
        self.assertEqual(self.read_by(page, "sleeper")["source"], "sleeper")
        rec = self.read_by(page, "paste that shows no settings")
        self.assert_settings(page, waiting)
        self.assertEqual(rec["scoring"], waiting["scoring"])

    def test_the_same_league_pasted_or_loaded_again_keeps_its_own_settings_to_the_end(self):
        """The review's path: read, leave without Next, Edit teams, Paste rosters again, the same league, Next, Looks right."""
        for way in ("paste", "sleeper"):
            with self.subTest(way=way):
                page = self.start("new tab")
                self.read_by(page, way)
                new = page.evaluate(TAB)
                self.assertEqual(new["teams"], {"paste": 10, "sleeper": 8}[way])
                self.assertEqual(new["roster"]["SUPERFLEX"], {"paste": 0, "sleeper": 1}[way])
                self.leave_by_the_wordmark(page)
                self.again(page)
                self.read_by(page, way)
                self.assert_league(page, self.old, new)
                if way == "sleeper":   # no team by the old one's name
                    self.next_to(page, "setup.html")
                    page.locator(".setup-option").first.click()
                self.next_to(page, "settings.html")
                self.assert_league(page, new, new)
                if way == "paste":
                    self.assertEqual(self.markers(page), FIELDS, "not checked by the reader yet, so still marked")
                    self.assertIn(WE_SET, self.notice(page))
                self.next_to(page, "team.html")
                self.assert_league(page, new, new)
                self.assert_come_back(page, new)
                self.assertEqual(page.errors, [])

    def test_back_then_next_again_leaves_the_settings_in_use_alone(self):
        """Next, a change on League settings, Back to this page as the browser kept it (see ReadFromTheBox), Next again: what
        the platform gave is not applied a second time, so the reader's change stays."""
        next_held = """() => { const a = document.getElementById('connect-next');
            a.addEventListener('click', e => e.preventDefault(), {once: true}); a.click(); }"""
        for start in (self.edit, self.again):
            for way in ("sleeper", "espn"):
                with self.subTest(start=start.__name__, way=way):
                    page = self.start("new tab")
                    start(page)
                    self.read_by(page, way)
                    page.evaluate(next_held)
                    self.assertNotIn("settingsWait", json.loads(self.record(page)))
                    page.evaluate("() => { DDF.engine.apply({teams: 10}); window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true})); }")
                    used = self.settings(page)
                    self.assertEqual(used["teams"], 10)
                    self.assertTrue(page.is_visible("#recognized"), "the read card is still there, with its Next")
                    page.evaluate(next_held)
                    self.assertEqual(self.settings(page), used)
                    self.assertEqual(page.errors, [])

    def test_keep_my_current_rosters_gives_back_the_waiting_league_and_keep_my_league_the_old_one(self):
        page = self.start("new tab")
        self.read_new(page)
        self.again(page)
        page.evaluate("() => DDF.engine.apply({teams: 12})")   # the reader's own change, before pasting again
        tab, record = dict(self.new, teams=12), self.record(page)
        self.assertEqual(page.evaluate(TAB), tab)
        self.again(page)
        record = self.record(page)
        rec = self.read_by(page, "paste")
        self.assertEqual(rec["settingsWait"]["teams"], 12, "paste again keeps the reader's change")
        self.assertNotIn("BENCH", rec["confirmed"])
        self.reload(page)
        self.keep(page)
        self.assertEqual(self.record(page), record, "the league this tab had before pasting again")
        self.assert_league(page, self.old, tab)
        self.edit(page)
        self.assertEqual(page.text_content("#entry-keep"), "Keep my league")
        self.keep(page)
        self.assert_league(page, self.old, self.old)
        self.assertEqual(page.errors, [])

    def test_a_dropped_league_leaves_nothing_for_the_next_read(self):
        """The review's public path: a Sleeper league, an ESPN copy that is cut off, then a paste that shows no settings, Next."""
        page = self.start("new tab")
        self.read_by(page, "sleeper")
        self.fail_to_read(page)
        self.assertEqual(self.settings(page), self.old_settings(), "the old league again")
        rec = self.read_by(page, "paste that shows no settings")
        want = self.on_top_of(self.old_settings(), rec)
        self.assert_settings(page, want)
        self.next_to(page, "settings.html")   # the old league's team is in it by name, so it is picked already
        saved = page.evaluate(SAVED)
        self.assertEqual({k: saved[k] for k in want}, want)
        self.assertEqual(len(saved["rosters"]), 10)
        self.assertEqual(page.errors, [])

    def test_a_chat_league_given_back_on_this_page_is_still_where_the_next_read_starts(self):
        page = self.start("new tab")
        self.open_a_chat_league(page)
        chat = self.settings(page)
        self.edit(page)
        self.read_by(page, "sleeper")
        self.fail_to_read(page)
        self.assertEqual(self.settings(page), chat)
        self.type_a_name(page)   # one typed team is no league yet: the chat league stays
        self.assertEqual(self.settings(page), chat)
        self.assert_settings(page, self.on_top_of(chat, self.read_by(page, "paste that shows no settings")))

    def test_a_typed_league_while_editing(self):
        for end in ("keep", "looks right"):
            with self.subTest(end=end):
                page = self.start("new tab")
                self.read_by(page, "typed")
                new = page.evaluate(TAB)
                self.assertEqual(sorted(new["rosters"]), ["Typed One", "Typed Two"])
                self.leave_by_the_wordmark(page)
                self.menu(page, "setup.html")
                page.locator(".setup-option").nth(1).click()
                self.next_to(page, "settings.html")
                self.assert_league(page, self.old, new)
                self.assert_come_back(page, self.old)
                if end == "keep":
                    self.edit(page)
                    self.keep(page)
                    self.assert_league(page, self.old, self.old)
                else:
                    self.next_to(page, "team.html")
                    self.assert_league(page, new, new)
                    self.assert_come_back(page, new)
                self.assertEqual(page.errors, [])

    def test_keep_and_a_typed_name_before_the_player_values_load(self):
        for act in ("keep", "typed name"):
            with self.subTest(act=act):
                page = self.start("new tab")
                self.read_new(page)
                # the data files never come; the player table is read with a blocking request, so that one does
                page.route(re.compile(r"\.json(\?|$)"), lambda r: r.continue_() if r.request.resource_type == "xhr" else None)
                page.goto(f"{self.base}/connect.html?edit=1", wait_until="domcontentloaded", timeout=60000)
                page.wait_for_selector("#entry-keep:not([hidden])", timeout=10000)
                self.assertEqual(page.evaluate("() => Promise.race([DDF.engine.ready.then(() => 'loaded'), Promise.resolve().then(() => 'loading')])"), "loading")
                page.evaluate("() => { window.stay = e => e.preventDefault(); document.getElementById('entry-keep').addEventListener('click', stay); }")
                if act == "keep":
                    page.click("#entry-keep")
                else:
                    self.type_a_name(page)
                self.assertIsNone(page.evaluate("() => DDF.state.get('pasted', null)"))
                self.assertEqual(page.errors, [])

    def type_a_name(self, page):
        page.evaluate("() => { const n = document.getElementById('manual-names'); n.value = 'Typed One'; n.dispatchEvent(new Event('input', {bubbles: true})); }")

    def test_start_fresh_while_a_league_waits_leaves_nothing(self):
        for where in ("connect.html?edit=1", "team.html"):
            with self.subTest(where=where):
                page = self.start("new tab")
                self.read_new(page)
                self.go(page, where)
                page.evaluate("() => DDF.startFresh.open()")
                page.click(".ddf-sf-go")
                page.wait_for_function("() => /connect(\\.html)?$/.test(location.pathname) && !location.search && document.readyState === 'complete'")
                self.loaded(page)
                self.assertEqual(self.stored(page), [None, None, None, None], "nothing was saved as the page closed")
                self.assertEqual(self.settings(page), page.evaluate("() => ({scoring: 'ppr', teams: DDF.engine.defaultTeams(), roster: DDF.engine.defaultRoster()})"))
                self.assertEqual(page.errors, [])


class PasteMyLeague(TwoLeagues):
    """Menu > "Paste my league" with a league saved: the same rule, with no edit and so no Keep my league. A saved league
    this tab did not write is replaced only when the reader says so on the team page."""

    def start(self, tab):
        page = super().start(tab)
        self.leave_by_the_wordmark(page)
        self.menu(page, "connect.html")
        self.assertTrue(page.is_hidden("#entry-keep"))
        self.read_new(page)
        self.assert_league(page, self.old, self.new)
        self.assert_come_back(page, self.old)
        return page

    def test_same_tab_league_settings_looks_right(self):
        page = self.start("same tab")
        self.leave_by_the_wordmark(page)
        self.menu(page, "settings.html")
        self.assert_league(page, self.old, self.new)
        self.next_to(page, "team.html")
        self.assert_league(page, self.new, self.new)
        self.assertEqual(page.errors, [])

    def test_same_tab_next(self):
        page = self.start("same tab")
        self.next_to(page, "settings.html")
        self.assert_league(page, self.new, self.new)
        self.assertEqual(page.errors, [])

    def test_the_box_cleared_gives_back_the_saved_league(self):
        page = self.start("new tab")
        page.fill("#rosters", "")
        self.assert_league(page, self.old, self.old)
        self.assertEqual(page.errors, [])

    def test_new_tab_next_then_replace_it(self):
        page = self.start("new tab")
        self.next_to(page, "setup.html")
        self.assert_league(page, self.old, self.new)
        page.click("#bridge-replace")
        self.assertEqual(page.text_content("#bridge-status"), "Done. Find a trade now uses these rosters.")
        self.assert_league(page, self.new, self.new)
        self.assert_come_back(page, self.new)
        self.next_to(page, "settings.html")
        self.assert_league(page, self.new, self.new)
        self.assertEqual(page.errors, [])

    def test_new_tab_next_then_keep_the_saved_league(self):
        page = self.start("new tab")
        self.next_to(page, "setup.html")
        page.click("#bridge-keep")
        self.next_to(page, "settings.html")
        self.assert_league(page, self.old, self.new)
        self.next_to(page, "team.html")   # Looks right: this tab's league, and the saved one is still the reader's other league
        self.assert_league(page, self.old, self.new)
        self.assert_come_back(page, self.old)
        self.edit(page)
        self.keep(page)
        self.assert_league(page, self.old, self.new)
        self.assertEqual(page.errors, [])


if __name__ == "__main__":
    unittest.main()
