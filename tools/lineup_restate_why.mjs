// JEG-2394: why the lineup adjustment missed marks 1 and 3. Written AFTER the result; diagnosis only, no method comes from it.
//   node tools/lineup_restate_why.mjs --dir DIR   (DIR from tools/lineup_restate_check.mjs --fetch)
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const E = require("../app/draft/draft-engine.js"), D = require("../app/draft/draft-data.js"), R = require("../app/shared-value/lineup-restate.js");
const dir = process.argv[process.argv.indexOf("--dir") + 1], repo = (f) => JSON.parse(fs.readFileSync(new URL("../" + f, import.meta.url), "utf8"));
const doc = JSON.parse(fs.readFileSync(path.join(dir, "espn.json"), "utf8")), lineup = E.preseasonLineup(repo("config/lineup_parameters.json"));
const POS = { 1: "QB", 2: "RB", 3: "WR", 4: "TE" }, STAT = { pass_yds: 3, pass_tds: 4, ints: 20, rush_yds: 24, rush_tds: 25, rec: 53, rec_yds: 42, rec_tds: 43, fum_lost: 72 };
const pos = {}, one = {}, sf = {}, rank = {}, ppr = {}, half = {};
doc.players.forEach(({ player: p }) => {
  const ps = POS[p.defaultPositionId], r = p.draftRanksByRankType || {}; if (!ps) return;
  const k = D.normName(p.fullName) + "|" + ps, s = (p.stats || []).find((x) => x.seasonId === 2026 && x.statSourceId === 1 && x.statSplitTypeId === 0);
  pos[k] = ps; if (r.PPR) { one[k] = r.PPR.auctionValue; rank[k] = r.PPR.rank; } if (r.SUPERFLEX) sf[k] = r.SUPERFLEX.auctionValue;
  if (s && s.stats) { const st = Object.fromEntries(Object.entries(STAT).map(([f, i]) => [f, s.stats[i] || 0])); ppr[k] = E.fantasyPoints(st, E.SCORING_PRESETS.ppr) / 17; half[k] = E.fantasyPoints(st, E.SCORING_PRESETS.half) / 17; }
});
const from = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1 }, lg = (qb, bn, teams = 10) => ({ teams, slots: { ...from, QB: qb, K: 1, DST: 1, BN: bn } });
const f = (x) => x.toFixed(1), rmse = (e) => Math.sqrt(e.reduce((t, x) => t + x * x, 0) / e.length);
const run = (bn) => R.restate({ list: one, rank, floor: 1, pos, points: ppr, from, league: lg(2, bn), lineup, build: E._valueBuild });
const pool = Object.keys(sf).filter((k) => one[k] != null && (one[k] > 1 || sf[k] > 1)), base = run(7);

// 1. The best any rule could do that reads only the one-QB list's own order at a position: a best-fit curve that never rises.
console.log("RMSE floor for any rule that keeps the one-QB list's order at a position, against the method:");
["QB", "RB", "WR", "TE"].forEach((p) => {
  const ks = pool.filter((k) => pos[k] === p).sort((a, b) => rank[a] - rank[b]), g = [];
  ks.forEach((k) => { g.push({ s: sf[k], n: 1 }); while (g.length > 1 && g[g.length - 2].s / g[g.length - 2].n < g[g.length - 1].s / g[g.length - 1].n) { const b = g.pop(); g[g.length - 1].s += b.s; g[g.length - 1].n += b.n; } });
  const fit = g.flatMap((x) => Array(x.n).fill(x.s / x.n));
  console.log(" ", p, f(rmse(ks.map((k, i) => fit[i] - sf[k]))), "method", f(rmse(ks.map((k) => base.prices[k] - sf[k]))));
});
// 2. Where the lines sit, and the seats the value build pays.
[["one QB", lg(1, 7)], ["two QB", lg(2, 7)], ["two QB, no bench", lg(2, 0)]].forEach(([n, L]) => console.log(n.padEnd(18), "rostered", JSON.stringify(R.curves(ppr, pos, L, lineup, E._valueBuild).rostered)));
// 3. QB prices by rank, and how much of the position's money the best ones hold.
const qb = Object.keys(sf).filter((k) => pos[k] === "QB"), sorted = (l) => qb.map((k) => Math.max(0, (l[k] || 0) - 1)).sort((a, b) => b - a);
const top = (v, n) => f(100 * v.slice(0, n).reduce((a, b) => a + b, 0) / v.reduce((a, b) => a + b, 0)) + "%";
const proj = R.curves(ppr, pos, lg(2, 7), lineup, E._valueBuild).pos.QB.v.slice().reverse(), nobench = run(0);
console.log("QB dollars above $1 by rank 1, 6, 12, 18, 24 | share held by the top 6, top 12");
[["ESPN superflex", sorted(sf)], ["method", sorted(base.prices)], ["method, no bench", sorted(nobench.prices)], ["DDF logic on ESPN's projections", proj]].forEach(([n, v]) => console.log(" ", n.padEnd(34), [0, 5, 11, 17, 23].map((i) => f(v[i] || 0)).join("  "), "|", top(v, 6), top(v, 12)));
const qbe = (r) => pool.filter((k) => pos[k] === "QB").map((k) => r.prices[k] - sf[k]);
console.log("QB RMSE with no bench spots:", f(rmse(qbe(nobench))), "average miss", f(qbe(nobench).reduce((a, b) => a + b, 0) / 27));
// 4. Is the flat spread ESPN's alone? Top 6 and top 12 QBs' share, each chart's own two-QB values against the method.
const d = repo("data/fixtures/current/comparison-sources-data.json"), info = Object.fromEntries(repo("data/fixtures/current/players.json").players.map((p) => [p.player_key, p]));
const two = lg(2, 7, 12), W1 = R.curves(half, pos, lg(1, 7, 12), lineup, E._valueBuild).rostered, W2 = R.curves(half, pos, two, lineup, E._valueBuild).rostered;
[["cbs", "half_12"], ["fantasycalc", "half_12_qb1"], ["fantasypros", "half_12"], ["usatoday", "half_12"]].forEach(([n, c]) => {
  const C = d.sources[n].combos[c], l1 = {}, l2 = {}, P = { ...pos };
  const take = (o, to) => Object.entries(o).forEach(([s, v]) => { const p = info[d.player_keys[s]]; if (p && /^(QB|RB|WR|TE)$/.test(p.pos)) { const k = D.normName(p.name) + "|" + p.pos; P[k] = p.pos; to[k] = Number(v); } });
  take(C.native, l1); take(C.native, l2); take(C.native_superflex, l2);
  const line = (l, W, p) => { const v = Object.keys(l).filter((k) => P[k] === p).map((k) => l[k]).sort((a, b) => b - a); return v[Math.min(W[p], v.length - 1)]; };
  const floor = Object.fromEntries(["QB", "RB", "WR", "TE"].map((p) => [p, line(l1, W1, p)]));
  const got = R.restate({ list: l1, floor, pos: P, points: half, from, league: two, lineup, build: E._valueBuild }).prices, z = line(l2, W2, "QB");
  const own = Object.keys(l2).filter((k) => P[k] === "QB").map((k) => Math.max(0, l2[k] - z)).sort((a, b) => b - a), m = Object.keys(got).filter((k) => P[k] === "QB").map((k) => Math.max(0, got[k] - floor.QB)).sort((a, b) => b - a);
  console.log(" ", n.padEnd(12), "own", top(own, 6), top(own, 12), "| method", top(m, 6), top(m, 12));
});
