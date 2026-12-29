"""JEG-1188 (Jeremy, 2026-12-29: "B: Yes, now"): on the redesigned pages a loaded league's own rosters set the bench.

Drives the built pages. Teams are made up: a snake draft of the engine's own player list.
  - no league: every value over a sample of settings is what it was before a league was ever loaded, and no pipeline
    run is given a league field (so the engine's no-league numbers cannot move)
  - a league that qualifies: DDF Value is the DDF level, the published charts are the market level (getLeagueLevel)
  - one number per player on Values, Build a Trade, Find, Team and Waivers
  - a league that does not qualify, or the switch off: the standard bench, with the reason on the page
"""
from __future__ import annotations

import contextlib
import datetime
import json
import unittest

from tests import _render_env
from tests._dist_server import serve

READY = ("() => window.DDF && DDF.engine && DDF.engine.ready && window.TradeValueCurveControls"
         " && TradeValueCurveControls.isReady()")
SETTINGS = {"v": 1, "scoring": "half_ppr", "teams": 12,
            "roster": {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "FLEX": 1, "SUPERFLEX": 0, "BENCH": 5, "K": 1, "DST": 1}}
PAGES = ("values.html", "build.html", "find.html", "team.html", "waivers.html")
CHARTS = ["fantasycalc", "usatoday", "fantasypros", "cbs"]
VALUES = """() => Object.fromEntries(TradeValueCurveControls.getAllRows().map(r => [r.player_key, r.values]))"""
GRID = """(charts) => {
  const C = TradeValueCurveControls, out = {}, start = C.getState();
  const shapes = [{}, {WR: 3, BENCH: 5}, {SUPERFLEX: 1}, {QB: 2, BENCH: 6}, {FLEX: 2, TE: 2, BENCH: 8}];
  for (const scoring of ['ppr', 'half_ppr', 'standard']) for (const teams of [8, 10, 12, 14]) shapes.forEach((s, i) => {
    C.setLeague({scoring, teams, roster: {QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: 0, BENCH: 7, ...s}});
    out[[scoring, teams, i]] = JSON.stringify([C.getAllRows().map(r => [r.player_key, r.values]), C.getAdjustmentWeights(), C.getBenchShareReadout()]);
  });
  return out;
}"""
SPY = """(() => { window.__leagueRuns = 0; let model;
  Object.defineProperty(window, 'ValueModel', {configurable: true, get: () => model, set: (m) => {
    const run = m.runValuePipeline;
    m.runValuePipeline = function (input) {
      if (['league_rostered', 'league_reserve', 'bench_level'].some(k => k in ((input && input.setting) || {}))) window.__leagueRuns += 1;
      return run.apply(this, arguments);
    };
    model = m;
  }}); })();"""


def setUpModule():
    _render_env.ensure_built()


def day(ago: int = 0) -> datetime.datetime:
    return datetime.datetime.now() - datetime.timedelta(days=ago)


def workspace(teams: list[list[dict]], *, ago: int = 0, read: bool = True, unlisted: int = 0) -> dict:
    now = day(ago)
    ms = int(now.timestamp() * 1000)
    prov = ({"unresolved": 0, "unreadReserve": 0, "observedAt": ms, "editedAt": None} if read
            else {"unresolved": 0, "editedAt": ms})
    return {"v": 1, "activeId": "L", "workspaces": [{
        "id": "L", "name": "Test league", "settings": None, "createdAt": ms, "updatedAt": ms,
        "enteredAt": now.strftime("%Y-%m-%d"), "myTeamId": "t0", "ownTeamId": "t0", "rosterRead": SETTINGS["roster"],
        "teams": [{"id": f"t{i}", "name": f"Team {i + 1}",
                   "entries": [*t, {"key": f"x:K:k{i}", "name": f"Kicker {i}", "pos": "K"}],
                   "unlisted": ["Nobody Known"] * (unlisted if i == 0 else 0), "provenance": prov}
                  for i, t in enumerate(teams)]}]}


def pasted(teams: list[list[dict]], *, source: str = "paste", unmatched: int = 0) -> dict:
    return {"v": 1, "source": source, "site": "yahoo", "me": 0, "enteredAt": day().strftime("%Y-%m-%d"),
            "teams": [{"name": f"Team {i + 1}", "players": t,
                       "unmatched": [{"line": "Nobody Known", "reason": "missing"}] * (unmatched if i == 0 else 0)}
                      for i, t in enumerate(teams)]}


