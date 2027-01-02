// test_defense_above_bench_paste.mjs: JEG-2260, JEG-2261, JEG-2262. A pasted league whose rosters list the defense above the bench reads as its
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
  ESPN: { cell: p => `${p.team} ${p.pos}`, bench: "Bench", def: "D/ST", added: true, defense: { "nickname D/ST": d => [`${d.nick} D/ST`, `${d.code} D/ST`], "printed twice": d => [`${d.nick} D/ST${d.nick} D/ST`, `${d.code} D/ST`], "city only": d => [d.city] } },
  Sleeper: { cell: p => `${p.pos} - ${p.team}`, bench: "BN", def: "DEF", defense: { "code, nickname": d => [d.code, d.nick], "full name": d => [`${d.city} ${d.nick}`, `DEF - ${d.code}`], "nickname only": d => [d.nick] } },
  "labels only": { cell: null, bench: "BN", def: "DEF", defense: { "nickname only": d => [d.nick], "city only": d => [d.city], "full name": d => [`${d.city} ${d.nick}`, `DEF - ${d.code}`] } },
  "no slot labels": { cell: p => `${p.pos} - ${p.team}`, bench: "", def: "", defense: { "full name": d => [`${d.city} ${d.nick}`, `DEF - ${d.code}`], "nickname only": d => [d.nick], "city only": d => [d.city] } },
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
const unclear = (site, head, form) => head === "nothing" && (site === "labels only" || /only$/.test(form) && site !== "Sleeper");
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

// JEG-2261: a name can start with a number. Only "1. " and "1) " are a rank, and a line like "3rd" or "98% rostered" is no name
const NUMBERED = ["Alpha Dogs", "1st and Ten", "3 and Out", "12 Monkeys", "49er Faithful", "2 Legit 2 Quit", "7-Eleven Crew", "4th & Goal", "2Pac Attack", "99 Problems"];
test("teams whose names start with a number", () => {
  for (const site of Object.keys(SITES)) for (const head of Object.keys(HEADS)) for (const form of Object.keys(SITES[site].defense)) for (const teams of [2, 4, 10]) if (!unclear(site, head, form)) both(league(site, head, form, "above", { names: NUMBERED, teams }), `${site}; ${head}; ${form}; ${teams} teams`);
});
test("a rank before each name is not part of it", () => {
  for (const site of Object.keys(SITES)) for (const dot of [". ", ") "]) {
    const page = league(site, "nothing", "full name" in SITES[site].defense ? "full name" : Object.keys(SITES[site].defense)[0], "above", { names: TEAMS.map((n, i) => `${i + 1}${dot}${n}`) });
    if (!unclear(site, "nothing", "")) both({ text: page.text, want: page.want.map(([n, mine], i) => [TEAMS[i], mine]) }, `${site}; "1${dot}"`);
  }
});
test("a count or a place between the rows is no team, also beside names that start with a number", () => {
  const COUNTS = ["3rd", "98% rostered", "12.4 pts", "1st place", "2 weeks ago", "12 players", "3 of 12", "2 trades", "5 news"];
  for (const site of ["Yahoo", "ESPN", "Sleeper"]) for (const head of Object.keys(HEADS)) for (const names of [TEAMS, NUMBERED]) {
    const form = Object.keys(SITES[site].defense)[0], page = league(site, head, form, "above", { names }), cell = SITES[site].cell;
    const cells = new Set(site === "ESPN" ? ["Draft"] : PLAYERS.map(cell)), text = page.text.split("\n").map((l, i) => (cells.has(l) && i % 5 === 0 ? l + "\n" + COUNTS[i % 9] : l)).join("\n");
    both({ text, want: page.want }, `${site}; ${head}; ${names[1]}`);
  }
});

