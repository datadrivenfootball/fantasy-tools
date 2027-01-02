// JEG-2412: does the board's Should sell rate running backs too low in one-QB leagues? Research only: changes no price.
//
//   node tools/draft_rb_prices.mjs measure --state S --split SPLIT --data PRIVATE --set design --out ROWS.json
//   node tools/draft_rb_prices.mjs report --rows ROWS.json
//   node tools/draft_rb_prices.mjs power --rows SCORED_DESIGN.json
//   node tools/draft_rb_prices.mjs score --set design|test (and the same four files as measure)   the plan's two arms
//   node tools/draft_rb_prices.mjs marks --rows SCORED.json
// PRIVATE is the private data folder (jeg2394v2/lists, jeg2288, jeg2412). Prints counts and averages only.
import fs from "node:fs";
import { createRequire } from "node:module";
import * as T from "./draft_two_qb_score.mjs";
import * as V from "./draft_two_qb_v2.mjs";
import { loadRooms } from "./draft_one_qb_split.mjs";

const require = createRequire(import.meta.url);
const PP = require("../app/shared-value/position-prices.js");
const E = require("../app/draft/draft-engine.js"), C = require("../app/draft/draft-core.js"), D = require("../app/draft/draft-data.js");
const arg = (n) => { const i = process.argv.indexOf("--" + n); return i < 0 ? null : process.argv[i + 1]; };
const read = (f) => JSON.parse(fs.readFileSync(f, "utf8")), repo = (f) => read(new URL("../" + f, import.meta.url));
const SKILL = T.SKILL;
const id = (name, pos) => D.normName(({ "Chigoziem Okonkwo": "Chig Okonkwo", "Hollywood Brown": "Marquise Brown", "Cameron Ward": "Cam Ward", "Kenny Gainwell": "Kenneth Gainwell" })[name] || name) + "|" + pos;

// A season's lists. fp: FantasyPros PPR by date. fpHalf: its half-PPR list (2026 only, as of September 10). espn: ESPN's
// own list (2025 and 2026 only: earlier ones were overwritten). curve: ESPN's dollars by rank. ffc: real drafts, last week of August.
export function seasonLists(dir, y) {
  const fp = y === "2026" ? read(`${dir}/jeg2412/fp_ppr_2026.json`) : read(`${dir}/jeg2394v2/lists/fp_ppr_by_date.json`), dates = Object.keys(fp).filter((d) => d.startsWith(y)), out = { fp, dates, fpHalf: null, espn: null, proj: {}, ffc: {} };
  if (y === "2026") {
    const b = read(`${dir}/jeg2288/bundle_2026.json`).players.filter((p) => SKILL.includes(p.pos)), half = {}, espn = {};
    b.forEach((p) => { const k = id(p.name, p.pos); if (p.ecr.HALF && p.ecr.HALF.rank != null) half[k] = p.ecr.HALF.rank; if (p.espn.PPR != null) espn[k] = p.espn.PPR; if (p.proj) out.proj[k] = { name: p.name, pos: p.pos, proj: p.proj }; });
    out.fpHalf = Object.keys(half).sort((p, q) => half[p] - half[q]); out.espn = espn; out.curve = Object.values(espn).filter((d) => d > 0);
  } else {
    const e = V.espnList(`${dir}/jeg2394v2/lists`, y); out.curve = e.curve; out.proj = V.projections(`${dir}/jeg2394v2/lists`, y); if (y === "2025") out.espn = e.dollars;
    ["ppr", "half-ppr"].forEach((s) => { out.ffc[s] = read(`${dir}/jeg2394v2/lists/ffc_${y}_${s}.json`).players.filter((p) => SKILL.includes(p.position)).map((p) => id(p.name, p.position)); });
  }
  return out;
}
const ranks = (keys) => Object.fromEntries(keys.map((k, i) => [k, i + 1]));
// The lists a room would have seen on its day, as {name: {key: published dollars}}.
export function roomLists(S, a) {
  const half = a.scoring.rec < 0.75, day = V.listFor(S.dates, a.start), list = S.fp[day].map(([n, p]) => id(n, p)), $ = (keys) => E.rankImpliedDollars(ranks([...new Set(keys)]), S.curve);
  const own = half && S.fpHalf ? S.fpHalf : list;
  return { day, half, rank: ranks([...new Set(own)]), fp: $(own), fpPpr: $(list), espn: S.espn, ffc: S.ffc.ppr ? $(S.ffc[half ? "half-ppr" : "ppr"]) : null };
}
export function bundleOf(S, L) {
  const by = {}; Object.entries(S.proj).forEach(([k, p]) => { by[k] = { key: k, name: p.name, pos: p.pos, proj: p.proj, vegas: null, ecr: {}, espn: {} }; });
  [L.rank, L.espn || {}, L.fpPpr].forEach((m) => Object.keys(m).forEach((k) => { if (!by[k]) { const [name, pos] = k.split("|"); by[k] = { key: k, name, pos, proj: null, vegas: null, ecr: {}, espn: {} }; } }));
  Object.entries(L.rank).forEach(([k, r]) => { by[k].ecr = { PPR: { rank: r }, HALF: { rank: r }, STD: { rank: r } }; });
  Object.entries(L.espn || {}).forEach(([k, d]) => { by[k].espn = { PPR: d, STD: d }; });
  return { players: Object.values(by) };
}
// The board's model with other published lists in the two places Should sell reads.
export function withLists(base, market, site) {
  const m = E.roomPrices(market, base.league), s = site ? E.roomPrices(site, base.league) : { dollars: {}, published: m.published && {} };
  return { ...base, prices: { ...base.prices, market: m.dollars, platform: s.dollars, published: { market: m.published, platform: s.published } } };
}
export const sell = (s, M, d, k) => Math.max(1, E.opponentModel({ ...C.engineState(s, M, d), me: null }, k, {}).clearing ?? 1);

