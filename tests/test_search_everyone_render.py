"""JEG-1505 step 1: search boxes and pick lists find every player we hold, also the ones no chart or projection prices.

Jeremy, 2026-11-04: "We need a way of including all unretired players in the universe as there will always be a few per
season that reenter the picture." players.json held them; the live pages searched only the priced rows.

The players are chosen by rule from the build under test (three with a roster status, those on injured reserve first, one
free agent and one with no status, whichever of these the week has), never by name, so a data update cannot empty the test. Each test checks one promise:
  - a search finds them, after every priced player, once, and shows DDF Value 0.0, dashes and the reason;
  - they are in no value list, league total or suggestion;
  - a priced player with the same name always wins in a pick list, and the league paste reads as before.
"""
from __future__ import annotations

import json
import re
import unittest

from tests import _render_env
from tests._dist_server import serve
from tests.test_team_engine_parity import seed_script
from tests.test_waiver_open_spots import sized_league

ENGINE = "() => window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls()"
VALUES = "() => window.DDFValues && DDFValues.D.length && DDFValues.find"
# {name, key, pos, team, status, why} of the chosen players, from the engine's own search (on main too), so the choice does
# not depend on the code under test.
CHOOSE = r"""() => {
  const C = DDF.engine.controls(), rows = C.getAllRows(), priced = new Set(rows.map(r => r.player_key)), all = new Map();
  'aeiouy'.split('').forEach(q => C.searchPlayers(q, {limit: 5000}).forEach(r => { if (!priced.has(r.player_key)) all.set(r.player_key, r); }));
  const list = [...all.values()].filter(r => /^[A-Z][a-z]+ [A-Z][a-z]{3,}$/.test(r.name)
    && !rows.some(p => p.name.split(' ').pop() === r.name.split(' ').pop())).sort((a, b) => a.player_key - b.player_key);
  const take = (n, f) => list.filter(f).slice(0, n), st = s => r => r.roster_status === s;
  const ir = list.filter(st('injured_reserve')), other = list.filter(r => r.roster_status && !ir.includes(r) && r.roster_status !== 'free_agent');
  const held = ir.concat(other, list.filter(st('free_agent'))).slice(0, 3), rest = f => take(1, r => !held.includes(r) && f(r));
  return held.concat(rest(st('free_agent')), rest(r => !r.roster_status))
    .map(r => ({name: r.name, key: String(r.player_key), pos: r.pos, team: r.team, status: r.roster_status, why: r.unpriced_reason}));
}"""
# My team by rule, from the engine's own list: the starting spots, then the four best players left, all far above 0.0 in
# any week. It starts a dozen places down, so the two best players are free. A name two priced players share is passed over.
TEAM_BY_RULE = r"""
  const shape = TradeValueCurveControls.getRosterShape(), count = new Map(), team = [];
  DDF.engine.players().forEach(p => count.set(p.n, (count.get(p.n) || 0) + 1));
  const all = DDF.engine.players().filter(p => count.get(p.n) === 1 && p.n.length >= 5).sort((a, b) => b.ddf - a.ddf), left = all.slice(12);
  const take = (n, f) => { for (let i = 0; i < n; i++) team.push(left.splice(left.findIndex(f), 1)[0]); };
  ['QB', 'RB', 'WR', 'TE'].forEach(pos => take(shape[pos] || 0, p => p.pos === pos));
  take(shape.FLEX || 0, p => p.pos !== 'QB'); take(shape.SUPERFLEX || 0, () => true);
  const starters = team.slice(), bench = left.slice(0, 4);"""
