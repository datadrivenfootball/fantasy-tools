// JEG-2394, version 3: the corrected list (JEG-2412, pricesKeeping) first, then the two-QB step (restateForQbs). Research
// only: changes no price and nothing loads it. Plan and marks: docs/draft-tool/learnings/2027-01-01-jeg-2394-two-qb-v3-plan.md.
//
//   node tools/draft_two_qb_v3.mjs split --state NEW_STATE --old OLD_STATE --out SPLIT          reads no player's price
//   node tools/draft_two_qb_v3.mjs score --set old|test --state S --split SPLIT --data PRIVATE --out ROWS   old: the rooms of versions 1 and 2
//   node tools/draft_two_qb_v3.mjs marks --rows ROWS
//   node tools/draft_two_qb_v3.mjs power --rows OLD_ROWS --split SPLIT
// Every file is private and stays out of the repo. Prints counts and averages only.
import fs from "node:fs";
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import * as T from "./draft_two_qb_score.mjs";
import * as V1 from "./draft_rb_prices.mjs";
import * as V2 from "./draft_two_qb_v2.mjs";
import { rng } from "./draft_rb_prices_v2.mjs";
import { loadRooms as loadOneQb } from "./draft_one_qb_split.mjs";

const require = createRequire(import.meta.url), C = require("../app/draft/draft-core.js"), E = require("../app/draft/draft-engine.js"), D = require("../app/draft/draft-data.js");
const PP = require("../app/shared-value/position-prices.js"), R = require("../app/shared-value/lineup-restate.js");
const arg = (n) => { const i = process.argv.indexOf("--" + n); return i < 0 ? null : process.argv[i + 1]; };
const read = (f) => JSON.parse(fs.readFileSync(f, "utf8")), sha = (x) => createHash("sha256").update(x).digest("hex");
const count = (xs) => xs.reduce((o, x) => { o[x] = (o[x] || 0) + 1; return o; }, {}), { f2, line, draw } = V1;
export const SEED = 23943, RESERVE = 0.15, ARMS = ["today", "qb", "both"], ORDINARY = 9;
const STOCK = 9; // JEG-2412's rule: the same scoring in this many rooms is a site default, not one league
const KICKOFF = { 2023: "2023-09-08T00:20:00Z", 2024: "2024-09-06T00:20:00Z", 2025: "2025-09-05T00:20:00Z", 2026: "2026-09-10T00:20:00Z" };
const now = (season) => season >= "2025"; // the seasons with both of the board's own lists

