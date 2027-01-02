// test_entry_league_paste.js — JEG-1538: the connect.html paste reader (app/next/league-paste.js).
// Run: node tests/test_entry_league_paste.js
// 1. Parity: on the live whole-league fixtures (tests/fixtures/league_paste), read() gives the same teams and players
//    as the live reader DDFRosterPaste.parseLeague, so a paste the live League tab reads today reads the same here.
// 2. Regression: tests/fixtures/entry_paste, the rosterparse.js fixtures from the redesign, including two real pastes
//    (01 iPhone Safari tab text, 02 Yahoo markdown; team and league names replaced): team names (*.expect.json) and the
//    matched players per team (players.expect.json) against the published player table.
// 3. The edit-names path (readWithNames), one-team pages, and the ddf:pasted record shape setup.html reads.
"use strict";
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const ROOT = path.resolve(__dirname, "..");
global.window = globalThis;
globalThis.DDFRosterPaste = require(path.join(ROOT, "app", "v2", "roster-paste.js"));
require(path.join(ROOT, "app", "next", "rosterparse.js"));
const LP = require(path.join(ROOT, "app", "next", "league-paste.js"));
const TABLE = JSON.parse(fs.readFileSync(path.join(ROOT, "app", "next", "players-table-1.json"), "utf8"));
const TABLE_ROWS = TABLE.map(r => { const f = r.split("|"); return {name: f[0], pos: f[1], team: f[2], player_key: Number(f[3])}; });

let passed = 0, failed = 0;
function test(name, fn) {
  try { fn(); passed++; console.log(`  ok  ${name}`); }
  catch (error) { failed++; console.log(`  FAIL ${name}\n       ${error.message}`); }
}

// 1. parity with the live reader
const LIVE_DIR = path.join(ROOT, "tests", "fixtures", "league_paste");
const LIVE_TEAMS = JSON.parse(fs.readFileSync(path.join(LIVE_DIR, "teams.json"), "utf8"));
const LIVE_ROWS = [];
Object.values(LIVE_TEAMS).forEach(rows => rows.forEach(([name, team, pos]) => {
  if (pos !== "K" && pos !== "D/ST") LIVE_ROWS.push({player_key: name.toLowerCase().replace(/[^a-z]/g, "_"), name, pos, team});
}));
fs.readdirSync(LIVE_DIR).filter(f => f.endsWith(".txt")).sort().forEach(f => {
  test(`parity with parseLeague: ${f}`, () => {
    const text = fs.readFileSync(path.join(LIVE_DIR, f), "utf8");
    const live = DDFRosterPaste.parseLeague(text, LIVE_ROWS);
    const ours = LP.read(text, LIVE_ROWS);
    assert.ok(live.teams.length >= 2, "the live reader reads this fixture");
    assert.strictEqual(ours.ok, true, `read() ok (${ours.reason})`);
    assert.deepStrictEqual(ours.teams.map(t => t.name), live.teams.map(t => t.teamName), "team names");
    ours.teams.forEach((t, i) => assert.deepStrictEqual(t.players.map(p => p.key).sort(), live.teams[i].players.map(p => String(p.id)).sort(), `${t.name} players`));
    assert.strictEqual(ours.site, live.site, "site");
  });
});

