// test_defense_above_bench_paste.mjs: JEG-2260. A pasted league whose rosters list the defense above the bench reads as its
// real teams, on the site and through the chat connector's own readLeague (it loads the same three files from the site).
// Run: node --experimental-strip-types --no-warnings tests/test_defense_above_bench_paste.mjs [folder with the reader files]
// Before: "Chiefs" over Yahoo's "Kc - DEF" started a new team, because only "KC - DEF" in capitals counted as a defense's row;
// so did an empty slot's "Empty", and ESPN's "Free Agency" under a player. 10 teams read as 19 or 20.
// Every name is made up, so no published data can change a result.
import fs from "node:fs";
import path from "node:path";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { evalPasteReader, readLeague } from "../supabase/functions/mcp/league.ts";

const ROOT = path.resolve(process.argv[2] || path.join(path.dirname(fileURLToPath(import.meta.url)), ".."));
const file = f => fs.readFileSync(path.join(ROOT, "app", f), "utf8");
const KICKERS = ["Otto Bootwell", "Ivan Longleg", "Milo Upright", "Hugo Crossbar", "Abel Tee", "Remy Hashmark", "Lars Kickoff", "Nils Squib", "Paco Onside", "Theo Holder"];
const { reader } = evalPasteReader([`window.TradeValueKDef = {kickers: ${JSON.stringify(KICKERS.map(name => ({ name, team: "BUF" })))}};`, file("v2/roster-paste.js"), file("next/rosterparse.js"), file("next/league-paste.js")]);

const FIRST = ["Arlo", "Bram", "Cedric", "Dorian", "Ezra", "Felix", "Gideon", "Harlan", "Jasper", "Kelvin", "Lionel", "Magnus", "Nestor", "Orville", "Quentin", "Rufus"];
const LAST = ["Ashdown", "Birchwood", "Copperfield", "Dunmore", "Eastlake", "Fairbanks", "Greystone", "Hollister", "Ironwood", "Kingsley", "Larkspur", "Merriweather", "Northcott", "Oakhurst", "Pemberton", "Quillfeather"];
const NFL = { Chiefs: "KC|Kansas City", Jets: "NYJ|New York", Ravens: "BAL|Baltimore", Broncos: "DEN|Denver", Cowboys: "DAL|Dallas", Dolphins: "MIA|Miami", Bills: "BUF|Buffalo", Raiders: "LV|Las Vegas", "49ers": "SF|San Francisco", Packers: "GB|Green Bay" };
const DEFENSES = Object.entries(NFL).map(([nick, v]) => ({ nick, code: v.split("|")[0], city: v.split("|")[1] }));
const POSITIONS = ["QB", "RB", "RB", "WR", "WR", "TE", "WR", "RB"];
// each first and last name pair once; the position goes with the place in the list, so that a roster can be filled in order
const PLAYERS = Array.from({ length: 160 }, (_, i) => ({ name: `${FIRST[(i + Math.floor(i / 16)) % 16]} ${LAST[i % 16]}`, pos: POSITIONS[i % 8], team: DEFENSES[(i * 7) % 10].code, player_key: 5001 + i }));
assert.equal(new Set(PLAYERS.map(p => p.name)).size, 160);
const TABLE = PLAYERS.filter((_, i) => i % 11 !== 3).map(p => [p.name, p.pos, p.team, p.player_key].join("|"));   // the site's table lacks some priced players
const TEAMS = ["Alpha Dogs", "Beta Blockers", "Gamma Rays", "Delta Force", "Echo Chamber", "Foxtrot Five", "Golf Club", "Hotel Party", "India Ink", "Juliet Jam"];

