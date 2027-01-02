// JEG-2394, version 4: version 3's two steps, with the two-QB step reading DDF Value (the trade charts) and not the value
// build's projections-only fallback. Research only: changes no price and nothing loads it.
// Plan and marks: docs/draft-tool/learnings/2027-01-01-jeg-2394-two-qb-v4-plan.md.
//
//   node tools/draft_two_qb_v4.mjs charts --out CHARTS                              the week 5 charts, from this repo's own history
//   node tools/draft_two_qb_v4.mjs need --state S --old OLD --seen SEEN --v3split V3 --out IDS      auctions whose people are needed
//   node tools/draft_two_qb_v4.mjs people --ids IDS --out PEOPLE                    asks Sleeper who drafted in each; no price
//   node tools/draft_two_qb_v4.mjs split --state S --old OLD --seen SEEN --v3split V3 --people PEOPLE --out SPLIT    reads no player's price
//   node tools/draft_two_qb_v4.mjs score --set old|test --state S --split SPLIT --v3split V3 --charts CHARTS --data PRIVATE --out ROWS [--part 0 --of 2]
//   node tools/draft_two_qb_v4.mjs marks --rows ROWS[,ROWS]
//   node tools/draft_two_qb_v4.mjs power --rows ROWS[,ROWS] --want '{"2023":9,...}'
//   node tools/draft_two_qb_v4.mjs why --state V3STATE --v3split V3 --charts CHARTS --data PRIVATE --out ROWS [--part 0 --of 2]   seen rooms only
// Every file is private and stays out of the repo. Prints counts and averages only.
import fs from "node:fs";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import * as T from "./draft_two_qb_score.mjs";
import * as V1 from "./draft_rb_prices.mjs";
import * as V2 from "./draft_two_qb_v2.mjs";
import * as V3 from "./draft_two_qb_v3.mjs";
import { rng } from "./draft_rb_prices_v2.mjs";
import { loadRooms as loadOneQb } from "./draft_one_qb_split.mjs";

const require = createRequire(import.meta.url), C = require("../app/draft/draft-core.js"), E = require("../app/draft/draft-engine.js"), D = require("../app/draft/draft-data.js");
const R = require("../app/shared-value/lineup-restate.js"), DV = require("../app/shared-value/ddf-value-places.js"), VM = require("../app/trade-value-chart/assets/value-model.js");
const arg = (n) => { const i = process.argv.indexOf("--" + n); return i < 0 ? null : process.argv[i + 1]; };
const read = (f) => JSON.parse(fs.readFileSync(f, "utf8")), sha = (x) => createHash("sha256").update(x).digest("hex");
const save = (f, o, fresh) => fs.writeFileSync(f, JSON.stringify(o), { mode: 0o600, flag: fresh ? "wx" : "w" });
const count = (xs) => xs.reduce((o, x) => { o[x] = (o[x] || 0) + 1; return o; }, {}), { f2, line, draw } = V1, { ORDINARY } = V3;
export const ARMS = ["today", "v3", "v4"], SEED = 23944, STOCK = 9;
const now = (season) => season >= "2025"; // the seasons with both of the board's own lists
const benchOf = (a) => a.rounds - V1.spots(a).length, half = (a) => a.scoring.rec < 0.75;

