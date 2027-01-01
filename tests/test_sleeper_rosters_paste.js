// test_sleeper_rosters_paste.js: JEG-2229. A pasted Sleeper rosters page reads as its real teams, never as teams named after
// NFL defenses.
// Run: node tests/test_sleeper_rosters_paste.js
// Before: Sleeper prints a defense on three lines ("DEF", "NYJ", "Jets"), and rosterparse.js took "NYJ" for the next team's
// name. With more defenses than teams on the page, league-paste.js chose that reading over the live reader's.
// It needs a player table to show: without one rosterparse finds no team at all, so test_entry_league_paste.js never saw it.
// Rules held here: the lines under a slot label are a defense only when both name the same NFL team, on a page that prints its
// players that way; a team really called "KC" or "Jets" is read, and its name inside a defense row is not its header.
// The players and kickers are the fixture's own list, so no published data can change a result.
"use strict";
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const ROOT = path.resolve(__dirname, "..");
const DIR = path.join(ROOT, "tests", "fixtures", "league_paste");
global.window = globalThis;
globalThis.DDFRosterPaste = require(path.join(ROOT, "app", "v2", "roster-paste.js"));
require(path.join(ROOT, "app", "next", "rosterparse.js"));
const LP = require(path.join(ROOT, "app", "next", "league-paste.js"));

const PAGE = fs.readFileSync(path.join(DIR, "sleeper-league-rosters.txt"), "utf8");
const TEAMS = JSON.parse(fs.readFileSync(path.join(DIR, "teams.json"), "utf8"));
const EVERYONE = Object.values(TEAMS).flat().map(([name, team, pos]) => ({name, team, pos}));
const ROWS = EVERYONE.filter(p => p.pos !== "K" && p.pos !== "D/ST").map((p, i) => Object.assign({player_key: 1001 + i}, p));
const TABLE = ROWS.map(r => [r.name, r.pos, r.team, r.player_key].join("|"));
const KICKERS = EVERYONE.filter(p => p.pos === "K").map(p => ({name: p.name, team: p.team}));

let passed = 0, failed = 0;
function test(name, fn) {
  globalThis.TradeValueKDef = {kickers: KICKERS};
  try { fn(); passed++; console.log(`  ok  ${name}`); }
  catch (error) { failed++; console.log(`  FAIL ${name}\n       ${error.message}`); }
}
const read = text => LP.read(text, ROWS, {table: TABLE});
// [team, its players, its kickers and defenses], in any order within a team
const rosters = res => res.teams.map(t => [t.name, t.players.map(p => p.name).sort(), t.unmatched.map(u => `${u.reason} ${u.line}`).sort()]);

test("the page's five teams, each with every player, kicker and defense it prints", () => {
  const want = Object.entries(TEAMS).map(([name, list]) => [name, list.filter(p => !/^(K|D\/ST)$/.test(p[2])).map(p => p[0]).sort(),
    list.filter(p => /^(K|D\/ST)$/.test(p[2])).map(p => "kdef " + p[0].replace(" D/ST", "")).sort()]);
  const res = read(PAGE);
  assert.deepStrictEqual(rosters(res), want);
  assert.deepStrictEqual([res.matchedAll, res.look, res.missing], [EVERYONE.length, 0, 0]);
  assert.deepStrictEqual(LP.rosterCheck(res), []);
  assert.strictEqual(res.pasteSettings.partial, false);
  // a kicker who left the NFL since is not on the list
  globalThis.TradeValueKDef = {kickers: []};
  assert.deepStrictEqual(rosters(read(PAGE)), want, "with no kicker list");
});

// A league of four, printed as Sleeper prints it: six players, and a defense in the lineup and on the bench.
const POOL = ROWS.filter(r => /^[A-Z][a-z]+ [A-Z][a-z]+$/.test(r.name));
const DEFENSES = [["KC", "Kansas City Chiefs"], ["NYJ", "New York Jets"], ["SF", "San Francisco 49ers"], ["JAX", "Jacksonville Jaguars"],
  ["NYG", "New York Giants"], ["BAL", "Baltimore Ravens"], ["LAR", "Los Angeles Rams"], ["DEN", "Denver Broncos"]];
const nick = d => d[1].split(" ").pop();
const PRINTED = {"\"DEF\", \"NYJ\", \"Jets\"": d => [d[0], nick(d)], "\"DEF\", \"New York Jets\", \"DEF - NYJ\"": d => [d[1], "DEF - " + d[0]]};
const HEADER = {"a manager and a record": (n, i) => [n, "@manager" + i, `${5 - i}-${1 + i}`], "a manager": (n, i) => [n, "@manager" + i], "the name only": n => [n]};
const NAMES = [["Alpha Dogs", "KC", "Gamma Rays", "Jets"], ["KC", "Chiefs", "NYJ", "New York Jets"], ["BAL", "Ravens", "Rams", "Delta Force"]];
function league(names, header, printed) {
  const players = names.map((_, t) => [0, 1, 2, 3, 4, 5].map(k => POOL[t + k * names.length])), held = names.map((_, t) => [DEFENSES[t], DEFENSES[t + 4]]);
  const row = (slot, p) => [slot, p.name, `${p.pos} - ${p.team}`];
  return {text: names.map((n, t) => header(n, t).concat(...players[t].slice(0, 4).map(p => row(p.pos, p)), ["DEF"], printed(held[t][0]), row("BN", players[t][4]), ["BN"], printed(held[t][1]), row("BN", players[t][5])).join("\n")).join("\n"),
    want: names.map((n, t) => [n, players[t].map(p => p.name).sort(), held[t].map(d => d[0]).sort()])};
}
const found = res => res.teams.map(t => [t.name, t.players.map(p => p.name).sort(), t.unmatched.map(u => (u.team === "JAC" ? "JAX" : u.team)).sort()]);

Object.keys(PRINTED).forEach(shape => Object.keys(HEADER).forEach(top => {
  test(`teams really called KC, Jets, NYJ and Chiefs keep their rosters: ${shape}, under ${top}`, () => {
    NAMES.forEach(names => {
      const {text, want} = league(names, HEADER[top], PRINTED[shape]), res = read(text);
      assert.deepStrictEqual(found(res), want, names.join());
      assert.deepStrictEqual(found(LP.readWithNames(text, names, ROWS, {table: TABLE})), want, names.join() + ", with the names typed in");
      // the slot labels are counted on the team that prints them
      assert.deepStrictEqual(res.pasteSettings.rostered.perTeam.map(t => [t.count, t.slots]), names.map(() => [8, 8]), names.join());
    });
  });
}));

test("\"DEF\" over a team's name is not that team's defense: read as before the fix", () => {
  const p = POOL.slice(0, 6).map(r => r.name), over = i => ["QB", p[i], "QB - BUF"], teams = lines => read(lines.join("\n")).teams.map(t => [t.name, t.players.length]);
  // an empty defense slot, then a team called KC under a manager called Jets: two NFL teams, so not one defense
  assert.deepStrictEqual(teams(["Alpha Dogs", ...over(0), ...over(1), "DEF", "KC", "Jets", ...over(2), ...over(3)]), [["Alpha Dogs", 2], ["KC", 2]]);
  // each label is under its player, so this "DEF" belongs to the Broncos and KC, managed by Chiefs, is the next team
  assert.deepStrictEqual(teams(["Alpha Dogs", p[0], "QB", p[1], "RB", "Broncos", "DEF", "KC", "Chiefs", p[2], "QB", p[3], "RB"]).pop(), ["KC", 2]);
});

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
