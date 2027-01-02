// JEG-2394: scores three ways of pricing players on real two-QB and superflex auctions. Research only: changes no
// price and nothing loads it. Rules and marks: docs/draft-tool/learnings/2027-01-01-jeg-2394-two-qb-score-plan.md.
//
//   node tools/draft_two_qb_score.mjs rooms --state S.json                       which auctions are in, no prices read
//   node tools/draft_two_qb_score.mjs score --state S.json --bundle B.json --lists DIR --out ROWS.json
//   node tools/draft_two_qb_score.mjs marks --rows ROWS.json                     the marks and the checks around them
//   node tools/draft_two_qb_score.mjs why --rows ROWS.json                       where the misses are, written after the marks
// Keep S, B, DIR and ROWS out of the repo: private auctions and third-party numbers. Prints counts and averages only.
import fs from "node:fs";
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import { parseFpEcr } from "../supabase/functions/draft-pull/parse.js";

const require = createRequire(import.meta.url);
const E = require("../app/draft/draft-engine.js"), C = require("../app/draft/draft-core.js"), D = require("../app/draft/draft-data.js");
const L = require("../app/draft/draft-league.js"), R = require("../app/shared-value/lineup-restate.js");
const arg = (n) => { const i = process.argv.indexOf("--" + n); return i < 0 ? null : process.argv[i + 1]; };
const read = (f) => JSON.parse(fs.readFileSync(f, "utf8"));
const repo = (f) => read(new URL("../" + f, import.meta.url));
export const SKILL = ["QB", "RB", "WR", "TE"], ARMS = ["today", "method", "swap"];
const ESPN_SPOTS = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: 0 }; // ESPN's default league, which its lists are made for
const START = Date.parse("2026-08-01T05:00:00Z"), KICKOFF = Date.parse("2026-09-10T00:20:00Z");
// Two players the ID table lacks or spells another way.
const ALIAS = { 12530: ["Travis Hunter", "WR"] }, SPELLING = { "Kenny Gainwell": "Kenneth Gainwell" };
const hash = (x) => createHash("sha256").update(JSON.stringify(x)).digest("hex").slice(0, 12);
const count = (xs) => xs.reduce((o, x) => { o[x] = (o[x] || 0) + 1; return o; }, {});

// ---- which auctions are in. Returns the reason an auction is out, or null. Reads team spending, never a player's price.
export function reasonOut(a, { from = START, to = KICKOFF, budgets = [150, 300], qb = 2 } = {}) {
  const p = count(a.positions || []), s = a.scoring || {}, n = (k) => Number(s[k]) || 0;
  if (!a.fits || a.qb !== qb) return "not a full two-QB redraft auction";
  if (!(a.start >= from)) return "before August";
  if (!(a.start < to)) return "after the season started";
  if (["DL", "LB", "DB", "IDP_FLEX", "DE", "DT", "CB", "S"].some((k) => p[k])) return "defensive players";
  if (!(p.RB && p.WR && p.TE)) return "no RB, WR or TE spot";
  if (!(a.budget >= budgets[0] && a.budget <= budgets[1])) return "budget";
  if (!(n("rec") >= 0.5 && n("rec") <= 1) || !(n("pass_td") >= 4 && n("pass_td") <= 6) || n("bonus_rec_te") > 1 || n("rec_fd") > 0.5 || n("rush_fd") > 0.5) return "extreme scoring";
  const spent = {};
  a.sales.forEach(([, , t, x]) => { spent[t] = (spent[t] || 0) + x; });
  if (Object.keys(spent).length < a.teams || Object.values(spent).some((x) => x < a.budget / 2)) return "a team left half its money";
  return null;
}
// Auctions that may share an organizer: `same` is the same scoring, teams and roster; `linked` also joins auctions that
// share only the scoring or only the roster, teams and budget. Stock scoring joins strangers too, so `linked` is strict.
export function groups(rooms) {
  const sc = (a) => hash(Object.entries(a.scoring || {}).filter(([k, v]) => v && /^(pass|rush|rec|bonus|fum)/.test(k)).map(([k, v]) => [k, +v.toFixed(3)]).sort());
  const shape = (a) => hash([a.teams, a.rounds, [...a.positions].sort()]);
  const up = rooms.map((_, i) => i), root = (i) => (up[i] === i ? i : root(up[i])), seen = {};
  rooms.forEach((a, i) => [sc(a), shape(a) + a.budget].forEach((k) => { if (k in seen) up[root(i)] = root(seen[k]); else seen[k] = i; }));
  return rooms.map((a, i) => ({ same: sc(a) + shape(a), linked: root(i) }));
}
export const kind = (a) => (a.positions.filter((p) => p === "QB").length === 2 ? "two" : "superflex");