// ---- DDF Value's inputs: the first week this repo saved with every chart's two-QB list (week 5 of 2026, saved October 10).
export const CHARTS_AT = "b2721634", CHARTS = ["cbs", "fantasycalc", "fantasypros", "usatoday"], PROJECTIONS = ["espn", "cbsros", "razzball"];
export function readCharts(data, people) {
  const pos = {}; people.forEach((p) => { if (T.SKILL.includes(p.pos)) pos[D.normName(p.name)] = p.pos; });
  const keep = (m) => Object.fromEntries(Object.entries(m || {}).map(([n, v]) => [D.normName(n), v]).filter(([k, v]) => pos[k] && Number.isFinite(v)));
  const combo = (s) => { const c = data.sources[s].combos; return c[Object.keys(c).find((k) => k.startsWith("full_12"))]; };
  return { pos, charts: Object.fromEntries(CHARTS.map((s) => [s, { one: keep(combo(s).native), twoQb: keep(combo(s).native_superflex) }])), projections: Object.fromEntries(PROJECTIONS.map((s) => [s, keep(combo(s).native)])) };
}
// {slots} -> DDF Value by place in this league with those starting spots. Kept, because many rooms share a setting.
export function valuesFor(charts, lineup) {
  const kept = {};
  return (league) => (slots) => {
    const lg = { ...league, slots }, setting = E.pipelineSetting(lg), narrow = E.hasNarrowFlex(E.leagueShape(lg).slots), key = JSON.stringify([setting, narrow && slots]);
    if (kept[key]) return kept[key];
    let seats;
    if (narrow) { // RB/WR or WR/TE spots: the board's own seat counts, on the same projections
      const sum = {}, n = {}; Object.values(charts.projections).forEach((m) => Object.entries(m).forEach(([k, v]) => { sum[k] = (sum[k] || 0) + v; n[k] = (n[k] || 0) + 1; }));
      const ppg = Object.fromEntries(Object.keys(sum).map((k) => [k, sum[k] / n[k]])), players = Object.fromEntries(Object.keys(sum).map((k) => [k, { pos: charts.pos[k] }]));
      seats = E._valueBuild(ppg, players, lg, lineup).pipeline.allocationMix;
    }
    return (kept[key] = DV.valuesByPlace({ ...charts, setting, lineup, seats }));
  };
}

// ---- the arms. Version 3's lists, then version 4's: the same, with DDF Value in the two-QB step.
export function lists(L, lg, proj, lineup, values) {
  const X = V3.lists(L, lg, proj, lineup), pos = {}, points = {}, leaguePoints = {}; [L.rank, L.espn || L.ffc].forEach((m) => Object.keys(m).forEach((k) => { pos[k] = k.split("|")[1]; }));
  Object.entries(proj).forEach(([k, p]) => { pos[k] = p.pos; points[k] = E.fantasyPoints(p.proj, lg.scoring) / 17; leaguePoints[k] = points[k] + E.tePremiumPoints(p.proj, lg.scoring, p.pos) / 17; });
  const step = (list, rank) => R.restateForQbs({ list, rank, floor: 1, pos, points, leaguePoints, from: V2.FROM, league: lg, valuesByPlace: values(lg) }).prices;
  return { today: X.today, fixed: X.fixed, v3: X.both, v4: [step(X.fixed[0], L.rank), step(X.fixed[1], L.siteRank)] };
}
const armsFor = (dir, lineup, values) => (L, base, s, S) => {
  const key = L.half ? "half" : "full", cache = (S.siteRanks = S.siteRanks || {}); L.siteRank = cache[key] = cache[key] || V3.siteRank(dir, S.dates[0].slice(0, 4), S, L.half);
  const X = lists(L, base.league, S.proj, lineup, values), out = {}; L.out = X; ARMS.forEach((m) => { out[m] = V1.withLists(base, ...X[m]); }); return out;
};
// What must not move: each list's money above $1 and the room's own, and every Bid to, at the start and halfway.
const above = (m, f) => Object.values(m).reduce((t, v) => t + Math.max(0, v - f), 0);
export function unchanged(w) {
  const X = w.lists.out, picks = w.state.picks, M = w.models, money = Math.max(...[0, 1].map((i) => Math.abs(above(X.v4[i], 1) - above(X.today[i], 1))), ...["market", "platform"].map((k) => Math.abs(above(M.v4.prices[k], 1) - above(M.today.prices[k], 1))));
  const bid = [0, Math.floor(picks.length / 2)].reduce((t, n) => { const s = { ...w.state, picks: picks.slice(0, n) }, [x, y] = ["today", "v4"].map((k) => C.board(s, { ...M[k], pos: w.base.pos }).rows); return t + Object.keys(x).filter((k) => x[k].buyLimit !== y[k].buyLimit).length; }, 0);
  return { money, bid };
}
// A one-QB league before its first sale: how many prices the two-QB step moves, after the corrected list.
function oneQbMoved(a, ctx, arms) {
  const S = ctx.season(a.season), L = V1.roomLists(S, a), s = C.normalizeState(C.newState(T.leagueOf(a))), base = C.buildModel(V1.bundleOf(S, L), s.league, s.overrides, ctx.lineup); arms(L, base, s, S); const { fixed: x, v4: y } = L.out;
  return [0, 1].reduce((t, i) => t + [...new Set([...Object.keys(x[i]), ...Object.keys(y[i])])].filter((k) => x[i][k] !== y[i][k]).length, 0);
}