// JEG-2198: players a rosters page lists on IR are marked; the lines, counts and settings read are as they were
const marks = res => res.teams.map(t => t.players.concat(t.unmatched).filter(p => p.slot).map(p => (p.name || p.line) + " " + p.slot));
["espn-league-rosters.txt", "espn-league-rosters-split-record.txt", "sleeper-league-rosters.txt", "yahoo-league-rosters.txt"].forEach(f => {
  test(`IR players are marked: ${f}`, () => {
    const res = LP.read(fs.readFileSync(path.join(LIVE_DIR, f), "utf8"), LIVE_ROWS);
    assert.deepStrictEqual(marks(res).flat(), ["Deebo Samuel Sr. IR", "Zach Charbonnet IR"], "an empty IR slot marks nobody");
  });
});
["yahoo-12team-superflex.txt", "espn-10team.txt"].forEach(f => {
  test(`IR players are marked, one per team, and the settings read do not change: ${f}`, () => {
    const text = fs.readFileSync(path.join(ROOT, "tests", "fixtures", "paste_defaults", f), "utf8"), res = LP.read(text, TABLE_ROWS);
    assert.deepStrictEqual(marks(res).map(m => m.length), res.teams.map(() => 1));
    assert.deepStrictEqual(LP.inferSettings(text, {teams: res.teams.map(t => Object.assign({}, t, {players: t.players.map(p => Object.assign({}, p, {slot: ""}))}))}), res.pasteSettings);
    const named = LP.readWithNames(text, res.teams.map(t => t.name), TABLE_ROWS);
    assert.deepStrictEqual(marks(named), marks(res), "the edit-names path marks the same players");
  });
});
test("IR as an injury status, or a page without a label on every row, marks nobody", () => {
  const two = rows => LP.read(["Alpha (5-1-0)", ...rows, "", "Beta (4-2-0)", "QB", "Josh Allen", "BN", "Bijan Robinson", "BN", "Derrick Henry"].join("\n"), TABLE_ROWS);
  const status = two(["Jordan Love", "IR", "Saquon Barkley", "CeeDee Lamb"]);   // IR is Jordan Love's status
  assert.strictEqual(status.teams[0].players.length, 3);
  assert.deepStrictEqual(marks(status), [[], []]);
  const labelled = two(["QB", "Jordan Love", "IR", "GB - QB", "BN", "Saquon Barkley", "PHI - RB", "BN", "CeeDee Lamb"]);   // a status on a labelled row
  assert.strictEqual(labelled.teams[0].players.length, 3);
  assert.deepStrictEqual(marks(labelled), [[], []]);
  // a row without a label under a player whose status is IR or NA: the status is not that row's label
  ["IR", "NA"].forEach(st => {
    const gap = two(["QB", "Jordan Love", "RB", "Saquon Barkley", st, "Kyren Williams", "WR", "CeeDee Lamb"]);
    assert.strictEqual(gap.teams[0].players.length, 4);
    assert.deepStrictEqual(marks(gap), [[], []], st + " is Saquon Barkley's status");
  });
  const slots = two(["QB", "Jordan Love", "GB - QB", "TAXI", "Saquon Barkley", "PHI - RB", "NA", "CeeDee Lamb"]);
  assert.deepStrictEqual(marks(slots), [["Saquon Barkley TAXI", "CeeDee Lamb IR"], []]);
});

// 2. redesign fixtures, real pastes included
const DIR = path.join(ROOT, "tests", "fixtures", "entry_paste");
const PLAYERS = JSON.parse(fs.readFileSync(path.join(DIR, "players.expect.json"), "utf8"));
fs.readdirSync(DIR).filter(f => f.endsWith(".txt")).sort().forEach(f => {
  test(`entry fixture: ${f}`, () => {
    const text = fs.readFileSync(path.join(DIR, f), "utf8");
    const names = JSON.parse(fs.readFileSync(path.join(DIR, f.replace(".txt", ".expect.json")), "utf8"));
    assert.deepStrictEqual(window.DDF.rosterParse.teams(text, {players: TABLE}).map(t => t.name), names, "rosterparse team names");
    const res = LP.read(text, TABLE_ROWS, {table: TABLE});
    const want = PLAYERS[f];
    assert.strictEqual(res.ok, want.ok, `ok (${res.reason})`);
    assert.strictEqual(res.reason, want.reason, "reason");
    assert.deepStrictEqual(res.teams.map(t => ({name: t.name, players: t.players.map(p => p.name), unmatched: t.unmatched.map(u => u.reason)})), want.teams);
    if (res.ok) assert.deepStrictEqual(res.teams.map(t => t.name), names, "read() keeps rosterparse's names");
    res.teams.forEach(t => t.players.forEach(p => {
      assert.ok(p.key && /^\d+$/.test(p.key), `${p.name}: engine key`);
      assert.strictEqual(String(TABLE[p.id]).split("|")[3], p.key, `${p.name}: table id points at the same player`);
    }));
  });
});