// ---- one auction -> a row per sale, each arm's Should sell just before it
export function leagueOf(a) {
  const l = C.normalizeLeague(L.fromSleeper({ roster_positions: a.positions, scoring_settings: a.scoring, settings: {} }, [], []));
  l.teams = Array.from({ length: a.teams }, (_, i) => ({ name: "Team " + (i + 1), budget: a.budget })); l.budget = a.budget;
  const starters = Object.entries(l.slots).reduce((t, [k, v]) => t + (k === "BN" || k === "IR" ? 0 : v), 0);
  l.slots.BN = Math.max(0, a.rounds - starters); // the rounds drafted, in case the roster was edited later
  return C.normalizeLeague(l);
}
// lists: {espn: {key: $}, fp: {HALF: {key: rank}, PPR: {...}}, espnRank: {key: rank}}
export function models(bundle, lists, state, lineup) {
  const today = C.buildModel(bundle, state.league, state.overrides, lineup), lg = today.league, pos = {}, points = {}, out = { today };
  bundle.players.filter((p) => SKILL.includes(p.pos)).forEach((p) => { pos[p.key] = p.pos; if (p.proj) points[p.key] = E.fantasyPoints(p.proj, lg.scoring) / 17; });
  const fmt = C.ecrFormat(lg);
  const with2 = (market, platform) => {
    const a = E.roomPrices(market, lg), b = E.roomPrices(platform, lg);
    return { ...today, prices: { ...today.prices, market: a.dollars, platform: b.dollars, published: { market: a.published, platform: b.published } } };
  };
  const pays = (l) => Object.values(l).filter((d) => d > 0);
  const ecr = {}, one = {};
  bundle.players.filter((p) => SKILL.includes(p.pos)).forEach((p) => { if (p.ecr[fmt] && p.ecr[fmt].rank != null) ecr[p.key] = p.ecr[fmt].rank; if (p.espn.PPR != null) one[p.key] = p.espn.PPR; });
  const move = (list, rank) => R.restate({ list, rank, floor: 1, pos, points, from: ESPN_SPOTS, league: lg, lineup: E.preseasonLineup(lineup), build: E._valueBuild }).prices;
  out.method = with2(move(E.rankImpliedDollars(ecr, pays(one)), ecr), move(one, lists.espnRank));
  const two = lg.slots.QB + lg.slots.SUPERFLEX === 2;
  out.swap = two ? with2(E.rankImpliedDollars(lists.fp[fmt], pays(lists.espn)), lists.espn) : today;
  return out;
}
export function walk(a, id, ctx) {
  const { bundle, lists, lineup, keyOf } = ctx, s = C.normalizeState(C.newState(leagueOf(a))), M = models(bundle, lists, s, lineup);
  const seats = [...new Set(a.sales.map((x) => x[2]))].sort((x, y) => x - y), unit = 199 / (a.budget - 1), rows = [], lost = [];
  const priced = (m, k) => [m.prices.market[k], m.prices.platform[k]].some((v) => v != null);
  const bids = Object.fromEntries(ARMS.map((m) => [m, C.board(s, M[m]).rows])), keys = Object.keys(bids.today);
  const open = C.derive(s, M.today), first = Object.fromEntries(ARMS.map((m) => { const es = { ...C.engineState(s, M[m], open), me: null }, cache = E.boardCache(es);
    return [m, Object.fromEntries(keys.filter((k) => SKILL.includes(M.today.pos[k])).map((k) => [k, E.opponentModel(es, k, { cache }).clearing ?? 1]))]; }));
  a.sales.forEach(([n, pid, seat, price], i) => {
    const who = keyOf(pid), pos = who.pos;
    if (who.key && SKILL.includes(pos)) {
      const d = C.derive(s, M.today), row = { room: id, n: i, key: who.key, pos, price, unit };
      ARMS.forEach((m) => { row[m] = Math.max(1, E.opponentModel({ ...C.engineState(s, M[m], d), me: null }, who.key, {}).clearing ?? 1); row["p_" + m] = priced(M[m], who.key); });
      row.rank = lists.qbRank[who.key] ?? null;
      rows.push(row);
    } else if (!who.key && SKILL.includes(pos || "QB")) lost.push({ room: id, pos: pos || "?", price, unit });
    // A player with no row still takes the buyer's money and spot.
    s.picks.push([who.key || "lost:" + i, seats.indexOf(seat), price]);
    if (!who.key) ARMS.forEach((m) => { M[m].pos["lost:" + i] = pos || "WR"; });
  });
  return { rows, lost, bidMoved: Object.fromEntries(["method", "swap"].map((m) => [m, keys.filter((k) => bids[m][k].buyLimit !== bids.today[k].buyLimit).length])),
    sellMoved: Object.fromEntries(["method", "swap"].map((m) => [m, Object.keys(first.today).filter((k) => Math.abs(first[m][k] - first.today[k]) > 1e-9).length])),
    start: Object.fromEntries(ARMS.map((m) => [m, Object.entries(first[m]).filter(([k]) => M.today.pos[k] === "QB").map(([, v]) => (v - 1) * unit).sort((x, y) => y - x).slice(0, 60)])) };
}

