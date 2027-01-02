// JEG-2394: scores version 2 of the two-QB prices on 2023 to 2025 auctions. Research only: changes no price and nothing
// loads it. Method, rules and marks: docs/draft-tool/learnings/2027-01-01-jeg-2394-two-qb-v2-plan.md.
//
//   node tools/draft_two_qb_v2.mjs rooms --state S.json --lists DIR               which auctions are in. Reads no player's price
//   node tools/draft_two_qb_v2.mjs score --state S.json --lists DIR --season Y --out ROWS_Y.json
//   node tools/draft_two_qb_v2.mjs marks --rows ROWS_2023.json,ROWS_2024.json,ROWS_2025.json
// DIR holds fp_ppr_by_date.json (FantasyPros' one-QB PPR list, {date: [[name, pos, rank]]}, from DynastyProcess's db_fpecr),
// espn_Y.json (ESPN's public player list) and consensus_Y.csv (FantasyPros' projections). Keep all of it out of the repo.
import fs from "node:fs";
import { createRequire } from "node:module";
import * as T from "./draft_two_qb_score.mjs";

const require = createRequire(import.meta.url);
const E = require("../app/draft/draft-engine.js"), C = require("../app/draft/draft-core.js"), D = require("../app/draft/draft-data.js");
const R = require("../app/shared-value/lineup-restate.js");
const arg = (n) => { const i = process.argv.indexOf("--" + n); return i < 0 ? null : process.argv[i + 1]; };
const read = (f) => JSON.parse(fs.readFileSync(f, "utf8")), repo = (f) => read(new URL("../" + f, import.meta.url));
const count = (xs) => xs.reduce((o, x) => { o[x] = (o[x] || 0) + 1; return o; }, {});
export const SEASONS = ["2023", "2024", "2025"], FROM = { QB: 1, SUPERFLEX: 0, BN: 7 }; // ESPN's default league
const KICKOFF = { 2023: "2023-09-08T00:20:00Z", 2024: "2024-09-06T00:20:00Z", 2025: "2025-09-05T00:20:00Z" };
const ESPN_POS = { 1: "QB", 2: "RB", 3: "WR", 4: "TE" }, ESPN_STAT = { pass_yds: 3, pass_tds: 4, ints: 20, rush_yds: 24, rush_tds: 25, rec: 53, rec_yds: 42, rec_tds: 43, fum_lost: 72 };
const CSV_STAT = { pass_yds: "passing_yards", pass_tds: "passing_tds", ints: "interceptions", rush_yds: "rushing_yards", rush_tds: "rushing_tds", rec: "receptions", rec_yds: "receiving_yards", rec_tds: "receiving_tds", fum_lost: "fumbles_lost" };

const windowOf = (y, wide) => ({ from: Date.parse(`${y}-0${wide ? 6 : 8}-01T05:00:00Z`), to: Date.parse(KICKOFF[y]), ...(wide ? { budgets: [100, 1000] } : {}) });
const spots = (a) => a.positions.filter((p) => p !== "BN" && p !== "IR").length;
// The newest list from before the auction started (the file is dated by day, so a list from the same day is not used).
export const listFor = (dates, start) => { const day = new Date(start).toISOString().slice(0, 10); return dates.filter((d) => d < day).sort().pop() || null; };
export function pick(all) {
  const rooms = all.filter((a) => SEASONS.includes(a.season) && !T.reasonOut(a, windowOf(a.season, true))).sort((x, y) => x.start - y.start);
  // Within a season, rooms are linked as in version 1's score. Across seasons, and to the 2026 rooms used for the
  // design, only the very same scoring, teams and roster counts: a league that came back.
  const linked = {};
  SEASONS.forEach((y) => { const mine = rooms.map((a, i) => [a, i]).filter(([a]) => a.season === y); T.groups(mine.map(([a]) => a)).forEach((g, j) => { linked[mine[j][1]] = y + ":" + g.linked; }); });
  const used = all.filter((a) => a.season === "2026" && !T.reasonOut(a)), G = T.groups([...rooms, ...used]).map((g) => g.same), old = new Set(G.slice(rooms.length));
  return rooms.map((a, i) => ({ a, info: { season: a.season, kind: T.kind(a), teams: a.teams, budget: a.budget, bench: a.rounds - spots(a), te: Number((a.scoring || {}).bonus_rec_te) || 0,
    main: !T.reasonOut(a, windowOf(a.season)), linked: linked[i], same: G[i], seen: old.has(G[i]) } }));
}