// One auction -> a row per sale, with each arm's Should sell just before it. arms(room's lists, base model, state) -> {name: model}
export function walk(a, room, ctx, arms) {
  const S = ctx.season(a.season), L = roomLists(S, a), bundle = bundleOf(S, L), s = C.normalizeState(C.newState(T.leagueOf(a))), base = C.buildModel(bundle, s.league, s.overrides, ctx.lineup), M = arms(L, base, s, S), names = Object.keys(M);
  const keyOf = T.players(bundle, ctx.ids).keyOf, seats = [...new Set(a.sales.map((x) => x[2]))].sort((x, y) => x - y), unit = 199 / (a.budget - 1), rows = [], lost = [];
  const posRank = {}, seen = {}; Object.keys(L.rank).sort((p, q) => L.rank[p] - L.rank[q]).forEach((k) => { const p = k.split("|")[1]; seen[p] = (seen[p] || 0) + 1; posRank[k] = seen[p]; });
  a.sales.forEach(([, pid, seat, price], i) => {
    const who = keyOf(pid), skill = SKILL.includes(who.pos);
    if (who.key && skill) { const d = C.derive(s, base), row = { room, key: who.key, pos: who.pos, price, unit, pr: posRank[who.key] ?? 999 }; names.forEach((m) => { row[m] = sell(s, M[m], d, who.key); }); rows.push(row); }
    else if (!who.key && (skill || !who.pos)) lost.push({ room, pos: who.pos || "?", price, unit });
    s.picks.push([who.key || "lost:" + i, seats.indexOf(seat), price]);
    if (!who.key) { base.pos["lost:" + i] = who.pos || "WR"; }
  });
  return { rows, lost, base, state: s, models: M, lists: L };
}
export const spots = (a) => a.positions.filter((p) => p !== "BN" && p !== "IR");
export const infoOf = (r) => ({ season: r.a.season, teams: r.a.teams, budget: r.a.budget, half: r.a.scoring.rec < 0.75, bench: r.a.rounds - spots(r.a).length, flex: spots(r.a).filter((p) => /FLEX/.test(p)).length, wr: spots(r.a).filter((p) => p === "WR").length, te: Number(r.a.scoring.bonus_rec_te) || 0, group: r.group });
export function context(dir) {
  const cache = {}; return { lineup: repo("config/lineup_parameters.json"), ids: repo("data/inputs/sleeper_identity_base.json").by_sleeper_id, season: (y) => (cache[y] = cache[y] || seasonLists(dir, y)) };
}
// Stage 2's arms. live: the board's own two lists (2025, 2026). fp, espn: either list in both places. ffc2: FantasyPros with real drafts as the second list.
const stage2 = (L, base) => { const out = { fp: withLists(base, L.fp, null) };
  if (L.espn) { out.live = base; out.espn = withLists(base, L.espn, null); } if (L.ffc) out.ffc2 = withLists(base, L.fp, L.ffc); return out; };