// ---- inputs
export function players(bundle, ids) {
  const id = (name, pos) => D.normName(name) + "|" + pos, by = Object.fromEntries(bundle.players.map((p) => [id(p.name, p.pos), p]));
  return { id, by, keyOf: (pid) => {
    if (!/^\d+$/.test(pid)) return { pos: "DST", key: null, team: true };
    const m = ids[pid], [name, pos] = ALIAS[pid] || (m ? [SPELLING[m.name] || m.name, m.pos] : [null, null]), p = name && by[id(name, pos)];
    return { pos, key: p ? p.key : null };
  } };
}
function context() {
  const bundle = read(arg("bundle")), P = players(bundle, repo("data/inputs/sleeper_identity_base.json").by_sleeper_id), POS = { 1: "QB", 2: "RB", 3: "WR", 4: "TE" };
  const lists = { espn: {}, espnRank: {}, fp: {}, qbRank: {} }, at = (name, pos) => (P.by[P.id(name, pos)] || {}).key, file = (f) => fs.readFileSync(arg("lists") + "/" + f, "utf8"), missed = {};
  JSON.parse(file("espn.json")).players.forEach(({ player: p }) => {
    const k = POS[p.defaultPositionId] && at(p.fullName, POS[p.defaultPositionId]), r = p.draftRanksByRankType || {};
    if (!k) { if (r.SUPERFLEX && r.SUPERFLEX.auctionValue > 1 && POS[p.defaultPositionId]) missed.espn = (missed.espn || 0) + 1; return; }
    if (r.SUPERFLEX) lists.espn[k] = r.SUPERFLEX.auctionValue;
    if (r.PPR) lists.espnRank[k] = r.PPR.rank;
  });
  [["HALF", "fp_superflex.html"], ["PPR", "fp_ppr-superflex.html"]].forEach(([f, name]) => { lists.fp[f] = {};
    parseFpEcr(file(name), f, 2026).rows.filter((r) => SKILL.includes(r.pos)).forEach((r) => { const k = at(r.player_name, r.pos); if (k) lists.fp[f][k] = r.rank_overall; else if (r.rank_overall <= 200) missed[f] = (missed[f] || 0) + 1; }); });
  const qb = Object.keys(lists.fp.PPR).filter((k) => bundle.players.some((p) => p.key === k && p.pos === "QB")).sort((a, b) => lists.fp.PPR[a] - lists.fp.PPR[b]);
  qb.forEach((k, i) => { lists.qbRank[k] = i + 1; });
  return { bundle, lists, lineup: repo("config/lineup_parameters.json"), keyOf: P.keyOf, missed };
}

