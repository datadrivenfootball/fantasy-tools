// test_jeg2405_reread_lineup.js — JEG-2405: after editing team names and reading again,
// the detected lineup must match the first read on all three league paste fixtures.
//
// The bug: extractPlayers (roster-paste.js) produces two kdef entries for one kicker slot—
// one from the kicker's name (TradeValueKDef lookup) and one from the position-indicator line
// ("ARI K", "Ari - K", "K - ARI"). When they have different teams (ESPN: Chris Boswell=PIT
// but indicator says "BUF K") or when the indicator has mixed case (Yahoo: "Ari - K" passes
// the named() check), both entries are kept, inflating the count and breaking inferSettings.
//
// The fix uses per-team indicator absorption: each indicator is absorbed by a same-team named
// entry; only leftover named kickers absorb leftover indicators (any team). DEF indicators
// are absorbed only by a same-team named defense.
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

// Load public-preview copy (same module structure, different filter)
let LP_PUB;
try {
  LP_PUB = require(path.join(ROOT, "app", "public-preview", "league-paste.js"));
} catch (e) {
  LP_PUB = null;
}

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

// kdef lines from team 0's unmatched array for a given pos ("K" or "DEF").
function kdefLines(res, teamIdx, pos) {
  const t = res.teams && res.teams[teamIdx];
  if (!t) return [];
  return (t.unmatched || []).filter(u => u.reason === "kdef" && (!pos || u.pos === pos)).map(u => u.line).sort();
}

const FIXTURES = [
  {file: "espn-10team.txt",            label: "ESPN 10-team"},
  {file: "yahoo-12team-superflex.txt", label: "Yahoo 12-team superflex"},
  {file: "sleeper-14team.txt",         label: "Sleeper 14-team"},
];

// ── 1. Unchanged names (original bug) ────────────────────────────────────────
// Without the fix (origin/main), readWithNames returns all nulls because
// extractPlayers adds both a kicker-by-name entry and a position-indicator entry
// for each kicker slot, inflating counts and causing inferSettings to return no-labels.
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

// ── 2. Edited team name (brief requirement) ───────────────────────────────────
// When one team name is edited to a string not in the paste, that team's block is
// empty (blocks() cannot find it). The remaining N-1 teams are still split and
// processed, so they must have the same per-team kdef entries as in the first read.
// Editing triggers the byNames/extractPlayers path where TradeValueKDef is active;
// without the fix the kdef count for non-edited teams is inflated (extra indicator
// entry), which would corrupt the roster counts JEG-1844/JEG-2197 depend on.
FIXTURES.forEach(({file, label}) => {
  const text = fs.readFileSync(path.join(FIXTURE_DIR, file), "utf8");
  const opts = {table: TABLE};

  test(label + ": readWithNames with first team name edited: other teams keep correct kdef", () => {
    const res1 = LP.read(text, TABLE_ROWS, opts);
    assert.ok(res1.ok, "first read ok");

    // Edit only the first team name; rest are unchanged so their blocks are still found.
    const names = res1.teams.map((t, i) => (i === 0 ? t.name + " (edited)" : t.name));
    const res2 = LP.readWithNames(text, names, TABLE_ROWS, opts);

    // Teams 1..N-1 (whose names are unchanged) must have the same kdef count as read().
    // Match by team name because blocks() places the unfound team last, shifting indices.
    // A miscount means an extra position-indicator was kept when it should be absorbed.
    for (let i = 1; i < res1.teams.length; i++) {
      const name = res1.teams[i].name;
      const t2 = res2.teams.find(t => t.name === name);
      if (!t2) continue; // not in paste, skip
      const kdef1 = (res1.teams[i].unmatched || []).filter(u => u.reason === "kdef").length;
      const kdef2 = (t2.unmatched || []).filter(u => u.reason === "kdef").length;
      assert.strictEqual(kdef2, kdef1,
        "team " + i + " (" + name + ") kdef count changed: " + kdef1 + " → " + kdef2);
    }
  });
});

// ── 3. Two defenses, one all-caps indicator: both kept ────────────────────────
// "Jets D/ST" is a named defense (has lowercase); "DET D/ST" is a different team's
// all-caps position indicator. The fix absorbs an indicator only when a same-team
// named defense was read: Jets=NYJ, DET!=NYJ, so "DET D/ST" must be kept.
// This test FAILS on 7c276cf5f (which dropped all indicators once any named DEF existed).
(function () {
  // Build a minimal two-team paste using some priced players.
  const p = TABLE_ROWS.slice(0, 16).filter(r => r.pos !== "K" && r.pos !== "DEF");
  const half = Math.floor(p.length / 2);
  const mkTeam = (name, rows, extras) =>
    [name, ...rows.map(r => r.name), ...extras].join("\n");
  const text = [
    mkTeam("Alpha", p.slice(0, half), ["Jets D/ST", "DET D/ST"]),
    "",
    mkTeam("Beta",  p.slice(half),    ["Aaron Jones"]),  // just a named player
  ].join("\n");

  test("two defenses, one all-caps 'DET D/ST': both kept in readWithNames", () => {
    const res = LP.readWithNames(text, ["Alpha", "Beta"], TABLE_ROWS, {table: TABLE});
    const lines = kdefLines(res, 0, "DEF");
    assert.ok(lines.includes("Jets D/ST"), "Jets D/ST missing; got: " + JSON.stringify(lines));
    assert.ok(lines.includes("DET D/ST"),  "DET D/ST missing; got: " + JSON.stringify(lines));
  });
})();

