// test_unpriced_roster_lines.js: JEG-2216. A rostered player no source prices joins his team, from the Sleeper and ESPN
// imports and from a pasted roster, and a roster line that names nobody is listed, not dropped.
// Run: node tests/test_unpriced_roster_lines.js
// Before: extractPlayers (app/v2/roster-paste.js) put such a line with the page's headings and buttons, so the team was a
// player short and the page did not say so. In a list of bare names his line even became the name of a new team.
// Rules held here: a priced player keeps every line he had; prose, headings, settings and team names are never players; a
// name the lines around it do not confirm is listed, not added; without opts.others the readers answer as before.
"use strict";
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const ROOT = path.resolve(__dirname, "..");
global.window = globalThis;
const P = globalThis.DDFRosterPaste = require(path.join(ROOT, "app", "v2", "roster-paste.js"));
require(path.join(ROOT, "app", "next", "rosterparse.js"));
globalThis.TradeValueKDef = JSON.parse(fs.readFileSync(path.join(ROOT, "tests", "fixtures", "defense_names", "kickers.json"), "utf8"));
const LP = require(path.join(ROOT, "app", "next", "league-paste.js"));
const SL = require(path.join(ROOT, "app", "next", "sleeper-import.js"));
const ES = require(path.join(ROOT, "app", "next", "espn-import.js"));
const fixture = f => fs.readFileSync(path.join(ROOT, "tests", "fixtures", f), "utf8");

// The priced players are the published table; the unpriced ones are a fixed list with keys no table row has.
const TABLE = JSON.parse(fs.readFileSync(path.join(ROOT, "app", "next", "players-table-1.json"), "utf8"));
const ROWS = TABLE.map(r => { const f = r.split("|"); return {name: f[0], pos: f[1], team: f[2], player_key: Number(f[3])}; });
const OTHERS = [["Quincy Testerman", "QB", ""], ["Rufus Benchley", "RB", "ATL"], ["Walt Sideline Jr.", "WR", ""], ["Theo Practice", "TE", "DAL"], ["Tyler Johnson", "WR", ""]]
  .map(([name, pos, team], i) => ({player_key: String(900001 + i), name, pos, team}));
const OF = {QB: OTHERS[0], RB: OTHERS[1], WR: OTHERS[2], TE: OTHERS[3]};
const NOBODY = "Bartholomew Nobodyson";

let passed = 0, failed = 0;
const tests = [];
const test = (name, fn) => tests.push([name, fn]);
const read = text => LP.read(text, ROWS, {table: TABLE, others: OTHERS});
const names = t => t.players.map(p => p.name);
const lines = t => t.unmatched.filter(u => u.reason === "missing").map(u => u.line);
// one team's lines, as a page's block is read
const look = text => { const x = P.extractPlayers(text, ROWS, {others: OTHERS}).extra; return {players: x.players.map(p => p.name), listed: x.unmatched.map(u => u.line)}; };

const middle = res => { const n = res.teams.reduce((a, t, i) => (t.players.length > res.teams[a].players.length ? i : a), 0), p = res.teams[n].players; return [n, p[p.length >> 1]]; };

const PAGES = ["league_paste/espn-league-rosters.txt", "league_paste/espn-league-rosters-split-record.txt", "league_paste/yahoo-league-rosters.txt",
  "paste_defaults/espn-10team.txt", "paste_defaults/sleeper-14team.txt", "paste_defaults/yahoo-12team-superflex.txt", "entry_flow/uso-rosters.txt",
  "defense_names/uso-bare-names.txt", "defense_names/yahoo-screenshot-bare-names.txt", "entry_paste/01-yahoo-iphone.txt", "entry_paste/02-yahoo-markdown.txt",
  "entry_paste/03-espn.txt", "entry_paste/04-owner-line.txt", "entry_paste/06-inline-lists.txt", "entry_paste/07-csv.txt", "entry_paste/12-sleeper-style.txt"];

PAGES.forEach(f => {
  test(`an unpriced player in a priced one's place joins that team and changes nothing else: ${f}`, () => {
    const text = fixture(f), before = LP.read(text, ROWS, {table: TABLE});
    assert.deepStrictEqual(read(text), before, "a page of priced players reads the same");
    // the middle player of the biggest team, never the first or last line of a list
    const [n, him] = middle(before), other = OF[him.pos];
    const after = read(text.split(him.name).join(other.name));
    assert.deepStrictEqual(after.teams.map(t => t.name), before.teams.map(t => t.name), "the same teams");
    after.teams.forEach((t, i) => assert.deepStrictEqual(names(t).filter(n => n !== other.name), names(before.teams[i]).filter(n => n !== him.name), `${t.name}: the other players`));
    assert.strictEqual(after.teams[n].players.find(p => p.name === other.name).key, other.player_key);
    assert.deepStrictEqual([after.matched, after.missing, after.look], [before.matched, before.missing, before.look], "the counts");
    assert.deepStrictEqual(after.pasteSettings, before.pasteSettings, "the settings read from the page");
  });
});