// ---- which auctions
const isTwoQb = (a) => a.fits && a.qb === 2;
export const reasonOut = (a) => T.reasonOut(a, { from: Date.parse(`${a.season}-08-01T05:00:00Z`), to: Date.parse(KICKOFF[a.season]) });
const scoring = (a) => JSON.stringify(Object.entries(a.scoring || {}).filter(([, v]) => v).map(([k, v]) => [k, +v.toFixed(3)]).sort());
const benchOf = (a) => a.rounds - V1.spots(a).length, half = (a) => a.scoring.rec < 0.75;
// JEG-2412's linking rule on two-QB auctions: one person's run in the search, or the same unusual scoring, and on down the chain.
export function linkedGroups(all) {
  const keys = Object.keys(all), run = {}; let r = 0;
  keys.forEach((id, i) => { if (i && Number(all[id].season) > Number(all[keys[i - 1]].season)) r += 1; run[id] = "run" + r; });
  const ids = keys.filter((id) => isTwoQb(all[id])), held = count(ids.map((id) => scoring(all[id]))), up = Object.fromEntries(ids.map((id) => [id, id])), seen = {};
  const root = (i) => { while (up[i] !== i) i = up[i] = up[up[i]]; return i; };
  ids.forEach((id) => { const s = scoring(all[id]); [run[id], ...(held[s] < STOCK ? [s] : [])].forEach((k) => { if (k in seen) up[root(id)] = root(seen[k]); else seen[k] = id; }); });
  return Object.fromEntries(ids.map((id) => [id, root(id)]));
}
// old: the auctions of versions 1 and 2. A new room in a group with any of them is "linked" and stays shut. Half-PPR rooms
// are too few to judge and stay shut with their whole group. Then whole groups, biggest first in a seeded order, go to the
// reserve while it is short in the group's own seasons and bench sizes.
export function splitNew(all, old) {
  const group = linkedGroups(all), used = new Set(Object.keys(group).filter((id) => id in old).map((id) => group[id])), by = {}, out = {}, next = rng(SEED);
  Object.keys(group).filter((id) => !(id in old)).sort().forEach((id) => { (by[group[id]] = by[group[id]] || []).push(id); });
  const fits = (ids) => ids.filter((id) => !reasonOut(all[id])), cell = (id) => (now(all[id].season) ? "now " : "before ") + (benchOf(all[id]) <= ORDINARY ? "ordinary" : "deep");
  const put = (ids, set) => ids.forEach((id) => { out[id] = { set, group: group[id], in: !reasonOut(all[id]) }; }), free = [];
  Object.entries(by).forEach(([g, ids]) => { const x = { ids, r: next() }; if (used.has(g)) put(ids, "linked"); else if (fits(ids).some((id) => half(all[id]))) put(ids, "half"); else free.push(x); });
  const want = count(free.flatMap((x) => fits(x.ids)).map(cell)), got = {};
  free.sort((a, b) => fits(b.ids).length - fits(a.ids).length || a.r - b.r).forEach(({ ids, r }) => {
    const mine = count(fits(ids).map(cell)), need = Object.entries(mine).reduce((t, [c, n]) => t + n * (RESERVE - ((got[c] || 0) + n / 2) / want[c]), 0), set = Object.keys(mine).length ? (need > 0 ? "reserved" : "test") : r < RESERVE ? "reserved" : "test";
    if (set === "reserved") Object.entries(mine).forEach(([c, n]) => { got[c] = (got[c] || 0) + n; });
    put(ids, set);
  });
  return out;
}
export function loadNew(stateFile, splitFile, set) {
  if (set !== "test") throw new Error("only the test set may be opened");
  const raw = fs.readFileSync(stateFile, "utf8"), s = read(splitFile); if (s.state !== sha(raw)) throw new Error("the split was made from another file");
  const all = JSON.parse(raw).auctions; return Object.keys(s.rooms).filter((id) => s.rooms[id].set === set && s.rooms[id].in).map((id) => ({ id, a: all[id], group: s.rooms[id].group }));
}
export function loadSeen(stateFile) { // versions 1 and 2's rooms, every one already priced
  const all = read(stateFile).auctions, group = linkedGroups(all);
  return Object.keys(group).filter((id) => !reasonOut(all[id])).map((id) => ({ id, a: all[id], group: group[id] }));
}