export const f2 = (x) => (Number.isFinite(x) ? x.toFixed(2) : "-"), line = (...c) => console.log("| " + c.join(" | ") + " |");
function rng(seed) { let t = seed; return () => { t = (t + 0x6d2b79f5) | 0; let z = Math.imul(t ^ (t >>> 15), 1 | t); z = (z + Math.imul(z ^ (z >>> 7), 61 | z)) ^ z; return ((z ^ (z >>> 14)) >>> 0) / 4294967296; }; }
// A statistic of per-group sums with a 95% interval from drawing whole groups.
export function draw(rows, by, add, stat, draws = 2000) {
  const g = {}; rows.forEach((r) => { const k = by(r), o = (g[k] = g[k] || {}); Object.entries(add(r)).forEach(([n, v]) => { o[n] = (o[n] || 0) + v; }); });
  const G = Object.values(g), sum = (xs) => xs.reduce((t, o) => { Object.entries(o).forEach(([n, v]) => { t[n] = (t[n] || 0) + v; }); return t; }, {}), next = rng(2412), v = [];
  for (let d = 0; d < draws; d += 1) v.push(stat(sum(G.map(() => G[Math.floor(next() * G.length)]))));
  v.sort((p, q) => p - q); return { at: stat(sum(G)), lo: v[Math.floor(draws * 0.025)], hi: v[Math.ceil(draws * 0.975) - 1], groups: G.length };
}
const ci = (x, d = 2) => `${x.at.toFixed(d)} (${x.lo.toFixed(d)} to ${x.hi.toFixed(d)})`;
// Share of the money above $1 that an arm gives each position, less the share rooms paid, in points.
export function shareGap(rows, arm, pos, by) {
  const add = (r) => ({ a: (r[arm] - 1) * r.unit, b: (r.price - 1) * r.unit, ap: r.pos === pos ? (r[arm] - 1) * r.unit : 0, bp: r.pos === pos ? (r.price - 1) * r.unit : 0 });
  return { gap: draw(rows, by, add, (s) => 100 * (s.ap / s.a - s.bp / s.b)), model: draw(rows, by, add, (s) => (100 * s.ap) / s.a, 1).at, paid: draw(rows, by, add, (s) => (100 * s.bp) / s.b, 1).at };
}
export const miss = (rows, arm, by) => draw(rows, by, (r) => ({ n: 1, m: (r[arm] - r.price) * r.unit }), (s) => s.m / s.n);
export const rmse = (rows, arm) => Math.sqrt(rows.reduce((t, r) => t + ((r[arm] - r.price) * r.unit) ** 2, 0) / rows.length);