// 3. edit names, one team, record
test("readWithNames: typed names split a paste the reader could not", () => {
  const text = "zzz\nGG!\nJosh Allen\nBijan Robinson\nTT!\nJordan Love\nSaquon Barkley\n";
  const res = LP.readWithNames(text, ["GG!", "TT!"], TABLE_ROWS, {table: TABLE});
  assert.strictEqual(res.ok, true);
  assert.deepStrictEqual(res.teams.map(t => [t.name, t.players.map(p => p.name)]), [["GG!", ["Josh Allen", "Bijan Robinson"]], ["TT!", ["Jordan Love", "Saquon Barkley"]]]);
});
test("readWithNames: a typed name not in the paste is still a team, one name is not a league", () => {
  const res = LP.readWithNames("GG!\nJosh Allen\n", ["GG!", "Somebody Else"], TABLE_ROWS);
  assert.deepStrictEqual(res.teams.map(t => [t.name, t.players.length]), [["GG!", 1], ["Somebody Else", 0]]);
  assert.strictEqual(LP.readWithNames("GG!\nJosh Allen\n", ["GG!"], TABLE_ROWS).ok, false);
});
test("a team named like a player's first name does not swallow that player", () => {
  const res = LP.read("Josh\nJosh Allen\nBijan Robinson\nMike\nJordan Love\nSaquon Barkley\n", TABLE_ROWS, {table: TABLE});
  assert.deepStrictEqual(res.teams.map(t => [t.name, t.players.map(p => p.name)]), [["Josh", ["Josh Allen", "Bijan Robinson"]], ["Mike", ["Jordan Love", "Saquon Barkley"]]]);
  const paren = LP.readWithNames("Josh (5-2)\nJosh Allen (QB BUF)\nMike (Walt)\nMike Evans (WR TB)\n", ["Josh", "Mike"], TABLE_ROWS);
  assert.deepStrictEqual(paren.teams.map(t => [t.name, t.players.map(p => p.name)]), [["Josh", ["Josh Allen"]], ["Mike", ["Mike Evans"]]]);
  const named = LP.readWithNames("Allen\nKyler Murray\nJosh Allen\nKyler\nJordan Love\n", ["Allen", "Kyler"], TABLE_ROWS);
  assert.deepStrictEqual(named.teams.map(t => [t.name, t.players.map(p => p.name)]), [["Allen", ["Kyler Murray", "Josh Allen"]], ["Kyler", ["Jordan Love"]]]);
});
test("kickers and defenses keep the live roster key", () => {
  const res = LP.read(fs.readFileSync(path.join(DIR, "01-yahoo-iphone.txt"), "utf8"), TABLE_ROWS, {table: TABLE});
  const kd = res.teams[1].unmatched.filter(u => u.reason === "kdef");
  assert.strictEqual(kd.length, 1);
  assert.ok(/^x:DEF:/.test(kd[0].key), kd[0].key);
});
test("readWithNames: a long typed name is one team", () => {
  const long = "The Long Name Report With Bill And Friends";
  const res = LP.readWithNames("GG!\nJosh Allen\n", ["GG!", long], TABLE_ROWS);
  assert.deepStrictEqual(res.teams.map(t => t.name), ["GG!", long]);
});
test("unreadable and empty pastes", () => {
  assert.strictEqual(LP.read("", TABLE_ROWS).reason, "empty");
  const r = LP.read("Alpha Squad\nfoo bar\nBeta Crew\nbaz qux", TABLE_ROWS);
  assert.strictEqual(r.ok, false);
  assert.strictEqual(r.reason, "unreadable");
});
test("record: the ddf:pasted shape setup.html reads", () => {
  const res = LP.read(fs.readFileSync(path.join(DIR, "03-espn.txt"), "utf8"), TABLE_ROWS, {table: TABLE});
  const rec = LP.record(res, "paste");
  assert.deepStrictEqual(Object.keys(rec).sort(), ["enteredAt", "leagueId", "leagueState", "leagueStateReason", "me", "pasteSettings", "platform", "site", "source", "suggestedName", "teams", "v", "weeksFilled"]);   // JEG-1685: leagueState (null with a reason for a paste), weeksFilled
  assert.ok(/^\d{4}-\d{2}-\d{2}$/.test(rec.enteredAt), "enteredAt is a local date");
  assert.strictEqual(rec.me, null);
  assert.deepStrictEqual(Object.keys(rec.teams[0]).sort(), ["name", "players", "unmatched"]);
  assert.deepStrictEqual(Object.keys(rec.teams[0].players[0]).sort(), ["id", "key", "line", "name", "pos", "slot", "team"]);
});

