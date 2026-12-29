"""Muse audit fixes in the browser (JEG-1796), on the built pages: dist/ (from app/next) and a public build made here.

1. JEG-1806: one typed team, with and without a saved league. Every reader (header chip, DDF.league, "Viewing as",
   Edit teams, Add your league) names the same league, and what was typed stays stored.
2. JEG-1809: the "Data updated" chip on Values is the data's own time in Central, on both builds.
3. JEG-1814: Find a player names a known status on both builds, and says nothing when the status is only inferred. A
   known free agent reads "Free agent" with no team, also when his row still has one.
4. JEG-1815: switching platform keeps a Sleeper username typed while ESPN was selected, clears one going to ESPN, and
   never looks a username up as an ESPN league. Typed, pasted, loaded, and after the Back button.

Chromium via Playwright; skipped with a notice where it is missing, an error where RENDER_TESTS_REQUIRED=1.
"""
from __future__ import annotations

import datetime
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_public_build import CELL, bps, built_site_ready

ROOT = Path(__file__).resolve().parents[1]
FX = ROOT / "tests" / "fixtures" / "sleeper"
LEAGUE_ID, USER = "100000000000000001", "alpha_user"
ESPN_LINK = "https://fantasy.espn.com/football/league?leagueId=123456"
LIVE = "() => document.body.classList.contains('values-live') && !!(window.DDFValues && DDFValues.find && DDFValues.D.length)"
ENGINE_READY = "() => window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls() && DDF.leagueMeta && DDF.viewAs"
LEAGUE_READY = ENGINE_READY + " && DDF.league && DDF.league.current && DDF.league.current()"
TODAY = "(() => { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); })()"
TYPED = {"v": 1, "source": "manual", "site": "manual", "me": None,
         "teams": [{"name": "Typed Team", "players": [{"name": "Puka Nacua", "key": "1370", "pos": "WR", "team": "LA"}], "unmatched": []}]}
SAVED = {"v": 1, "activeId": "L1", "workspaces": [{"id": "L1", "name": "Saved League", "settings": None, "myTeamId": "t1", "teams": [
    {"id": "t1", "name": "Fourth Down Club", "entries": [{"key": "869", "name": "Josh Allen", "pos": "QB"}]},
    {"id": "t2", "name": "Hail Marys", "entries": [{"key": "2227", "name": "Jahmyr Gibbs", "pos": "RB"}]}]}]}


def seed(typed=True, saved=False) -> str:
    out = "(() => { if (sessionStorage.getItem('ddf:seeded')) return; sessionStorage.setItem('ddf:seeded', '1');"
    if typed:
        out += f" sessionStorage.setItem('ddf:pasted', JSON.stringify(Object.assign({json.dumps(TYPED)}, {{enteredAt: {TODAY}}})));"
    if saved:
        out += f" localStorage.setItem('ddf.v2.workspaces', {json.dumps(json.dumps(SAVED))});"
    return out + " })()"


def central(iso: str) -> str:
    t = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ZoneInfo("America/Chicago"))
    return f"Data updated {t:%b} {t.day}, {t.hour % 12 or 12}:{t:%M} {'AM' if t.hour < 12 else 'PM'}"


def setUpModule():
    _render_env.ensure_built()