class LiveLeagueBench(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        cls.stack = contextlib.ExitStack()
        cls.addClassCleanup(cls.stack.close)
        cls.base = cls.stack.enter_context(serve())
        pw = cls.stack.enter_context(sync_playwright())
        try:
            cls.browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS,
                                             executable_path=_render_env.chromium_executable())
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc
        cls.stack.callback(cls.browser.close)
        pg = cls.open("values.html")
        rows = pg.evaluate("""() => TradeValueCurveControls.getAllRows().filter(r => r.values.ddf_value > 0)
            .sort((a, b) => b.values.ddf_value - a.values.ddf_value).map(r => ({key: String(r.player_key), name: r.name, pos: r.pos}))""")
        pg.context.close()
        teams: list[list[dict]] = [[] for _ in range(12)]
        for n, row in enumerate(rows[:156]):
            rnd, seat = divmod(n, 12)
            teams[seat if rnd % 2 == 0 else 11 - seat].append(row)
        cls.teams = teams
        cls.standard = None

    @classmethod
    def open(cls, page: str, store: dict | None = None, *scripts: str):
        ctx = cls.browser.new_context()
        for js in scripts:
            ctx.add_init_script(js)
        items = {"ddf.v2.league-settings": SETTINGS, **(store or {})}
        body = "".join(f"{'sessionStorage' if k == 'ddf:pasted' else 'localStorage'}.setItem({json.dumps(k)}, {json.dumps(v if isinstance(v, str) else json.dumps(v))});"
                       for k, v in items.items())
        ctx.add_init_script("if (!sessionStorage.__seeded) { sessionStorage.__seeded = 1; " + body + " }")
        pg = ctx.new_page()
        pg.goto(f"{cls.base}/{page}", wait_until="load")
        pg.wait_for_function(READY, timeout=90000)
        pg.evaluate("() => DDF.engine.ready")
        return pg

    def read(self, page: str, store: dict | None = None):
        pg = self.open(page, store)
        out = pg.evaluate(VALUES), pg.evaluate("() => DDF.engine.rosterState()"), pg.evaluate(
            "() => { const n = document.getElementById('league-bench-note'); return n && !n.hidden ? n.innerText : ''; }")
        pg.context.close()
        return out

    def test_no_league_values_are_unchanged(self):
        pg = self.open("values.html", None, SPY)
        before = pg.evaluate(GRID, CHARTS)
        self.assertEqual(pg.evaluate("() => window.__leagueRuns"), 0, "a run was given league rosters with none loaded")
        self.assertEqual(len(before), 60)
        self.assertGreater(len(set(before.values())), 50, "the settings did not change the values")
        teams = [{"id": str(i), "unresolved": 0, "loadedAt": int(day().timestamp() * 1000), "players": [{"key": p["key"]} for p in t]}
                 for i, t in enumerate(self.teams)]
        pg.evaluate("(s) => TradeValueCurveControls.setLeague(s)", SETTINGS)
        standard = pg.evaluate(VALUES)
        self.assertTrue(pg.evaluate("(t) => TradeValueCurveControls.setLeagueRosters({teams: t, now: Date.now()})", teams))
        self.assertNotEqual(pg.evaluate(VALUES), standard)
        self.assertTrue(pg.evaluate("(t) => TradeValueCurveControls.setLeagueRosters({teams: t})", teams))
        self.assertEqual(pg.evaluate("() => TradeValueCurveControls.getLeagueRosters().reasons"), ["stale"])
        self.assertEqual(pg.evaluate(VALUES), standard)
        pg.evaluate("() => TradeValueCurveControls.setLeagueRosters(null)")
        self.assertEqual(pg.evaluate(VALUES), standard)
        self.assertEqual(pg.evaluate(GRID, CHARTS), before)
        pg.context.close()

    def test_levels_and_every_page_agree(self):
        store = {"ddf.v2.workspaces": workspace(self.teams)}
        first = None
        for page in PAGES:
            values, state, note = self.read(page, store)
            self.assertEqual(state["state"], "on", f"{page}: {state}")
            self.assertIn("your league’s own rosters", note, page)
            first = first or values
            self.assertEqual(values, first, f"{page} prices a player differently")
        pg = self.open("values.html", store)
        got = pg.evaluate("""(charts) => { const C = TradeValueCurveControls, rows = C.getAllRows(), alloc = C.getAdjustmentWeights().allocation;
            const keys = DDF.league.current().teams.flatMap(t => t.players.map(p => p.key)).filter(k => C.getPlayer(Number(k)));
            C.setLeagueRosters(null); const read = level => C.getLeagueLevel({rostered: keys, reserve: [], level});
            const d = read('ddf'), m = read('market'), pick = (r, k) => r.values[k] ?? null, off = [];
            const of = l => new Map(l.rows.map(r => [r.player_key, r])), D = of(d), M = of(m);
            rows.forEach(r => { ['ddf_value', 'espn', 'cbsros', 'razzball'].forEach(k => { if (pick(r, k) !== pick(D.get(r.player_key), k)) off.push([r.name, k]); });
              charts.forEach(k => { if (pick(r, k) !== pick(M.get(r.player_key), k)) off.push([r.name, k]); }); });
            return {off: off.slice(0, 5), alloc, market: m.allocation, keys: keys.length}; }""", CHARTS)
        pg.context.close()
        self.assertEqual(got["off"], [])
        self.assertEqual(got["keys"], 156)
        self.assertEqual(got["alloc"], got["market"])

    def test_a_pasted_league_counts_the_same(self):
        saved, _, _ = self.read("build.html", {"ddf.v2.workspaces": workspace(self.teams)})
        for source in ("paste", "sleeper"):
            values, state, _ = self.read("build.html", {"ddf:pasted": pasted(self.teams, source=source)})
            self.assertEqual(state["state"], "on", f"{source}: {state}")
            self.assertEqual(values, saved, source)

    def test_not_qualified_keeps_the_standard_bench(self):
        standard, state, note = self.read("build.html")
        self.assertEqual((state["state"], note), ("none", ""))
        twice = [list(t) for t in self.teams]
        twice[1] = [*twice[1], twice[0][0]]
        ws = "ddf.v2.workspaces"
        cases = {
            "a week old": ({ws: workspace(self.teams, ago=8)}, "stale"),
            "typed by hand": ({ws: workspace(self.teams, read=False)}, "no_timestamp"),
            "typed on Paste my league": ({"ddf:pasted": pasted(self.teams, source="manual")}, "no_timestamp"),
            "a line matched nobody": ({ws: workspace(self.teams, unlisted=1)}, "unresolved"),
            "a pasted line matched nobody": ({"ddf:pasted": pasted(self.teams, unmatched=1)}, "unresolved"),
            "a team missing": ({ws: workspace(self.teams[:11])}, "team_count"),
            "a short team": ({ws: workspace([self.teams[0][:5], *self.teams[1:]])}, "short_roster"),
            "a player on two teams": ({ws: workspace(twice)}, "duplicate_owner"),
        }
        pg = self.open("build.html", {ws: workspace(self.teams)})
        for name, (store, reason) in cases.items():
            with self.subTest(name):
                state = pg.evaluate("""(store) => { localStorage.removeItem('ddf.v2.workspaces'); sessionStorage.removeItem('ddf:pasted');
                    Object.entries(store).forEach(([k, v]) => (k === 'ddf:pasted' ? sessionStorage : localStorage).setItem(k, JSON.stringify(v)));
                    DDF.engine.syncRosters(); return DDF.engine.rosterState(); }""", store)
                self.assertEqual(state["state"], "blocked")
                self.assertIn(reason, state["reasons"])
                self.assertIn("standard bench, not your league’s rosters, because", pg.inner_text("#league-bench-note"))
                self.assertEqual(pg.evaluate(VALUES), standard)
        pg.context.close()

    def test_switch_and_settings_change(self):
        store = {"ddf.v2.workspaces": workspace(self.teams)}
        standard, _, _ = self.read("build.html")
        pg = self.open("settings.html", store)
        pg.wait_for_function("() => !document.getElementById('league-rosters').hidden")
        self.assertTrue(pg.is_checked("#use-rosters"))
        pg.click("#use-rosters")
        self.assertEqual(pg.evaluate("() => DDF.engine.rosterState().state"), "off")
        self.assertEqual(pg.evaluate(VALUES), standard)
        pg.evaluate("() => DDF.engine.apply({scoring: 'ppr'})")
        pg.evaluate("() => DDF.engine.apply({scoring: 'half_ppr'})")
        pg.reload(wait_until="load")
        pg.wait_for_function(READY, timeout=90000)
        pg.evaluate("() => DDF.engine.ready")
        self.assertEqual(pg.evaluate("() => DDF.engine.rosterState().state"), "off", "the switch is saved with the league")
        pg.wait_for_function("() => !document.getElementById('use-rosters').disabled")
        pg.click("#use-rosters")
        self.assertEqual(pg.evaluate("() => DDF.engine.rosterState().state"), "on")
        pg.evaluate("() => DDF.engine.apply({teams: 10})")
        self.assertEqual(pg.evaluate("() => DDF.engine.rosterState().reasons"), ["team_count"])
        self.assertTrue(pg.is_disabled("#use-rosters"))
        pg.context.close()

    def test_learn_keeps_the_standard_bench(self):
        store = {"ddf.v2.workspaces": workspace(self.teams)}
        pg = self.open("learn.html", store)
        self.assertFalse(pg.evaluate("() => TradeValueCurveControls.getLeagueRosters().on"))
        self.assertIn("standard bench", pg.evaluate("() => document.querySelector('[data-ddf-basis-notice=\"learn\"]').textContent"))
        pg.context.close()


if __name__ == "__main__":
    unittest.main()