// 4. League name, ID and platform from the page header (JEG-1564)
const LEAGUE_CASES = [
  ["entry_paste/02-yahoo-markdown.txt", {leagueName: "Sample League", leagueId: "123456", platform: "yahoo"}],
  ["entry_paste/01-yahoo-iphone.txt", {leagueName: null, leagueId: null}],
  ["entry_paste/03-espn.txt", {leagueName: null, leagueId: null}],
  ["league_paste/espn-league-rosters.txt", {leagueName: "Test Skeeper League", platform: "espn"}],
  ["league_paste/sleeper-league-rosters.txt", {leagueName: null, platform: "sleeper"}],
  ["roster_paste/yahoo-team.txt", {leagueName: "Test League Name", leagueId: "000000", platform: "yahoo"}],
  ["roster_paste/espn-team.txt", {leagueName: null, platform: "espn"}],
];
LEAGUE_CASES.forEach(([f, want]) => test(`league header: ${f}`, () => {
  const text = fs.readFileSync(path.join(ROOT, "tests", "fixtures", f), "utf8");
  const got = window.DDF.rosterParse.league(text, {teams: window.DDF.rosterParse.teams(text, {players: TABLE})});
  Object.keys(want).forEach(k => assert.strictEqual(got[k], want[k], k));
}));
test("league header: section headings and team names are never the league name", () => {
  const rp = window.DDF.rosterParse;
  assert.strictEqual(rp.league("Starting Rosters\nTeam\nWeek 9\n").leagueName, null);
  assert.strictEqual(rp.league("League Rosters\nSettings\n").leagueName, null);
  assert.strictEqual(rp.league("League Rosters\nGridiron Gurus\nQB Josh Allen BUF\n", {teams: [{name: "Gridiron Gurus"}]}).leagueName, null);
  assert.strictEqual(rp.league("League Rosters\nTeam Alpha (5-1-0)\n").leagueName, null);
  const info = rp.league("League Info\nBasic Settings\nLeague ID\n806463\n");
  assert.strictEqual(info.leagueId, "806463");
  assert.strictEqual(info.leagueName, null);
  assert.strictEqual(rp.league("https://fantasy.espn.com/football/league?leagueId=4455\n").leagueId, "4455");
});
test("record carries the suggestion, never a saved name", () => {
  const res = LP.read(fs.readFileSync(path.join(DIR, "02-yahoo-markdown.txt"), "utf8"), TABLE_ROWS, {table: TABLE});
  const rec = LP.record(res, "paste");
  assert.strictEqual(rec.suggestedName, "Sample League");
  assert.strictEqual(rec.leagueId, "123456");
  assert.ok(!("name" in rec));
});

// 4. JEG-1844: kickers and defenses the reader identifies count as matched; roster size and the per-team check
const mk = (n, kdef, extra) => ({name: "T" + n + kdef, players: Array.from({length: n}, (_, i) => ({line: "p" + i})),
  unmatched: Array.from({length: kdef}, (_, i) => ({reason: "kdef", line: "k" + i})).concat(extra || [])});