class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import Error as PlaywrightError, sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        cls._pwcm = sync_playwright()
        cls.pw = cls._pwcm.__enter__()
        cls.addClassCleanup(cls._pwcm.__exit__, None, None, None)
        try:
            cls.browser = cls.pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
        except PlaywrightError as exc:
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc
        cls.addClassCleanup(cls.browser.close)

    @classmethod
    def site(cls, directory=DIST):
        server = serve(directory)
        base = server.__enter__()
        cls.addClassCleanup(server.__exit__, None, None, None)
        return base

    def page(self, width=1280, script=None, tz=None):
        context = self.browser.new_context(viewport={"width": width, "height": 900}, **({"timezone_id": tz} if tz else {}))
        self.addCleanup(context.close)
        page = context.new_page()
        page.calls, page.errors = [], []
        page.on("pageerror", lambda e: page.errors.append(str(e)))

        def other(route):
            page.calls.append(route.request.url)
            route.abort()

        def sleeper(route):
            page.calls.append(route.request.url)
            path, hdr = route.request.url.split("/v1/", 1)[1], {"Access-Control-Allow-Origin": "*"}
            bodies = {f"league/{LEAGUE_ID}": "league.json", f"league/{LEAGUE_ID}/users": "users.json", f"league/{LEAGUE_ID}/rosters": "rosters.json",
                      "state/nfl": "state.json", f"user/{USER}": "user.json"}
            if path.startswith("user/u1/leagues/nfl/"):
                return route.fulfill(status=200, body=json.dumps(json.loads((FX / "user-leagues.json").read_text())[:1]), content_type="application/json", headers=hdr)
            if path not in bodies:
                return route.fulfill(status=404, body="null", content_type="application/json", headers=hdr)
            route.fulfill(status=200, body=(FX / bodies[path]).read_text(), content_type="application/json", headers=hdr)

        page.route(lambda u: not u.startswith("http://127.0.0.1"), other)
        page.route("https://api.sleeper.app/v1/**", sleeper)
        if script:
            page.add_init_script(script)
        return page


class OneTypedTeamTest(Browser):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.base = cls.site()

    def open(self, page, path, ready=ENGINE_READY):
        page.goto(f"{self.base}/{path}", wait_until="networkidle", timeout=60000)
        page.wait_for_function(ready, timeout=60000)

    READ = """() => ({info: DDF.leagueMeta.info(), viewAs: (DDF.viewAs.read() || {}).names || null, chip: (document.querySelector('header .ddf-chip-t') || {}).textContent || null,
      league: DDF.league && DDF.league.current && DDF.league.current() ? {source: DDF.league.current().source, teams: DDF.league.current().teams.map(t => t.name)} : null,
      typed: (JSON.parse(sessionStorage.getItem('ddf:pasted')) || {teams: []}).teams.map(t => [t.name, t.players.length])})"""

    def test_with_a_saved_league_every_page_reads_the_saved_one(self):
        for path, ready in (("team.html", LEAGUE_READY), ("find.html", LEAGUE_READY), ("values.html", ENGINE_READY), ("teams.html", ENGINE_READY)):
            with self.subTest(page=path):
                page = self.page(script=seed(saved=True))
                self.open(page, path, ready)
                got = page.evaluate(self.READ)
                self.assertEqual(("saved", "Saved League"), (got["info"]["source"], got["info"]["name"]))
                self.assertEqual(["Fourth Down Club", "Hail Marys"], got["viewAs"])
                self.assertIn("Saved League", got["chip"])
                if got["league"]:
                    self.assertEqual({"source": "saved", "teams": ["Fourth Down Club", "Hail Marys"]}, got["league"])
                self.assertEqual([["Typed Team", 1]], got["typed"], "what was typed stays stored")
                self.assertEqual([], page.errors)
        self.assertIn("Fourth Down Club", page.text_content("#tm-teams"))
        self.assertNotIn("Typed Team", page.text_content("#tm-teams"))

    def test_the_typed_team_is_still_on_add_your_league(self):
        for saved in (False, True):
            with self.subTest(saved=saved):
                page = self.page(script=seed(saved=saved))
                self.open(page, "connect.html")
                self.assertEqual("Typed Team", page.input_value("#manual-names"))
                self.assertEqual("false" if saved else "true", page.get_attribute(".ddf-actionbar__next", "aria-disabled"),
                                 "one typed team is not enough to move on; a saved league is")
                self.assertEqual([], page.errors)

    def test_without_a_saved_league_edit_teams_knows_the_entry_date(self):
        page = self.page(script=seed())
        self.open(page, "teams.html")
        self.assertIn("today", page.text_content("#tm-fresh-title"))
        self.assertIn("Typed Team", page.text_content("#tm-teams"))
        got = page.evaluate(self.READ)
        self.assertEqual(("pasted", ["Typed Team"]), (got["info"]["source"], got["viewAs"]))
        self.assertEqual([], page.errors)


