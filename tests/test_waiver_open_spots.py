"""JEG-1759: waiver pickups on a full roster name a drop, and a filter that lists nothing is loosened.

Jeremy, 2026-11-30: "in the leagues I'm entering, the rosters are full. Why does this show up?" (every pickup card read
"Nobody (open roster spot)"), and "When this is going to show 0, then loosen the criteria."

Cause: open spots were the settings' roster size (the 16-spot standard roster when a paste shows no lineup labels) less the
evaluated rows, which leave out the kicker and defense lines a paste keeps in team.unmatched. A 15-player Yahoo roster read
as 13 rows against 16 spots showed 3 open spots.

What we guard:
- DDF.find.openSpots: every line a team holds counts (unmatched K/DEF too), and the largest roster a quarter of the
  teams hold caps the settings' size. Full 15-player rosters against 16 spots have 0 open; a team one short has 1; one team
  alone uses the settings; rivals a player short, or only part entered, do not close a real open spot.
- find.html with a pasted league of full 15-player rosters (13 players + K and DEF lines kept apart): every pickup card names
  a drop, none reads "Nobody (open roster spot)".
- DDF.find.pickupsLoosened: the asked basis and minimum when they list something; else the same basis at any gain, then Both
  at the minimum, then Both at any gain; loosened is reported. find.html says what it shows in its note, and its selects keep
  the reader's choice.
- JEG-2167: a paste without slot labels hides who is on IR. When nobody gave the roster size (current().sizeKnown false), IR
  players on three rivals or on my own team never turn a full roster into an open spot, on find.html and waivers.html; a
  team really short of the others still shows one. A size the league or the reader gave is used as before.
- JEG-2141: a player marked IR or TAXI by a league import holds no spot: 14 active players in a 15-spot league have one open
  spot, 15 have none. The marks change no value, starter or total.
- JEG-2196: a player on IR or taxi is never the drop, on find.html, waivers.html, team.html and build.html's suggestion; with
  nobody else to drop there is no card. JEG-2198: a labelled paste with an IR player shows a real open spot. JEG-2197: the
  saved copy counts the lines that matched no player.
- JEG-1773: after roster moves, Undo, Edit teams or a reload, who holds no spot follows from the players still on the team.
- Drift: the checks fail when find-engine.js is served without the league cap, or without the stricter one.
"""
from __future__ import annotations

import json
import re
import unittest

from tests import _render_env
from tests._dist_server import DIST, ROOT, serve
from tests.test_ddf_why import _launch
from tests.test_team_engine_parity import seed_script

LEAGUE_READY = "() => window.DDF && DDF.league && DDF.league.current && DDF.league.current() !== null"


def full_paste_league() -> dict:
    """12 teams of 15: 13 skill players snake-drafted from the frozen table, plus a K and a DEF line the paste keeps apart."""
    rows = [r.split("|") for r in json.loads((ROOT / "app/next/players-table-1.json").read_text())]
    rows = [r for r in rows if len(r) > 3 and r[1] in ("QB", "RB", "WR", "TE") and r[3]][:156]
    teams = [{"name": "My Squad" if i == 0 else f"Team {i + 1:02d}", "players": [], "unmatched": []} for i in range(12)]
    for n, r in enumerate(rows):
        rnd, pos = divmod(n, 12)
        i = pos if rnd % 2 == 0 else 11 - pos
        teams[i]["players"].append({"name": r[0], "key": r[3], "pos": r[1], "team": r[2]})
    for i, t in enumerate(teams):
        t["unmatched"] += [{"line": f"K Kicker {i}", "name": f"Kicker {i}", "pos": "K", "reason": "kdef"},
                           {"line": f"DEF Defense {i}", "name": f"Defense {i}", "pos": "DEF", "reason": "kdef"}]
    # Team 02 also has a player on IR (no roster spot), and Team 03's kicker line was read as a player too (one row):
    # both still hold 15, so neither may raise the league's roster size and reopen a spot on mine.
    extra = [r for r in (x.split("|") for x in json.loads((ROOT / "app/next/players-table-1.json").read_text()))
             if len(r) > 3 and r[1] == "RB" and r[3]][-1]   # the last keyed RB: far past the 156 drafted
    teams[1]["players"].append({"name": extra[0], "key": extra[3], "pos": "RB", "team": extra[2], "slot": "IR", "line": "IR " + extra[0]})
    teams[2]["players"].append({"name": "Kicker 2", "key": None, "pos": "K", "line": "K Kicker 2"})
    return {"v": 1, "source": "paste", "site": "yahoo", "me": 0, "teams": teams}


def table_rows() -> list[list[str]]:
    rows = [r.split("|") for r in json.loads((ROOT / "app/next/players-table-1.json").read_text())]
    return [r for r in rows if len(r) > 3 and r[1] in ("QB", "RB", "WR", "TE") and r[3]]


def sized_league(skill: int, extra: dict[int, list[str]] | None = None, **record) -> dict:
    """12 teams of `skill` players plus a K and a DEF line. extra: {team index: [slot of each added RB]}, "" = no label."""
    rows = table_rows()
    drafted, spare = rows[:12 * skill], [r for r in rows[12 * skill:] if r[1] == "RB"]
    entry = lambda r: {"name": r[0], "key": r[3], "pos": r[1], "team": r[2], "slot": "", "line": f"{r[0]} {r[1]} {r[2]}"}  # noqa: E731
    teams = [{"name": "My Squad" if i == 0 else f"Team {i + 1:02d}", "players": [],
              "unmatched": [{"line": f"K Kicker {i}", "pos": "K", "reason": "kdef"}, {"line": f"DEF Defense {i}", "pos": "DEF", "reason": "kdef"}]}
             for i in range(12)]
    for n, r in enumerate(drafted):
        rnd, pos = divmod(n, 12)
        teams[pos if rnd % 2 == 0 else 11 - pos]["players"].append(entry(r))
    for i, slots in (extra or {}).items():
        for slot in slots:
            teams[i]["players"].append(dict(entry(spare.pop()), slot=slot))
    return dict({"v": 1, "source": "paste", "site": "yahoo", "me": 0, "teams": teams}, **record)