// ---- which auctions. Linked: they share a person, or the same unusual scoring (in fewer than 9 auctions).
const scoring = (a) => JSON.stringify(Object.entries(a.scoring || {}).filter(([, v]) => v).map(([k, v]) => [k, +v.toFixed(3)]).sort());
// Every two-QB auction already priced: versions 1 and 2 (version 2 also looked at June, July and other budgets), and version 3's test.
export function seenIds(seenAuctions, v3split) {
  const wide = new Set(V2.pick(Object.values(seenAuctions)).map((r) => r.a));
  return [...Object.keys(seenAuctions).filter((id) => { const a = seenAuctions[id]; return a.fits && a.qb === 2 && (!V3.reasonOut(a) || wide.has(a)); }), ...Object.keys(v3split.rooms).filter((id) => v3split.rooms[id].set === "test")];
}
// New: not in the last file. Version 3's unopened reserve may be used too. Full PPR only.
export function candidates(all, old, v3split) {
  return Object.keys(all).filter((id) => all[id].fits && all[id].qb === 2 && !V3.reasonOut(all[id]) && !half(all[id]) && (!(id in old) || (v3split.rooms[id] || {}).set === "reserved"));
}
// -> {id: {set: "test" | "linked" | "unknown", group}}. Linked rooms share a person or a scoring with a priced one and stay
// shut; so do rooms whose people couldn't be read. Groups come from every room, shut and priced ones too, before any is left
// out: two test rooms joined only through a shut room are one group.
export function splitNew(all, old, seen, v3split, people) {
  const ids = candidates(all, old, v3split), held = count(Object.keys(all).filter((id) => all[id].fits && all[id].qb === 2).map((id) => scoring(all[id])));
  const keys = (id) => { const s = scoring(all[id]); return [...(people[id] || []), ...(held[s] < STOCK ? [s] : [])]; }, used = new Set(seen.flatMap(keys)), out = {}, up = {}, first = {};
  const root = (i) => { while (up[i] !== i) i = up[i] = up[up[i]]; return i; };
  ids.forEach((id) => { if (!(people[id] || []).length) out[id] = { set: "unknown", group: id }; else out[id] = { set: keys(id).some((k) => used.has(k)) ? "linked" : "test", group: id }; });
  [...new Set([...ids, ...seen])].forEach((id) => { up[id] = id; });
  Object.keys(up).forEach((id) => keys(id).forEach((k) => { if (k in first) up[root(id)] = root(first[k]); else first[k] = id; }));
  Object.keys(out).forEach((id) => { if (out[id].set === "test") out[id].group = root(id); });
  return out;
}
export function loadNew(stateFile, splitFile, set) {
  if (set !== "test") throw new Error("only the test set may be opened");
  const raw = fs.readFileSync(stateFile, "utf8"), s = read(splitFile); if (s.state !== sha(raw)) throw new Error("the split was made from another file");
  const all = JSON.parse(raw).auctions; return Object.keys(s.rooms).filter((id) => s.rooms[id].set === set).map((id) => ({ id, a: all[id], group: s.rooms[id].group }));
}