["league_paste/espn-league-rosters.txt", "league_paste/yahoo-league-rosters.txt", "paste_defaults/sleeper-14team.txt", "entry_flow/uso-rosters.txt", "entry_paste/02-yahoo-markdown.txt",
  "entry_paste/06-inline-lists.txt"].forEach(f => {
  test(`a roster row that names nobody is listed on its team: ${f}`, () => {
    const text = fixture(f), before = LP.read(text, ROWS, {table: TABLE}), [n, him] = middle(before);
    const after = read(text.split(him.name).join(NOBODY));
    assert.deepStrictEqual(after.teams.map(t => t.name), before.teams.map(t => t.name));
    assert.ok(lines(after.teams[n]).some(l => l.includes(NOBODY)), JSON.stringify(after.teams[n].unmatched));
    assert.deepStrictEqual([after.matched, after.missing], [before.matched - 1, before.missing + 1]);
  });
});

test("the lines that make a player: his row, however the page prints it", () => {
  ["Rufus Benchley RB ATL", "BN Rufus Benchley", "RB\nRufus Benchley", "BN\nRufus Benchley\nWR", "Rufus Benchley\nATL RB", "Rufus Benchley\nRB - FA", "Rufus BenchleyQ\nAtl - RB",
    "Rufus BenchleyRufus Benchley\nATL RB", "Benchley, Rufus\tRB\tATL", "12  Rufus Benchley  ATL  RB  10  8  18  12.4", "| BN | Rufus Benchley Q Atl - RB Sun 1:00 pm @ Mia |",
    "Active\tRB\tRufus Benchley\tATL\tvs MIA\t11.0\t8.7", "Josh Allen\nRufus Benchley\nPuka Nacua"].forEach(t => assert.deepStrictEqual(look(t), {players: ["Rufus Benchley"], listed: []}, t));
});

test("a news line, a heading and a settings line are not players, beside a row that is", () => {
  const row = "\nTE\nTheo Practice\nDAL TE";
  ["Falcons sign Rufus Benchley to the practice squad", "RB Rufus Benchley signs with Atlanta", "Rufus Benchley (ankle) misses practice", "Manager Rufus Benchley",
    "QB Passing Yards\nRB Rushing Yards\nWR Receiving Yards", "Roster Positions QB, RB, RB, WR, WR, TE, FLEX", "Josh Allen\nBUF QB\nFree Agency", "View Team\nPropose Trade"]
    .forEach(t => assert.deepStrictEqual(look(t + row), {players: ["Theo Practice"], listed: []}, t));
});

test("a name the page does not confirm is listed, never added", () => {
  ["Rufus Benchley", "WR Rufus Benchley ATL", "Rufus Benchley RB ATL signs a new deal"].forEach(t => assert.deepStrictEqual(look(t), {players: [], listed: [t]}, t));
});

test("a priced player keeps his line when an unpriced one has the same name", () => {
  const twin = [{player_key: "900099", name: "Josh Allen", pos: "QB", team: ""}].concat(OTHERS);
  const got = LP.fromBlocks([{name: "A", text: "Josh Allen QB\nRufus Benchley RB"}, {name: "B", text: "Jordan Love QB GB"}], ROWS, {others: twin});
  assert.deepStrictEqual(got.teams[0].players.map(p => p.key), [String(ROWS.find(r => r.name === "Josh Allen").player_key), "900002"]);
  // two of the name on one imported roster are two players
  const both = LP.fromBlocks([{name: "A", text: "Josh Allen QB BUF\nJosh Allen QB"}, {name: "B", text: "Jordan Love QB GB"}], ROWS, {others: twin});
  assert.deepStrictEqual(both.teams[0].players.map(p => p.key), [String(ROWS.find(r => r.name === "Josh Allen").player_key), "900099"]);
});

test("a list of bare names: his line is not the next team's name, and a team that has his name stays a team", () => {
  const league = (second, fifth) => [["Alpha Dogs", ["Josh Allen", "Bijan Robinson", "Ja'Marr Chase", "Puka Nacua"]], [second, ["Jordan Love", "Saquon Barkley", "CeeDee Lamb", "Nico Collins"]],
    ["Gamma Rays", ["Joe Burrow", fifth, "Tee Higgins", "Drake London"]]];
  [league("Beta Blockers", "Rufus Benchley"), league("Rufus Benchley", "Breece Hall")].forEach(teams => {
    const got = read(teams.map(([n, p]) => [n].concat(p).join("\n")).join("\n"));
    assert.deepStrictEqual(got.teams.map(t => [t.name, names(t).sort()]), teams.map(([n, p]) => [n, p.slice().sort()]));
  });
});