// ---- the three arms. Two lists each: FantasyPros' order, and the site's own prices (2023 and 2024: real drafts stand in).
const SPELLING = { "Chigoziem Okonkwo": "Chig Okonkwo", "Hollywood Brown": "Marquise Brown", "Cameron Ward": "Cam Ward", "Kenny Gainwell": "Kenneth Gainwell" }, POS = { 1: "QB", 2: "RB", 3: "WR", 4: "TE" };
export function siteRank(dir, y, S, isHalf) { // the site's own order, which places the players it lists at $0
  if (!S.espn) return Object.fromEntries([...new Set(S.ffc[isHalf ? "half-ppr" : "ppr"])].map((k, i) => [k, i + 1]));
  const out = {}; read(y === "2026" ? `${dir}/jeg2394/lists/espn.json` : `${dir}/jeg2394v2/lists/espn_${y}.json`).players.forEach(({ player: p }) => { const pos = POS[p.defaultPositionId], r = (p.draftRanksByRankType || {}).PPR; if (pos && r) out[D.normName(SPELLING[p.fullName] || p.fullName) + "|" + pos] = r.rank; });
  return out;
}
// The corrected list, then the two-QB step. L: {rank, fp, espn or ffc, siteRank}. proj: {key: {pos, proj}}.
// The cut at the room's number of spots waits for the room itself, as it does today. In a one-QB league the second step
// returns the list as it is, so the first step makes the cut and holds the quarterbacks.
export function lists(L, lg, proj, lineup) {
  const site = L.espn || L.ffc, pos = {}, points = {}, leaguePoints = {}; [L.rank, site].forEach((m) => Object.keys(m).forEach((k) => { pos[k] = k.split("|")[1]; }));
  Object.entries(proj).forEach(([k, p]) => { pos[k] = p.pos; points[k] = E.fantasyPoints(p.proj, lg.scoring) / 17; leaguePoints[k] = points[k] + E.tePremiumPoints(p.proj, lg.scoring, p.pos) / 17; });
  const step = (list, rank) => R.restateForQbs({ list, rank, floor: 1, pos, points, leaguePoints, from: V2.FROM, league: lg, lineup: E.preseasonLineup(lineup), build: E._valueBuild }).prices;
  const room = E.leagueShape(lg), one = (lg.slots.QB || 0) === V2.FROM.QB && !(lg.slots.SUPERFLEX || 0), fixed = PP.pricesKeeping(L.fp, L.rank, site, pos, ["QB"], one ? room.teams * room.valuedSlotsPerTeam : undefined), siteNew = step(site, L.siteRank);
  return { today: [L.fp, site], fixed: [fixed, site], qb: [step(L.fp, L.rank), siteNew], both: [step(fixed, L.rank), siteNew] };
}
const armsFor = (dir, lineup) => (L, base, s, S) => {
  const y = S.dates[0].slice(0, 4), key = L.half ? "half" : "full", cache = (S.siteRanks = S.siteRanks || {}); L.siteRank = cache[key] = cache[key] || siteRank(dir, y, S, L.half);
  const X = lists(L, base.league, S.proj, lineup), out = {}; L.out = X; ARMS.forEach((m) => { out[m] = V1.withLists(base, ...X[m]); }); return out;
};
// What must not move: each list's money above $1 and the room's own, and every Bid to, at the start and halfway.
const above = (m, f) => Object.values(m).reduce((t, v) => t + Math.max(0, v - f), 0);
export function unchanged(w) {
  const X = w.lists.out, picks = w.state.picks, gap = (m) => Math.max(...[0, 1].map((i) => Math.abs(above(X[m][i], 1) - above(X.today[i], 1))), ...["market", "platform"].map((k) => Math.abs(above(w.models[m].prices[k], 1) - above(w.models.today.prices[k], 1))));
  const bid = (m) => [0, Math.floor(picks.length / 2)].reduce((t, n) => { const s = { ...w.state, picks: picks.slice(0, n) }, [x, y] = ["today", m].map((k) => C.board(s, { ...w.models[k], pos: w.base.pos }).rows); return t + Object.keys(x).filter((k) => x[k].buyLimit !== y[k].buyLimit).length; }, 0);
  return { money: Math.max(gap("qb"), gap("both")), bid: bid("qb") + bid("both") };
}
// A one-QB league before its first sale: how many prices the two-QB step moves, alone and after the corrected list.
function oneQbMoved(a, ctx, arms) {
  const S = ctx.season(a.season), L = V1.roomLists(S, a), s = C.normalizeState(C.newState(T.leagueOf(a))), base = C.buildModel(V1.bundleOf(S, L), s.league, s.overrides, ctx.lineup); arms(L, base, s, S);
  const diff = (x, y) => [0, 1].reduce((t, i) => t + [...new Set([...Object.keys(x[i]), ...Object.keys(y[i])])].filter((k) => x[i][k] !== y[i][k]).length, 0);
  return diff(L.out.today, L.out.qb) + diff(L.out.fixed, L.out.both);
}