// ---- marks. Dollars are in a $200 budget.
const add = (a, b) => (r) => ({ n: 1, a: ((r[a] - r.price) * r.unit) ** 2, b: ((r[b] - r.price) * r.unit) ** 2, ma: (r[a] - r.price) * r.unit, mb: (r[b] - r.price) * r.unit });
const dR = (s) => Math.sqrt(s.b / s.n) - Math.sqrt(s.a / s.n), mB = (s) => s.mb / s.n, halfMiss = (s) => Math.abs(s.mb / s.n) - Math.abs(s.ma / s.n) / 2;
export const MIN_GROUPS = 5;
const lower = (least) => (c) => (c.at <= -least && c.hi < 0 ? "met" : c.lo > -least ? "missed" : "unclear");
const noWorse = (c) => (c.at <= 0 ? "met" : c.lo > 0 ? "missed" : "unclear"); // the rule of versions 1 to 3: no margin
const within = (d) => (c) => (Math.abs(c.at) <= d ? "met" : c.lo > d || c.hi < -d ? "missed" : "unclear");
const mean = (x, m) => T.mean(x.map((r) => (r[m] - r.price) * r.unit)), at = (x, p, lo = 0, hi = 1e9) => x.filter((r) => r.pos === p && r.pr >= lo && r.pr <= hi);
// A mark with no sales, or too few linked groups for an interval, is unclear and never skipped.
function putter(out, by, a, b, draws) {
  return (name, x, f, v) => { const groups = new Set(x.map(by)).size, rooms = new Set(x.map((r) => r.room)).size; if (!x.length) { out[name] = { v: "unclear", n: 0 }; return; }
    const c = draw(x, by, add(a, b), f, draws), err = f === dR; out[name] = { c, v: groups < MIN_GROUPS ? "unclear" : v(c), n: rooms, a: err ? V1.rmse(x, a) : mean(x, a), b: err ? V1.rmse(x, b) : mean(x, b) }; };
}
export function marks(rows, rooms, by, one, draws = 2000) {
  const out = {}, put = putter(out, by, "today", "v4", draws), main = rows.filter((r) => now(rooms[r.room].season)), info = [...new Set(rows.map((r) => r.room))].map((i) => rooms[i].same || {});
  put("1 QB typical error $0.50 lower", at(main, "QB"), dR, lower(0.5));
  put("2 QB average miss within $3", at(main, "QB"), mB, within(3)); put("2 everyone's average miss within $1", main, mB, within(1));
  put("3 QBs 1 to 6, typical error $0.50 lower", at(main, "QB", 1, 6), dR, lower(0.5)); put("3 QBs 1 to 6, average miss at least halved", at(main, "QB", 1, 6), halfMiss, lower(0));
  put("3 QBs 7 to 20, typical error $0.50 lower", at(main, "QB", 7, 20), dR, lower(0.5)); put("3 QBs 7 to 20, average miss within $3", at(main, "QB", 7, 20), mB, within(3));
  ["RB", "WR", "TE"].forEach((p) => put(`4 ${p} no worse`, at(main, p), dR, noWorse));
  T.SKILL.forEach((p) => put(`5 ${p} no worse, 2023 to 2026`, at(rows, p), dR, noWorse));
  const exact = (name, bad, n) => { out[name] = { v: !n ? "unclear" : bad ? "missed" : "met", bad, n, exact: true }; }; // a room that was not checked misses
  exact("6 total money the same", info.filter((x) => !(x.money < 0.005)).length, info.length); exact("6 Bid to the same", info.filter((x) => x.bid !== 0).length, info.length);
  exact("6 one-QB leagues not moved by the two-QB step", (one || []).filter((x) => x !== 0).length, (one || []).length);
  return out;
}
// Is it better than version 3? Its own answer, not part of the verdict.
export function versusV3(rows, rooms, by, draws = 2000) {
  const out = {}, put = putter(out, by, "v3", "v4", draws), main = rows.filter((r) => now(rooms[r.room].season));
  put("A QB typical error lower", at(main, "QB"), dR, lower(0)); put("B QBs 7 to 20, typical error lower", at(main, "QB", 7, 20), dR, lower(0)); put("C QBs 1 to 6 no worse", at(main, "QB", 1, 6), dR, noWorse);
  ["RB", "WR", "TE"].forEach((p) => put(`D ${p} no worse`, at(main, p), dR, noWorse));
  return out;
}
export const { verdict } = V3;