class SwitchingPlatformTest(Browser):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.base = cls.site()

    def connect(self):
        page = self.page()
        page.goto(f"{self.base}/connect.html", wait_until="networkidle", timeout=60000)
        page.wait_for_function(ENGINE_READY + " && DDF.sleeper", timeout=60000)
        page.calls.clear()
        return page

    def espn_calls(self, page):
        return [u for u in page.calls if "espn" in u or "yahoo" in u]

    def paste(self, page, text):
        page.click("#league-ref")
        page.eval_on_selector("#league-ref", """(el, t) => { el.dispatchEvent(new ClipboardEvent('paste', {bubbles: true, cancelable: true}));
            el.value = t; el.dispatchEvent(new Event('input', {bubbles: true})); }""", text)

    def test_a_username_typed_or_pasted_before_tapping_sleeper_loads_the_league(self):
        for how in ("typed", "pasted"):
            with self.subTest(how=how):
                page = self.connect()
                self.assertEqual("true", page.get_attribute("[data-provider=espn]", "aria-pressed"), "ESPN is preselected")
                if how == "typed":
                    page.click("#league-ref")
                    page.keyboard.type(USER)
                else:
                    self.paste(page, USER)
                page.click("[data-provider=sleeper]")
                self.assertEqual(USER, page.input_value("#league-ref"))
                page.click("#get-link")
                page.wait_for_selector("#recognized:not([hidden])", timeout=20000)
                self.assertIn("Gridiron Test League", page.text_content("#link-result"))
                self.assertEqual([], self.espn_calls(page), "the username is never looked up on ESPN")
                self.assertEqual([], page.errors)

    def test_a_sleeper_username_is_never_looked_up_on_espn(self):
        page = self.connect()
        page.click("[data-provider=sleeper]")
        page.click("#league-ref")
        page.keyboard.type("jeremy12345")
        page.click("[data-provider=espn]")
        self.assertEqual("", page.input_value("#league-ref"))
        page.click("[data-provider=sleeper]")
        page.click("[data-provider=espn]")
        page.wait_for_timeout(800)
        self.assertEqual([], self.espn_calls(page))
        self.assertEqual([], page.errors)

    def test_an_espn_id_or_link_does_not_follow_to_sleeper(self):
        for value in ("12345678", ESPN_LINK):
            with self.subTest(value=value):
                page = self.connect()
                page.fill("#league-ref", value)
                page.click("[data-provider=sleeper]")
                self.assertEqual("", page.input_value("#league-ref"))
        page = self.connect()
        page.fill("#league-ref", "12345678")
        page.click("[data-provider=yahoo]")
        self.assertEqual("12345678", page.input_value("#league-ref"), "a league number fits ESPN and Yahoo alike")

    def test_back_button_keeps_the_league_and_a_username_typed_again(self):
        page = self.connect()
        page.fill("#league-ref", USER)
        page.click("[data-provider=sleeper]")
        page.click("#get-link")
        page.wait_for_selector("#recognized:not([hidden])", timeout=20000)
        before = page.evaluate("sessionStorage.getItem('ddf:pasted')")
        page.goto(f"{self.base}/settings.html", wait_until="networkidle", timeout=60000)
        page.go_back(wait_until="networkidle")
        page.wait_for_function(ENGINE_READY + " && DDF.sleeper", timeout=60000)
        self.assertEqual(before, page.evaluate("sessionStorage.getItem('ddf:pasted')"), "the loaded league is still there")
        page.click("[data-provider=espn]")
        page.fill("#league-ref", USER)
        page.click("[data-provider=sleeper]")
        self.assertEqual(USER, page.input_value("#league-ref"))
        self.assertEqual([], self.espn_calls(page))
        self.assertEqual([], page.errors)