test("teamCount: K and DEF count as matched, once per line; needs-a-look and not-found do not", () => {
  const t = {players: [{line: "A"}, {line: "B"}], unmatched: [{reason: "kdef", line: "Bills"}, {reason: "kdef", line: "A"}, {reason: "missing", line: "X"}, {reason: "look", line: "Y"}]};
  assert.deepStrictEqual(LP.teamCount(t), {valued: 2, kdef: 1, all: 3});
  assert.deepStrictEqual(LP.teamCount({}), {valued: 0, kdef: 0, all: 0});
});
test("rosterCheck: lines read vs the slots each team's rows print; whole-league reader only", () => {
  const teams = [mk(4, 2), mk(3, 2), mk(6, 2), mk(3, 2, [{reason: "missing", line: "x"}]), mk(5, 2)];
  const perTeam = [{count: 6, slots: 6}, {count: 5, slots: 6}, {count: 8, slots: 7}, {count: 6, slots: 6}, {count: 7}]
    .map((r, i) => Object.assign({name: teams[i].name}, r));
  const res = {strategy: "live", teams, pasteSettings: {rostered: {perTeam}}};
  assert.deepStrictEqual(LP.rosterCheck(res).map(x => [x.index, x.count, x.size, x.kind]), [[1, 5, 6, "short"], [2, 8, 7, "over"]],
    "team 3's not-found line counts as read; team 4 prints no slot labels, so no check");
  assert.deepStrictEqual(LP.rosterCheck(Object.assign({}, res, {strategy: "edited-names"})), [], "edited names: no check");
  assert.deepStrictEqual(LP.rosterCheck({strategy: "live", teams}), [], "no settings read: no check");
});
test("rosterCheck: no flags on the whole-league fixtures that print slot labels", () => {
  ["espn-league-rosters.txt", "yahoo-league-rosters.txt"].forEach(f => {
    const res = LP.read(fs.readFileSync(path.join(LIVE_DIR, f), "utf8"), TABLE_ROWS, {table: TABLE});
    assert.ok(res.pasteSettings.rostered.perTeam.every(t => t.slots > 0), `${f}: slot labels read`);
    assert.deepStrictEqual(LP.rosterCheck(res), [], f);
  });
});
test("rosterCheck: a player line the reader drops shows as a short team (Yahoo league rosters)", () => {
  const text = fs.readFileSync(path.join(LIVE_DIR, "yahoo-league-rosters.txt"), "utf8").replace("Javonte WilliamsNo new player Notes", "");
  const res = LP.read(text, TABLE_ROWS, {table: TABLE});
  assert.deepStrictEqual(LP.rosterCheck(res).map(x => [x.name, x.kind, x.size - x.count]), [["Team Alpha", "short", 1]]);
});
test("rosterCheck: an Empty row is not a slot; a taxi / reserve / NA row is", () => {
  const base = fs.readFileSync(path.join(LIVE_DIR, "yahoo-league-rosters.txt"), "utf8");
  const slots = text => LP.read(text, TABLE_ROWS, {table: TABLE}).pasteSettings.rostered.perTeam[0].slots;
  const before = slots(base);
  const at = base.indexOf("Pos\tKickers");
  const withRow = row => base.slice(0, at) + row + "\n" + base.slice(at);
  assert.strictEqual(slots(withRow("BN\n(Empty)")), before, "an empty bench slot adds a label and an Empty row: no change");
  ["Taxi", "TX", "RES", "NA"].forEach(label => assert.strictEqual(slots(withRow(label)), before + 1, label + " counts as a slot"));
});
test("read: matchedAll = valued players + kickers and defenses (Yahoo league rosters)", () => {
  const text = fs.readFileSync(path.join(LIVE_DIR, "yahoo-league-rosters.txt"), "utf8");
  const res = LP.read(text, LIVE_ROWS);
  assert.ok(res.kdefMatched > 0, "kickers and defenses identified");
  assert.strictEqual(res.matchedAll, res.matched + res.kdefMatched);
  assert.strictEqual(res.matchedAll, res.teams.reduce((a, t) => a + LP.teamCount(t).all, 0));
});

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