const ci = (x, d = 2) => `${x.at.toFixed(d)} (${x.lo.toFixed(d)} to ${x.hi.toFixed(d)})`;
function show(title, rows, m, by) {
  console.log(`\n## ${title}: ${new Set(rows.map((r) => r.room)).size} rooms, ${new Set(rows.map(by)).size} drawn units, ${rows.length} sales -> ${verdict(m)}`); line("Mark", "Rooms", "Before", "After", "Change or miss (95%)", "Result");
  Object.entries(m).forEach(([k, x]) => (x.c ? line(k, x.n, f2(x.a), f2(x.b), ci(x.c), x.v + (x.v === "met" && / no worse/.test(k) && x.c.hi > 0 ? ", not proven" : "")) : line(k, x.n, "", "", x.exact ? `${x.bad} moved` : "no sales", x.v)));
}
const PLACES = [["QB", 1, 6], ["QB", 7, 12], ["QB", 13, 20], ["QB", 7, 20], ["QB", 21, 999], ["RB", 1, 12], ["RB", 13, 24], ["RB", 25, 999], ["WR", 1, 12], ["WR", 13, 36], ["WR", 37, 999], ["TE", 1, 6], ["TE", 7, 999]];
export function table(title, x, by, arms = ARMS) {
  if (!x.length) return; console.log(`\n## ${title}: ${new Set(x.map((r) => r.room)).size} rooms`); line("Pos", "Sales", "Paid", "Share paid", ...arms.map((m) => "Share " + m), ...arms.map((m) => "Miss " + m), ...arms.map((m) => "Error " + m));
  T.SKILL.forEach((p) => { const z = at(x, p); if (!z.length) return; const g = arms.map((m) => V1.shareGap(x, m, p, by)); line(p, z.length, f2(T.mean(z.map((r) => r.price * r.unit))), g[0].paid.toFixed(1), ...g.map((s) => s.model.toFixed(1)), ...arms.map((m) => f2(mean(z, m))), ...arms.map((m) => f2(V1.rmse(z, m)))); });
  PLACES.forEach(([p, lo, hi]) => { const q = at(x, p, lo, hi); if (q.length) line(`${p} ${lo}-${hi}`, q.length, f2(T.mean(q.map((r) => r.price * r.unit))), ...arms.map((m) => f2(mean(q, m)) + " / " + f2(V1.rmse(q, m)))); });
}
function report({ rooms, rows, one, lost }) {
  const group = (r) => rooms[r.room].group, cut = (f, x = rows) => x.filter((r) => f(rooms[r.room])), ord = (i) => i.bench <= ORDINARY;
  const first = {}; Object.keys(rooms).forEach((i) => { const k = [now(rooms[i].season), ord(rooms[i]), rooms[i].group].join(); if (!(k in first)) first[k] = i; }); const firsts = new Set(Object.values(first).map(String));
  [["Ordinary rooms", ord], ["Bigger benches", (i) => !ord(i)]].forEach(([n, f]) => {
    const x = cut(f); if (!x.length) return; const main = cut((i) => now(i.season), x);
    show(`${n}, linked groups drawn (decides)`, x, marks(x, rooms, group, one), group); show(`${n}, against version 3`, main, versusV3(x, rooms, group), group);
    show(`${n}, rooms drawn singly`, x, marks(x, rooms, (r) => r.room, one), (r) => r.room); const y = x.filter((r) => firsts.has(String(r.room))); show(`${n}, one room per group`, y, marks(y, rooms, group, one), group);
    const z = cut((i) => !i.twin, x); if (z.length !== x.length) show(`${n}, no settings twin among used rooms`, z, marks(z, rooms, group, one), group);
    table(`${n}, 2025 and 2026`, main, group); table(`${n}, 2023 and 2024`, cut((i) => !now(i.season), x), group); ["2023", "2024", "2025", "2026"].forEach((s) => table(`${n}, ${s}`, cut((i) => i.season === s, x), group)); ["superflex", "two"].forEach((k) => table(`${n}, ${k}, every season`, cut((i) => i.kind === k, x), group));
  });
  const all = Object.values(rooms); console.log(`\nmoney: most $${Math.max(...all.map((r) => r.same.money)).toFixed(4)} | Bid to moved in ${all.filter((r) => r.same.bid).length} of ${all.length} rooms | one-QB rooms moved ${one.filter((x) => x).length} of ${one.length} | no match: ${lost.length} sales, $${lost.reduce((t, r) => t + r.price * r.unit, 0).toFixed(0)}`);
}
// How often each mark would be met by test rooms in these numbers, drawn by linked group from the seen rooms of the same
// season. effect: 1 keeps the seen rooms' change, 0 takes it away. harm: {pos: dollars by which the new error is made to
// end up above today's, by stretching every new miss}.
export function power(out, want, trials, { effect = 1, harm = {} } = {}) {
  const next = rng(7), hit = {}, all = {}, by = {}, stretch = {};
  Object.entries(harm).forEach(([p, d]) => { const x = at(out.rows.filter((r) => now(out.rooms[r.room].season)), p); stretch[p] = (V1.rmse(x, "today") + d) / V1.rmse(x, "v4"); });
  out.rows.forEach((r) => { const i = out.rooms[r.room], g = ((by[i.season] = by[i.season] || {})[i.group] = by[i.season][i.group] || {}), e = r.today + effect * (r.v4 - r.today); (g[r.room] = g[r.room] || []).push({ ...r, v4: r.price + (e - r.price) * (stretch[r.pos] ?? 1) }); });
  for (let t = 0; t < trials; t += 1) {
    const x = [], Rm = {}; let n = 0, d = 0;
    Object.entries(want).forEach(([y, size]) => { const G = Object.values(by[y] || {}); let m = 0; while (G.length && m < size) { d += 1; for (const rs of Object.values(G[Math.floor(next() * G.length)])) { if (m >= size) break; Rm[n] = { ...out.rooms[rs[0].room], group: d }; rs.forEach((r) => x.push({ ...r, room: n })); n += 1; m += 1; } } });
    const k = marks(x, Rm, (r) => Rm[r.room].group, out.one, 300), v = verdict(k); all[v] = (all[v] || 0) + 1; Object.entries(k).forEach(([a, b]) => { hit[a] = hit[a] || {}; hit[a][b.v] = (hit[a][b.v] || 0) + 1; });
  }
  return { hit, all };
}
// Rows from one file or several parts, full PPR only.
function load(files) {
  const out = { rooms: {}, rows: [], one: [], lost: [] };
  files.split(",").map(read).forEach((o) => { Object.assign(out.rooms, o.rooms); out.rows.push(...o.rows); out.lost.push(...o.lost); out.one.push(...o.one); });
  Object.keys(out.rooms).forEach((i) => { if (out.rooms[i].half) delete out.rooms[i]; }); ["rows", "lost"].forEach((k) => { out[k] = out[k].filter((r) => r.room in out.rooms); }); return out;
}