// ---- statistics. Dollars are in a $200 budget: each miss times 199 / (budget - 1).
export const mean = (a) => a.reduce((t, x) => t + x, 0) / a.length;
const miss = (r, m) => (r[m] - r.price) * r.unit;
export const rmse = (x, m) => Math.sqrt(mean(x.map((r) => miss(r, m) ** 2))), bias = (x, m) => mean(x.map((r) => miss(r, m)));
function rng(seed) { let t = seed; return () => { t = (t + 0x6d2b79f5) | 0; let z = Math.imul(t ^ (t >>> 15), 1 | t); z = (z + Math.imul(z ^ (z >>> 7), 61 | z)) ^ z; return ((z ^ (z >>> 14)) >>> 0) / 4294967296; }; }
// 95% interval of f(rows), drawing whole groups (`by` names a row's group) with replacement.
export function interval(rows, f, by, draws = 2000) {
  const g = Object.values(rows.reduce((o, r) => { (o[by(r)] = o[by(r)] || []).push(r); return o; }, {})), next = rng(2394), got = [];
  for (let d = 0; d < draws; d += 1) { const x = []; for (let i = 0; i < g.length; i += 1) x.push(...g[Math.floor(next() * g.length)]); got.push(f(x)); }
  got.sort((a, b) => a - b);
  return [got[Math.floor(draws * 0.025)], got[Math.ceil(draws * 0.975) - 1]];
}
export function marks(rows, rooms, m, by = (r) => r.room) {
  const of = (p) => rows.filter((r) => r.pos === p), qb = of("QB"), gain = rmse(qb, "today") - rmse(qb, m), out = {};
  const sq = interval(qb, (x) => mean(x.map((r) => miss(r, m) ** 2 - miss(r, "today") ** 2)), by), gainCI = interval(qb, (x) => rmse(x, "today") - rmse(x, m), by);
  out.gain = gain; out.sq = sq; out.gainCI = gainCI; out.qbMiss = bias(qb, m); out.allMiss = bias(rows, m); out.qbMissCI = interval(qb, (x) => bias(x, m), by);
  const kinds = ["two", "superflex"].map((k) => { const x = qb.filter((r) => rooms[r.room].kind === k), n = new Set(x.map((r) => r.room)).size; return { k, n, today: n ? rmse(x, "today") : null, got: n ? rmse(x, m) : null, tested: n >= 5 }; });
  out.met = { 1: gain >= 0.5 && sq[1] < 0, "2 QB": Math.abs(out.qbMiss) <= 3, "2 all": Math.abs(out.allMiss) <= 1,
    3: ["RB", "WR", "TE"].every((p) => rmse(of(p), m) <= rmse(of(p), "today")), 4: kinds.filter((x) => x.tested).every((x) => x.got < x.today) };
  out.kinds = kinds;
  out.failed = sq[0] > 0 || gainCI[1] < 0.5;
  out.rooms = new Set(rows.map((r) => r.room)).size;
  return out;
}