function report(out) {
  const { rooms } = out, rows = out.rows, group = (r) => rooms[r.room].group, cut = (f) => rows.filter((r) => f(rooms[r.room]));
  const block = (title, x, arms) => { const n = new Set(x.map((r) => r.room)).size; if (!n) return; console.log(`\n## ${title}: ${n} rooms, ${new Set(x.map(group)).size} groups, ${x.length} sales`);
    line("Arm", "Pos", "Paid share", "Arm share", "Gap, points (95%)", "Average miss (95%)", "RMSE");
    arms.forEach((m) => { const y = x.filter((r) => m in r); if (y.length) SKILL.forEach((p) => { const s = shareGap(y, m, p, group), z = y.filter((r) => r.pos === p); line(m, p, s.paid.toFixed(1), s.model.toFixed(1), ci(s.gap, 1), ci(miss(z, m, group)), f2(rmse(z, m))); }); }); };
  const both = (i) => i.season >= "2025", L = ["live"];
  block("Both lists, 2025 and 2026", cut(both), ["live", "fp", "espn"]); ["2025", "2026"].forEach((y) => block(y, cut((i) => i.season === y), ["live", "fp", "espn", "ffc2"]));
  ["2023", "2024"].forEach((y) => block(y + " (FantasyPros alone, and with real drafts as the second list)", cut((i) => i.season === y), ["fp", "ffc2"]));
  block("Full PPR, both lists", cut((i) => both(i) && !i.half), L); block("Half PPR, both lists", cut((i) => both(i) && i.half), L); block("Half PPR 2026", cut((i) => i.season === "2026" && i.half), ["live", "fp"]);
  block("Bench 5 or fewer", cut((i) => both(i) && i.bench <= 5), L); block("Bench 6 to 9", cut((i) => both(i) && i.bench > 5 && i.bench <= 9), L); block("Bench over 9", cut((i) => both(i) && i.bench > 9), L);
  block("One flex", cut((i) => both(i) && i.flex === 1), L); block("Two or more flex", cut((i) => both(i) && i.flex > 1), L);
  const x = cut(both); console.log("\n## By price level, live, 2025 and 2026 (grouped by what Should sell said, so a miss is not built in)"); line("Pos", "Should sell", "Sales", "Paid", "Live", "Average miss (95%)", "RMSE");
  SKILL.forEach((p) => [[30, 999], [15, 30], [5, 15], [1.01, 5], [0, 1.01]].forEach(([lo, hi]) => { const y = x.filter((r) => r.pos === p && r.live * r.unit >= lo && r.live * r.unit < hi); if (y.length > 5) line(p, hi === 1.01 ? "$1" : `$${lo}-${hi}`, y.length, f2(T.mean(y.map((r) => r.price * r.unit))), f2(T.mean(y.map((r) => r.live * r.unit))), ci(miss(y, "live", group)), f2(rmse(y, "live"))); }));
  console.log("\nno match:", out.lost.length, "sales, $" + out.lost.reduce((t, r) => t + r.price * r.unit, 0).toFixed(0), "dearest", f2(Math.max(0, ...out.lost.map((r) => r.price * r.unit))));
}
// ---- stage 4: the one version the plan names, against today's. Plan: 2027-01-01-jeg-2412-rb-prices-plan.md.
// 2025 and 2026 decide: the board's own two lists. 2023 and 2024 have no ESPN list, so real drafts stand in for it.
export const ARMS = ["today", "ladder"];
export function planArms(L, base) {
  const site = L.espn || L.ffc, pos = {}; [L.rank, site].forEach((m) => Object.keys(m).forEach((k) => { pos[k] = k.split("|")[1]; }));
  return { today: L.espn ? base : withLists(base, L.fp, site), ladder: withLists(base, PP.pricesByPosition(L.rank, site, pos), site) };
}
// Money above $1 on each side at the start, and players whose Bid to differs, before the first sale and halfway.
function unchanged(w, a) {
  const money = ARMS.map((m) => ["market", "platform"].reduce((t, x) => t + Object.values(w.models[m].prices[x]).reduce((u, v) => u + v - 1, 0), 0)), picks = w.state.picks;
  const bid = [0, Math.floor(picks.length / 2)].map((n) => { const s = { ...w.state, picks: picks.slice(0, n) }, [x, y] = ARMS.map((m) => C.board(s, { ...w.models[m], pos: w.base.pos }).rows); return Object.keys(x).filter((k) => x[k].buyLimit !== y[k].buyLimit).length; });
  return { money: Math.abs(money[0] - money[1]), total: money[0], bid: bid[0] + bid[1] };
}
const add2 = (r) => ({ n: 1, a: ((r.today - r.price) * r.unit) ** 2, b: ((r.ladder - r.price) * r.unit) ** 2, ma: (r.today - r.price) * r.unit, mb: (r.ladder - r.price) * r.unit });
const dR = (s) => Math.sqrt(s.b / s.n) - Math.sqrt(s.a / s.n), dM = (s) => Math.abs(s.mb / s.n) - Math.abs(s.ma / s.n);
export const MIN_GAIN = 0.15, MIN_MISS = 0.5, MARGIN = 0.1;
// rows: 2025 and 2026. wide: every season, for the one mark that needs more rooms.
export function marks(rows, rooms, by, wide = rows, draws = 2000) {
  const out = {}, at = (p, x) => x.filter((r) => r.pos === p), ordinary = rows.filter((r) => rooms[r.room].bench <= 9);
  const rb = at("RB", rows), all = at("RB", wide), e = draw(all, by, add2, dR, draws), e2 = draw(rb, by, add2, dR, draws), m = draw(rb, by, add2, dM, draws), t = miss(rb, "today", by), n = miss(rb, "ladder", by);
  const both = (x) => ({ today: rmse(x, "today"), ladder: rmse(x, "ladder") });
  out["1 RB typical error $0.15 lower, every season given"] = { ...both(all), c: e, v: e.at <= -MIN_GAIN && e.hi < 0 ? "met" : e.lo > -MIN_GAIN ? "missed" : "unclear" };
  out["1 RB typical error lower, 2025 and 2026"] = { ...both(rb), c: e2, v: e2.at < 0 ? "met" : e2.lo > 0 ? "missed" : "unclear" };
  out["2 RB average miss $0.50 smaller"] = { today: t.at, ladder: n.at, c: m, v: m.at <= -MIN_MISS && m.hi < 0 ? "met" : m.lo > -MIN_MISS ? "missed" : "unclear" };
  // No worse: within $0.10 and not clearly above zero. `strict` is the two-QB plan's rule, with no margin.
  const noWorse = (x) => { const c = draw(x, by, add2, dR, draws); return { ...both(x), c, v: c.lo > 0 ? "missed" : c.at <= MARGIN ? "met" : "unclear", strict: c.at <= 0 ? "met" : c.lo > 0 ? "missed" : "unclear" }; };
  ["QB", "WR", "TE"].forEach((p) => { out[`3 ${p} no worse`] = noWorse(at(p, rows)); });
  SKILL.forEach((p) => { out[`4 ${p} no worse, bench of 9 or fewer`] = noWorse(at(p, ordinary)); });
  return out;
}
function showMarks(title, rows, rooms, by, wide) {
  const n = new Set(rows.map((r) => r.room)).size; if (!n) return; console.log(`\n## ${title}: ${n} rooms, ${new Set(rows.map(by)).size} drawn units, ${rows.length} sales`); line("Mark", "Today", "New", "Change (95%)", "Result", "No margin");
  Object.entries(marks(rows, rooms, by, wide)).forEach(([k, x]) => line(k, f2(x.today), f2(x.ladder), ci(x.c), x.v, x.strict || ""));
}
function marksReport(out) {
  const { rooms } = out, group = (r) => rooms[r.room].group, cut = (f) => out.rows.filter((r) => f(rooms[r.room])), now = (i) => i.season >= "2025", main = cut(now), first = {}; Object.keys(rooms).forEach((i) => { const k = now(rooms[i]) + rooms[i].group; if (!(k in first)) first[k] = Number(i); }); const firsts = new Set(Object.values(first));
  showMarks("2025 and 2026, linked groups drawn (decides)", main, rooms, group, out.rows); showMarks("Rooms drawn", main, rooms, (r) => r.room, out.rows); showMarks("One room per linked group", main.filter((r) => firsts.has(r.room)), rooms, group, out.rows.filter((r) => firsts.has(r.room)));
  if (Object.values(rooms).some((r) => "twin" in r)) showMarks("Without rooms whose settings match a design room", cut((i) => now(i) && !i.twin), rooms, group, cut((i) => !i.twin));
  ["2025", "2026"].forEach((y) => showMarks(y, cut((i) => i.season === y), rooms, group)); showMarks("Full PPR", cut((i) => now(i) && !i.half), rooms, group); showMarks("Half PPR", cut((i) => now(i) && i.half), rooms, group);
  showMarks("2023 and 2024, real drafts standing in for ESPN's list", cut((i) => !now(i)), rooms, group);
  const all = Object.values(rooms); console.log("\n5. money differs by more than $1 in", all.filter((r) => r.same.money > 1).length, "of", all.length, "rooms, most $" + f2(Math.max(...all.map((r) => r.same.money))), "| 6. Bid to moved in", all.filter((r) => r.same.bid).length, "rooms");
  console.log("\n## Share of money above $1, and average miss"); line("Pos", "Paid", "Today", "New", "Gap today", "Gap new", "Miss today", "Miss new");
  SKILL.forEach((p) => { const a = shareGap(main, "today", p, group), b = shareGap(main, "ladder", p, group), x = main.filter((r) => r.pos === p); line(p, a.paid.toFixed(1), a.model.toFixed(1), b.model.toFixed(1), ci(a.gap, 1), ci(b.gap, 1), ci(miss(x, "today", group)), ci(miss(x, "ladder", group))); });
  console.log("\n## RBs by place on the consensus list"); line("RB", "Sales", "Paid", "Today: miss / RMSE", "New: miss / RMSE");
  [[1, 12], [13, 24], [25, 36], [37, 999]].forEach(([lo, hi]) => { const x = main.filter((r) => r.pos === "RB" && r.pr >= lo && r.pr <= hi); if (x.length) line(`${lo}-${hi}`, x.length, f2(T.mean(x.map((r) => r.price * r.unit))), ...ARMS.map((m) => f2(miss(x, m, group).at) + " / " + f2(rmse(x, m)))); });
  console.log("no match:", out.lost.length, "sales, $" + out.lost.reduce((t, r) => t + r.price * r.unit, 0).toFixed(0));
}
// How often each mark would be met by a new test set of this size, drawn by linked group from the design rooms.
function power(out, size = 77, trials = 300) {
  const { rooms } = out, by = {}, next = rng(7), hit = {}; let all = 0;
  out.rows.forEach((r) => { const g = (by[rooms[r.room].group] = by[rooms[r.room].group] || {}); (g[r.room] = g[r.room] || []).push(r); }); const G = Object.values(by);
  for (let t = 0; t < trials; t += 1) {
    const x = [], R = {}; let n = 0, d = 0;
    while (n < size) { const g = G[Math.floor(next() * G.length)]; d += 1; Object.entries(g).forEach(([i, rs]) => { R[n] = { ...rooms[i], group: d }; rs.forEach((r) => x.push({ ...r, room: n })); n += 1; }); }
    const m = marks(x.filter((r) => R[r.room].season >= "2025"), R, (r) => R[r.room].group, x, 300); let ok = true;
    Object.entries(m).forEach(([k, v]) => { hit[k] = (hit[k] || 0) + (v.v === "met"); ok = ok && v.v === "met"; }); all += ok;
  }
  Object.entries(hit).forEach(([k, v]) => line(k, Math.round((100 * v) / trials) + "%")); line("every mark", Math.round((100 * all) / trials) + "%");
}
function main() {
  const mode = process.argv[2];
  if (mode === "measure") {
    const set = arg("set"); if (set !== "design") throw new Error("stage 2 reads the design set only");
    const ctx = context(arg("data")), out = { rooms: {}, rows: [], lost: [] };
    loadRooms(arg("state"), arg("split"), set).forEach((r, i) => { const w = walk(r.a, i, ctx, stage2); out.rooms[i] = infoOf(r); out.rows.push(...w.rows); out.lost.push(...w.lost); });
    fs.writeFileSync(arg("out"), JSON.stringify(out), { mode: 0o600 }); console.log("rooms", Object.keys(out.rooms).length, "sales", out.rows.length);
  } else if (mode === "score") {
    const set = arg("set"), ctx = context(arg("data")), out = { set, rooms: {}, rows: [], lost: [] }, rs = loadRooms(arg("state"), arg("split"), set), design = loadRooms(arg("state"), arg("split"), "design");
    const same = T.groups([...design, ...rs].map((r) => r.a)).map((g) => g.same), old = new Set(same.slice(0, design.length));
    rs.forEach((r, i) => { const w = walk(r.a, i, ctx, planArms); out.rooms[i] = { ...infoOf(r), twin: old.has(same[design.length + i]), same: unchanged(w, r.a) }; out.rows.push(...w.rows); out.lost.push(...w.lost); });
    fs.writeFileSync(arg("out"), JSON.stringify(out), { mode: 0o600, flag: set === "test" ? "wx" : "w" }); console.log(set, "rooms", rs.length, "sales", out.rows.length);
  } else if (mode === "report") report(read(arg("rows"))); else if (mode === "marks") marksReport(read(arg("rows"))); else if (mode === "power") power(read(arg("rows")));
  else throw new Error("first argument: measure, report, score, marks or power");
}
if (process.argv[1] && fs.realpathSync(process.argv[1]) === fs.realpathSync(new URL(import.meta.url).pathname)) main();