// ---- marks. Dollars are in a $200 budget. a: the arm compared with. b: the new one.
const add = (a, b) => (r) => ({ n: 1, a: ((r[a] - r.price) * r.unit) ** 2, b: ((r[b] - r.price) * r.unit) ** 2, ma: (r[a] - r.price) * r.unit, mb: (r[b] - r.price) * r.unit });
const dR = (s) => Math.sqrt(s.b / s.n) - Math.sqrt(s.a / s.n), dM = (s) => Math.abs(s.mb / s.n) - Math.abs(s.ma / s.n), mB = (s) => s.mb / s.n;
export const MIN_GROUPS = 5;
const lower = (least) => (c) => (c.at <= -least && c.hi < 0 ? "met" : c.lo > -least ? "missed" : "unclear");
const noWorse = (c) => (c.at <= 0 ? "met" : c.lo > 0 ? "missed" : "unclear"); // versions 1 and 2's rule: no margin
const within = (d) => (c) => (Math.abs(c.at) <= d ? "met" : c.lo > d || c.hi < -d ? "missed" : "unclear");
const mean = (x, m) => T.mean(x.map((r) => (r[m] - r.price) * r.unit));
// A mark with no sales, or too few linked groups for an interval, is unclear and never skipped.
function putter(out, by, a, b, draws) {
  return (name, x, f, v) => { const groups = new Set(x.map(by)).size, rooms = new Set(x.map((r) => r.room)).size; if (!x.length) { out[name] = { v: "unclear", n: 0 }; return; }
    const c = draw(x, by, add(a, b), f, draws), err = f === dR; out[name] = { c, v: groups < MIN_GROUPS ? "unclear" : v(c), n: rooms, a: err ? V1.rmse(x, a) : mean(x, a), b: err ? V1.rmse(x, b) : mean(x, b) }; };
}
const at = (x, p) => x.filter((r) => r.pos === p);
// rows: the rooms of one bench size. Both steps against today. Marks 1 to 3 use 2025 and 2026.
export function marks(rows, rooms, by, one, draws = 2000) {
  const out = {}, put = putter(out, by, "today", "both", draws), main = rows.filter((r) => now(rooms[r.room].season)), info = [...new Set(rows.map((r) => r.room))].map((i) => rooms[i].same || {});
  put("1 QB typical error $0.50 lower", at(main, "QB"), dR, lower(0.5));
  put("2 QB average miss within $3", at(main, "QB"), mB, within(3)); put("2 everyone's average miss within $1", main, mB, within(1));
  ["RB", "WR", "TE"].forEach((p) => put(`3 ${p} no worse`, at(main, p), dR, noWorse));
  T.SKILL.forEach((p) => put(`4 ${p} no worse, 2023 to 2026`, at(rows, p), dR, noWorse));
  // A room that was not checked misses mark 5.
  const exact = (name, bad, n) => { out[name] = { v: !n ? "unclear" : bad ? "missed" : "met", bad, n, exact: true }; };
  exact("5 total money the same", info.filter((x) => !(x.money < 0.005)).length, info.length); exact("5 Bid to the same", info.filter((x) => x.bid !== 0).length, info.length);
  exact("5 one-QB leagues not moved by the two-QB step", (one || []).filter((x) => x !== 0).length, (one || []).length);
  return out;
}
// Does the corrected list earn its place? Both steps against the two-QB step alone. Its own answer, not part of the verdict.
export function listMarks(rows, rooms, by, draws = 2000) {
  const out = {}, put = putter(out, by, "qb", "both", draws), main = rows.filter((r) => now(rooms[r.room].season));
  put("A RB average miss smaller", at(main, "RB"), dM, lower(0)); put("B RB, WR and TE typical error lower", main.filter((r) => r.pos !== "QB"), dR, lower(0));
  T.SKILL.forEach((p) => put(`C ${p} no worse`, at(main, p), dR, noWorse));
  return out;
}
export const verdict = (m) => { const v = Object.values(m).map((x) => x.v); return v.includes("missed") ? "fail" : v.every((x) => x === "met") ? "pass" : "unclear"; };