class ValuesOnBothBuildsTest(Browser):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        reason = built_site_ready()
        if reason:
            raise _render_env.unavailable(reason)
        tmp = Path(tempfile.mkdtemp(prefix="muse-public-"))
        cls.addClassCleanup(shutil.rmtree, tmp, ignore_errors=True)
        cls.public = bps.build(DIST, tmp / "dist-public", cells=[CELL], cache=None, receipt=None)
        cls.bases = {"normal": cls.site(), "public": cls.site(cls.public)}
        cls.rows = None

    def values(self, build, **kw):
        page = self.page(**kw)
        page.goto(f"{self.bases[build]}/values.html", wait_until="domcontentloaded", timeout=90000)
        page.wait_for_function(LIVE, timeout=60000)
        return page

    def baked(self):
        """The engine's own rows: key, status, label, inferred, team."""
        page = self.values("normal")
        return page.evaluate("""() => DDF.engine.controls().getAllRows().filter(r => ['QB','RB','WR','TE'].includes(r.pos)).map(r => ({key: String(r.player_key),
          name: r.name, status: r.roster_status, label: r.roster_status_label, inferred: !!r.roster_status_inferred, team: r.team || ''}))""")

    def test_data_updated_is_the_datas_time_in_central(self):
        page = self.values("normal", tz="Asia/Tokyo")
        built_at = page.evaluate("() => window.TradeValueProductData.getSnapshot().built_at")
        self.assertEqual(central(built_at), page.inner_text("#vchip-updated"))
        grid = json.loads((self.public / "data" / "grid.json").read_text(encoding="utf-8"))
        self.assertEqual(central(built_at), central(grid["as_of"]), "both builds state the same data")
        page = self.values("public", tz="Asia/Tokyo")
        self.assertEqual(central(grid["as_of"]), page.inner_text("#vchip-updated"))

    def test_the_chip_leaves_the_customize_menu_on_screen(self):
        """The longer chip row pushed Customize to the left at tablet widths and its menu opened off the screen."""
        for build in self.bases:
            for width in (375, 768, 900, 1024, 1280):
                with self.subTest(build=build, width=width):
                    page = self.values(build, width=width)
                    page.evaluate("document.getElementById('vchip-sf').hidden = false")   # the longest row: superflex
                    self.assertTrue(page.is_visible("#vchip-updated"))
                    page.click(".values-more > summary")
                    left, right, scroll = page.evaluate("""() => { const b = document.querySelector('.values-more .menu-panel').getBoundingClientRect();
                      return [b.left, b.right, document.documentElement.scrollWidth]; }""")
                    self.assertGreaterEqual(left, 0)
                    self.assertLessEqual(right, width)
                    self.assertLessEqual(scroll, width)

    def test_status_is_named_only_when_known(self):
        seen = set(self.values("normal").evaluate("() => DDFValues.D.map(p => String(p.key))"))
        rows = [{**r, "team": r["team"].replace("—", "")} for r in self.baked() if r["key"] in seen]   # the normal build writes a blank team as a dash
        first = lambda ok: next((r for r in rows if ok(r)), None)
        kinds = {
            "a known status": first(lambda r: r["status"] == "injured_reserve" and not r["inferred"]),
            "a free agent still listed with a team": first(lambda r: r["status"] == "free_agent" and r["team"]),
            "a team and no status, as a new signing has (JEG-2166)": first(lambda r: r["status"] is None and r["team"]),
            "an inferred status": first(lambda r: r["status"] == "practice_squad" and r["inferred"]),
            "an active player": first(lambda r: r["status"] == "active_roster")}
        for kind in ("a known status", "a team and no status, as a new signing has (JEG-2166)", "an active player"):
            self.assertTrue(kinds[kind], f"vacuous: no priced player with {kind}")
        for build in self.bases:
            page = self.values(build)
            on_page = set(page.evaluate("() => DDFValues.D.map(p => String(p.key))"))
            for kind, r in kinds.items():
                with self.subTest(build=build, kind=kind):
                    if not r or r["key"] not in on_page:
                        self.skipTest(f"no player on the page with {kind}")
                    page.evaluate("k => DDFValues.find.pick(DDFValues.D.find(p => String(p.key) === k).key)", r["key"])
                    page.wait_for_function("n => (document.getElementById('vfind-name') || {textContent: ''}).textContent.includes(n)", arg=r["name"])
                    free = r["status"] == "free_agent"
                    named = r["status"] not in (None, "active_roster") and not r["inferred"] and not free
                    self.assertEqual([r["label"]] if named else [], page.locator(".vfind-rs").all_inner_texts(), r)
                    want = ["Free agent"] if free else [r["team"], r["label"]] if named else [r["team"]]
                    line = page.inner_text(".vfind-ctx").split(" · ")
                    self.assertEqual(want, line[:len(want)], r)
                    self.assertTrue(line[len(want)].startswith("WEEK"), f"nothing else before the week: {line}")
            for blank in ("", "—", "PIT"):   # JEG-2166: a free agent's row has no team; the public build writes "", the normal one a dash; an old team is not shown either
                with self.subTest(build=build, blank=blank):
                    page.evaluate("""t => { const p = DDFValues.D.find(p => p.ddf > 1); p.rs = 'Free agent'; p.team = t; DDFValues.find.pick(p.key); }""", blank)
                    self.assertTrue(page.inner_text(".vfind-ctx").startswith("Free agent · WEEK"), page.inner_text(".vfind-ctx"))
                    self.assertEqual(0, page.locator(".vfind-rs").count())
            self.assertEqual([], page.errors)

    def test_the_pasted_league_is_null_when_storage_is_blocked(self):
        """Reading either storage throws (JEG-2161): DDF.pastedLeague() and every page that asks it carry on without a league."""
        block = ("for (const k of ['localStorage', 'sessionStorage']) Object.defineProperty(window, k,"
                 " {get() { throw new DOMException('denied', 'SecurityError'); }});")
        for build, pages in (("public", ("settings.html", "connect.html", "setup.html", "teams.html", "team.html", "values.html")), ("normal", ("settings.html",))):
            for name in pages:
                with self.subTest(build=build, page=name):
                    page = self.page(script=block)
                    page.goto(f"{self.bases[build]}/{name}", wait_until="load", timeout=60000)
                    page.wait_for_function("() => window.DDF && DDF.pastedLeague", timeout=20000)
                    self.assertEqual([None, False], page.evaluate("[DDF.pastedLeague(), DDF.pastedReady()]"))
                    page.wait_for_timeout(500)
                    if build == "public":   # only the public pages promise to work without storage
                        self.assertIsNone(page.evaluate("DDF.leagueMeta.info()"))
                        self.assertIsNone(page.evaluate("DDF.viewAs.read()"))
                        self.assertEqual([], page.errors)

    def test_a_free_agent_in_the_cards_list_has_no_team_either(self):
        for build in self.bases:
            with self.subTest(build=build):
                page = self.values(build)
                # Two players next to each other above 0.0, made free agents whose rows still have a team.
                me, other = page.evaluate("""() => { const a = DDFValues.D.filter(p => p.team && ['QB','RB','WR','TE'].includes(p.pos) && Math.round(p.ddf * 10) > 0).sort((x, y) => y.ddf - x.ddf).slice(5, 7);
                  a.forEach(p => { p.rs = 'Free agent' }); DDFValues.find.pick(a[0].key); return a.map(p => ({key: String(p.key), team: p.team})); }""")
                page.click("#vfind-card [data-band='10']")
                page.wait_for_selector("#vfind-card .vfind-self")
                self.assertTrue(page.inner_text(".vfind-self .vfind-meta").startswith("Free agent · #"))
                row = page.locator(f"#vfind-card .vfind-rows button[data-key='{other['key']}']")
                self.assertTrue(row.locator(".vfind-meta").inner_text().startswith("Free agent · #"))
                self.assertIn(", free agent, DDF Value", row.get_attribute("aria-label"))


if __name__ == "__main__":
    unittest.main()