test("one roster per player: a second team that lists him does not get him", () => {
  const got = LP.readWithNames("Team A\nRufus Benchley RB ATL\nJosh Allen QB BUF\nTeam B\nJordan Love QB GB\nRufus Benchley RB ATL", ["Team A", "Team B"], ROWS, {table: TABLE, others: OTHERS});
  assert.deepStrictEqual(got.teams.map(names), [["Josh Allen", "Rufus Benchley"], ["Jordan Love"]]);
});

test("the roster check no longer calls the team short", () => {
  const page = p => `Alpha (1-0)\nSLOT\tPLAYER\nQB\nJosh Allen\nBUF QB\nBN\n${p}\nATL RB\nBeta (0-1)\nSLOT\tPLAYER\nQB\nJordan Love\nGB QB\nBN\nPuka Nacua\nLAR WR\n`;
  assert.deepStrictEqual([LP.rosterCheck(read(page("Rufus Benchley"))), LP.rosterCheck(read(page(NOBODY)))], [[], []]);
});

const sleeper = (players, rosters) => {
  const id = "100000000000000001", json = {[`/league/${id}`]: JSON.parse(fixture("sleeper/league.json")), [`/league/${id}/users`]: JSON.parse(fixture("sleeper/users.json")),
    [`/league/${id}/rosters`]: rosters, "/state/nfl": JSON.parse(fixture("sleeper/state.json")), "sleeper-players.json": {v: 1, p: players}};
  SL._reset();
  return SL.load(id, {rows: ROWS, others: OTHERS, table: TABLE, fetch: url => {
    const hit = Object.keys(json).find(k => url.endsWith(k));
    return Promise.resolve({ok: !!hit, status: hit ? 200 : 404, json: () => Promise.resolve(hit ? json[hit] : null)});
  }});
};
test("Sleeper import: he is on the team, on IR when the league has him there, and an unknown player is listed", async () => {
  const out = await sleeper({1: ["Josh Allen", "QB", "BUF"], 2: ["Rufus Benchley", "RB", "ATL"], 3: [NOBODY, "WR", "DAL"], 4: ["Jordan Love", "QB", "GB"], 5: ["Tyler Johnson", "WR", ""]},
    [{roster_id: 1, owner_id: "u1", players: ["1", "2", "3", "KC"], reserve: ["2"]}, {roster_id: 2, owner_id: "u2", players: ["4", "5"]}]);
  assert.strictEqual(out.ok, true, out.code);
  const [a, b] = out.result.teams;
  assert.deepStrictEqual(a.players.map(p => [p.name, p.key, p.slot]), [["Josh Allen", a.players[0].key, ""], ["Rufus Benchley", "900002", "IR"]]);
  assert.deepStrictEqual(a.unmatched.map(u => [u.line, u.reason]), [["KC Defense DEF", "kdef"], [NOBODY + " WR DAL", "missing"]]);
  assert.deepStrictEqual([names(b), b.unmatched], [["Jordan Love", "Tyler Johnson"], []], "his own name, not a priced player's initial");
  assert.deepStrictEqual([out.result.matched, out.result.missing], [4, 1]);
});

test("ESPN import: the same", () => {
  const entry = (fullName, defaultPositionId, proTeamId, lineupSlotId) => ({lineupSlotId, playerPoolEntry: {player: {fullName, defaultPositionId, proTeamId}}});
  const j = {settings: {name: "Test", size: 2}, teams: [
    {id: 1, name: "Alpha", roster: {entries: [entry("Josh Allen", 1, 2, 0), entry("Walt Sideline Jr.", 3, 0, 20), entry(NOBODY, 4, 6, 20)]}},
    {id: 2, name: "Beta", roster: {entries: [entry("Jordan Love", 1, 9, 0), entry("Theo Practice", 4, 6, 21)]}}]};
  const out = ES.fromLeague(j, j, "1", {rows: ROWS, others: OTHERS, table: TABLE});
  assert.deepStrictEqual(out.result.teams.map(names), [["Josh Allen", "Walt Sideline Jr."], ["Jordan Love", "Theo Practice"]]);
  assert.deepStrictEqual(out.result.teams.map(lines), [[NOBODY + " TE DAL"], []]);
  assert.strictEqual(out.result.teams[1].players[1].slot, "IR");
});

(async () => {
  for (const [name, fn] of tests) {
    try { await fn(); passed++; console.log(`  ok  ${name}`); } catch (e) { failed++; console.log(`  FAIL ${name}\n       ${e.message}`); }
  }
  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})();