// ---- inputs for a season
const SPELLING = { "Chigoziem Okonkwo": "Chig Okonkwo", "Hollywood Brown": "Marquise Brown", "Cameron Ward": "Cam Ward" }; // as Sleeper's ID table has them
const id = (name, pos) => D.normName(SPELLING[name] || name) + "|" + pos;
export function projections(dir, y) {
  const out = {};
  if (y === "2024") { // the FantasyPros file has no receivers or tight ends that year
    read(`${dir}/espn_2024.json`).players.forEach(({ player: p }) => { const pos = ESPN_POS[p.defaultPositionId], s = (p.stats || []).find((x) => x.seasonId === 2024 && x.statSourceId === 1 && x.statSplitTypeId === 0);
      if (pos && s && s.stats && s.appliedTotal > 0) out[id(p.fullName, pos)] = { name: p.fullName, pos, proj: Object.fromEntries(Object.entries(ESPN_STAT).map(([k, i]) => [k, s.stats[i] || 0])) }; });
  } else {
    const [head, ...lines] = fs.readFileSync(`${dir}/consensus_${y}.csv`, "utf8").trim().split(/\r?\n/).map((l) => l.split(","));
    lines.forEach((c) => { const r = Object.fromEntries(head.map((h, i) => [h, c[i]])); out[id(r.player_name, r.pos)] = { name: r.player_name, pos: r.pos, proj: Object.fromEntries(Object.entries(CSV_STAT).map(([k, h]) => [k, Number(r[h]) || 0])) }; });
  }
  return out;
}
export function bundleFor(list, proj, espn) {
  const by = {};
  Object.entries(proj).forEach(([k, p]) => { by[k] = { key: k, name: SPELLING[p.name] || p.name, pos: p.pos, proj: p.proj, vegas: null, ecr: {}, espn: {} }; });
  list.forEach(([name, pos], i) => { const k = id(name, pos), p = (by[k] = by[k] || { key: k, name: SPELLING[name] || name, pos, proj: null, vegas: null, ecr: {}, espn: {} }); if (!p.ecr.PPR) p.ecr = { PPR: { rank: i + 1 }, HALF: { rank: i + 1 } }; });
  Object.entries(espn || {}).forEach(([k, d]) => { if (by[k]) by[k].espn = { PPR: d }; });
  return { players: Object.values(by) };
}
export function espnList(dir, y) {
  const dollars = {}, rank = {};
  read(`${dir}/espn_${y}.json`).players.forEach(({ player: p }) => { const pos = ESPN_POS[p.defaultPositionId], r = (p.draftRanksByRankType || {}).PPR; if (pos && r) { dollars[id(p.fullName, pos)] = r.auctionValue; rank[id(p.fullName, pos)] = r.rank; } });
  return { dollars, rank, curve: Object.values(dollars).filter((d) => d > 0) };
}

// ---- prices. lists: [{dollars, rank}] as the board would hold them: consensus, then the draft site (2025 only)
export function models(bundle, lists, state, lineup) {
  const base = C.buildModel(bundle, state.league, state.overrides, lineup), lg = base.league, pos = {}, points = {}, leaguePoints = {};
  bundle.players.forEach((p) => { pos[p.key] = p.pos; if (p.proj) { points[p.key] = E.fantasyPoints(p.proj, lg.scoring) / 17; leaguePoints[p.key] = points[p.key] + E.tePremiumPoints(p.proj, lg.scoring, p.pos) / 17; } });
  const arm = (f) => { const [m, s] = lists.map((l) => E.roomPrices(f(l), lg)), site = s || { dollars: {}, published: m.published && {} };
    return { ...base, prices: { ...base.prices, market: m.dollars, platform: site.dollars, published: { market: m.published, platform: site.published } } }; };
  return { today: arm((l) => l.dollars), v2: arm((l) => R.restateForQbs({ list: l.dollars, rank: l.rank, floor: 1, pos, points, leaguePoints, from: FROM, league: lg, lineup: E.preseasonLineup(lineup), build: E._valueBuild }).prices) };
}
const ARMS = ["today", "v2"];
const sell = (s, M, d, k, cache) => Math.max(1, E.opponentModel({ ...C.engineState(s, M, d), me: null }, k, cache ? { cache } : {}).clearing ?? 1);
// How many players' Bid to, and Should sell before the first sale, differ between the two.
export function moved(a, M, s) {
  const d = C.derive(s, M.today), b = ARMS.map((m) => C.board(s, M[m]).rows), q = ARMS.map((m) => E.boardCache({ ...C.engineState(s, M[m], d), me: null })), keys = Object.keys(b[0]);
  return { bid: keys.filter((k) => b[0][k].buyLimit !== b[1][k].buyLimit).length, sell: keys.filter((k) => Math.abs(sell(s, M.today, d, k, q[0]) - sell(s, M.v2, d, k, q[1])) > 1e-9).length };
}
export function walk(a, room, { bundle, lists, lineup, keyOf, qbRank = {}, both = null }) {
  const s = C.normalizeState(C.newState(T.leagueOf(a))), M = models(bundle, lists, s, lineup), M2 = both && models(bundle, both, s, lineup), seats = [...new Set(a.sales.map((x) => x[2]))].sort((x, y) => x - y), unit = 199 / (a.budget - 1), rows = [], lost = [];
  const change = moved(a, M, s);
  a.sales.forEach(([, pid, seat, price], i) => {
    const who = keyOf(pid), skill = T.SKILL.includes(who.pos);
    if (who.key && skill) {
      const d = C.derive(s, M.today), row = { room, key: who.key, pos: who.pos, price, unit, rank: qbRank[who.key] ?? null };
      ARMS.forEach((m) => { row[m] = sell(s, M[m], d, who.key); if (M2) row[m + "_both"] = sell(s, M2[m], d, who.key); });
      rows.push(row);
    } else if (!who.key && (skill || !who.pos)) lost.push({ room, pos: who.pos || "?", price, unit });
    s.picks.push([who.key || "lost:" + i, seats.indexOf(seat), price]);
    if (!who.key) [M, M2].forEach((x) => x && ARMS.forEach((m) => { x[m].pos["lost:" + i] = who.pos || "WR"; }));
  });
  return { rows, lost, moved: change };
}

