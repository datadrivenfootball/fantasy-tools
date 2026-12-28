// test_team_names_paste.js: JEG-2251 and JEG-2252. In a pasted league, a team called what a roster slot or an NFL team is
// ("SF", "K", "Bench", "Special K") keeps its roster, and a priced player the player table lacks is never a team.
// Run: node tests/test_team_names_paste.js
// JEG-2261, JEG-2262: names that start with a number and very deep rosters are in test_defense_above_bench_paste.mjs.
// Before: a slot's name was never a team's, even with the team's record beside it; "SF" as a slot label was read as a team; and
// rosterparse.js knew the players of the published table only, so any other priced player's line could start a new team.
// Rules held here: only a mark (a record, an "@handle", a heading, a table under it) makes a slot's name a team; a name in
// neither place reads as it did; a team that has a player's name is still read.
// The players are a fixed list, so no published data can change a result.
"use strict";
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const ROOT = path.resolve(__dirname, "..");
global.window = globalThis;
globalThis.DDFRosterPaste = require(path.join(ROOT, "app", "v2", "roster-paste.js"));
require(path.join(ROOT, "app", "next", "rosterparse.js"));
const LP = require(path.join(ROOT, "app", "next", "league-paste.js"));
const TEAMS = JSON.parse(fs.readFileSync(path.join(ROOT, "tests", "fixtures", "league_paste", "teams.json"), "utf8"));
globalThis.TradeValueKDef = {kickers: []};

const LATE = [{name: "Rufus Benchley", pos: "RB", team: "ATL"}, {name: "Walt Sideline Jr.", pos: "WR", team: "SF"}];   // priced, not in the table
const ROWS = Object.values(TEAMS).flat().filter(p => p[2] !== "K" && p[2] !== "D/ST").map(([name, team, pos]) => ({name, team, pos})).concat(LATE).map((p, i) => Object.assign({player_key: 1001 + i}, p));
const TABLE = ROWS.slice(0, -LATE.length).map(r => [r.name, r.pos, r.team, r.player_key].join("|"));
const POOL = ROWS.slice(0, -LATE.length).filter(r => /^[A-Z][a-z]+ [A-Z][a-z]+$/.test(r.name));

let passed = 0, failed = 0;
function test(name, fn) {
  try { fn(); passed++; console.log(`  ok  ${name}`); }
  catch (error) { failed++; console.log(`  FAIL ${name}\n       ${error.message.slice(0, 600)}`); }
}

// four teams of six, printed every way a page prints a team's name and a player's row
const rec = i => `${5 - i}-${1 + i}`;
const HEAD = {"a record beside it": (n, i) => [`${n} (${rec(i)})`], "a manager and a record": (n, i) => [n, "@manager" + i, rec(i)], "a record under it": (n, i) => [n, rec(i)],
  "a record and a table": (n, i) => [`${n} (${rec(i)})`, "SLOT\tPLAYER"], "a manager": (n, i) => [n, "@manager" + i], "a heading": n => ["## " + n], "a table": n => [n, "Pos\tPlayer"], "nothing": n => [n]};
const RECORDS = Object.keys(HEAD).slice(0, 4), MARKED = Object.keys(HEAD).slice(0, 5);
const ROW = {"slot, name, position": (s, p) => [s, p.name, `${p.pos} - ${p.team}`], "slot, name, team": (s, p) => [s, p.name, `${p.team} ${p.pos}`], "name, slot": (s, p) => [p.name, s],
  "slot, name": (s, p) => [s, p.name], "name, team": (s, p) => [p.name, `${p.team} - ${p.pos}`], "one line": (s, p) => [`${s} ${p.name} ${p.team}`], "names only": (s, p) => [p.name]};