// ---- why version 3 missed: one part of the two-QB step changed at a time, on rooms already seen.
export const CAUSES = ["v3", "asis", "line", "backups", "dollars", "shape", "share", "both"];
function whyArms(dir, lineup, values) {
  const total = (v) => v.reduce((a, b) => a + b, 0), base = armsFor(dir, lineup, values);
  return (L, model, s, S) => {
    base(L, model, s, S); const lg = model.league, X = L.out, pos = {}, points = {}, after = {}; [L.rank, L.espn || L.ffc].forEach((m) => Object.keys(m).forEach((k) => { pos[k] = k.split("|")[1]; }));
    Object.entries(S.proj).forEach(([k, p]) => { pos[k] = p.pos; points[k] = E.fantasyPoints(p.proj, lg.scoring) / 17; after[k] = points[k] + E.tePremiumPoints(p.proj, lg.scoring, p.pos) / 17; });
    const P = E.preseasonLineup(lineup), sizes = (pts, slots) => { const c = R.curves(pts, pos, { ...lg, slots }, P, E._valueBuild), o = {}; T.SKILL.forEach((p) => { o[p] = c.pos[p].v.slice().reverse(); }); return { o, c }; };
    const from = { ...lg.slots, QB: 1, SUPERFLEX: 0, BN: V2.FROM.BN }, one = sizes(points, from).o, { o: two, c } = sizes(after, lg.slots), q = c.pos.QB, x = q.x.slice().reverse(), zero = (k) => { let i = 0; while (i + 1 < k.x.length && k.v[i + 1] <= 0) i += 1; return k.x[i]; };
    const players = Object.fromEntries(Object.keys(after).map((k) => [k, { pos: pos[k] }])), starters = E._valueBuild(after, players, lg, P).pipeline.allocation.QB.starters;
    // Version 3 counts a quarterback only above the best RB, WR or TE on waivers.
    const spare = (lg.slots.SUPERFLEX || 0) > 0 ? Math.max(...["RB", "WR", "TE"].map((p) => zero(c.pos[p]))) : 0, floor = spare ? two.QB[x.findIndex((v) => v <= spare)] || 0 : 0, qb = two.QB.map((v) => Math.max(0, v - floor)), rest = (o) => total(["RB", "WR", "TE"].map((p) => total(o[p])));
    const ddf = values(lg)(lg.slots), line = (x[starters - 1] + x[starters]) / 2, low = zero(q), to = (v, sum) => v.map((z) => (z * sum) / total(v)), share = (total(ddf.QB) / rest(ddf)) * rest(two);
    const QB = { line: to(two.QB.map((v, i) => (x[i] > line ? (v * (x[i] - line)) / (x[i] - low) : 0)), total(qb)), asis: qb, backups: qb.map((v, i) => (i < starters ? v : 0)), shape: to(ddf.QB, total(qb)), share: to(qb, share), both: to(ddf.QB, share) };
    // The bonus for tight ends is already in `two`, so it is not passed again.
    const step = (list, rank, arm) => R.restateForQbs({ list, rank, floor: 1, pos, points, from: V2.FROM, league: lg, valuesByPlace: (slots) => (slots === lg.slots ? { ...two, QB: QB[arm] } : one) }).prices;
    // dollars: the room's extra money shared in proportion, not the same amount on every player.
    const scaled = (m) => { const z = E.roomPrices(m, lg), ks = Object.keys(z.published), least = E.leagueShape(lg).minBid, k = total(ks.map((i) => z.dollars[i] - least)) / total(ks.map((i) => z.published[i] - least)); return Object.fromEntries(Object.entries(m).map(([i, v]) => [i, v > 1 ? 1 + (v - 1) * k : v])); };
    const out = { today: X.today, v3: X.v3, dollars: X.v3.map(scaled) }; Object.keys(QB).forEach((m) => { out[m] = [step(X.fixed[0], L.rank, m), step(X.fixed[1], L.siteRank, m)]; });
    return Object.fromEntries(["today", ...CAUSES].map((m) => [m, V1.withLists(model, ...out[m])]));
  };
}