# the 15-spot league an import reads (1 QB, 2 RB, 2 WR, 1 TE, 1 FLEX, K, DEF, 6 bench)
SIZE_15 = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "BENCH": 6, "K": 1, "DST": 1}
IMPORTED = {"source": "sleeper", "site": "sleeper", "importSettings": {"scoring": "half_ppr", "teams": 12, "superflex": False, "roster": SIZE_15}}

# page, cards container, a selector for its two filters
PICKUP_PAGES = {"find.html": ("#pickup-cards", "#pickup-basis", "#minimum-gain"), "waivers.html": ("#adds", "#adds-basis", "#adds-min")}

CARDS = r"""([box, basis, min]) => {
  const b = document.querySelector(basis), m = document.querySelector(min);
  b.value = 'both'; m.value = '0'; m.dispatchEvent(new Event('change', {bubbles: true}));
  const cur = DDF.league.current();
  return {cards: [...document.querySelectorAll(box + ' [data-pickup]')].map(c => [c.dataset.drop || '', /open roster spot/.test(c.textContent)]),
    known: cur.sizeKnown, open: DDF.find.openSpots(cur, DDF.league.myTeam(), DDF.find.context().shape),
    overflow: document.documentElement.scrollWidth > window.innerWidth + 1};
}"""

# the size nobody gave (sizeKnown false) against the size the league or the reader gave (true), 16 settings spots
STRICT = r"""() => {
  const shape16 = {QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: 0, BENCH: 7, K: 1, DST: 1};
  const T = n => ({players: Array.from({length: n}, (_, i) => ({key: 'k' + i})), unmatched: [], notHeld: 0});
  const run = (sizes, sizeKnown) => { const ts = sizes.map(T); return DDF.find.openSpots({teams: ts, sizeKnown}, ts[0], shape16); };
  const of = (n, k) => Array.from({length: k}, () => n);
  const both = sizes => [run(sizes, false), run(sizes, true)];
  return {rivalIr: both([...of(15, 9), ...of(16, 3)]), myIr: both([15, ...of(14, 11)]), mostIr: both([...of(15, 4), ...of(16, 6), ...of(17, 2)]),
    mixed: both([...of(15, 5), ...of(16, 4), ...of(14, 3)]), short: both([14, ...of(15, 11)]), partial: both([14, ...of(3, 11)]),
    alone: both([15]), full: both(of(16, 12))};
}"""

# where the roster size came from: standard settings nobody touched, then the QB flex spot only, then the bench
SOURCE = r"""() => {
  const known = () => { DDF.league.refresh(); return DDF.league.current().sizeKnown; };
  const out = {standard: known()};
  DDF.engine.apply({superflexSlots: 1}); out.superflexOnly = known();
  DDF.engine.apply({superflexSlots: 0, roster: {BENCH: 6}}); out.benchChanged = known();
  return out;
}"""

# the same league as a returning reader has it: only the saved copy setup-entry.js bridge() writes (slots kept, K and DEF as entries)
SAVED = r"""() => {
  const rec = JSON.parse(sessionStorage.getItem('ddf:pasted'));
  const teams = rec.teams.map((t, i) => ({id: 't' + i, name: t.name, entries: t.players.map(p => ({key: p.key, name: p.name, pos: p.pos, slot: p.slot}))
    .concat(t.unmatched.map(u => ({key: 'x:' + u.pos + ':' + i, name: u.line, pos: u.pos})))}));
  localStorage.setItem('ddf.v2.workspaces', JSON.stringify({v: 1, activeId: 'w', workspaces: [{id: 'w', name: 'L', myTeamId: 't0', teams}]}));
  sessionStorage.removeItem('ddf:pasted');
  DDF.league.refresh();
  const cur = DDF.league.current();
  return [cur.source, cur.sizeKnown, DDF.find.openSpots(cur, DDF.league.myTeam(), DDF.find.context().shape)];
}"""

# the same rosters as a link carries them: skill players only (no K or DEF, no slots), with settings that count K and DEF
LINKED = r"""() => {
  const cur = DDF.league.current(), st = {name: 'L', me: 0, settings: {scoring: 'half_ppr', teams: 12, superflex: false, slots: [1, 2, 2, 1, 1, 6]},
    teams: cur.teams.map(t => ({name: t.name, players: t.players.map(p => p.name)}))};
  DDF.link.current = () => st;
  DDF.link.player = n => ({name: n});
  DDF.league.refresh();
  const got = DDF.league.current();
  return [got.source, got.sizeKnown, got.teams[0].players.length, DDF.find.openSpots(got, DDF.league.myTeam(), DDF.find.context().shape)];
}"""

# where the league came from, who gave its size, and my open spots
SPOTS = r"""() => {
  const cur = DDF.league.current();
  return [cur.source, cur.sizeKnown, DDF.find.openSpots(cur, DDF.league.myTeam(), DDF.find.context().shape)];
}"""

# every drop the page's own cards and the engine name for my roster, my IR and taxi players, and the two-for-two texts
DROPS = r"""([box, basis, min]) => {
  const b = document.querySelector(basis), m = document.querySelector(min);
  b.value = 'both'; m.value = '0'; m.dispatchEvent(new Event('change', {bubbles: true}));
  const cur = DDF.league.current(), me = DDF.league.myTeam(), ctx = DDF.find.context();
  const cards = [...document.querySelectorAll(box + ' [data-pickup]')];
  const out = DDF.find.pickups(ctx, DDF.find.entriesOf(me), cur.waivers.map(p => ({key: p.key, name: p.n, pos: p.pos, team: p.team})), 'DDF', DDF.find.openSpots(cur, me, ctx.shape));
  return {cards: cards.map(c => c.dataset.drop), text: cards.map(c => c.textContent).join(' | '), results: out.results.map(r => r.drop && String(r.drop.player_key)).filter(Boolean),
    combos: out.combos.flatMap(c => c.drops.map(d => String(d.player_key))), overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
    note: (document.getElementById('pickup-note') || document.getElementById('adds-note')).textContent};
}"""