// JEG-2262: lists of names with a record by each team, one roster far deeper than the others
test("a player no list has, or the page's only defense, inside a very deep roster is no team", () => {
  const RECORD_HEADS = ["a record beside it", "a record under it"];
  for (const head of RECORD_HEADS) for (const extra of ["Zebedee Nobody", "Chiefs", "Kansas City Chiefs"]) for (const deep of [18, 20, 24]) for (const at of [9, 12, 16]) {
    let next = 0; const starters = PLAYERS.filter(p => p.pos === "QB"), rest = PLAYERS.filter(p => p.pos !== "QB");
    const want = TEAMS.slice(0, 6).map((name, t) => [name, [starters[t], ...rest.slice(next, next += t === 2 ? deep - 1 : 13)].map(p => p.name)]);
    const text = want.map(([name, mine], t) => [...HEADS[head](name, t), ...(t === 2 ? [...mine.slice(0, at), extra, ...mine.slice(at)] : mine)].join("\n")).join("\n");
    both({ text, want: want.map(([n, mine]) => [n, mine.slice().sort()]) }, `${head}; ${extra}; ${deep}; ${at}`);
  }
});
test("a defense printed as its city only, in a deep roster and on two teams", () => {
  for (const head of ["a record beside it", "a record under it", "a manager"]) for (const site of ["no slot labels", "ESPN"]) for (const names of [TEAMS, NUMBERED]) both(league(site, head, "city only", "above", { long: true, names }), `${site}; ${head}; ${names[1]}`);
  const la = league("labels only", "nothing", "city only", "above", { teams: 8 }), text = la.text.replace("Kansas City", "Los Angeles").replace("Baltimore", "Los Angeles");
  both({ text, want: la.want }, "Los Angeles twice, no marks");
});
test("ESPN's names printed twice, with a slot called SF", () => {
  for (const head of Object.keys(HEADS)) for (const flex of ["SF", "OP"]) for (const teams of [2, 10]) for (const kicker of [true, false]) {
    const page = league("ESPN", head, "printed twice", "above", { teams, kicker }), names = new Set(PLAYERS.map(p => p.name));
    const lines = page.text.split("\n"); lines.forEach((l, i) => { if (names.has(l)) { lines[i] = l + l; if (lines[i - 1] === "TE") lines[i - 1] = flex; } });
    both({ text: lines.join("\n"), want: page.want }, `${head}; ${flex}; ${teams} teams; kicker ${kicker}`);
  }
});
test("teams called what a defense is, where a page's label is under its player or a DEF slot is empty", () => {
  const names = ["Alpha Dogs", "Jets", "Gamma Rays", "Cowboys"];
  const page = (head, row, last, called) => { const want = called.map((n, t) => [n, PLAYERS.slice(t * 8, t * 8 + 6)]);
    return { text: want.map(([n, mine], t) => [...head(n, t), ...mine.flatMap(p => row(p.pos, p.name)), ...last(t)].join("\n")).join("\n"), want: want.map(([n, mine]) => [n, mine.map(p => p.name).sort()]) }; };
  for (const head of Object.keys(HEADS)) if (head !== "nothing") both(page(HEADS[head], (s, n) => [n, s], t => [["Bills", "Raiders", "Packers", "Broncos"][t], "DEF"], names), "label under; " + head);
  for (const head of Object.keys(HEADS)) if (head !== "nothing") both(page(HEADS[head], (s, n) => [n, s], t => [["Buffalo", "Las Vegas", "Green Bay", "Denver"][t], "DEF"], ["Alpha Dogs", "New York", "Gamma Rays", "Dallas"]), "label under, cities; " + head);
  for (const head of Object.keys(HEADS)) both(page(HEADS[head], (s, n) => [s, n], t => (t === 0 ? ["DEF"] : []), ["Alpha Dogs", "Jets", "Gamma Rays", "Delta Force"]), "one empty DEF slot; " + head);
});