const NAMES = ["Alpha Dogs", "Beta Blockers", "Gamma Rays", "Delta Force"];
// small: the team called `name` and the one before it have three players each
function page(head, row, {name, at = 1, flex = "FLEX", him, small} = {}) {
  const names = NAMES.map((n, t) => (name && t === at ? name : n)), slots = ["", "", "", flex, "BN", "BN"];
  const teams = names.map((_, t) => slots.map((_, k) => POOL[t + k * 4]));
  if (him) teams[0].splice(2, 1, him);
  if (small) [at - 1, at].forEach(t => { teams[t].length = 3; });
  return {names, text: names.map((n, t) => HEAD[head](n, t).concat(...teams[t].map((p, k) => ROW[row](slots[k] || p.pos, p))).join("\n")).join("\n"),
    want: names.map((n, t) => [n, teams[t].map(p => p.name).sort()])};
}
const teams = res => res.teams.map(t => [t.name, t.players.map(p => p.name).sort()]);
const reads = (p, msg, opts = {table: TABLE}) => {
  assert.deepStrictEqual(teams(LP.read(p.text, ROWS, opts)), p.want, msg);
  assert.deepStrictEqual(teams(LP.readWithNames(p.text, p.names, ROWS, opts)), p.want, msg + ", with the names typed in");
};
const each = (heads, rows, fn) => heads.forEach(h => rows.forEach(r => fn(h, r, `${h}; ${r}`)));
const SLOTS = ["SF", "OP", "K", "QB", "TE", "FLEX", "Flex", "Bench", "BN", "IR", "Taxi", "DEF", "D/ST", "SUPERFLEX"], WITHIN = ["Special K", "Team OP", "The IR Kings", "Big TE"];

test("a team called what a slot is keeps its roster when its record or its manager is there", () => {
  each(MARKED, Object.keys(ROW), (h, r, msg) => SLOTS.concat(WITHIN).forEach(name => [0, 3].forEach(at => {
    const p = page(h, r, {name, at});
    reads(p, `${name}: ${msg}`);
    // the slot labels are still counted on the team that prints them
    LP.read(p.text, ROWS, {table: TABLE}).pasteSettings.rostered.perTeam.forEach(t => { if (t.slots !== undefined) assert.strictEqual(t.slots, t.count, `${name}: ${msg}: ${t.name}`); });
  })));
});

test("a slot's name within a team's name, in a heading; SF and OP over a table", () => {
  each(["a heading"], Object.keys(ROW), (h, r, msg) => WITHIN.concat("SF", "OP").forEach(name => reads(page(h, r, {name}), `${name}: ${msg}`)));
  each(["a table"], Object.keys(ROW), (h, r, msg) => ["SF", "OP"].forEach(name => reads(page(h, r, {name}), `${name}: ${msg}`)));
});

test("\"SF\" as a slot label is a slot, also when a team is called SF", () => {
  const rows = ["slot, name, position", "slot, name, team", "name, slot", "slot, name", "one line"];
  each(Object.keys(HEAD), rows, (h, r, msg) => { reads(page(h, r, {flex: "SF"}), msg); reads(page(h, r, {flex: "SF"}), "no table: " + msg, {}); reads(page(h, r, {flex: "SF", name: "SF"}), "a team SF: " + msg); });
});

test("\"KC - RB\" is a player's team, not the team called KC", () => {
  each(Object.keys(HEAD), ["name, team"], (h, r, msg) => ["KC", "SF", "DAL"].forEach(name => {
    const him = POOL.slice(12).concat(LATE).find(p => p.team === name) || Object.assign({}, POOL[8], {team: name});
    reads(page(h, r, {name, him: Object.assign({}, POOL[8], {team: him.team})}), `${name}: ${msg}`);
  }));
});

test("a priced player the table lacks is on his team, with a table and without one", () => {
  const shown = Object.keys(ROW).filter(r => r !== "names only");
  LATE.forEach(him => {
    each(Object.keys(HEAD), shown, (h, r, msg) => { reads(page(h, r, {him}), `${him.name}: ${msg}`); reads(page(h, r, {him}), `${him.name}, no table: ${msg}`, {}); });
    each(RECORDS, ["names only"], (h, r, msg) => reads(page(h, r, {him}), `${him.name}: ${msg}`));
  });
});