MY_TEAM = "() => {" + TEAM_BY_RULE + r"""
  return starters.concat(bench).map(p => ({name: p.n, key: p.key, pos: p.pos, team: p.team || '', slot: '', line: p.n}));
}"""
WAIVER_LINES = "() => {" + TEAM_BY_RULE + r"""
  const free = all.slice(0, 2), line = p => p.n + ' · ' + p.pos;
  return {mine: starters.map(line), free: free.map(line), freeKeys: free.map(p => p.key), bench: line(bench[0]), benchKey: bench[0].key};
}"""
# An unpriced player for the public build, by rule: one whose surname no priced player has, with a roster status if there is one.
PUBLIC_PLAYER = r"""() => {
  const last = n => n.split(' ').pop().normalize('NFD').replace(/[^A-Za-z]/g, ''), taken = new Set(DDF.engine.players().map(p => last(p.n)));
  const list = DDF.engine.unpriced().filter(p => /^[A-Z][a-z]+ [A-Z][a-z]{3,}$/.test(p.n) && !taken.has(last(p.n))), p = list.find(p => p.row.offRosterStatus) || list[0];
  return {name: p.n, key: p.key, pos: p.pos};
}"""
BOARD = r"""() => ({
  drop: (document.querySelector('#wv-roster input:checked') || {}).value || null, text: document.querySelector('#wv-adds').innerText,
  groups: [...document.querySelectorAll('#wv-roster > *')].map(e => e.matches('.wv-group') ? e.textContent : e.querySelector('input').value),
  adds: [...document.querySelectorAll('#wv-adds [data-pick]')].map(b => b.dataset.pick), suggested: !!document.querySelector('#wv-roster .wv-sugg-tag'),
})"""


def check_waiver_drop(case, page, p):
    """Add from waivers with an unpriced player ({name, key, pos}): as the only bench player, as the chosen drop, and as an add."""
    page.wait_for_function("() => DDF.engine.players().length > 100", timeout=60000)   # the values come after the page
    lines = page.evaluate(WAIVER_LINES)
    him = f"{p['name']} · {p['pos']}"

    def paste(roster, free):
        page.evaluate("() => { document.querySelector('#wv-roster-entry').open = true; const e = document.querySelector('#wv-entry'); if (e.hidden) document.querySelector('#wv-open-entry').click(); }")
        for box, button, rows in (("#wv-roster-paste", "#wv-roster-add", roster), ("#wv-paste", "#wv-paste-add", free)):
            if rows:
                page.evaluate("() => { document.querySelector('#wv-roster-entry').open = true; }")
                page.fill(box, "\n".join(rows))
                page.click(button)

    paste(lines["mine"] + [him], lines["free"])
    for reloaded in (False, True):
        if reloaded:   # the page opens with starters plus this one player
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector("#wv-adds li", timeout=60000)
        got = page.evaluate(BOARD)
        case.assertEqual(got["drop"], p["key"], "the only bench player is the suggested drop")
        case.assertTrue(got["suggested"])
        case.assertEqual(got["groups"][:3], ["Bench · DDF", p["key"], "Starters · DDF"])
        case.assertNotIn("No DDF Value", got["text"])
        case.assertEqual(sorted(got["adds"]), sorted(lines["freeKeys"]), "every add has its button")
    paste([lines["bench"]], [])
    page.check(f'#wv-roster input[value="{lines["benchKey"]}"]')
    page.check(f'#wv-roster input[value="{p["key"]}"]')
    got = page.evaluate(BOARD)
    case.assertEqual((got["drop"], sorted(got["adds"])), (p["key"], sorted(lines["freeKeys"])))
    case.assertNotIn("No DDF Value", got["text"])
    page.click(f'#wv-adds [data-pick="{lines["freeKeys"][0]}"]')
    case.assertIn(p["name"], page.input_value("#claim"))
    page.click("#wv-confirm")   # he is an available player now: worth 0.0, so evaluated and no gain
    got = page.evaluate(BOARD)
    case.assertIn(p["key"], got["adds"])
    case.assertNotIn("No DDF Value", got["text"])


PASTED = "() => JSON.parse(sessionStorage.getItem('ddf:pasted'))"


def check_my_league_adds_him(case, page, p):
    """JEG-2218, My league: a confirmed add no source prices joins the bench, not the starters, and is then the suggested drop."""
    page.evaluate("p => DDF.state.set('available', {players: [{n: p.name, pos: p.pos}]})", p)   # as entered on Waivers
    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("#wv-adds [data-pick]", timeout=60000)
    page.click(f'#wv-adds [data-pick="{p["key"]}"]')
    page.click("#wv-confirm")
    got = page.evaluate(BOARD)
    groups = got["groups"]
    case.assertIn("Starters · DDF", groups)
    case.assertLess(groups.index(p["key"]), groups.index("Starters · DDF"), "listed under Starters")
    case.assertEqual(got["drop"], p["key"])


