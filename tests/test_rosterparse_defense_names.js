// test_rosterparse_defense_names.js — a defense line is never a team name in the league paste reader.
// Run: node tests/test_rosterparse_defense_names.js
// The bug (2026-11-22): a whole league pasted as bare player names (no slot labels) ends every team with its defense
// ("Lions", "Jaguars", "49ers"). rosterparse.js read that line as the next team's name: on the USO paste 11 of 12 teams
// were renamed and 11 defenses lost; a Yahoo Starting Rosters screenshot paste lost both defenses.
// Rule held here: a line that IS a defense (nickname, "City Nickname", "Nickname D/ST") is a roster row, not a team
// name, except where the page marks it as a header (markdown heading, above a "Pos Player" table, before a ":" list,
// or the first line of the paste). A line with other words ("Lions Fans") is a team name as before.
// Fixtures in tests/fixtures/defense_names hold real player names; team names are scrubbed ("Team 1", "Team A").
"use strict";
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const ROOT = path.resolve(__dirname, "..");
const DIR = path.join(ROOT, "tests", "fixtures", "defense_names");
global.window = globalThis;
globalThis.TradeValueKDef = JSON.parse(fs.readFileSync(path.join(DIR, "kickers.json"), "utf8"));
globalThis.DDFRosterPaste = require(path.join(ROOT, "app", "v2", "roster-paste.js"));
require(path.join(ROOT, "app", "next", "rosterparse.js"));
const LP = require(path.join(ROOT, "app", "next", "league-paste.js"));
const TABLE = JSON.parse(fs.readFileSync(path.join(ROOT, "app", "next", "players-table-1.json"), "utf8"));
const ROWS = TABLE.map(r => { const f = r.split("|"); return {name: f[0], pos: f[1], team: f[2], player_key: Number(f[3])}; });
const RP = window.DDF.rosterParse;

let passed = 0, failed = 0;
function test(name, fn) {
  try { fn(); passed++; console.log(`  ok  ${name}`); }
  catch (error) { failed++; console.log(`  FAIL ${name}\n       ${error.message}`); }
}
const fixture = f => fs.readFileSync(path.join(DIR, f), "utf8");
const names = text => RP.teams(text, {players: TABLE}).map(t => t.name);
const kdefCount = res => res.teams.reduce((a, t) => a + t.unmatched.filter(u => u.reason === "kdef").length, 0);

test("USO bare-name paste: all 12 team names come back, no defense is a team name", () => {
  const text = fixture("uso-bare-names.txt");
  assert.deepStrictEqual(names(text), Array.from({length: 12}, (_, i) => `Team ${i + 1}`));
  const res = LP.read(text, ROWS, {table: TABLE});
  assert.strictEqual(res.ok, true, res.reason);
  assert.deepStrictEqual(res.teams.map(t => t.name), Array.from({length: 12}, (_, i) => `Team ${i + 1}`));
  assert.strictEqual(res.teams.reduce((a, t) => a + t.players.length, 0), 156, "skill players kept");
  assert.strictEqual(kdefCount(res), 24, "12 kickers and 12 defenses kept as not evaluated");
  res.teams.forEach(t => assert.strictEqual(t.unmatched.filter(u => u.reason === "kdef").length, 2, `${t.name}: K and DEF`));
});

test("Yahoo Starting Rosters screenshot shape (bare names): all 4 teams, both defenses and both kickers kept", () => {
  const text = fixture("yahoo-screenshot-bare-names.txt");
  assert.deepStrictEqual(names(text), ["Team A", "Team B", "Team C", "Team D"]);
  const res = LP.read(text, ROWS, {table: TABLE});
  assert.strictEqual(res.ok, true, res.reason);
  assert.strictEqual(kdefCount(res), 4, "2 kickers and 2 defenses");
  const first = res.teams[0].unmatched.map(u => u.line);
  assert.ok(first.includes("Lions"), "Lions kept on the first team");
  assert.ok(res.teams[1].unmatched.map(u => u.line).includes("Jaguars"), "Jaguars kept on the second team");
});