// ---- marks. Everything is a sum over rooms, so draws of rooms or of linked groups only add up those sums.
const KEYS = ["n", "a", "b", "ma", "mb"]; // sales, squared error and miss of today and of version 2
function sums(rows, by, suffix) {
  const g = {};
  rows.forEach((r) => { const o = (g[by(r)] = g[by(r)] || {}), add = (k) => { const c = (o[k] = o[k] || { n: 0, a: 0, b: 0, ma: 0, mb: 0 }), x = (r["today" + suffix] - r.price) * r.unit, y = (r["v2" + suffix] - r.price) * r.unit; c.n += 1; c.a += x * x; c.b += y * y; c.ma += x; c.mb += y; };
    add(r.pos); add("All"); });
  return Object.values(g);
}
function rng(seed) { let t = seed; return () => { t = (t + 0x6d2b79f5) | 0; let z = Math.imul(t ^ (t >>> 15), 1 | t); z = (z + Math.imul(z ^ (z >>> 7), 61 | z)) ^ z; return ((z ^ (z >>> 14)) >>> 0) / 4294967296; }; }
const total = (list, k) => { const t = { n: 0, a: 0, b: 0, ma: 0, mb: 0 }; list.forEach((g) => { if (g[k]) KEYS.forEach((x) => { t[x] += g[k][x]; }); }); return t; };
const change = (t) => Math.sqrt(t.b / t.n) - Math.sqrt(t.a / t.n);
// For one position ("All" = everyone): today's and version 2's RMSE and miss, the change in RMSE, with 95% intervals.
export function compare(rows, k, by = (r) => r.room, { suffix = "", draws = 2000 } = {}) {
  const g = sums(rows, by, suffix).filter((x) => x[k]), t = total(g, k), next = rng(2394), c = [], sq = [], ms = [];
  for (let d = 0; d < draws; d += 1) { const s = total(g.map(() => g[Math.floor(next() * g.length)]), k); c.push(change(s)); sq.push((s.b - s.a) / s.n); ms.push(s.mb / s.n); }
  const ci = (v) => { v.sort((x, y) => x - y); return [v[Math.floor(draws * 0.025)], v[Math.ceil(draws * 0.975) - 1]]; };
  return { n: t.n, groups: g.length, today: Math.sqrt(t.a / t.n), v2: Math.sqrt(t.b / t.n), missToday: t.ma / t.n, miss: t.mb / t.n, change: change(t), ci: ci(c), sq: ci(sq), missCI: ci(ms) };
}
const noWorse = (x) => (x.change <= 0 ? "met" : x.ci[0] > 0 ? "missed" : "unclear");
const within = (x, d) => (Math.abs(x.miss) <= d ? "met" : x.missCI[0] > d || x.missCI[1] < -d ? "missed" : "unclear");
export function marks(rows, rooms, by = (r) => r.room, o = {}) {
  const at = (k, x = rows) => compare(x, k, by, o), qb = at("QB"), all = at("All"), ordinary = rows.filter((r) => rooms[r.room].bench <= 9), out = {};
  out["1 QB error $0.50 lower"] = [qb, qb.change <= -0.5 && qb.sq[1] < 0 ? "met" : qb.ci[0] > -0.5 ? "missed" : "unclear"];
  out["2 QB miss within $3"] = [qb, within(qb, 3)];
  out["2 everyone within $1"] = [all, within(all, 1)];
  ["RB", "WR", "TE"].forEach((p) => { const x = at(p); out["3 " + p + " no worse"] = [x, noWorse(x)]; });
  ["two", "superflex"].forEach((k) => { const y = rows.filter((r) => rooms[r.room].kind === k), n = new Set(y.map((r) => r.room)).size; if (n >= 5) { const x = at("QB", y); out["4 QB better, " + k + " rooms"] = [x, x.change < 0 ? "met" : x.ci[0] > 0 ? "missed" : "unclear"]; } });
  if (ordinary.length) T.SKILL.forEach((p) => { const x = at(p, ordinary); out["6 " + p + " no worse, ordinary rooms"] = [x, noWorse(x)]; });
  return out;
}