const f2 = (x) => (x == null || !Number.isFinite(x) ? "-" : x.toFixed(2)), line = (...c) => console.log("| " + c.join(" | ") + " |");
function table(rows, title) {
  console.log("\n## " + title); line("Players", "Sales", "Paid", ...ARMS.flatMap((m) => [m + " RMSE", m + " miss"]));
  const q = rows.filter((r) => r.pos === "QB"), rk = (lo, hi) => q.filter((r) => (r.rank ?? 999) >= lo && (r.rank ?? 999) <= hi);
  [["QB", q], ["QB 1-6", rk(1, 6)], ["QB 7-20", rk(7, 20)], ["QB rest", rk(21, 999)], ...["RB", "WR", "TE"].map((p) => [p, rows.filter((r) => r.pos === p)]), ["RB WR TE", rows.filter((r) => r.pos !== "QB")], ["All", rows]]
    .forEach(([n, x]) => { if (x.length) line(n, x.length, f2(mean(x.map((r) => r.price * r.unit))), ...ARMS.flatMap((m) => [f2(rmse(x, m)), f2(bias(x, m))])); });
}
function main() {
  const mode = process.argv[2];
  if (mode === "rooms" || mode === "score") {
    const all = Object.values(read(arg("state")).auctions), old = all.filter((a) => a.season === "2026" && a.fits && a.qb === 2);
    const say = (f) => JSON.stringify(count(old.map((a) => reasonOut(a, f) || "IN")));
    console.log("2026 two-QB auctions that fit:", old.length, say({}));
    const wide = { from: Date.parse("2026-06-01T05:00:00Z"), budgets: [100, 1000] };
    console.log("wide version:", say(wide));
    const byDate = (x, y) => x.start - y.start, rooms = old.filter((a) => !reasonOut(a, wide)).sort(byDate);
    // Added after the first scoring: one of these had gained a superflex spot after its draft. No two-QB room had.
    const ones = all.filter((a) => a.season === "2026" && !reasonOut(a, { qb: 1 }) && a.positions.filter((p) => p === "QB" || p === "SUPER_FLEX").length === 1).sort(byDate);
    const info = (a, g) => ({ kind: kind(a), teams: a.teams, rounds: a.rounds, budget: a.budget, bench: a.rounds - a.positions.filter((p) => p !== "BN" && p !== "IR").length, main: !reasonOut(a), te: Number((a.scoring || {}).bonus_rec_te) || 0, flex: a.positions.filter((p) => /FLEX/.test(p) && p !== "SUPER_FLEX").length, same: g.same, linked: g.linked });
    const G = groups(rooms), list = rooms.map((a, i) => info(a, G[i])), use = list.filter((r) => r.main);
    console.log("main version by kind:", JSON.stringify(count(use.map((r) => r.kind))), "teams", JSON.stringify(count(use.map((r) => r.teams))), "budget", JSON.stringify(count(use.map((r) => r.budget))), "bench", JSON.stringify(count(use.map((r) => r.bench))));
    console.log("groups: same settings", new Set(use.map((r) => r.same)).size, "| linked", new Set(use.map((r) => r.linked)).size, "| biggest linked", Math.max(...Object.values(count(use.map((r) => r.linked)))), "| one-QB auctions for the side check", ones.length);
    if (mode === "rooms") return;
    const ctx = context(), rows = [], lost = [], G1 = groups(ones), one = { rooms: ones.map((a, i) => info(a, G1[i])), rows: [] };
    console.log("list names with no match:", JSON.stringify(ctx.missed));
    rooms.forEach((a, i) => { const w = walk(a, i, ctx); rows.push(...w.rows); lost.push(...w.lost.filter((x) => x.pos !== "DST")); Object.assign(list[i], { bidMoved: w.bidMoved, sellMoved: w.sellMoved, start: w.start }); });
    ones.forEach((a, i) => { const w = walk(a, i, ctx), espnSpots = R.sameLineup(ESPN_SPOTS, leagueOf(a).slots); one.rows.push(...w.rows); Object.assign(one.rooms[i], { espnSpots, bidMoved: w.bidMoved, sellMoved: w.sellMoved }); });
    fs.writeFileSync(arg("out"), JSON.stringify({ rooms: list, rows, lost, one }), { mode: 0o600 });
    console.log("rows", rows.length, "no match", lost.length, "one-QB rows", one.rows.length);
  } else if (mode === "marks") {
    const { rooms, rows: every, lost, one } = read(arg("rows")), rows = every.filter((r) => rooms[r.room].main), main = lost.filter((r) => rooms[r.room].main);
    table(rows, "Main version"); ["two", "superflex"].forEach((k) => table(rows.filter((r) => rooms[r.room].kind === k), k));
    console.log("\nno match, main version:", main.length, "sales, $" + main.reduce((t, r) => t + r.price * r.unit, 0).toFixed(0), "in $200 money, dearest $" + Math.max(0, ...main.map((r) => r.price * r.unit)).toFixed(0), JSON.stringify(count(main.map((r) => r.pos))));
    ARMS.forEach((m) => console.log(m, "sales on neither list:", rows.filter((r) => !r["p_" + m]).length, "average paid", f2(mean(rows.filter((r) => !r["p_" + m]).map((r) => r.price * r.unit)))));
    const firstOf = (k) => { const seen = {}; rooms.forEach((r, i) => { if (r.main && !(r[k] in seen)) seen[r[k]] = i; }); return new Set(Object.values(seen)); }, one1 = firstOf("linked");
    const plus = [...rows, ...main.filter((r) => SKILL.includes(r.pos)).map((r) => ({ ...r, ...Object.fromEntries(ARMS.map((m) => [m, 1])) }))];
    const V = { "main, rooms resampled (decides)": [rows], "same-settings groups resampled": [rows, (r) => rooms[r.room].same], "linked groups resampled": [rows, (r) => rooms[r.room].linked], "one room per linked group": [rows.filter((r) => one1.has(r.room))],
      "bench of 9 or fewer": [rows.filter((r) => rooms[r.room].bench <= 9)], "$200 rooms": [rows.filter((r) => rooms[r.room].budget === 200)], "June on, $100 to $1,000": [every], "unmatched players at $1": [plus] };
    ["method", "swap"].forEach((m) => { console.log("\n## Marks: " + m); line("Version", "Rooms", "1 gain (95%)", "squared error 95%", "2 QB miss (95%)", "2 all miss", "3 RB WR TE", "4 kinds", "met");
      Object.entries(V).forEach(([n, [x, by]]) => { const k = marks(x, rooms, m, by);
        line(n, k.rooms, `${f2(k.gain)} (${k.gainCI.map(f2)})`, k.sq.map(f2).join(" to "), `${f2(k.qbMiss)} (${k.qbMissCI.map(f2)})`, f2(k.allMiss), ["RB", "WR", "TE"].map((p) => { const y = x.filter((r) => r.pos === p); return f2(rmse(y, "today") - rmse(y, m)); }).join("/"),
          k.kinds.map((y) => `${y.k} ${y.n}: ${f2(y.today)}>${f2(y.got)}`).join(", "), Object.entries(k.met).map(([a, b]) => a + (b ? " yes" : " NO")).join(", ") + (k.failed ? ", FAIL" : "")); }); });
    const use = rooms.filter((r) => r.main), top = (r) => Math.max(...["method", "swap"].map((m) => r.bidMoved[m]));
    console.log("\nmark 5, Bid to moved in rooms:", use.filter(top).length, "| one-QB rooms:", one.rooms.length, "with ESPN's spots", one.rooms.filter((r) => r.espnSpots).length, "| Should sell moved there: method", one.rooms.filter((r) => r.espnSpots && r.sellMoved.method).length, "| in other one-QB rooms: method", one.rooms.filter((r) => !r.espnSpots && r.sellMoved.method).length, "swap", one.rooms.filter((r) => r.sellMoved.swap).length);
    if (one.rows.length) { table(one.rows, "One-QB rooms, side check"); console.log("method minus today, squared error, all positions, 95%:", interval(one.rows, (x) => mean(x.map((r) => miss(r, "method") ** 2 - miss(r, "today") ** 2)), (r) => r.room).map(f2).join(" to ")); }
    // How QB money is split: each room's own order by price, against each arm's starting prices in its own order.
    const split = (v) => { const t = v.reduce((a, b) => a + b, 0); return [t, v.slice(0, 6).reduce((a, b) => a + b, 0) / t, v.slice(6, 20).reduce((a, b) => a + b, 0) / t, v.slice(20).reduce((a, b) => a + b, 0) / t]; };
    console.log("\n## QB money above $1, per room, in $200 money"); line("Kind", "", "$ per team", "1-6", "7-20", "rest");
    ["two", "superflex"].forEach((k) => { const ids = rooms.map((r, i) => i).filter((i) => rooms[i].main && rooms[i].kind === k); if (!ids.length) return;
      const paid = ids.map((i) => split(rows.filter((r) => r.room === i && r.pos === "QB").map((r) => (r.price - 1) * r.unit).sort((a, b) => b - a)));
      const show = (n, x) => line(k, n, f2(mean(x.map((v, j) => v[0] / rooms[ids[j]].teams))), ...[1, 2, 3].map((j) => (100 * mean(x.map((v) => v[j]))).toFixed(0) + "%"));
      show("rooms paid", paid); ARMS.forEach((m) => show(m, ids.map((i) => split(rooms[i].start[m])))); });
  } else if (mode === "why") {
    const { rooms, rows: every, one } = read(arg("rows")), rows = every.filter((r) => rooms[r.room].main);
    const cut = (title, x, R, by) => { console.log("\n## " + title); line("Rooms", "Number", "Position", "Paid", ...ARMS.flatMap((m) => [m + " RMSE", m + " miss"]));
      [...new Set(R.map(by))].sort().forEach((g) => SKILL.forEach((p) => { const y = x.filter((r) => by(R[r.room]) === g && r.pos === p); if (y.length) line(g, new Set(y.map((r) => r.room)).size, p, f2(mean(y.map((r) => r.price * r.unit))), ...ARMS.flatMap((m) => [f2(rmse(y, m)), f2(bias(y, m))])); })); };
    cut("Tight end bonus per catch", rows, rooms, (r) => (r.te === 0 ? "none" : r.te <= 0.5 ? "up to 0.5" : "over 0.5"));
    cut("Bench", rows, rooms, (r) => (r.bench <= 9 ? "9 or fewer" : "over 9"));
    cut("Flex spots", rows, rooms, (r) => (r.flex <= 1 ? "1" : r.flex === 2 ? "2" : "3 or more"));
    cut("One-QB rooms by tight end bonus", one.rows, one.rooms, (r) => (r.te ? "bonus" : "none"));
    cut("One-QB rooms by flex spots", one.rows, one.rooms, (r) => (r.flex <= 1 ? "1" : r.flex === 2 ? "2" : "3 or more"));
    console.log("\n## QB money by bench"); line("Bench", "Rooms", "$ per team", "top 6 share", "QB 1-6 paid", "method", "swap", "QB 7-20 paid", "method", "swap");
    [["9 or fewer", (b) => b <= 9], ["over 9", (b) => b > 9]].forEach(([n, f]) => { const q = rows.filter((r) => r.pos === "QB" && f(rooms[r.room].bench)), ids = [...new Set(q.map((r) => r.room))];
      const per = ids.map((i) => q.filter((r) => r.room === i).map((r) => (r.price - 1) * r.unit).sort((a, b) => b - a)), t = (v) => v.reduce((a, b) => a + b, 0), v = (lo, hi, k) => f2(mean(q.filter((r) => r.rank >= lo && r.rank <= hi).map((r) => r[k] * r.unit)));
      line(n, ids.length, f2(mean(per.map((x, i) => t(x) / rooms[ids[i]].teams))), (100 * mean(per.map((x) => t(x.slice(0, 6)) / t(x)))).toFixed(0) + "%", ...["price", "method", "swap"].map((k) => v(1, 6, k)), ...["price", "method", "swap"].map((k) => v(7, 20, k))); });
    console.log("\n## Money by position, everyone sold, share of all money above $1"); line("Bench", "", ...SKILL);
    [["9 or fewer", (b) => b <= 9], ["over 9", (b) => b > 9]].forEach(([n, f]) => ["price", ...ARMS].forEach((k) => { const x = rows.filter((r) => f(rooms[r.room].bench)), t = (y) => y.reduce((a, r) => a + (r[k] - 1) * r.unit, 0); line(n, k, ...SKILL.map((p) => ((100 * t(x.filter((r) => r.pos === p))) / t(x)).toFixed(1) + "%")); }));
  } else throw new Error("first argument: rooms, score, marks or why");
}
if (process.argv[1] && fs.realpathSync(process.argv[1]) === fs.realpathSync(new URL(import.meta.url).pathname)) main();
