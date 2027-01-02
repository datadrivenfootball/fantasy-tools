// test_jeg2405_reread_lineup.js — JEG-2405: after editing team names and reading again,
// the detected lineup must match the first read on all three league paste fixtures.
//
// The bug: extractPlayers (roster-paste.js) produces two kdef entries for one kicker slot—
// one from the kicker's name (TradeValueKDef lookup) and one from the position-indicator line
// ("ARI K", "Ari - K", "K - ARI"). When they have different teams (ESPN: Chris Boswell=PIT
// but indicator says "BUF K") or when the indicator has mixed case (Yahoo: "Ari - K" passes
// the named() check), both entries are kept, inflating the count and breaking inferSettings.
//
// The bug only manifests when global.TradeValueKDef is loaded (as in the browser).
//
// Run: node tests/test_jeg2405_reread_lineup.js
"use strict";
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const ROOT = path.resolve(__dirname, "..");
global.window = globalThis;

// Simulate the browser's TradeValueKDef, which is loaded from trade values.
// The teams are the kickers' real NFL teams; some do NOT match the position-indicator
// team codes in the ESPN fixture (e.g. Chris Boswell is PIT but the ESPN fixture says
// "BUF K") — this mismatch is exactly what triggers the ESPN variant of the bug.
global.TradeValueKDef = {
  kickers: [
    {name: "Jason Myers",       team: "ARI"},
    {name: "Chad Ryland",       team: "NE"},
    {name: "Matt Gay",          team: "IND"},
    {name: "Chris Boswell",     team: "PIT"},
    {name: "Dominic Zvada",     team: "CAR"},
    {name: "Cameron Dicker",    team: "LAC"},
    {name: "Jake Elliott",      team: "PHI"},
    {name: "Wil Lutz",          team: "DEN"},
    {name: "Brandon Aubrey",    team: "DAL"},
    {name: "Tyler Bass",        team: "BUF"},
    {name: "Ka'imi Fairbairn",  team: "HOU"},
    {name: "Harrison Butker",   team: "KC"},
    {name: "Jake Bates",        team: "DET"},
    {name: "Evan McPherson",    team: "CIN"},
  ],
  defenses: [
    {name: "Browns",    team: "CLE"}, {name: "Cowboys",   team: "DAL"},
    {name: "Broncos",   team: "DEN"}, {name: "Lions",     team: "DET"},
    {name: "Packers",   team: "GB"},  {name: "Texans",    team: "HOU"},
    {name: "Colts",     team: "IND"}, {name: "Jaguars",   team: "JAC"},
    {name: "Chiefs",    team: "KC"},  {name: "Chargers",  team: "LAC"},
    {name: "Rams",      team: "LAR"}, {name: "Raiders",   team: "LV"},
    {name: "Dolphins",  team: "MIA"}, {name: "Vikings",   team: "MIN"},
    {name: "Bills",     team: "BUF"},
  ],
};

globalThis.DDFRosterPaste = require(path.join(ROOT, "app", "v2", "roster-paste.js"));
require(path.join(ROOT, "app", "next", "rosterparse.js"));
const LP = require(path.join(ROOT, "app", "next", "league-paste.js"));
const TABLE = JSON.parse(fs.readFileSync(path.join(ROOT, "app", "next", "players-table-1.json"), "utf8"));
const TABLE_ROWS = TABLE.map(r => {
  const f = r.split("|");
  return {name: f[0], pos: f[1], team: f[2], player_key: Number(f[3])};
});

const FIXTURE_DIR = path.join(ROOT, "tests", "fixtures", "paste_defaults");

let passed = 0, failed = 0;
function test(name, fn) {
  try { fn(); passed++; console.log(`  ok  ${name}`); }
  catch (err) { failed++; console.log(`  FAIL ${name}\n       ${err.message}`); }
}

// Compare the roster key lineup object (slot counts) as a string.
function rosterKey(ps) {
  return ps && ps.roster ? JSON.stringify(ps.roster) : null;
}

const FIXTURES = [
  {file: "espn-10team.txt",            label: "ESPN 10-team"},
  {file: "yahoo-12team-superflex.txt", label: "Yahoo 12-team superflex"},
  {file: "sleeper-14team.txt",         label: "Sleeper 14-team"},
];

// For each fixture:
//   - first read detects a lineup
//   - readWithNames with the same names (the "Edit team names" path, no actual change)
//     also detects the same lineup
// Without the fix (origin/main), readWithNames returns all nulls because
// extractPlayers adds both a kicker-by-name entry and a position-indicator entry
// (e.g. "ARI K", "Ari - K") for each kicker slot, inflating counts and
// causing inferSettings to fall back to "no-labels" for every slot.
FIXTURES.forEach(({file, label}) => {
  const text = fs.readFileSync(path.join(FIXTURE_DIR, file), "utf8");
  const opts = {table: TABLE};

  test(label + ": readWithNames with unchanged names detects the same lineup as read()", () => {
    const res1 = LP.read(text, TABLE_ROWS, opts);
    assert.ok(res1.ok, "first read ok");
    const ps1 = res1.pasteSettings;
    assert.ok(ps1 && ps1.roster && ps1.roster.QB !== null,
      "first read detects lineup (got " + rosterKey(ps1) + ")");

    const names = res1.teams.map(t => t.name);
    const res2 = LP.readWithNames(text, names, TABLE_ROWS, opts);
    const ps2 = res2.pasteSettings;

    assert.strictEqual(rosterKey(ps2), rosterKey(ps1),
      "lineup mismatch:\n  read:      " + rosterKey(ps1) +
      "\n  readAgain: " + rosterKey(ps2) +
      "\n  why: " + JSON.stringify(ps2 && ps2.why));
  });
});

// Summary
console.log("\n" + passed + " passed, " + failed + " failed");
if (failed > 0) process.exit(1);