const cap = code => code[0] + code.slice(1).toLowerCase();
const SITES = {
  Yahoo: { cell: p => `${cap(p.team)} - ${p.pos}`, bench: "BN", def: "DEF", defense: { nickname: d => [d.nick, `${cap(d.code)} - DEF`], city: d => [d.city, `${cap(d.code)} - DEF`], "full name": d => [`${d.city} ${d.nick}`, `${cap(d.code)} - DEF`], code: d => [d.code, `${cap(d.code)} - DEF`],
    "nickname with notes": d => [d.nick + "No new player Notes", `${cap(d.code)} - DEF`] } },
  ESPN: { cell: p => `${p.team} ${p.pos}`, bench: "Bench", def: "D/ST", added: true, defense: { "nickname D/ST": d => [`${d.nick} D/ST`, `${d.code} D/ST`], "printed twice": d => [`${d.nick} D/ST${d.nick} D/ST`, `${d.code} D/ST`] } },
  Sleeper: { cell: p => `${p.pos} - ${p.team}`, bench: "BN", def: "DEF", defense: { "code, nickname": d => [d.code, d.nick], "full name": d => [`${d.city} ${d.nick}`, `DEF - ${d.code}`], "nickname only": d => [d.nick] } },
  "labels only": { cell: null, bench: "BN", def: "DEF", defense: { "nickname only": d => [d.nick], "full name": d => [`${d.city} ${d.nick}`, `DEF - ${d.code}`] } },
  "no slot labels": { cell: p => `${p.pos} - ${p.team}`, bench: "", def: "", defense: { "full name": d => [`${d.city} ${d.nick}`, `DEF - ${d.code}`], "nickname only": d => [d.nick] } },
};
const HEADS = { "a record beside it": (n, t) => [`${n} (${t}-${9 - t})`], "a record under it": (n, t) => [n, `${t}-${9 - t}`], "a manager": (n, t) => [n, "@manager" + t], "a manager and a record": (n, t) => [n, "@manager" + t, `${t}-${9 - t}`],
  "a heading": n => ["## " + n], "a table": n => [n, "Pos\tOffense\tAction\tForecast"], nothing: n => [n] };

function league(site, head, form, at, { teams = 10, bench = 2, empty = "", ir = false, kicker = true, hurt = "", stranger = "", long = false, notes = "", names = TEAMS } = {}) {
  const s = SITES[site], lines = [], want = [];
  names.slice(0, teams).forEach((name, t) => {
    const mine = PLAYERS.slice(t * 8, t * 8 + 8), more = long && t % 3 === 1 ? PLAYERS.slice(80 + t * 8, 88 + t * 8) : [], row = (slot, p) => { lines.push(...(s.def ? [slot] : []), p.name + notes, ...(hurt && p.player_key % 3 === 0 ? [hurt] : []), ...(s.cell ? [s.cell(p)] : []), ...(notes ? ["Sun 12:00 pm vs Opp"] : [])); if (s.added) lines.push((t + p.player_key) % 3 ? "Draft" : "Free Agency"); };
    const defense = () => { lines.push(...(s.def ? [s.def] : []), ...s.defense[form](DEFENSES[t])); if (s.added) lines.push("Free Agency"); };
    lines.push(...HEADS[head](name, t));
    mine.slice(0, 6).forEach(p => row(p.pos, p));
    if (kicker) row("K", { name: KICKERS[t], pos: "K", team: "BUF", player_key: t });
    if (at === "above") defense();
    if (empty) lines.push(...(s.def ? [s.bench] : []), empty);
    if (bench) row(s.bench, mine[6]);
    if (at === "below") defense();
    if (stranger && t % 3 === 1) row(s.bench, { name: stranger + " " + LAST[t], pos: "WR", team: "KC", player_key: t });
    if (bench > 1) row(ir ? "IR" : s.bench, mine[7]);
    more.forEach(p => row(s.bench, p));
    if (at === "last") defense();
    want.push([name, mine.slice(0, 6 + bench).concat(more).map(p => p.name).sort()]);
  });
  return { text: lines.join("\n"), want };
}
// with no mark on any team and no "WR - KC" under a player, a line like "Chiefs" or "Empty", or a player no list has, can be the next team
const unclear = (site, head, form) => head === "nothing" && (site === "labels only" || site === "no slot labels" && form === "nickname only");
const bare = name => name.replace(/ \(\d+-\d+\)$/, "");
const onSite = text => reader.read(text, PLAYERS, { table: TABLE, others: [] }).teams.map(t => [bare(t.name), t.players.map(p => p.name).sort()]);
const inChat = text => readLeague({ league_paste: text }, PLAYERS, reader).teams.map(t => [bare(t.name), t.players.slice().sort()]);
const both = (page, msg) => { assert.deepEqual(onSite(page.text), page.want, "site: " + msg); assert.deepEqual(inChat(page.text), page.want, "connector: " + msg); };

let passed = 0, failed = 0;
function test(name, fn) {
  try { fn(); passed++; console.log(`  ok  ${name}`); }
  catch (error) { failed++; console.log(`  FAIL ${name}\n       ${error.message.slice(0, 500)}`); }
}