test("every defense spelling is skipped as a team name", () => {
  ["Lions", "Detroit Lions", "Lions D/ST", "Lions DST", "Lions DEF", "Lions Defense", "49ers", "San Francisco 49ers", "New York Giants", "Washington Commanders", "lions"].forEach(def => {
    const text = `Team 1\nJosh Allen\nBijan Robinson\n${def}\nTeam 2\nJordan Love\nSaquon Barkley\n`;
    assert.deepStrictEqual(names(text), ["Team 1", "Team 2"], def);
  });
});

test("a real team named like a defense is not broken where the page marks the header", () => {
  const tableHeader = "Lions\nPos Player\nQB Josh Allen\nRB Bijan Robinson\nTeam 2\nPos Player\nQB Jordan Love\nRB Saquon Barkley\n";
  assert.deepStrictEqual(names(tableHeader), ["Lions", "Team 2"], "above a table header");
  const markdown = "## Lions\nJosh Allen\nBijan Robinson\n## Team 2\nJordan Love\nSaquon Barkley\n";
  assert.deepStrictEqual(names(markdown), ["Lions", "Team 2"], "markdown heading");
  const first = "Lions\nJosh Allen\nBijan Robinson\nTeam 2\nJordan Love\nSaquon Barkley\n";
  assert.deepStrictEqual(names(first), ["Lions", "Team 2"], "first line of the paste");
  const inline = "Lions: Josh Allen, Bijan Robinson, Jordan Love, Saquon Barkley\nJaguars: Mike Evans, Tyreek Hill, Derrick Henry, Josh Jacobs\n";
  assert.deepStrictEqual(names(inline), ["Lions", "Jaguars"], "before a colon list");
});

test("a team whose name only holds a defense word is still a team name", () => {
  const text = "Team 1\nJosh Allen\nBijan Robinson\nJaguars Fans\nJordan Love\nSaquon Barkley\nMiami\nMike Evans\nDerrick Henry\n";
  assert.deepStrictEqual(names(text), ["Team 1", "Jaguars Fans", "Miami"], "'Jaguars Fans' and a lone city are kept as names");
});

test("pastes with slot labels or tags read as before", () => {
  const labeled = "Team 1\nQB Josh Allen\nRB Bijan Robinson\nDEF Lions\nTeam 2\nQB Jordan Love\nRB Saquon Barkley\nDEF Jaguars\n";
  assert.deepStrictEqual(names(labeled), ["Team 1", "Team 2"]);
});

// Review of PR 1509 (2026-11-22): a team named like a defense, mid-paste, must not merge into the team above it.
// A line is a defense only while the current team has none yet and no player row follows it.
const read = text => LP.read(text, ROWS, {table: TABLE});
const shape = text => { const r = read(text); return r.ok ? r.teams.map(t => [t.name, t.players.length]) : r.reason; };
test("ESPN slot labels: a third team named Raiders stays a team", () => {
  const team = (n, qb, rb, wr) => `${n}\nQB ${qb}\nRB ${rb}\nWR ${wr}\nD/ST Lions D/ST\n`;
  const text = team("Team 1", "Josh Allen", "Bijan Robinson", "Ja'Marr Chase") + team("Team 2", "Jordan Love", "Saquon Barkley", "CeeDee Lamb") + team("Raiders", "Lamar Jackson", "Derrick Henry", "Justin Jefferson");
  assert.deepStrictEqual(names(text), ["Team 1", "Team 2", "Raiders"]);
  assert.deepStrictEqual(shape(text).map(t => t[0]), ["Team 1", "Team 2", "Raiders"]);
});
test("Sleeper-style tags: a second team named Bears stays a team", () => {
  const text = "Team 1\nJosh Allen QB - BUF\nBijan Robinson RB - ATL\nJa'Marr Chase WR - CIN\nBears\nJordan Love QB - GB\nSaquon Barkley RB - PHI\nCeeDee Lamb WR - DAL\nTeam 3\nLamar Jackson QB - BAL\nDerrick Henry RB - BAL\nJustin Jefferson WR - MIN\n";
  assert.deepStrictEqual(names(text), ["Team 1", "Bears", "Team 3"]);
});
test("bare names with no defense lines: a second team named Raiders stays a team", () => {
  const text = "Team 1\nJosh Allen\nBijan Robinson\nJa'Marr Chase\nRaiders\nJordan Love\nSaquon Barkley\nCeeDee Lamb\nTeam 3\nLamar Jackson\nDerrick Henry\nJustin Jefferson\n";
  assert.deepStrictEqual(names(text), ["Team 1", "Raiders", "Team 3"]);
  assert.deepStrictEqual(shape(text), [["Team 1", 3], ["Raiders", 3], ["Team 3", 3]]);
});
test("bare names with defense lines: a second team named Raiders stays a team and the defenses stay rows", () => {
  const text = "Team 1\nJosh Allen\nBijan Robinson\nLions\nRaiders\nJordan Love\nSaquon Barkley\nJaguars\nTeam 3\nLamar Jackson\nDerrick Henry\nBengals\n";
  assert.deepStrictEqual(names(text), ["Team 1", "Raiders", "Team 3"]);
});
test("bare names, every team named like a defense: all teams read, edit box not needed", () => {
  const text = "Bears\nJosh Allen\nBijan Robinson\nPackers\nJordan Love\nSaquon Barkley\nVikings\nLamar Jackson\nDerrick Henry\nRams\nJustin Jefferson\nCeeDee Lamb\n";
  assert.deepStrictEqual(names(text), ["Bears", "Packers", "Vikings", "Rams"]);
  assert.strictEqual(read(text).ok, true);
});