const ci = (x, d = 2) => `${x.at.toFixed(d)} (${x.lo.toFixed(d)} to ${x.hi.toFixed(d)})`;
function show(title, rows, m, by) {
  console.log(`\n## ${title}: ${new Set(rows.map((r) => r.room)).size} rooms, ${new Set(rows.map(by)).size} drawn units, ${rows.length} sales -> ${verdict(m)}`); line("Mark", "Rooms", "Before", "After", "Change or miss (95%)", "Result");
  Object.entries(m).forEach(([k, x]) => (x.c ? line(k, x.n, f2(x.a), f2(x.b), ci(x.c), x.v + (x.v === "met" && / no worse/.test(k) && x.c.hi > 0 ? ", not proven" : "")) : line(k, x.n, "", "", x.exact ? `${x.bad} moved` : "no sales", x.v)));
}
function table(title, x, by) {
  if (!x.length) return; console.log(`\n## ${title}: ${new Set(x.map((r) => r.room)).size} rooms`); line("Pos", "Sales", "Paid", "Share paid", ...ARMS.map((m) => "Share " + m), ...ARMS.map((m) => "Miss " + m), ...ARMS.map((m) => "Error " + m), "Both less today (95%)", "Both less QB step (95%)");
  T.SKILL.forEach((p) => { const z = at(x, p); if (!z.length) return; const g = ARMS.map((m) => V1.shareGap(x, m, p, by)); line(p, z.length, f2(T.mean(z.map((r) => r.price * r.unit))), g[0].paid.toFixed(1), ...g.map((s) => s.model.toFixed(1)), ...ARMS.map((m) => f2(mean(z, m))), ...ARMS.map((m) => f2(V1.rmse(z, m))), ci(draw(z, by, add("today", "both"), dR)), ci(draw(z, by, add("qb", "both"), dR))); });
}
function report(out) {
  const { rooms, rows, one } = out, group = (r) => rooms[r.room].group, cut = (f, x = rows) => x.filter((r) => f(rooms[r.room])), ord = (i) => i.bench <= ORDINARY;
  const first = {}; Object.keys(rooms).forEach((i) => { const k = [now(rooms[i].season), ord(rooms[i]), rooms[i].group].join(); if (!(k in first)) first[k] = Number(i); }); const firsts = new Set(Object.values(first));
  [["Ordinary rooms", ord], ["Bigger benches", (i) => !ord(i)]].forEach(([n, f]) => {
    const x = cut(f); if (!x.length) return; const main = cut((i) => now(i.season), x);
    show(`${n}, linked groups drawn (decides)`, x, marks(x, rooms, group, one), group); show(`${n}, does the list correction earn its place`, main, listMarks(x, rooms, group), group);
    show(`${n}, rooms drawn singly`, x, marks(x, rooms, (r) => r.room, one), (r) => r.room); const y = x.filter((r) => firsts.has(r.room)); show(`${n}, one room per group`, y, marks(y, rooms, group, one), group); const z = cut((i) => !i.twin, x); show(`${n}, no settings twin among used rooms`, z, marks(z, rooms, group, one), group);
    table(`${n}, 2025 and 2026`, main, group); table(`${n}, 2023 and 2024`, cut((i) => !now(i.season), x), group); ["2023", "2024", "2025", "2026"].forEach((s) => table(`${n}, ${s}`, cut((i) => i.season === s, x), group)); ["superflex", "two"].forEach((k) => table(`${n}, ${k}, every season`, cut((i) => i.kind === k, x), group));
    console.log(`\n## ${n}, 2025 and 2026, by place on the one-QB list: miss / error`); line("Players", "Sales", "Paid", ...ARMS); [["QB", 1, 6], ["QB", 7, 20], ["QB", 21, 999], ["RB", 1, 12], ["RB", 13, 24], ["RB", 25, 999], ["WR", 1, 12], ["WR", 13, 36], ["WR", 37, 999], ["TE", 1, 6], ["TE", 7, 999]].forEach(([p, lo, hi]) => { const q = at(main, p).filter((r) => r.pr >= lo && r.pr <= hi); if (q.length) line(`${p} ${lo}-${hi}`, q.length, f2(T.mean(q.map((r) => r.price * r.unit))), ...ARMS.map((m) => f2(mean(q, m)) + " / " + f2(V1.rmse(q, m)))); });
  });
  const all = Object.values(rooms); console.log(`\nmoney: most $${Math.max(...all.map((r) => r.same.money)).toFixed(4)} | Bid to moved in ${all.filter((r) => r.same.bid).length} of ${all.length} rooms | one-QB rooms moved ${one.filter((x) => x).length} of ${one.length} | no match: ${out.lost.length} sales, $${out.lost.reduce((t, r) => t + r.price * r.unit, 0).toFixed(0)}`);
}
// How often each mark would be met by test rooms in the split's numbers, drawn by linked group from the seen rooms of the
// same bench size and season. effect: 1 keeps the seen rooms' change, 0
// takes it away. harm: dollars by which the new RB error is made to end up above today's, by stretching every new RB miss.
export function power(out, want, trials, { effect = 1, harm = null } = {}) {
  const next = rng(7), hit = {}, all = {}, by = {}; const rb = out.rows.filter((r) => r.pos === "RB" && now(out.rooms[r.room].season)), stretch = harm === null ? 1 : (V1.rmse(rb, "today") + harm) / V1.rmse(rb, "both");
  out.rows.forEach((r) => { const i = out.rooms[r.room], g = ((by[i.season] = by[i.season] || {})[i.group] = by[i.season][i.group] || {}), e = r.today + effect * (r.both - r.today); (g[r.room] = g[r.room] || []).push({ ...r, both: r.pos === "RB" ? r.price + (e - r.price) * stretch : e }); });
  for (let t = 0; t < trials; t += 1) {
    const x = [], Rm = {}; let n = 0, d = 0;
    Object.entries(want).forEach(([y, size]) => { const G = Object.values(by[y] || {}); let m = 0; while (G.length && m < size) { d += 1; for (const rs of Object.values(G[Math.floor(next() * G.length)])) { if (m >= size) break; Rm[n] = { ...out.rooms[rs[0].room], group: d }; rs.forEach((r) => x.push({ ...r, room: n })); n += 1; m += 1; } } });
    const k = marks(x, Rm, (r) => Rm[r.room].group, out.one, 300), v = verdict(k); all[v] = (all[v] || 0) + 1; Object.entries(k).forEach(([a, b]) => { hit[a] = hit[a] || {}; hit[a][b.v] = (hit[a][b.v] || 0) + 1; });
  }
  return { hit, all };
}
function main() {
  const mode = process.argv[2];
  if (mode === "split") {
    const raw = fs.readFileSync(arg("state"), "utf8"), all = JSON.parse(raw).auctions, old = read(arg("old")).auctions; if (Object.keys(old).some((id) => !(id in all))) throw new Error("the new file must hold every old auction");
    const s = splitNew(all, old), sets = {};
    ["test", "reserved", "half", "linked"].forEach((x) => { const mine = Object.keys(s).filter((id) => s[id].set === x), use = mine.filter((id) => s[id].in), part = (f) => { const u = use.filter((id) => f(all[id])); return { rooms: u.length, groups: new Set(u.map((id) => s[id].group)).size, season: count(u.map((id) => all[id].season)), kind: count(u.map((id) => T.kind(all[id]))) }; };
      sets[x] = { rooms: use.length, held: mine.length, groups: new Set(use.map((id) => s[id].group)).size, biggest: Math.max(0, ...Object.values(count(use.map((id) => s[id].group)))), half: use.filter((id) => half(all[id])).length, bonus: use.filter((id) => all[id].scoring.bonus_rec_te).length, ordinary: part((a) => benchOf(a) <= ORDINARY), deep: part((a) => benchOf(a) > ORDINARY), sha256: sha(mine.slice().sort().join("\n")) }; });
    fs.writeFileSync(arg("out"), JSON.stringify({ seed: SEED, state: sha(raw), sets, rooms: s }), { mode: 0o600, flag: "wx" }); console.log("state", sha(raw).slice(0, 12)); Object.entries(sets).forEach(([k, v]) => console.log(k, JSON.stringify(v)));
  } else if (mode === "score") {
    const set = arg("set"), dir = arg("data"), ctx = V1.context(dir), arms = armsFor(dir, ctx.lineup), out = { set, rooms: {}, rows: [], lost: [] };
    const seen = loadSeen(`${dir}/jeg2394/state.json`), rs = set === "old" ? seen : loadNew(arg("state"), arg("split"), set), same = T.groups([...seen, ...rs].map((r) => r.a)).map((g) => g.same), used = new Set(same.slice(0, seen.length));
    out.one = ["design", "test"].flatMap((x) => loadOneQb(`${dir}/jeg2397/state.json`, `${dir}/jeg2412/split.json`, x)).map((r) => oneQbMoved(r.a, ctx, arms));
    rs.forEach((r, i) => { const w = V1.walk(r.a, i, ctx, arms); out.rooms[i] = { ...V1.infoOf(r), kind: T.kind(r.a), id: r.id, twin: set !== "old" && used.has(same[seen.length + i]), same: unchanged(w) }; out.rows.push(...w.rows); out.lost.push(...w.lost); });
    fs.writeFileSync(arg("out"), JSON.stringify(out), { mode: 0o600, flag: set === "test" ? "wx" : "w" }); console.log(set, "rooms", rs.length, "sales", out.rows.length, "one-QB rooms", out.one.length);
  } else if (mode === "marks") { const o = read(arg("rows")), full = (i) => !o.rooms[i].half; if (arg("half") !== "1") { o.rows = o.rows.filter((r) => full(r.room)); Object.keys(o.rooms).forEach((i) => { if (!full(i)) delete o.rooms[i]; }); } report(o); }
  else if (mode === "power") {
    const o = read(arg("rows")), sets = read(arg("split")).sets.test, trials = Number(arg("trials") || 200), pct = (h, k) => Math.round((100 * ((h || {})[k] || 0)) / trials) + "%";
    [["ordinary", (b) => b <= ORDINARY], ["deep", (b) => b > ORDINARY]].forEach(([n, f]) => [[{ effect: 1 }, "as in the seen rooms"], [{ effect: 0.5 }, "half of it"], [{ effect: 0 }, "no change"], ...[0, 0.34, 0.7].map((d) => [{ harm: d }, `as seen, but RB error ends $${d} above today's`])].forEach(([e, title]) => {
      const p = power({ ...o, rows: o.rows.filter((r) => f(o.rooms[r.room].bench) && !o.rooms[r.room].half) }, sets[n].season, trials, e); console.log(`\n## ${n}, ${title}, rooms ${JSON.stringify(sets[n].season)}`); line("Mark", "met", "unclear", "missed"); Object.entries(p.hit).forEach(([k, v]) => line(k, pct(v, "met"), pct(v, "unclear"), pct(v, "missed"))); line("verdict", "pass " + pct(p.all, "pass"), "unclear " + pct(p.all, "unclear"), "fail " + pct(p.all, "fail")); }));
  } else throw new Error("first argument: split, score, marks or power");
}
if (process.argv[1] && fs.realpathSync(process.argv[1]) === fs.realpathSync(new URL(import.meta.url).pathname)) main();