// one team's name has no mark, the others' have: it stays a team when its name is not printed as a player's row
const unmark = (page, head, t, name) => { const lines = page.text.split("\n"), mark = HEADS[head](page.want[t][0], t), at = lines.indexOf(mark[0]); lines.splice(at, mark.length, name); return { text: lines.join("\n"), want: page.want.map((w, i) => (i === t ? [name, w[1]] : w)) }; };
test("one team without a mark, called what a player is, on ESPN's page with names printed twice", () => {
  for (const head of ["a record beside it", "a record under it", "a heading", "a table"]) for (const teams of [4, 10]) for (const kicker of [true, false]) {
    const page = unmark(league("ESPN", head, "printed twice", "above", { teams, kicker }), head, 2, PLAYERS[146].name), names = new Set(PLAYERS.map(p => p.name));
    const text = page.text.split("\n").map(l => (names.has(l) && l !== PLAYERS[146].name ? l + l : l)).join("\n");
    if (kicker) both({ text, want: page.want }, `${head}; ${teams} teams`);
    else assert.deepEqual(onSite(text), page.want, `site: ${head}; ${teams} teams; no kicker`);   // the chat has no table: only the kickers show it how the page prints a player
  }
});
test("one team without a mark whose roster does not open with a QB, where players have cells", () => {
  for (const head of ["a record beside it", "a heading"]) {
    const page = unmark(league("no slot labels", head, "full name", "above"), head, 4, "Rowdy Bunch"), lines = page.text.split("\n"), at = lines.indexOf("Rowdy Bunch");
    lines.splice(at + 3, 0, ...lines.splice(at + 1, 2).slice(0, 0)); page.want[4][1] = page.want[4][1].filter(n => n !== PLAYERS[32].name);
    both({ text: lines.join("\n"), want: page.want }, head);
  }
});
test("a manager's name under a team is a mark, also when no list has its first player", () => {
  for (const names of [TEAMS, NUMBERED]) {
    const lines = [], want = names.map((n, t) => [n, PLAYERS.filter((_, i) => i % 11 !== 3).slice(t * 8, t * 8 + 8).map(p => p.name)]);
    want.forEach(([n, mine], t) => { lines.push(n, "@manager" + t, ...(t === 3 ? ["Zebedee Nobody"] : []), ...mine); });
    assert.deepEqual(onSite(lines.join("\n")), want.map(([n, mine]) => [n, mine.slice().sort()]), names[1]);
  }
});
test("in chat, a list of names with records: a player no list has, over a team's second defense, is no team", () => {
  for (const names of [TEAMS, NUMBERED]) for (const head of ["a record beside it", "a record under it"]) {
    const want = names.map((n, t) => [n, PLAYERS.slice(t * 8, t * 8 + 8).map(p => p.name)]);
    const text = want.map(([n, mine], t) => [...HEADS[head](n, t), DEFENSES[t].nick + " D/ST", ...mine.slice(0, 7), ...(t % 4 === 2 ? ["Zebedee Nobody", DEFENSES[(t + 5) % 10].nick + " D/ST"] : []), mine[7]].join("\n")).join("\n");
    both({ text, want: want.map(([n, mine]) => [n, mine.slice().sort()]) }, `${head}; ${names[1]}`);
  }
});
test("a menu word over the first team, which is called what a player is", () => {
  for (const site of ["Yahoo", "ESPN", "Sleeper"]) for (const names of [NUMBERED, TEAMS]) {
    const page = league(site, "a record beside it", Object.keys(SITES[site].defense)[0], "above", { names: [PLAYERS[150].name, ...names.slice(1)] });
    both({ text: "LEAGUE\nTRENDS\n" + page.text, want: page.want }, `${site}; ${names[1]}`);
  }
});
test("one team without a mark, called what a defense is, beside another small roster", () => {
  for (const head of ["a record beside it", "a manager and a record", "a heading"]) for (const site of ["Yahoo", "ESPN", "Sleeper"]) {
    const s = SITES[site], want = TEAMS.map((n, t) => [t === 3 ? "Chiefs" : n, PLAYERS.slice(t * 8, t * 8 + (t === 2 ? 5 : t === 3 ? 6 : 8))]);
    const text = want.map(([n, mine], t) => [...(t === 3 ? [n] : HEADS[head](n, t)), ...mine.flatMap((p, k) => [k < 6 ? p.pos : s.bench, p.name, s.cell(p)])].join("\n")).join("\n");
    both({ text, want: want.map(([n, mine]) => [n, mine.map(p => p.name).sort()]) }, `${site}; ${head}`);
  }
});
test("a name that starts with a number, where every roster opens with another position", () => {
  const names = ["Alpha Dogs", "1st and Ten", "Gamma Rays", "Delta Force"], opens = ["RB", "TE", "WR", "WR"];
  const want = names.map((n, t) => { const mine = PLAYERS.slice(t * 8, t * 8 + 8), at = mine.findIndex(p => p.pos === opens[t]); return [n, [...mine.splice(at, 1), ...mine]]; });
  both({ text: want.map(([n, mine]) => [n, ...mine.flatMap((p, k) => [k < 6 ? p.pos : "BN", p.name, SITES.Yahoo.cell(p)])].join("\n")).join("\n"), want: want.map(([n, mine]) => [n, mine.map(p => p.name).sort()]) }, "Yahoo");
});
// the page prints a number before every player's name: a place in the list, a jersey or points
const NUMBERS = { "1 ": k => `${k + 1} `, "1 and a tab": k => `${k + 1}\t`, "#12 ": k => `#${(k * 7) % 99 + 1} `, "points": k => `${(k * 1.7).toFixed(1)} `, "1. ": k => `${k + 1}. `, "1) ": k => `${k + 1}) ` };
const isPlayer = new Set([...PLAYERS.map(p => p.name), ...KICKERS]);
const isDefense = new Set(DEFENSES.flatMap(d => [d.nick, d.city, `${d.city} ${d.nick}`, d.nick + " D/ST"]));
const counted = (page, number, defenses) => { let k = 0; return { text: page.text.split("\n").map((l, i, all) => (isPlayer.has(l) || (defenses && (isDefense.has(l) || (/^[A-Z]{2,3}$/.test(l) && isDefense.has(all[i + 1])))) ? NUMBERS[number](k++) + l : l)).join("\n"), want: page.want }; };
for (const number of Object.keys(NUMBERS)) {
  test(`players with a number before their names: ${number}`, () => {
    for (const site of ["Yahoo", "ESPN", "Sleeper", "no slot labels"]) for (const head of Object.keys(HEADS)) for (const kicker of [true, false]) for (const names of [TEAMS, NUMBERED]) {
      const form = Object.keys(SITES[site].defense)[0];
      both(counted(league(site, head, form, "above", { teams: 3, kicker, names }), number, false), `${site}; ${head}; kicker ${kicker}; ${names[1]}`);
    }
  });
}
test("players with a number before their names on a page that prints no team or position under them", () => {
  for (const number of Object.keys(NUMBERS)) for (const head of ["a record beside it", "a manager", "a heading"]) for (const order of ["name", "name, slot", "slot, name"]) for (const names of [TEAMS, NUMBERED]) {
    const want = names.map((n, t) => [n, PLAYERS.slice(t * 8, t * 8 + 8)]);
    const text = want.map(([n, mine], t) => [...HEADS[head](n, t), ...mine.flatMap((p, k) => { const name = NUMBERS[number](k) + p.name; return order === "name" ? [name] : order === "slot, name" ? [p.pos, name] : [name, p.pos]; })].join("\n")).join("\n");
    both({ text, want: want.map(([n, mine]) => [n, mine.map(p => p.name).sort()]) }, `${number}; ${head}; ${order}; ${names[1]}`);
  }
});
test("a player no list has, in a plain list with a number before every player", () => {
  for (const number of ["1 ", "1 and a tab", "#12 ", "points"]) for (const head of ["a record beside it", "nothing"]) {   // "1. Name" can be a ranked team too: read as before
    const want = TEAMS.map((n, t) => [n, PLAYERS.filter((_, i) => i % 11 !== 3).slice(t * 8, t * 8 + 8).map(p => p.name)]);
    const text = want.map(([n, mine], t) => [...HEADS[head](n, t), ...[...mine.slice(0, 5), ...(t % 4 === 1 ? ["Zebedee Nobody"] : []), ...mine.slice(5)].map((p, k) => NUMBERS[number](k) + p)].join("\n")).join("\n");
    assert.deepEqual(onSite(text), want.map(([n, mine]) => [n, mine.slice().sort()]), `${number}; ${head}`);
  }
});
test("a player no list has, with a number before his name and the slot SF under it", () => {
  for (const number of ["1 ", "#12 ", "points"]) {
    const want = TEAMS.map((n, t) => [n, PLAYERS.filter((_, i) => i % 11 !== 3).slice(t * 8, t * 8 + 8)]);
    const text = want.map(([n, mine], t) => [n, ...[...mine, { name: t === 3 ? "Zebedee Nobody" : PLAYERS[150 + t].name, pos: "SF" }].flatMap((p, k) => [NUMBERS[number](k) + p.name, p.pos]), `${DEFENSES[t].code} DEF`].join("\n")).join("\n");
    assert.deepEqual(onSite(text), want.map(([n, mine], t) => [n, mine.map(p => p.name).concat(t === 3 ? [] : [PLAYERS[150 + t].name]).sort()]), number);
  }
});
test("the page's only defense, a city with a number before it, in a roster twice as deep as the others", () => {
  for (const number of Object.keys(NUMBERS)) {
    const want = TEAMS.slice(0, 3).map((n, t) => [n, PLAYERS.slice([0, 8, 24][t], [8, 24, 32][t])]);
    const text = want.map(([n, mine], t) => [`${n} (${t}-${9 - t})`, ...mine.flatMap((p, k) => [NUMBERS[number](k) + p.name, SITES.ESPN.cell(p), ...(t === 1 && k === 5 ? [NUMBERS[number](k) + "Denver"] : [])])].join("\n")).join("\n");
    both({ text, want: want.map(([n, mine]) => [n, mine.map(p => p.name).sort()]) }, number);
  }
});
test("a team called BN with a record, in a list of names with numbers", () => {
  for (const number of ["", ...Object.keys(NUMBERS)]) {
    const page = league("labels only", "a record under it", "full name", "above", { names: ["Alpha Dogs", "Beta Blockers", "BN", ...TEAMS.slice(3)] }), labels = new Set(["QB", "RB", "WR", "TE", "K", "DEF"]);
    const lines = page.text.split("\n").filter((l, i, all) => !labels.has(l) && (l !== "BN" || /^\d-\d$/.test(all[i + 1])));
    const list = { text: lines.join("\n"), want: page.want };
    both(number ? counted(list, number, false) : list, number);
  }
});
test("a defense with a number before its name", () => {
  for (const number of ["1 ", "#12 ", "points", "1) "]) for (const site of ["Yahoo", "Sleeper", "no slot labels"]) for (const form of Object.keys(SITES[site].defense)) for (const head of ["a record beside it", "a manager", "nothing"]) {
    if (unclear(site, head, form) || (number === "1) " && site === "Sleeper" && form === "nickname only" && head === "nothing")) continue;   // the last one is not read, as before
    both(counted(league(site, head, form, "above"), number, true), `${number}; ${site}; ${form}; ${head}`);
  }
  for (const number of ["1 ", "#12 ", "points", "1) "]) for (const head of ["a record beside it", "a table"]) both(counted(league("ESPN", head, "city only", "above"), number, true), `${number}; ESPN; city only; ${head}`);
});
test("a line with each player's bye week is no team", () => {
  for (const bye of ["Bye 11", "BYE: 7", "Bye Week 5", "Bye wk 9", "bye"]) for (const site of ["Yahoo", "ESPN", "Sleeper", "no slot labels"]) for (const head of ["a record beside it", "a manager", "nothing"]) for (const names of [TEAMS, NUMBERED]) {
    const cells = new Set(PLAYERS.map(SITES[site].cell)), page = league(site, head, Object.keys(SITES[site].defense)[0], "above", { names });
    both({ text: page.text.split("\n").flatMap((l, i, all) => (cells.has(site === "ESPN" ? all[i - 1] : l) ? [l, bye] : [l])).join("\n"), want: page.want }, `${bye}; ${site}; ${head}; ${names[1]}`);
  }
});
test("a team that starts with a number stays a team when four counts stand between its name and its first player", () => {
  const page = league("Yahoo", "nothing", "nickname", "above", { names: NUMBERED });
  both({ text: page.text.replace("1st and Ten\n", "1st and Ten\n3rd\n12 weeks\n5 days ago\n8th\n"), want: page.want }, "Yahoo");
});
test("a count over the first team is not its name", () => {
  for (const site of ["Yahoo", "Sleeper"]) { const page = league(site, "nothing", "full name", "above"); both({ text: "2 transactions\n" + page.text, want: page.want }, site); }
});
test("in chat, a priced player at the end of a very deep roster is no team, with no mark on any team", () => {
  const page = league("labels only", "nothing", "full name", "above", { long: true, kicker: false });
  both(page, "deep");
  const lines = page.text.split("\n"), at = lines.indexOf("Gamma Rays"); lines.splice(at - 2, 1, "IR");
  both({ text: lines.join("\n"), want: page.want }, "IR last");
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