for (const site of Object.keys(SITES)) {
  test(`${site}: ten teams with the defense above the bench, below it and last`, () => {
    for (const head of Object.keys(HEADS)) for (const form of Object.keys(SITES[site].defense)) for (const at of ["above", "below", "last"]) for (const kicker of [true, false]) if (!unclear(site, head, form)) both(league(site, head, form, at, { kicker }), `${head}; ${form}; ${at}; kicker ${kicker}`);
  });
  test(`${site}: an empty bench slot and an IR slot`, () => {
    for (const head of Object.keys(HEADS)) for (const form of Object.keys(SITES[site].defense)) for (const empty of ["Empty", "(Empty)", "--empty--"]) if (!unclear(site, head, form)) both(league(site, head, form, "above", { empty, ir: true }), `${head}; ${form}; ${empty}`);
  });
}

test("an injury tag on its own line under a player's name", () => {
  for (const site of Object.keys(SITES)) for (const head of Object.keys(HEADS)) for (const form of Object.keys(SITES[site].defense)) for (const hurt of ["Q", "IR"]) if (!unclear(site, head, form)) both(league(site, head, form, "above", { hurt }), `${site}; ${head}; ${form}; ${hurt}`);
});

test("a player no list has is on no team, and is not one", () => {
  // Yahoo's page as it copies: link text stuck to every name, the game under every player
  for (const head of Object.keys(HEADS)) for (const stranger of ["", "Zebedee"]) for (const teams of [2, 10]) both(league("Yahoo", head, "nickname with notes", "above", { stranger, teams, notes: "No new player Notes" }), `Yahoo, with notes; ${head}; ${stranger}; ${teams} teams`);
  for (const site of Object.keys(SITES)) for (const head of Object.keys(HEADS)) for (const form of Object.keys(SITES[site].defense)) if (!unclear(site, head, form)) both(league(site, head, form, "above", { stranger: "Zebedee" }), `${site}; ${head}; ${form}`);
});

test("nor on a team with twice the players of the others, where the page prints a label or a cell by him", () => {
  for (const site of Object.keys(SITES)) for (const head of ["a record beside it", "a record under it", "a manager and a record", "a heading"]) for (const form of Object.keys(SITES[site].defense)) if (form !== "nickname only") both(league(site, head, form, "above", { stranger: "Zebedee", long: true }), `${site}; ${head}; ${form}`);
});

test("Yahoo's link text stuck to every name, uneven rosters and no mark on a team: still read in the chat", () => {
  let at = 0;
  const want = TEAMS.slice(0, 3).map((name, t) => [name, PLAYERS.slice(at, at += 9 + t)]);
  const text = want.map(([name, mine]) => [name, "QB", ...mine.flatMap(p => [p.name + "No new player Notes", `${p.team[0]}${p.team.slice(1).toLowerCase()} - ${p.pos}`])].join("\n")).join("\n");
  assert.deepEqual(inChat(text), want.map(([name, mine]) => [name, mine.map(p => p.name).sort()]));
});

test("ESPN, two teams: \"Free Agency\" under a player is not a team", () => {
  for (const name of ["Team OP", "Beta Blockers"]) for (const at of ["above", "below"]) both(league("ESPN", "a record beside it", "nickname D/ST", at, { teams: 2, names: ["Alpha Dogs", name] }), `${name}; ${at}`);
});

test("a team called Chiefs, KC or Free Agency is still read, with its own defense or another's", () => {
  for (const site of Object.keys(SITES)) for (const head of ["a record beside it", "a manager", "a manager and a record"]) for (const form of Object.keys(SITES[site].defense)) for (const at of ["above", "last"]) for (const name of ["Chiefs", "KC", "Free Agency"]) for (const place of [0, 4]) {
    if (name === "Free Agency" && head !== "a record beside it") continue;   // under another mark it reads as it did: lost
    const names = TEAMS.slice();
    names[place] = name;
    both(league(site, head, form, at, { names }), `${site}; ${head}; ${form}; ${at}; ${name} at ${place}`);
  }
});

test("600 random leagues, each read right by both", () => {
  let seed = 2260;
  const random = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; }, pick = list => list[Math.floor(random() * list.length)];
  for (let i = 0; i < 600; i++) {
    const site = pick(Object.keys(SITES)), head = pick(Object.keys(HEADS)), form = pick(Object.keys(SITES[site].defense)), at = pick(["above", "below", "last"]);
    const opts = { teams: 2 + Math.floor(random() * 9), bench: 1 + Math.floor(random() * 2), empty: pick(["", "", "Empty"]), ir: random() < 0.4, hurt: pick(["", "", "Q", "IR"]), kicker: random() < 0.7 };
    if (!unclear(site, head, form)) both(league(site, head, form, at, opts), `league ${i}: ${site}; ${head}; ${form}; ${at}; ${JSON.stringify(opts)}`);
  }
});

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