const f2 = (x) => (Number.isFinite(x) ? x.toFixed(2) : "-"), line = (...c) => console.log("| " + c.join(" | ") + " |");
function show(title, m) {
  console.log("\n## " + title); line("Mark", "Groups", "Sales", "Today", "Version 2", "Change (95%)", "Miss today", "Miss v2 (95%)", "");
  Object.entries(m).forEach(([k, [x, v]]) => line(k, x.groups, x.n, f2(x.today), f2(x.v2), `${f2(x.change)} (${x.ci.map(f2).join(" to ")})`, f2(x.missToday), `${f2(x.miss)} (${x.missCI.map(f2).join(" to ")})`, v));
}
function main() {
  const mode = process.argv[2];
  if (mode === "rooms" || mode === "score") {
    const all = Object.values(read(arg("state")).auctions), rooms = pick(all), dir = arg("lists"), lists = read(dir + "/fp_ppr_by_date.json"), dates = Object.keys(lists);
    if (mode === "rooms") {
      SEASONS.forEach((y) => { const fit = all.filter((a) => a.season === y && a.fits && a.qb === 2), use = rooms.filter((r) => r.info.season === y && r.info.main), age = use.map((r) => Math.round((r.a.start - Date.parse(listFor(dates, r.a.start))) / 864e5)).sort((p, q) => p - q);
        console.log(y, "fit", fit.length, JSON.stringify(count(fit.map((a) => T.reasonOut(a, windowOf(y)) || "IN"))), "| kinds", JSON.stringify(count(use.map((r) => r.info.kind))), "| ordinary", use.filter((r) => r.info.bench <= 9).length, "| bonus", use.filter((r) => r.info.te).length, "| list age in days, median and most", age[age.length >> 1], age[age.length - 1]); });
      const use = rooms.filter((r) => r.info.main).map((r) => r.info);
      console.log("main", use.length, "| wide", rooms.length, "| linked groups", new Set(use.map((r) => r.linked)).size, "biggest", Math.max(...Object.values(count(use.map((r) => r.linked)))), "| same settings, any season", new Set(use.map((r) => r.same)).size, "| same settings as a 2026 room", use.filter((r) => r.seen).length);
      return;
    }
    const y = arg("season"), proj = projections(dir, y), espn = espnList(dir, y), lineup = repo("config/lineup_parameters.json"), ids = repo("data/inputs/sleeper_identity_base.json").by_sleeper_id, cache = {}, out = { rooms: {}, rows: [], lost: [], one: [] };
    const ctxFor = (a) => { const day = listFor(dates, a.start); if (cache[day]) return cache[day];
      const list = lists[day], bundle = bundleFor(list, proj, y === "2025" ? espn.dollars : null), rank = {}, qbRank = {}; let q = 0;
      bundle.players.forEach((p) => { if (p.ecr.PPR) rank[p.key] = p.ecr.PPR.rank; }); list.forEach(([n, pos]) => { if (pos === "QB") qbRank[id(n, pos)] = q += 1; });
      const ours = { dollars: E.rankImpliedDollars(rank, espn.curve), rank };
      return (cache[day] = { bundle, lists: [ours], both: y === "2025" ? [ours, { dollars: espn.dollars, rank: espn.rank }] : null, lineup, qbRank, keyOf: T.players(bundle, ids).keyOf }); };
    rooms.forEach(({ a, info }, i) => { if (info.season !== y) return; const w = walk(a, i, ctxFor(a)); out.rooms[i] = { ...info, moved: w.moved }; out.rows.push(...w.rows); out.lost.push(...w.lost); });
    all.filter((a) => a.season === y && !T.reasonOut(a, { ...windowOf(y), qb: 1 }) && a.positions.filter((p) => p === "QB" || p === "SUPER_FLEX").length === 1).forEach((a) => { const c = ctxFor(a), s = C.normalizeState(C.newState(T.leagueOf(a))); out.one.push(moved(a, models(c.bundle, c.lists, s, lineup), s)); });
    fs.writeFileSync(arg("out"), JSON.stringify(out), { mode: 0o600 });
    console.log(y, "rooms", Object.keys(out.rooms).length, "rows", out.rows.length, "no match", out.lost.length, "one-QB rooms", out.one.length);
  } else if (mode === "marks") {
    const files = arg("rows").split(",").map(read), rooms = Object.assign({}, ...files.map((f) => f.rooms)), every = files.flatMap((f) => f.rows), rows = every.filter((r) => rooms[r.room].main), lost = files.flatMap((f) => f.lost).filter((r) => rooms[r.room].main);
    const linked = (r) => rooms[r.room].linked, same = (r) => rooms[r.room].same, first = {}; Object.keys(rooms).map(Number).sort((a, b) => a - b).forEach((i) => { if (rooms[i].main && !(rooms[i].linked in first)) first[rooms[i].linked] = i; }); const firsts = new Set(Object.values(first));
    console.log("no match:", lost.length, "sales, $" + lost.reduce((t, r) => t + r.price * r.unit, 0).toFixed(0), "in $200 money, dearest $" + Math.max(0, ...lost.map((r) => r.price * r.unit)).toFixed(0), JSON.stringify(count(lost.map((r) => r.pos))));
    show("Main version, rooms drawn (decides)", marks(rows, rooms)); show("Linked groups drawn", marks(rows, rooms, linked)); show("Same settings in any season drawn together", marks(rows, rooms, same)); show("One room per linked group", marks(rows.filter((r) => firsts.has(r.room)), rooms));
    SEASONS.forEach((y) => { const x = rows.filter((r) => rooms[r.room].season === y); if (x.length) show(y, marks(x, rooms)); });
    ["two", "superflex"].forEach((k) => { const x = rows.filter((r) => rooms[r.room].kind === k); if (x.length) show("Kind: " + k, marks(x, rooms)); });
    show("Without leagues whose settings match a 2026 room", marks(rows.filter((r) => !rooms[r.room].seen), rooms)); show("June on, $100 to $1,000", marks(every, rooms));
    const b = rows.filter((r) => "v2_both" in r); if (b.length) show("2025 with ESPN's own list as well", marks(b, rooms, undefined, { suffix: "_both" }));
    const info = Object.values(rooms).filter((r) => r.main), one = files.flatMap((f) => f.one);
    console.log("\nmark 5. Bid to moved in", info.filter((r) => r.moved.bid).length, "of", info.length, "rooms | one-QB rooms with any Should sell moved:", one.filter((r) => r.sell).length, "or Bid to moved:", one.filter((r) => r.bid).length, "of", one.length);
    console.log("\n## By group"); line("Players", "Sales", "Paid", "Today", "Version 2");
    const q = rows.filter((r) => r.pos === "QB"), rk = (lo, hi) => q.filter((r) => (r.rank ?? 999) >= lo && (r.rank ?? 999) <= hi);
    [["QB 1-6", rk(1, 6)], ["QB 7-20", rk(7, 20)], ["QB rest", rk(21, 999)], ...T.SKILL.map((p) => [p, rows.filter((r) => r.pos === p)])].forEach(([n, x]) => line(n, x.length, f2(T.mean(x.map((r) => r.price * r.unit))), ...ARMS.map((m) => f2(T.rmse(x, m)) + " / " + f2(T.bias(x, m)))));
    console.log("\n## Share of money above $1"); line("Rooms", "", ...T.SKILL);
    [["ordinary", (r) => r.bench <= 9], ["deep bench", (r) => r.bench > 9]].forEach(([n, f]) => ["price", ...ARMS].forEach((k) => { const x = rows.filter((r) => f(rooms[r.room])), t = (y) => y.reduce((a, r) => a + (r[k] - 1) * r.unit, 0); line(n, k, ...T.SKILL.map((p) => ((100 * t(x.filter((r) => r.pos === p))) / t(x)).toFixed(1) + "%")); }));
  } else throw new Error("first argument: rooms, score or marks");
}
if (process.argv[1] && fs.realpathSync(process.argv[1]) === fs.realpathSync(new URL(import.meta.url).pathname)) main();