async function askPeople(ids, out) { // one request an auction: who drafted in it. IDs are hashed before they are saved.
  const have = fs.existsSync(out) ? read(out) : {};
  for (const id of ids.filter((i) => !(i in have))) {
    await new Promise((f) => setTimeout(f, 300));
    try { const r = await fetch("https://api.sleeper.app/v1/draft/" + id, { headers: { "User-Agent": "fantasy-tools-research-client" } }); if (!r.ok) continue; const d = await r.json(); have[id] = [...new Set([...Object.keys(d.draft_order || {}), ...(d.creators || [])])].filter((u) => u && u !== "0").map((u) => sha("2394:" + u).slice(0, 16)); } catch { /* left unread; asked again on the next run */ }
    save(out, have);
  }
  const n = ids.filter((i) => (have[i] || []).length).length; console.log("auctions asked about", ids.length, "answered with people", n);
}
async function main() {
  const mode = process.argv[2], mine = (xs) => { const of = Number(arg("of") || 1), part = Number(arg("part") || 0); return xs.map((x, i) => [x, i]).filter(([, i]) => i % of === part); };
  const inputs = () => { const dir = arg("data"), ctx = V1.context(dir), values = valuesFor(read(arg("charts")), E.preseasonLineup(ctx.lineup)); return { dir, ctx, values }; };
  const seenRooms = (dir, state) => [...V3.loadSeen(`${dir}/jeg2394/state.json`), ...V3.loadNew(state, arg("v3split"), "test")];
  if (mode === "charts") {
    const g = (f) => JSON.parse(execFileSync("git", ["show", `${CHARTS_AT}:data/fixtures/current/${f}`], { cwd: new URL("..", import.meta.url), maxBuffer: 1e9 })), d = g("comparison-sources-data.json"), p = g("players.json"), c = readCharts(d, Object.values(p.players || p));
    save(arg("out"), c, true); Object.entries(c.charts).forEach(([s, x]) => console.log(s, d.sources[s].week_designated, Object.keys(x.one).length, Object.keys(x.twoQb).length));
  } else if (mode === "need" || mode === "split") {
    const raw = fs.readFileSync(arg("state"), "utf8"), all = JSON.parse(raw).auctions, old = read(arg("old")).auctions, v3 = read(arg("v3split")), seen = seenIds(read(arg("seen")).auctions, v3); if (Object.keys(old).some((id) => !(id in all))) throw new Error("the new file must hold every old auction");
    if (mode === "need") { const ids = [...new Set([...seen, ...candidates(all, old, v3)])]; save(arg("out"), ids); console.log("seen", seen.length, "candidates", ids.length - new Set(seen).size); return; }
    const people = read(arg("people")), s = splitNew(all, old, seen, v3, people), sets = {}; console.log("seen rooms", seen.length, "with people", seen.filter((i) => (people[i] || []).length).length);
    ["test", "linked", "unknown"].forEach((x) => { const ids = Object.keys(s).filter((id) => s[id].set === x), part = (f) => { const u = ids.filter((id) => f(all[id])); return { rooms: u.length, groups: new Set(u.map((id) => s[id].group)).size, season: count(u.map((id) => all[id].season)), kind: count(u.map((id) => T.kind(all[id]))), nowRooms: u.filter((id) => now(all[id].season)).length, nowGroups: new Set(u.filter((id) => now(all[id].season)).map((id) => s[id].group)).size }; };
      sets[x] = { rooms: ids.length, biggest: Math.max(0, ...Object.values(count(ids.map((id) => s[id].group)))), fromReserve: ids.filter((id) => id in old).length, ordinary: part((a) => benchOf(a) <= ORDINARY), deep: part((a) => benchOf(a) > ORDINARY), sha256: sha(ids.slice().sort().join("\n")) }; });
    save(arg("out"), { state: sha(raw), sets, rooms: s }, arg("dry") !== "1"); console.log("state", sha(raw).slice(0, 12)); Object.entries(sets).forEach(([k, v]) => console.log(k, JSON.stringify(v)));
  } else if (mode === "people") await askPeople(read(arg("ids")), arg("out"));
  else if (mode === "score") {
    const set = arg("set"), { dir, ctx, values } = inputs(), arms = armsFor(dir, ctx.lineup, values), out = { set, rooms: {}, rows: [], lost: [], one: [] }, old = seenRooms(dir, `${dir}/jeg2412v2/state.json`);
    const rs = set === "old" ? old : loadNew(arg("state"), arg("split"), set), same = T.groups([...old, ...rs].map((r) => r.a)).map((g) => g.same), used = new Set(same.slice(0, old.length));
    mine(["design", "test"].flatMap((x) => loadOneQb(`${dir}/jeg2397/state.json`, `${dir}/jeg2412/split.json`, x))).forEach(([r]) => out.one.push(oneQbMoved(r.a, ctx, arms)));
    mine(rs).forEach(([r, i]) => { if (half(r.a)) return; const w = V1.walk(r.a, i, ctx, arms); out.rooms[i] = { ...V1.infoOf(r), kind: T.kind(r.a), id: r.id, twin: set !== "old" && used.has(same[old.length + i]), same: unchanged(w) }; out.rows.push(...w.rows); out.lost.push(...w.lost); });
    save(arg("out"), out, set === "test"); console.log(set, "rooms", Object.keys(out.rooms).length, "sales", out.rows.length, "one-QB rooms", out.one.length);
  } else if (mode === "why") {
    const { dir, ctx, values } = inputs(), arms = whyArms(dir, ctx.lineup, values), out = { rooms: {}, rows: [], lost: [], one: [] };
    mine(seenRooms(dir, arg("state")).filter((r) => !half(r.a) && benchOf(r.a) <= ORDINARY && now(r.a.season))).forEach(([r, i]) => { const w = V1.walk(r.a, i, ctx, arms); out.rooms[i] = V1.infoOf(r); out.rows.push(...w.rows); }); save(arg("out"), out);
  } else if (mode === "whytable") { const o = load(arg("rows")); table("Seen ordinary rooms of 2025 and 2026", o.rows, (r) => o.rooms[r.room].group, ["today", ...CAUSES]); }
  else if (mode === "marks") report(load(arg("rows")));
  else if (mode === "power") {
    const o = load(arg("rows")), want = JSON.parse(arg("want")), trials = Number(arg("trials") || 200), pct = (h, k) => Math.round((100 * ((h || {})[k] || 0)) / trials) + "%", deep = arg("deep") === "1", x = { ...o, rows: o.rows.filter((r) => (o.rooms[r.room].bench <= ORDINARY) !== deep) };
    [[{}, "as in the seen rooms"], [{ effect: 0.5 }, "half of it"], [{ harm: { TE: 0 } }, "TEs level with today"], [{ harm: { RB: 0 } }, "RBs level with today"], [{ harm: { TE: 0.25 } }, "TEs $0.25 worse"], [{ harm: { RB: 0.34 } }, "RBs $0.34 worse"], [{ effect: 0 }, "no change"]].forEach(([e, title]) => {
      const p = power(x, want, trials, e); console.log(`\n## ${title}`); line("Mark", "met", "unclear", "missed"); Object.entries(p.hit).forEach(([k, v]) => line(k, pct(v, "met"), pct(v, "unclear"), pct(v, "missed"))); line("verdict", "pass " + pct(p.all, "pass"), "unclear " + pct(p.all, "unclear"), "fail " + pct(p.all, "fail")); });
  } else throw new Error("first argument: charts, need, people, split, score, marks, power, why or whytable");
}
if (process.argv[1] && fs.realpathSync(process.argv[1]) === fs.realpathSync(new URL(import.meta.url).pathname)) await main();