# team.html: the drops behind "Your best move right now" (DDFOpportunity.computeTeam reads DDF.find.pickups)
TEAM_DROPS = r"""async () => {
  const seen = [], real = DDF.find.pickups;
  DDF.find.pickups = function () { const o = real.apply(this, arguments); seen.push(...o.results.map(r => r.drop && String(r.drop.player_key)).filter(Boolean)); return o; };
  const cur = DDF.league.current(), mine = DDF.league.myTeam();
  mine.players = mine.players.slice().reverse();   // another signature, so the page's cached answer is not used
  const res = await DDFOpportunity.computeTeam(cur, mine);
  DDF.find.pickups = real;
  return {seen, waiver: Boolean(res && res.waiver)};
}"""

# everything the pages read off a roster, for every team
READS = r"""() => {
  const L = DDF.league, cur = L.current(), pick = l => [l.starters.map(p => p.key), l.bench.map(p => p.key), l.starterValue, l.benchValue, l.total];
  return JSON.stringify({teams: cur.teams.map(t => [t.name, t.count, t.players.map(p => [p.key, p.ddf]), pick(L.lineup(t))]), table: L.leagueTable(),
    tiers: L.positionTiers().teams.map(t => Object.values(t.positions).map(p => [p.ratio, p.tier])), rank: L.partnerRank().map(p => [p.name, p.rank, p.score]),
    waivers: cur.waivers.map(p => p.key), settings: DDF.engine.settings()});
}"""


def strict_errors(page) -> list[str]:
    want = {"rivalIr": [0, 1], "myIr": [0, 1], "mostIr": [0, 1], "mixed": [0, 1], "short": [1, 1], "partial": [2, 2], "alone": [1, 1], "full": [0, 0]}
    got = page.evaluate(STRICT)
    return [f"{k}: open spots [size not given, given] {got[k]}, want {v}" for k, v in want.items() if got[k] != v]


OPEN = r"""() => {
  const T = (n, extra, notHeld) => ({players: Array.from({length: n}, (_, i) => ({key: 'k' + i})), unmatched: Array.from({length: extra || 0}, () => ({reason: 'kdef'})), notHeld: notHeld || 0});
  const shape16 = {QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: 0, BENCH: 7, K: 1, DST: 1};
  const full = Array.from({length: 12}, () => T(13, 2));
  const short = [T(12, 2)].concat(Array.from({length: 11}, () => T(13, 2)));
  const O = DDF.find.openSpots;
  return {full: O({teams: full}, full[0], shape16), short: O({teams: short}, short[0], shape16),
    alone: O({teams: [T(13, 2)]}, T(13, 2), shape16), noShape: O({teams: full}, full[0], null), noTeam: O({teams: full}, null, shape16),
    over: O({teams: [T(17), T(15)]}, T(17), shape16),
    rivalOver: (() => { const ts = Array.from({length: 11}, () => T(13, 2)).concat([T(14, 2)]); return O({teams: ts}, ts[0], shape16); })(),
    myIr: (() => { const me = T(13, 2, 1), ts = [me].concat(Array.from({length: 11}, () => T(13, 2))); return O({teams: ts}, me, shape16); })(),
    mixed: (() => { const S = [15, 15, 15, 15, 15, 16, 16, 16, 16, 14, 14, 14], ts = S.map(n => T(n - 2, 2)); return O({teams: ts}, ts[0], shape16); })(),
    partial: (() => { const me = T(12, 2), ts = [me].concat(Array.from({length: 11}, () => T(3))); return O({teams: ts}, me, shape16); })(),
    held: (() => { const lg = DDF.league.current(); return lg ? lg.teams.slice(0, 3).map(t => [t.players.length + t.unmatched.length, t.notHeld]) : null; })()};
}"""

LOOSEN = r"""() => {
  const R = (name, s, b) => ({name, starterDelta: s, benchDelta: b, totalDelta: (s || 0) + (b || 0)});
  const L = (res, basis, min) => { const p = DDF.find.pickupsLoosened(res, basis, min); return [p.basis, p.min, p.loosened, p.list.map(e => e.r.name)]; };
  const small = [R('Small Start', 0.6, 0)], bench = [R('Bench Only', 0, 0.4)], big = [R('Big Start', 3.2, 0), R('Small Start', 0.6, 0)];
  return {asked: L(big, 'starter', 2), anyGain: L(small, 'starter', 2), toBoth: L(bench, 'starter', 0), bothAny: L(bench, 'starter', 2),
    nothing: L([R('Nope', -1, -1)], 'starter', 2), words: [DDF.find.filterWords('starter', 2), DDF.find.filterWords('both', 0)]};
}"""


def open_errors(page) -> list[str]:
    r = page.evaluate(OPEN)
    errors = []
    if r["full"] != 0:
        errors.append(f"full 15-player rosters against 16 settings spots must have 0 open spots: {r['full']}")
    if r["short"] != 1:
        errors.append(f"a team one short of the league's full roster has 1 open spot: {r['short']}")
    if r["alone"] != 1:
        errors.append(f"one team alone is judged on the settings' 16 spots: {r['alone']}")
    if r["noShape"] is not None or r["noTeam"] is not None:
        errors.append(f"no size or no team means unknown (null): {r['noShape']} {r['noTeam']}")
    if r["over"] != 0:
        errors.append(f"a roster over the size (IR) has no open spot: {r['over']}")
    if r["rivalOver"] != 0:
        errors.append(f"one rival holding 16 (an unflagged IR) must not reopen a spot on a full 15: {r['rivalOver']}")
    if r["myIr"] != 1:
        errors.append(f"14 active plus 1 on IR in a 15-spot league has 1 open spot: {r['myIr']}")
    if r["mixed"] != 1:
        errors.append(f"four teams hold 16, so my 15 has 1 open spot though 15 is the most common roster: {r['mixed']}")
    if r["partial"] != 2:
        errors.append(f"rivals only part entered say nothing of the size: my 14 of 16 has 2 open spots: {r['partial']}")
    if r["held"] != [[15, 0], [16, 1], [16, 1]]:
        errors.append(f"the pasted IR player and the repeated kicker line hold no spot (lines, notHeld): {r['held']}")
    return errors


class WaiverOpenSpotsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        if not (DIST / "find.html").exists():
            raise _render_env.unavailable("dist/find.html is not built")
        cls.sync_playwright = staticmethod(sync_playwright)

    def _page(self, browser, base, url, league, width=1280):
        page = browser.new_page(viewport={"width": width, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(seed_script(league))
        page.goto(f"{base}/{url}", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function(LEAGUE_READY, timeout=120000)
        page.wait_for_function("() => window.DDF && DDF.find && DDF.find.openSpots && window.TradeValueWaivers", timeout=120000)
        return page, errors

    def test_open_spots_and_loosening_rules(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "find.html", full_paste_league())
                found = open_errors(page)
                self.assertEqual(found, [], "\n".join(found))
                r = page.evaluate(LOOSEN)
                self.assertEqual(r["asked"], ["starter", 2, False, ["Big Start"]])
                self.assertEqual(r["anyGain"], ["starter", 0, True, ["Small Start"]])
                self.assertEqual(r["toBoth"], ["both", 0, True, ["Bench Only"]])
                self.assertEqual(r["bothAny"], ["both", 0, True, ["Bench Only"]])
                self.assertEqual(r["nothing"], ["starter", 2, False, []])
                self.assertEqual(r["words"], ["Starter gain at 2 or more", "Both at any gain"])
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_full_pasted_rosters_name_a_drop_on_find(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "find.html", full_paste_league())
                page.select_option("#pickup-basis", "both")
                page.select_option("#minimum-gain", "0")
                page.wait_for_selector("#pickup-cards [data-pickup]", timeout=120000)   # no cards is a failure, not a pass
                cards = page.evaluate("() => [...document.querySelectorAll('#pickup-cards [data-pickup]')].map(c => [c.dataset.drop, c.querySelector('.pk-side b').textContent])")
                self.assertTrue(cards)
                for drop, text in cards:
                    self.assertTrue(drop, f"a full roster's pickup names no drop: {text}")
                    self.assertNotIn("open roster spot", text)
                # a bar no pickup clears (added here: the values are live, so any listed minimum can be met): loosened when it lists nothing, and the selects and note say what is shown
                # both selects at once, one change event (one at a time, the first would be loosened before the second is set)
                page.evaluate("() => { const b = document.querySelector('#pickup-basis'), m = document.querySelector('#minimum-gain');"
                              " b.value = 'starter'; m.add(new Option('999 or more', '999')); m.value = '999'; m.dispatchEvent(new Event('change', {bubbles: true})); }")
                shown = page.evaluate("() => [document.querySelector('#pickup-basis').value, document.querySelector('#minimum-gain').value,"
                                      " document.querySelectorAll('#pickup-cards [data-pickup]').length, document.querySelector('#pickup-note').dataset.loosened,"
                                      " document.querySelector('#pickup-note').textContent]")
                basis, minimum, count, loosened, note = shown
                self.assertEqual(loosened, "1", f"Starter gain at 999 or more lists nothing, so it must be loosened: {note}")
                self.assertGreater(count, 0)
                self.assertEqual([basis, minimum], ["starter", "999"], "loosening must not overwrite the reader's choice")
                self.assertIn("Nothing met Starter gain at 999 or more, so this list shows", note)
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_waivers_page_loosens_without_overwriting(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "waivers.html", full_paste_league(), width=390)
                page.wait_for_function("() => DDF.waiversPage && DDF.waiversPage.last()", timeout=120000)
                page.evaluate("() => { const b = document.querySelector('#adds-basis'), m = document.querySelector('#adds-min');"
                              " b.value = 'starter'; m.add(new Option('999 or more', '999')); m.value = '999'; m.dispatchEvent(new Event('change', {bubbles: true})); }")
                r = page.evaluate("() => [document.querySelector('#adds-basis').value, document.querySelector('#adds-min').value,"
                                  " document.querySelectorAll('#adds [data-pickup]').length, document.querySelector('#adds-note').dataset.loosened,"
                                  " document.querySelector('#adds-note').textContent,"
                                  " [...document.querySelectorAll('#adds [data-pickup]')].every(c => c.dataset.drop)]")
                self.assertEqual(r[:2], ["starter", "999"], "loosening must not overwrite the reader's choice")
                self.assertEqual(r[3], "1", r[4])
                self.assertGreater(r[2], 0)
                self.assertIn("Nothing met Starter gain at 999 or more, so this list shows", r[4])
                self.assertTrue(r[5], "a full roster's pickup on waivers.html names no drop")
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def _cards(self, browser, base, url, league, width=1280):
        page, errors = self._page(browser, base, url, league, width)
        if league.get("importSettings"):
            page.evaluate("s => { DDF.engine.apply(s); }", league["importSettings"])   # what Next does with an import's settings
        box, basis, minimum = PICKUP_PAGES[url]
        page.wait_for_selector(f"{box} [data-pickup]", timeout=120000)
        got = page.evaluate(CARDS, [box, basis, minimum])
        self.assertTrue(got["cards"], f"{url}: no pickup cards")
        self.assertFalse(got["overflow"], f"{url} at {width} scrolls sideways")
        self.assertEqual(errors, [])
        page.close()
        return got

    def test_unlabelled_ir_never_opens_a_full_roster(self):
        """JEG-2167: the two leagues of the review, on both pages, at both widths."""
        cases = {"15 spots, three rivals with an IR player": sized_league(13, {3: [""], 6: [""], 9: [""]}),
                 "14 spots, my own IR player": sized_league(12, {0: [""]})}
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for name, league in cases.items():
                    for url, width in (("find.html", 1280), ("find.html", 375), ("waivers.html", 1280), ("waivers.html", 375)):
                        with self.subTest(case=name, page=url, width=width):
                            got = self._cards(browser, base, url, league, width)
                            named = sum(1 for drop, says_open in got["cards"] if drop and not says_open)
                            self.assertEqual(named, len(got["cards"]), f"{named} of {len(got['cards'])} cards name a drop on a full roster")
                            self.assertEqual([got["open"], got["known"]], [0, False])
            finally:
                browser.close()

    def test_strict_cap_and_where_the_size_came_from(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "find.html", full_paste_league())
                self.assertEqual(strict_errors(page), [])
                self.assertEqual(page.evaluate(SOURCE), {"standard": False, "superflexOnly": False, "benchChanged": True})
                page.close()
                lineup = dict(SIZE_15, SUPERFLEX=0)
                for name, record, want in (("whole lineup read", {"pasteSettings": {"v": 1, "teams": 12, "roster": lineup}}, True),
                                           ("bench not read", {"pasteSettings": {"v": 1, "teams": 12, "roster": dict(lineup, BENCH=None)}}, False),
                                           ("import", IMPORTED, True)):
                    with self.subTest(size=name):
                        page, errs = self._page(browser, base, "find.html", sized_league(13, **record))
                        if name == "bench not read":   # what the paste did read is not the reader's change
                            page.evaluate("r => DDF.engine.apply({roster: r})", {k: v for k, v in SIZE_15.items() if k != "BENCH"})
                        self.assertEqual(page.evaluate("() => { DDF.league.refresh(); return DDF.league.current().sizeKnown; }"), want)
                        self.assertEqual(errs, [])
                        page.close()
                page, errs = self._page(browser, base, "find.html", sized_league(13, {0: [""]}))
                self.assertEqual(page.evaluate(LINKED), ["link", False, 14, 0], "13 and one on IR against rivals' 13 is a full roster")
                self.assertEqual(errs, [])
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_import_ir_and_taxi_hold_no_spot(self):
        """JEG-2141: 15 spots, rivals full. 14 active + IR + taxi = one open spot; 15 active + IR + taxi = none."""
        short = sized_league(13, {0: ["IR", "TAXI"], 4: ["IR"]}, **IMPORTED)
        short["teams"][0]["players"].pop(12)   # my last drafted player: 12 + K + DEF hold a spot
        full = sized_league(13, {0: ["IR", "TAXI"], 4: ["IR"]}, **IMPORTED)
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for url in PICKUP_PAGES:
                    with self.subTest(page=url):
                        got = self._cards(browser, base, url, short, 375 if url == "waivers.html" else 1280)
                        self.assertEqual([got["open"], got["known"]], [1, True])
                        self.assertTrue(all(says_open for _, says_open in got["cards"]), "a real open spot must show")
                        got = self._cards(browser, base, url, full)
                        self.assertEqual(got["open"], 0)
                        self.assertTrue(all(drop and not says_open for drop, says_open in got["cards"]), "a full roster must name a drop")
                page, errors = self._page(browser, base, "find.html", short)
                page.evaluate("s => { DDF.engine.apply(s); }", short["importSettings"])
                self.assertEqual(page.evaluate(SAVED), ["saved", True, 1], "the saved copy counts IR and taxi the same way")
                self.assertEqual(errors, [])
                page.close()
                # the marks are only about roster spots: nothing else the pages read may move
                reads = []
                for slot in ("IR", ""):
                    league = json.loads(json.dumps(full))
                    for t in league["teams"]:
                        for p in t["players"]:
                            p["slot"] = slot if p["slot"] else ""
                    page, errors = self._page(browser, base, "team.html", league)
                    reads.append(page.evaluate(READS))
                    self.assertEqual(errors, [])
                    page.close()
                self.assertEqual(reads[0], reads[1], "an IR mark changed a value, starter, total or rank")
            finally:
                browser.close()

    def _reload_saved(self, page, base, forget=False):
        """The league as a returning reader has it: written by setup.html's own bridge(), the tab's copy gone, the page loaded again."""
        page.goto(f"{base}/setup.html", wait_until="domcontentloaded")
        page.wait_for_function("() => window.DDF && DDF.setupEntry && DDF.setupEntry.bridge && DDF.pastedLeague && DDF.pastedLeague()", timeout=120000)
        self.assertEqual(page.evaluate("() => DDF.setupEntry.bridge(DDF.pastedLeague(), {replace: true})"), "written")
        if forget:   # a league saved before rosterRead was kept
            page.evaluate("""() => { const d = JSON.parse(localStorage['ddf.v2.workspaces']); delete d.workspaces[0].rosterRead;
              localStorage['ddf.v2.workspaces'] = JSON.stringify(d); }""")
        page.evaluate("() => sessionStorage.removeItem('ddf:pasted')")
        page.goto(f"{base}/find.html", wait_until="domcontentloaded")
        page.wait_for_function(LEAGUE_READY, timeout=120000)
        page.wait_for_function("() => DDF.find && DDF.find.openSpots", timeout=120000)
        return page.evaluate(SPOTS)

    def test_saved_copy_keeps_who_gave_the_size(self):
        """JEG-2167: 16 spots (the standard size), 4 rosters of 15 (mine too) and 8 of 16. The league gave the size: my spot is open."""
        shape = {i: [""] for i in range(4, 12)}
        size = dict(SIZE_15, BENCH=7)
        given = {"importSettings": {"scoring": "half_ppr", "teams": 12, "superflex": False, "roster": size}}
        whole = {"pasteSettings": {"v": 1, "roster": dict(size, SUPERFLEX=0)}}
        partial = {"pasteSettings": {"v": 1, "roster": dict(size, SUPERFLEX=0, BENCH=6, K=None, DST=None)}}
        cases = [("import", given, False, [True, 1], [True, 1]), ("whole lineup pasted", whole, False, [True, 1], [True, 1]),
                 ("nobody gave it", {}, False, [False, 0], [False, 0]), ("saved before this change", given, True, [True, 1], [False, 0])]
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for name, record, forget, visit, saved in cases:
                    with self.subTest(case=name):
                        page, errors = self._page(browser, base, "find.html", sized_league(13, shape, **record))
                        self.assertEqual(page.evaluate(SPOTS), ["pasted"] + visit)
                        self.assertEqual(self._reload_saved(page, base, forget), ["saved"] + saved)
                        self.assertEqual(errors, [])
                        page.close()
                # a partly read lineup is not a given size, during the visit or later
                page, errors = self._page(browser, base, "find.html", sized_league(13, shape, **partial))
                page.evaluate("r => { DDF.engine.apply({roster: r}); DDF.league.refresh(); }", dict(size, BENCH=6))
                self.assertIs(page.evaluate(SPOTS)[1], False)
                self.assertIs(self._reload_saved(page, base)[1], False)
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_ir_and_taxi_players_are_never_the_drop(self):
        """JEG-2196: 15 active players in 15 spots plus two on IR and taxi, my two least valuable. A card names an active one."""
        league = sized_league(13, {0: ["IR", "TAXI"], 4: ["IR"]}, **IMPORTED)
        off = {p["key"] for p in league["teams"][0]["players"] if p["slot"]}
        names = [p["name"] for p in league["teams"][0]["players"] if p["slot"]]
        active = {p["key"] for p in league["teams"][0]["players"]} - off
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for url, width in (("find.html", 1280), ("find.html", 375), ("waivers.html", 1280), ("waivers.html", 375)):
                    with self.subTest(page=url, width=width):
                        page, errors = self._page(browser, base, url, league, width)
                        page.evaluate("s => { DDF.engine.apply(s); }", league["importSettings"])
                        page.wait_for_selector(f"{PICKUP_PAGES[url][0]} [data-pickup]", timeout=120000)
                        got = page.evaluate(DROPS, list(PICKUP_PAGES[url]))
                        self.assertTrue(got["cards"] and got["results"])
                        self.assertEqual({k for k in got["cards"] + got["results"] + got["combos"]} - active, set(), "a drop that frees no roster spot")
                        self.assertFalse([n for n in names if n in got["text"]])
                        self.assertFalse(got["overflow"])
                        self.assertEqual(errors, [])
                        page.close()
                with self.subTest(page="team.html"):
                    page, errors = self._page(browser, base, "team.html", league)
                    page.evaluate("s => { DDF.engine.apply(s); }", league["importSettings"])
                    got = page.evaluate(TEAM_DROPS)
                    self.assertTrue(got["seen"] and got["waiver"], got)
                    self.assertEqual(set(got["seen"]) - active, set())
                    self.assertEqual(errors, [])
                    page.close()
                for width in (1280, 375):
                    with self.subTest(page="build.html", width=width):
                        page = browser.new_page(viewport={"width": width, "height": 900})
                        page.add_init_script(seed_script(league))
                        page.goto(f"{base}/build.html?mode=league&waivers=1", wait_until="domcontentloaded")
                        page.wait_for_selector("#wv-roster input:checked", state="attached", timeout=120000)
                        page.wait_for_function("() => /^Suggested/.test(document.getElementById('wv-suggest').textContent)", timeout=120000)
                        self.assertIn(page.evaluate("() => document.querySelector('#wv-roster input:checked').value"), active)
                        listed = set(page.evaluate("() => [...document.querySelectorAll('#wv-roster input')].map(i => i.value)"))
                        self.assertTrue(off <= listed, "the reader can still pick any player")
                        page.close()
            finally:
                browser.close()

    def test_no_card_when_only_ir_players_could_leave(self):
        """JEG-2196: a full roster whose only valued players are on IR (the rest matched no player): no pickup can be made."""
        league = sized_league(13, {0: ["IR", "IR"], 4: ["IR"]}, **IMPORTED)
        mine = league["teams"][0]
        for p in mine["players"][:13]:
            mine["unmatched"].append({"line": "Not found " + p["name"][-3:], "pos": "", "reason": "missing"})
        mine["players"] = mine["players"][13:]
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for url in PICKUP_PAGES:
                    with self.subTest(page=url):
                        page, errors = self._page(browser, base, url, league, 375)
                        page.evaluate("s => { DDF.engine.apply(s); DDF.league.refresh(); }", league["importSettings"])
                        self.assertEqual(page.evaluate(SPOTS)[2], 0)
                        got = page.evaluate(DROPS, list(PICKUP_PAGES[url]))
                        self.assertEqual([got["cards"], got["results"], got["combos"]], [[], [], []])
                        self.assertIn("No available player improves your starters or your bench right now.", got["note"])
                        self.assertEqual(errors, [])
                        page.close()
            finally:
                browser.close()

    def test_labelled_paste_shows_a_real_open_spot(self):
        """JEG-2198: a Yahoo page that prints labels, one bench row taken off my team, my IR slot filled: one spot is open."""
        text = (ROOT / "tests" / "fixtures" / "paste_defaults" / "yahoo-12team-superflex.txt").read_text()
        row = re.search(r"^BN\n.+\n.+\n.+\n", text, re.M)   # my team is the first one read
        short = text[:row.start()] + text[row.end():]
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for name, paste, want in (("full", text, 0), ("one bench row short", short, 1)):
                    with self.subTest(case=name):
                        page = browser.new_page()
                        page.goto(f"{base}/connect.html", wait_until="domcontentloaded")
                        page.wait_for_function("() => window.DDF && DDF.leaguePaste && DDF.engine && DDF.engine.controls && DDF.engine.controls() && DDF.engine.controls().getAllRows().length", timeout=120000)
                        record = page.evaluate("t => Object.assign(DDF.leaguePaste.record(DDF.leaguePaste.read(t, DDF.engine.controls().getAllRows()), 'paste'), {me: 0, own: 0})", paste)
                        page.close()
                        self.assertEqual(sum(1 for p in record["teams"][0]["players"] if p["slot"] == "IR"), 1)
                        page, errors = self._page(browser, base, "find.html", record)
                        page.evaluate("r => { DDF.engine.apply({roster: r}); DDF.league.refresh(); }", record["pasteSettings"]["roster"])
                        self.assertEqual(page.evaluate(SPOTS), ["pasted", True, want])
                        self.assertEqual(errors, [])
                        page.close()
            finally:
                browser.close()

    def test_saved_copy_counts_lines_that_matched_no_player(self):
        """JEG-2197: a full roster with one line that matched no player stays full for a returning reader."""
        def league(*lines):
            out = sized_league(13)
            out["teams"][0]["players"].pop()
            out["teams"][0]["unmatched"] += [dict({"line": f"Some Rookie {i} WR", "pos": "", "reason": "missing"}, **extra) for i, extra in enumerate(lines)]
            return dict(out, pasteSettings={"v": 1, "roster": dict(SIZE_15, SUPERFLEX=0)})
        cases = [("one line not matched", league({}), 0), ("that line is on IR", league({"slot": "IR"}), 1), ("nothing unmatched", league(), 1)]
        drop = "k => { const d = JSON.parse(localStorage['ddf.v2.workspaces']); d.workspaces[0].teams.forEach(t => k.forEach(x => delete t[x])); localStorage['ddf.v2.workspaces'] = JSON.stringify(d); DDF.league.refresh(); }"
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for name, record, want in cases:
                    with self.subTest(case=name):
                        page, errors = self._page(browser, base, "find.html", record)
                        page.evaluate("r => { DDF.engine.apply({roster: r}); DDF.league.refresh(); }", SIZE_15)
                        self.assertEqual(page.evaluate(SPOTS), ["pasted", True, want])
                        self.assertEqual(self._reload_saved(page, base), ["saved", True, want])
                        if name == "one line not matched":
                            page.evaluate(drop, ["unlisted"])   # saved before this change: the paste's own count is there
                            self.assertEqual(page.evaluate(SPOTS), ["saved", True, 0])
                            page.evaluate(drop, ["provenance"])   # older still: loads, and counts what it lists
                            self.assertEqual(page.evaluate(SPOTS), ["saved", True, 1])
                        self.assertEqual(errors, [])
                        page.close()
            finally:
                browser.close()

    def test_editing_a_saved_team_keeps_the_open_spots_right(self):
        """JEG-2197: a returning reader edits a full 15-spot team, one of whose lines matched nobody, on teams.html.

        Adding that very player by hand takes over the line, so dropping another then opens a spot. Adding anyone else, or
        editing a league saved before the lines were kept, leaves the count alone: never an open spot on a full roster.
        """
        store = "JSON.parse(localStorage['ddf.v2.workspaces']).workspaces[0].teams[0]"
        free = """() => { const on = new Set(JSON.parse(localStorage['ddf.v2.workspaces']).workspaces[0].teams.flatMap(t => t.entries.map(e => e.key)));
          const all = DDF.engine.controls().getAllRows(), n = r => all.filter(x => x.name === r.name).length;
          return all.filter(r => r.pos === 'WR' && !on.has(String(r.player_key)) && n(r) === 1).slice(0, 2).map(r => r.name); }"""
        listed = "n => [...document.querySelectorAll('#tm-options option')].map(o => o.value).find(v => v.startsWith(n + ' ('))"
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for name, add, old, want in (("the player of that line", 0, False, 1), ("somebody else", 1, False, 0), ("a league saved before", 0, True, 0)):
                    with self.subTest(added=name):
                        record = sized_league(13)
                        record["teams"][0]["players"].pop()
                        for team in record["teams"]:   # the reader gives kickers and defenses a key, so the saved copy lists them
                            for u in team["unmatched"]:
                                u.setdefault("key", f"x:{u['pos']}:{u['line'].lower()}")
                        record["teams"][0]["unmatched"].append({"line": "NAME WR", "pos": "", "reason": "missing"})
                        record["pasteSettings"] = {"v": 1, "roster": dict(SIZE_15, SUPERFLEX=0)}
                        page, errors = self._page(browser, base, "find.html", record)
                        page.evaluate("r => { DDF.engine.apply({roster: r}); DDF.league.refresh(); }", SIZE_15)
                        self.assertEqual(self._reload_saved(page, base), ["saved", True, 0])
                        names = page.evaluate(free)
                        page.evaluate("""([line, old]) => { const d = JSON.parse(localStorage['ddf.v2.workspaces']), t = d.workspaces[0].teams[0];
                          if (old) delete t.unlisted; else if (Array.isArray(t.unlisted)) t.unlisted = t.unlisted.map(l => l.replace('NAME', line));
                          localStorage['ddf.v2.workspaces'] = JSON.stringify(d); }""", [names[0], old])
                        page.goto(f"{base}/teams.html", wait_until="domcontentloaded")
                        page.wait_for_function("() => document.querySelectorAll('#tm-options option').length > 50", timeout=120000)
                        before = page.evaluate(store)
                        page.fill("#tm-find", page.evaluate(listed, names[add]))
                        page.click("#tm-add")
                        self.assertEqual(len(page.evaluate(store)["entries"]), len(before["entries"]) + 1)
                        page.click("#tm-undo")
                        self.assertEqual({k: v for k, v in page.evaluate(store).items() if k not in ("updatedAt", "provenance")},
                                         {k: v for k, v in before.items() if k not in ("updatedAt", "provenance")}, "Undo puts the line back")
                        page.fill("#tm-find", page.evaluate(listed, names[add]))
                        page.click("#tm-add")
                        page.click("#tm-rows button[data-remove]")
                        page.goto(f"{base}/find.html", wait_until="domcontentloaded")
                        page.wait_for_function(LEAGUE_READY, timeout=120000)
                        page.wait_for_function("() => DDF.find && DDF.find.openSpots", timeout=120000)
                        self.assertEqual(page.evaluate(SPOTS), ["saved", True, want])
                        self.assertEqual(errors, [])
                        page.close()
            finally:
                browser.close()

    def test_open_spots_follow_the_players_after_roster_moves(self):
        """JEG-1773: 15 active lines in 15 spots plus one player on IR and one on taxi. A move whose add is already on a roster
        only drops: dropping the IR or taxi player opens no spot, dropping an active one does. Same after a reload, in the
        saved copy, with a line that matched nobody (JEG-2197), and Undo brings back the first answer."""
        plain = sized_league(13, {0: ["IR", "TAXI"], 4: ["IR"]}, **IMPORTED)
        lined = sized_league(13, {0: ["IR", "TAXI"], 4: ["IR"]}, **IMPORTED)
        lined["teams"][0]["players"].pop(0)
        lined["teams"][0]["unmatched"].append({"line": "Some Rookie WR", "pos": "", "reason": "missing"})
        twice = sized_league(13, {0: ["IR", "TAXI"], 4: ["IR"]}, **IMPORTED)   # one row read as a player and as a kicker
        twice["teams"][0]["unmatched"].append({"line": twice["teams"][0]["players"][5]["line"], "pos": "K", "reason": "kdef", "key": "x:K:twice"})
        ir, taxi = (next(p["key"] for p in plain["teams"][0]["players"] if p["slot"] == s) for s in ("IR", "TAXI"))
        active, other = plain["teams"][0]["players"][5]["key"], plain["teams"][0]["players"][6]["key"]
        rival = plain["teams"][3]["players"][0]["key"]   # on a roster, so the add is skipped
        free = "() => DDF.league.current().waivers[0].key"
        cases = [("IR player", [(rival, ir)], 0), ("taxi player", [(rival, taxi)], 0), ("both", [(rival, ir), (rival, taxi)], 0),
                 ("active player", [(rival, active)], 1), ("active and IR player", [(rival, active), (rival, ir)], 1),
                 ("active player for a free one", [("free", active)], 0), ("IR player for a free one", [("free", ir)], 0),
                 ("IR player, then added back for an active one", [(rival, ir), (ir, active)], 0),
                 ("two active players", [(rival, active), (rival, other)], 2)]
        put = "ms => DDF.league.setMoves(ms.map((m, i) => ({add: m[0], drop: m[1], at: i + 1})))"
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for league, record in (("import", plain), ("a line that matched nobody", lined), ("a row read twice", twice), ("saved copy", lined)):
                    page, errors = self._page(browser, base, "find.html", record)
                    page.evaluate("s => { DDF.engine.apply(s); DDF.league.refresh(); }", record["importSettings"])
                    if league == "saved copy":
                        self._reload_saved(page, base)
                    self.assertEqual(page.evaluate(SPOTS)[1:], [True, 0], league)
                    source, pick = page.evaluate(SPOTS)[0], page.evaluate(free)
                    self.assertEqual(source, "saved" if league == "saved copy" else "pasted")
                    for name, moves, want in cases:
                        with self.subTest(league=league, drop=name):
                            page.evaluate(put, [[pick if a == "free" else a, d] for a, d in moves])
                            self.assertEqual(page.evaluate(SPOTS), [source, True, want])
                    with self.subTest(league=league, after="reload"):
                        page.evaluate(put, [[rival, ir]])
                        page.reload(wait_until="domcontentloaded")
                        page.wait_for_function("() => window.DDF && DDF.find && DDF.find.openSpots && DDF.league.current && DDF.league.current()", timeout=120000)
                        self.assertEqual(page.evaluate("() => DDF.league.moves().length"), 1)
                        self.assertEqual(page.evaluate(SPOTS), [source, True, 0])
                    self.assertEqual(errors, [])
                    page.close()
                for width in (1280, 375):
                    with self.subTest(page="waivers.html", width=width):   # the page's own cards and its Undo button
                        page, errors = self._page(browser, base, "waivers.html", plain, width)
                        page.evaluate("s => { DDF.engine.apply(s); }", plain["importSettings"])
                        page.evaluate(put, [[rival, active], [rival, ir]])
                        page.reload(wait_until="domcontentloaded")
                        page.wait_for_selector("#adds [data-pickup]", timeout=120000)
                        self.assertEqual(page.evaluate(SPOTS)[2], 1)
                        page.click("#undo-move")
                        self.assertEqual(page.evaluate(SPOTS)[2], 1)
                        page.click("#undo-move")
                        self.assertEqual(page.evaluate(SPOTS)[2], 0)
                        page.evaluate(put, [[rival, ir]])
                        page.reload(wait_until="domcontentloaded")
                        page.wait_for_selector("#adds [data-pickup]", timeout=120000)
                        got = page.evaluate(CARDS, list(PICKUP_PAGES["waivers.html"]))
                        self.assertTrue(got["cards"])
                        self.assertEqual([c for c in got["cards"] if c[1] or not c[0]], [], "an open spot on a full roster")
                        self.assertFalse(got["overflow"])
                        self.assertEqual(errors, [])
                        page.close()
            finally:
                browser.close()

    def test_open_spots_after_a_player_changes_teams(self):
        """JEG-1773: Edit teams moves my IR player to another team: my full roster stays full. An active one opens a spot."""
        league = sized_league(13, {0: ["IR"], 4: ["IR"]}, **IMPORTED)
        mine = league["teams"][0]["players"]
        listed = "k => { const r = DDF.engine.controls().getAllRows().find(x => String(x.player_key) === k); return [...document.querySelectorAll('#tm-options option')].map(o => o.value).find(v => v.startsWith(r.name + ' (' + r.pos)); }"
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for saved in (False, True):
                    for name, player, want in (("IR", mine[-1], 0), ("active", mine[5], 1)):
                        with self.subTest(player=name, saved=saved):
                            page, errors = self._page(browser, base, "find.html", league)
                            page.evaluate("s => { DDF.engine.apply(s); DDF.league.refresh(); }", league["importSettings"])
                            if saved:
                                self._reload_saved(page, base)
                            page.goto(f"{base}/teams.html?team=3", wait_until="domcontentloaded")
                            page.wait_for_function("() => document.querySelectorAll('#tm-options option').length > 50", timeout=120000)
                            page.fill("#tm-find", page.evaluate(listed, player["key"]))
                            page.click("#tm-add")
                            page.click("#tm-move")
                            page.goto(f"{base}/find.html", wait_until="domcontentloaded")
                            page.wait_for_function(LEAGUE_READY, timeout=120000)
                            page.wait_for_function("() => DDF.find && DDF.find.openSpots", timeout=120000)
                            self.assertEqual(page.evaluate(SPOTS), ["saved" if saved else "pasted", True, want])
                            self.assertEqual(page.evaluate("() => DDF.league.current().teams[3].notHeld"), 0, "the player holds a spot on the new team")
                            self.assertEqual(errors, [])
                            page.close()
            finally:
                browser.close()

    def test_guard_fails_without_the_strict_cap(self):
        src = (DIST / "find-engine.js").read_text()
        needle = "if (small !== null) return Math.max(0, Math.min(size, small) - mineHeld);"
        self.assertIn(needle, src)
        with serve(DIST, {"find-engine.js": src.replace(needle, "").encode()}) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, _ = self._page(browser, base, "find.html", full_paste_league())
                errors = strict_errors(page)
                self.assertTrue(any("rivalIr" in e for e in errors) and any("myIr" in e for e in errors), errors)
            finally:
                browser.close()

    def test_guard_fails_on_drift(self):
        src = (DIST / "find-engine.js").read_text()
        needle = "if (seen !== null && seen >= mineHeld) size = Math.min(size, seen);"
        self.assertIn(needle, src)
        with serve(DIST, {"find-engine.js": src.replace(needle, "").encode()}) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, _ = self._page(browser, base, "find.html", full_paste_league())
                self.assertTrue(any("0 open spots" in e for e in open_errors(page)), "dropping the league cap was not caught")
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