def setUpModule():
    _render_env.ensure_built()


class SearchEveryoneTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright, Error as PlaywrightError
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        cls._serve = serve()
        cls.base = cls._serve.__enter__()
        cls.addClassCleanup(cls._serve.__exit__, None, None, None)
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        exe = _render_env.chromium_executable(cls.pw)
        try:
            cls.browser = cls.pw.chromium.launch(args=_render_env.HERMETIC_ARGS, **({"executable_path": exe} if exe else {}))
        except PlaywrightError as exc:
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc
        cls.addClassCleanup(cls.browser.close)
        ctx = cls.browser.new_context()
        page = ctx.new_page()
        page.goto(cls.base + "/values.html", wait_until="domcontentloaded")
        page.wait_for_function(ENGINE, timeout=90000)
        cls.players = page.evaluate(CHOOSE)
        cls.team = page.evaluate(MY_TEAM)
        ctx.close()

    def open(self, name, league=None, width=1280):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900}, reduced_motion="reduce")
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.route(lambda url: not url.startswith(self.base), lambda route: route.abort())
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        if league:
            page.add_init_script(seed_script(league))
        page.goto(f"{self.base}/{name}", wait_until="domcontentloaded")
        page.wait_for_function(VALUES if name.startswith("values.html") else ENGINE, timeout=90000)
        return page

    def fits(self, page):
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0, "sideways scroll")
        self.assertEqual(self.errors, [])

    def test_the_week_has_players_to_find(self):
        self.assertGreaterEqual(len(self.players), 3, "no unpriced players by the rule: check CHOOSE against the data")
        self.assertTrue(self.players[0]["status"], "no unpriced player has a roster status")

    def test_an_injured_reserve_player_says_so(self):
        p = self.players[0]
        if p["status"] != "injured_reserve":
            self.skipTest("no unpriced player is on injured reserve this week (expected in the off-season)")
        page = self.open("values.html#player=" + p["key"])
        page.wait_for_selector("#vfind-why", timeout=60000)
        self.assertEqual(page.text_content("#vfind-card .vfind-rs"), "Injured reserve")
        self.assertTrue(page.text_content("#vfind-why").startswith("Injured reserve"))

    def test_engine_keeps_them_out_of_every_list(self):
        page = self.open("find.html", sized_league(13))
        out = page.evaluate("""keys => { const E = DDF.engine, U = E.unpriced(), priced = new Set(E.players().map(p => p.key));
          return {missing: keys.filter(k => !U.some(p => p.key === k)), both: U.filter(p => priced.has(p.key)).length, twice: U.length - new Set(U.map(p => p.key)).size,
            ddf: [...new Set(U.map(p => p.ddf))], noReason: U.filter(p => !/No chart or projection prices this player\\.$/.test(p.why)).length,
            numbers: U.filter(p => ['cbs','usat','fp','fc','espn','cbsros','razzball','vaw'].some(k => p[k] !== null)).length,
            asPriced: keys.filter(k => E.player(k) !== null), rows: E.controls().getAllRows().filter(r => keys.includes(String(r.player_key))).length,
            waivers: DDF.league.current().waivers.filter(r => keys.includes(r.key)).length}; }""", [p["key"] for p in self.players])
        self.assertEqual(out, {"missing": [], "both": 0, "twice": 0, "ddf": [0], "noReason": 0, "numbers": 0, "asPriced": [], "rows": 0, "waivers": 0})

    def test_a_saved_override_on_one_is_ignored(self):
        page = self.open("values.html")
        out = page.evaluate("""key => { const E = DDF.engine, before = JSON.stringify(E.players()); E.overrides.set(key, 12);
          const p = E.unpriced().find(p => p.key === key), out = [p.ddf, p.base, !!p.ov, JSON.stringify(E.players()) === before]; E.overrides.remove(key); return out; }""", self.players[0]["key"])
        self.assertEqual(out, [0, 0, False, True])

    def test_values_find_a_player(self):
        for width in (1280, 375):
            page = self.open("values.html", width=width)
            for p in self.players:
                with self.subTest(width=width, status=p["status"]):
                    page.fill("#vfind-q", p["name"])
                    page.wait_for_selector(f'#vfind-list button[data-key="{p["key"]}"]', timeout=10000)
                    self.assertEqual(page.locator("#vfind-list button[data-key]").count(), 1)
                    page.press("#vfind-q", "Enter")
                    page.wait_for_function("n => document.querySelector('#vfind-card:not([hidden]) #vfind-name')?.textContent.includes(n)", arg=p["name"], timeout=10000)
                    stats = page.locator("#vfind-card .vfind-stats dd").all_text_contents()
                    self.assertEqual(stats, ["0.0\u202fDD", "—", "—", "—"])
                    self.assertEqual(page.text_content("#vfind-why"), p["why"] or "No chart or projection prices this player.")
                    self.fits(page)
            # a reload or a shared address opens the same card
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector("#vfind-why", timeout=60000)

    def test_values_search_lists_priced_players_first(self):
        page = self.open("values.html")
        p = self.players[0]
        out = page.evaluate("""last => { const f = DDFValues.find.find, U = new Set(DDFValues.unpriced().map(p => p.key)), text = last.slice(0, 2);
          const hits = f(text).hits.map(p => U.has(p.key)), first = hits.indexOf(true);
          return {found: first >= 0, mixed: first >= 0 && hits.slice(first).includes(false), keys: f(text).hits.length - new Set(f(text).hits.map(p => p.key)).size}; }""", p["name"].split()[1])
        self.assertEqual(out, {"found": True, "mixed": False, "keys": 0})

    def test_values_table_search(self):
        page = self.open("values.html")
        page.wait_for_selector("#rows tr[data-i]")
        before = page.inner_text("#rows")
        for p in self.players:
            page.fill("#search", p["name"].lower())
            rows = page.locator("#rows tr[data-i]")
            self.assertEqual(rows.count(), 1, p)
            cells = [c.strip() for c in rows.first.locator("td.num").all_text_contents()]
            self.assertEqual(cells[0], "0.0\u202fDD", cells)
            self.assertFalse([c for c in cells[1:] if c not in ("—", "n/a")], cells)
            self.assertEqual(rows.first.locator("td.pl").get_attribute("title"), p["why"] or "No chart or projection prices this player.")
        page.fill("#search", "")
        self.assertEqual(page.inner_text("#rows"), before, "the table without a search is the priced players, as before")
        self.fits(page)

    def test_build_a_trade(self):
        p = self.players[0]
        for width in (1280, 375):
            page = self.open("build.html?mode=any", width=width)
            page.fill("#any-get-search", p["name"])
            page.click(f'#any-get-results button[data-add="{p["key"]}"]', timeout=20000)
            chosen = page.inner_text("#any-get-chosen")
            self.assertIn(p["name"], chosen)
            self.assertIn("DDF 0.00", chosen)
            self.assertIn(p["why"] or "No chart or projection prices this player.", chosen)
            self.fits(page)
        page = self.open("build.html?mode=any&get=" + p["name"].replace(" ", "%20"))
        page.wait_for_function("n => document.querySelector('#any-get-chosen').textContent.includes(n)", arg=p["name"])
        self.assertIn("DDF 0.00", page.inner_text("#any-get-chosen"))
        self.fits(page)

    def test_add_from_waivers_with_one_as_the_drop(self):
        for width in (1280, 375):
            with self.subTest(width=width):
                page = self.open("build.html?waivers=1", width=width)
                check_waiver_drop(self, page, self.players[0])
                self.fits(page)

    def valued_league(self):
        """sized_league with my team picked by value (MY_TEAM), so a player at 0.0 is the only one there in any week."""
        league, mine = sized_league(13), {e["name"] for e in self.team}
        for team in league["teams"]:
            team["players"] = [e for e in team["players"] if e["name"] not in mine]
        league["teams"][0]["players"] = json.loads(json.dumps(self.team))
        return league

    def waivers_board(self, league, mode="league"):
        page = self.open("build.html?waivers=1", league)
        page.wait_for_selector("#wv-roster input", timeout=60000)
        self.assertEqual(page.evaluate("DDFBuild.state().mode"), mode)
        return page, page.evaluate(BOARD)

    def test_my_league_suggests_the_same_drop_as_any_players(self):
        """JEG-2218: a player no source prices on my team is a drop to choose, and the suggested one, in both modes."""
        p, base = self.players[0], self.valued_league()
        entry = {"name": p["name"], "key": p["key"], "pos": p["pos"], "team": p["team"], "slot": "", "line": p["name"]}
        page, plain = self.waivers_board(base)
        self.assertNotIn(p["key"], plain["groups"])

        any_mode = self.open("build.html?waivers=1")
        any_mode.evaluate("() => { document.querySelector('#wv-roster-entry').open = true; }")
        any_mode.fill("#wv-roster-paste", "\n".join(f"{e['name']} · {e['pos']}" for e in base["teams"][0]["players"] + [entry]))
        any_mode.click("#wv-roster-add")
        want = any_mode.evaluate("() => ({drop: document.querySelector('#wv-roster input:checked').value, groups: [...document.querySelectorAll('#wv-roster input')].map(i => i.value)})")
        self.assertEqual(want["drop"], p["key"])

        for label, own in (("key", entry), ("name only", dict(entry, key=None))):
            with self.subTest(entry=label):
                league = json.loads(json.dumps(base))
                league["teams"][0]["players"].append(own)
                page, got = self.waivers_board(league)
                self.assertEqual(got["drop"], want["drop"])
                self.assertEqual([k for k in got["groups"] if k.isdigit()], want["groups"], "both modes list the same roster")
                self.assertNotIn("No DDF Value", got["text"])
                self.assertTrue(got["adds"])
                page.click("[data-pick-kind=trade]")   # trades read my team as before
                self.assertFalse(page.evaluate("k => DDFBuild.league().teams[0].keys.includes(k)", p["key"]))
                page.click("[data-pick-kind=waivers]")
                page.click(f'#wv-adds [data-pick="{got["adds"][0]}"]')
                page.click("#wv-confirm")
                self.assertNotIn(p["key"], page.evaluate(BOARD)["groups"], "dropped")
                page.click("#wv-undo")
                self.assertIn(p["key"], page.evaluate(BOARD)["groups"], "undone")
                self.fits(page)

    def test_one_on_ir_is_never_offered_as_the_drop(self):
        p, league = self.players[0], self.valued_league()
        _, plain = self.waivers_board(league)
        for slot in ("IR", "TAXI"):
            with self.subTest(slot=slot):
                held = json.loads(json.dumps(league))
                held["teams"][0]["players"].append({"name": p["name"], "key": p["key"], "pos": p["pos"], "team": p["team"], "slot": slot, "line": p["name"]})
                _, got = self.waivers_board(held)
                self.assertEqual(got, plain, "the board reads as it does without the player")

    def test_a_chat_link_league_offers_him_once(self):
        p, league = self.players[0], self.valued_league()
        teams = [{"name": t["name"], "players": [e["name"] for e in t["players"]]} for t in league["teams"]]
        teams[0]["players"].append(p["name"])
        state = {"v": 1, "settings": {"scoring": "ppr", "teams": 12, "superflex": False, "slots": [1, 2, 2, 1, 1, 6]}, "teams": teams, "me": 0}
        page = self.open("values.html")
        page.evaluate("s => { sessionStorage.setItem('ddf:league', JSON.stringify(s)); sessionStorage.setItem('ddf:link', JSON.stringify({source: 'link', at: Date.now()})); }", state)
        page.goto(self.base + "/build.html?waivers=1", wait_until="domcontentloaded")
        page.wait_for_selector("#wv-roster input", timeout=60000)
        got = page.evaluate(BOARD)
        self.assertEqual(got["drop"], p["key"])
        self.assertEqual([k for k in got["groups"] if k.startswith("n:")], [])
        self.assertEqual(got["groups"].count(p["key"]), 1)

    def test_a_confirmed_add_joins_my_bench(self):
        page, _ = self.waivers_board(self.valued_league())
        check_my_league_adds_him(self, page, self.players[0])

    def test_one_entered_on_waivers_reaches_build_a_trade(self):
        p = self.players[0]
        page = self.open("waivers.html")
        page.fill("#manual-name", p["name"])
        page.click("#manual-add")
        page.wait_for_function("n => document.querySelector('#manual-status').textContent === n + ' added.'", arg=p["name"], timeout=20000)   # the add reads a file first
        page.goto(self.base + "/build.html?waivers=1", wait_until="domcontentloaded")
        page.wait_for_function("() => document.body.classList.contains('build-live') && !document.getElementById('waivers-ui').hidden", timeout=60000)   # the panel shows before the values, its count still empty
        self.assertRegex(page.text_content("#wv-count"), r"^1 available player ")

    def test_edit_teams_and_team_assessment(self):
        p = self.players[0]
        page = self.open("teams.html", self.valued_league())
        page.wait_for_function("n => [...document.querySelectorAll('#tm-options option')].some(o => o.value.startsWith(n))", arg=p["name"])
        page.fill("#tm-find", p["name"])
        page.click("#tm-add")
        self.assertIn(f"Added {p['name']} to My Squad.", page.text_content("#tm-status"))
        self.assertEqual(page.evaluate(PASTED)["teams"][0]["players"][-1]["key"], p["key"])
        page.fill("#tm-find", p["name"])
        page.click("#tm-add")
        self.assertIn("is already on My Squad.", page.text_content("#tm-status"))
        self.fits(page)
        page.goto(self.base + "/team.html", wait_until="domcontentloaded")
        page.wait_for_function("() => window.DDF && DDF.league && DDF.league.current && DDF.league.current()", timeout=60000)
        me = page.evaluate("() => { const t = DDF.league.myTeam(), L = DDF.league.lineup(t); return {n: t.players.length, unpriced: L.unpriced.map(p => p.name)}; }")
        self.assertEqual(me, {"n": len(self.team) + 1, "unpriced": [p["name"]]})

    def test_waivers_and_typed_rosters_offer_the_names(self):
        names = [p["name"] for p in self.players]
        for name, options in (("waivers.html", "#all-players"), ("connect.html", "#player-options")):
            page = self.open(name)
            if name == "waivers.html":
                page.evaluate("document.querySelector('#manual-name').focus(); document.querySelector('#manual-name').dispatchEvent(new Event('focus'))")
            page.wait_for_function("([box, n]) => [...document.querySelectorAll(box + ' option')].some(o => o.value.startsWith(n))", arg=[options, names[0]], timeout=30000)
            values = page.evaluate("box => [...document.querySelectorAll(box + ' option')].map(o => o.value.replace(/ \\(.*$/, ''))", options)
            self.assertEqual([n for n in names if values.count(n) != 1], [], name)

    def test_a_paste_reads_as_before(self):
        """The paste matcher sees these players only when a page hands them over (opts.others, JEG-2216); without that a line of one adds nobody."""
        page = self.open("connect.html")
        priced = self.team[0]["name"]
        text = "\n\n".join(f"Team {c}\n{priced if c == 'A' else ''}\n{p['name']} {p['team'] if p['team'].isalpha() else 'FA'} - {p['pos']}" for c, p in zip("ABC", self.players))
        keys = page.evaluate("""text => { 
          const rows = DDF.engine.controls().getAllRows().map(r => ({player_key: r.player_key, name: r.name, pos: r.pos, team: r.team}));
          return DDF.leaguePaste.readWithNames(text, ['Team A', 'Team B', 'Team C'], rows, {}).teams.flatMap(t => t.players.map(p => p.name)); }""", text)
        self.assertEqual(keys, [priced])

    def test_pick_list_prefers_the_priced_player_of_two_with_one_name(self):
        league = sized_league(13)
        page = self.open("teams.html", league)
        name = page.evaluate("""() => { const mine = new Set(JSON.parse(sessionStorage.getItem('ddf:pasted')).teams.flatMap(t => t.players.map(p => p.name)));
          const p = DDF.engine.players().find(p => !mine.has(p.n)), real = DDF.engine.unpriced;
          DDF.engine.unpriced = () => real().concat([Object.assign({}, real()[0], {key: '999999', n: p.n, pos: p.pos, team: 'XX'})]);
          return {n: p.n, key: p.key}; }""")
        page.fill("#tm-find", name["n"])
        page.click("#tm-add")
        self.assertEqual(page.evaluate(PASTED)["teams"][0]["players"][-1]["key"], name["key"])


if __name__ == "__main__":
    unittest.main()