// ── 4. Two kickers with own indicators + extra indicator: extra kept ──────────
// K1 (team A) + A-indicator + K2 (team B) + B-indicator + extra C-indicator.
// K1 absorbs A-indicator (same team), K2 absorbs B-indicator (same team).
// The C-indicator has no absorber → must be kept.
(function () {
  const p = TABLE_ROWS.slice(0, 16).filter(r => r.pos !== "K" && r.pos !== "DEF");
  const half = Math.floor(p.length / 2);
  // Two named kickers with entries in TradeValueKDef:
  // Jason Myers = ARI, Harrison Butker = KC
  const text = [
    "Alpha",
    ...p.slice(0, half).map(r => r.name),
    "Jason Myers",   // kicker K (ARI)
    "ARI K",         // indicator for Jason Myers → absorbed
    "Harrison Butker", // kicker K (KC)
    "KC K",          // indicator for Butker → absorbed
    "DEN K",         // third indicator, no matching named kicker → kept
    "",
    "Beta",
    ...p.slice(half).map(r => r.name),
  ].join("\n");

  test("two kickers with own indicators + third indicator: third is kept", () => {
    const res = LP.readWithNames(text, ["Alpha", "Beta"], TABLE_ROWS, {table: TABLE});
    const kLines = kdefLines(res, 0, "K");
    // Named kickers are matched players (priced or kdef), indicators absorbed → only DEN K left
    assert.ok(kLines.includes("DEN K"),
      "third indicator DEN K was dropped; kdef K lines: " + JSON.stringify(kLines));
    assert.ok(!kLines.includes("ARI K"), "ARI K should be absorbed; got: " + JSON.stringify(kLines));
    assert.ok(!kLines.includes("KC K"),  "KC K should be absorbed; got: " + JSON.stringify(kLines));
  });
})();

// ── 5. Public-preview copy ─────────────────────────────────────────────────────
if (LP_PUB) {
  FIXTURES.forEach(({file, label}) => {
    const text = fs.readFileSync(path.join(FIXTURE_DIR, file), "utf8");
    const opts = {table: TABLE};

    test("[public-preview] " + label + ": readWithNames with unchanged names detects lineup", () => {
      const res1 = LP_PUB.read(text, TABLE_ROWS, opts);
      assert.ok(res1.ok, "first read ok");
      const ps1 = res1.pasteSettings;
      assert.ok(ps1 && ps1.roster && ps1.roster.QB !== null,
        "first read detects lineup (got " + rosterKey(ps1) + ")");

      const names = res1.teams.map(t => t.name);
      const res2 = LP_PUB.readWithNames(text, names, TABLE_ROWS, opts);
      const ps2 = res2.pasteSettings;

      assert.strictEqual(rosterKey(ps2), rosterKey(ps1),
        "lineup mismatch:\n  read:      " + rosterKey(ps1) +
        "\n  readAgain: " + rosterKey(ps2));
    });
  });

  FIXTURES.forEach(({file, label}) => {
    const text = fs.readFileSync(path.join(FIXTURE_DIR, file), "utf8");
    const opts = {table: TABLE};

    test("[public-preview] " + label + ": edited first team name: other teams keep correct kdef", () => {
      const res1 = LP_PUB.read(text, TABLE_ROWS, opts);
      assert.ok(res1.ok, "first read ok");

      const names = res1.teams.map((t, i) => (i === 0 ? t.name + " (edited)" : t.name));
      const res2 = LP_PUB.readWithNames(text, names, TABLE_ROWS, opts);

      for (let i = 1; i < res1.teams.length; i++) {
        const name = res1.teams[i].name;
        const t2 = res2.teams.find(t => t.name === name);
        if (!t2) continue;
        const kdef1 = (res1.teams[i].unmatched || []).filter(u => u.reason === "kdef").length;
        const kdef2 = (t2.unmatched || []).filter(u => u.reason === "kdef").length;
        assert.strictEqual(kdef2, kdef1,
          "team " + i + " (" + name + ") kdef count changed: " + kdef1 + " → " + kdef2);
      }
    });
  });
} else {
  console.log("  skip  public-preview/league-paste.js could not be loaded in node");
}

// Summary
console.log("\n" + passed + " passed, " + failed + " failed");
if (failed > 0) process.exit(1);