test("a team that has such a player's name, or its words, is still read", () => {
  each(["a manager", "a heading", "nothing"], Object.keys(ROW), (h, r, msg) => LATE.forEach(him => {
    reads(page(h, r, {name: him.name}), `${him.name}: ${msg}`);
    if (h !== "nothing" || r !== "names only") reads(page(h, r, {name: him.name.replace(" Jr.", "") + " Time", him}), `${him.name} Time: ${msg}`);
  }));
});

test("a team with a player's name and its record beside it is a team, whether or not the table holds him", () => {
  each(["a record beside it", "a record and a table"], Object.keys(ROW), (h, r, msg) => [LATE[0].name, POOL[40].name].forEach(name => reads(page(h, r, {name}), `${name}: ${msg}`)));
});

test("a team with a priced player's name and no mark, where the other teams are marked, is still a team", () => {
  const without = (h, r, opts) => {
    const p = page(h, r, Object.assign({at: 2}, opts)), mark = HEAD[h](opts.name, 2), at = p.text.indexOf(mark.join("\n"));
    p.text = p.text.slice(0, at) + opts.name + p.text.slice(at + mark.join("\n").length);
    return p;
  };
  const read = (p, msg, opts) => assert.deepStrictEqual(teams(LP.read(p.text, ROWS, opts)).map(t => [t[0].replace(/ \(\d-\d\)$/, ""), t[1]]), p.want, msg);
  each(["a record beside it", "a record under it", "a manager", "a heading"], Object.keys(ROW), (h, r, msg) => LATE.forEach(him => [false, true].forEach(small => {
    if (small && r === "names only") return;   // a short list of names with no marks can be one roster
    read(without(h, r, {name: him.name, small}), `${him.name}: ${msg}; small ${small}`, {table: TABLE});
    if (r === "slot, name" && !small) read(without(h, r, {name: him.name, small}), `${him.name}, no table: ${msg}`, {});   // the last player over his line is no team either
  })));
});

test("unchanged: an empty slot at a roster's end is not the player under it, nor the team over a record", () => {
  // "BN" with nothing in it, then the next team, called what a player is: no team is marked, so his name stays a team
  const p = page("nothing", "slot, name", {name: LATE[0].name}), cut = p.text.lastIndexOf("\n", p.text.indexOf(LATE[0].name) - 1);
  p.text = p.text.slice(0, cut) + "\nBN" + p.text.slice(cut);
  assert.deepStrictEqual(teams(LP.read(p.text, ROWS, {table: TABLE})), p.want);
  const two = page("nothing", "slot, name", {name: LATE[0].name, small: true});
  two.text = two.text.replace("\n" + LATE[0].name, "\nBN\nBN\n" + LATE[0].name);
  assert.deepStrictEqual(teams(LP.read(two.text, ROWS, {table: TABLE})), two.want);
  // the line right over the record is a player's name in the table: the "BN" above it does not become the team
  ["BN", "K", "IR", "Taxi"].forEach(slot => {
    const q = page("a record under it", "slot, name, position"), text = q.text.replace("\nGamma Rays\n", `\n${slot}\n${POOL[40].name}\n`);
    assert.ok(!teams(LP.read(text, ROWS, {table: TABLE})).some(t => t[0] === slot), slot);
  });
});

test("unchanged: a line that can be either one reads as it did", () => {
  const read = p => teams(LP.read(p.text, ROWS, {table: TABLE})).map(t => t[0]);
  // a "K" with nothing beside it, and a title over a table, can be a slot or a section
  assert.deepStrictEqual(read(page("nothing", "slot, name, position", {name: "K"})), ["Alpha Dogs", "Gamma Rays", "Delta Force"]);
  assert.ok(!read(page("a table", "slot, name, position", {name: "Bench"})).includes("Bench"));
  // in a list of bare names nothing says who is a player (JEG-2230)
  assert.ok(read(page("nothing", "names only", {him: LATE[0]})).includes(LATE[0].name));
});

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