// JEG-1718: short defense forms. On main before the fix "LA Rams" / "NY Giants" as Team 11's defense renamed Team 12
// to the defense and lost it; "PIT D/ST" (all caps) and "BN Steelers" were dropped without a word.
const USO = fixture("uso-bare-names.txt");
const defenseOf = (res, teamName) => res.teams.find(t => t.name === teamName).unmatched.filter(u => u.pos === "DEF");
test("short defense forms are rows, not team names, and each team keeps its defense", () => {
  [["Rams", "LA Rams", "LAR"], ["Rams", "NY Giants", "NYG"], ["Steelers", "PIT D/ST", "PIT"], ["Steelers", "BN Steelers", "PIT"],
   ["Steelers", "PIT Steelers", "PIT"]].forEach(([was, now, code]) => {
    const text = USO.replace(new RegExp(`^${was}$`, "m"), now);
    assert.deepStrictEqual(names(text), Array.from({length: 12}, (_, i) => `Team ${i + 1}`), now);
    const res = read(text);
    assert.strictEqual(res.ok, true, `${now}: ${res.reason}`);
    assert.strictEqual(kdefCount(res), 24, `${now}: 12 kickers and 12 defenses kept`);
    const owner = res.teams.find(t => t.unmatched.some(u => u.line === now));
    assert.ok(owner, `${now}: kept on a team`);
    assert.deepStrictEqual(defenseOf(res, owner.name).map(u => u.team), [code], `${now}: one defense, ${code}`);
  });
});
test("ESPN's all-caps team cell under a named defense is not a second defense", () => {
  const res = read("Team 1\nQB Josh Allen\nRB Bijan Robinson\nJets D/STJets D/ST\nNYJ D/ST\nTeam 2\nQB Jordan Love\nRB Saquon Barkley\nLions D/ST\nDET D/ST\n");
  assert.strictEqual(res.ok, true, res.reason);
  assert.deepStrictEqual(res.teams.map(t => defenseOf(res, t.name).map(u => u.team)), [["NYJ"], ["DET"]]);
});
test("the one-line reader names the team for each short form", () => {
  [["NY Giants", "NYG"], ["NY Jets", "NYJ"], ["LA Rams", "LAR"], ["LA Chargers", "LAC"], ["KC Chiefs", "KC"], ["SF 49ers", "SF"],
   ["DET D/ST", "DET"], ["BN Steelers", "PIT"], ["IR Lions", "DET"]].forEach(([line, code]) => {
    const res = globalThis.DDFRosterPaste.extractPlayers(line, ROWS);
    assert.deepStrictEqual(res.players, [], line);
    assert.deepStrictEqual(res.unmatched.map(u => [u.pos, u.team]), [["DEF", code]], line);
  });
});

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
