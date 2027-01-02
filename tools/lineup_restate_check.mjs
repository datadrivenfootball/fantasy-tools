// JEG-2394: tests the switched-off lineup adjustment (app/shared-value/lineup-restate.js) on published lists.
// Plan and pass marks: docs/draft-tool/learnings/2027-01-01-jeg-2394-lineup-prices-plan.md. Changes no price.
//
//   node tools/lineup_restate_check.mjs --fetch DIR   downloads the public lists into DIR (keep it out of the repo)
//   node tools/lineup_restate_check.mjs --dir DIR     prints the result tables
//   add --bundle B.json (from tools/draft_bundle.mjs) to read DDF's own projections in place of ESPN's
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { ESPN_FILTER, ESPN_URL, parseEspn, parseFpEcr } from "../supabase/functions/draft-pull/parse.js";

const require = createRequire(import.meta.url);
const E = require("../app/draft/draft-engine.js"), C = require("../app/draft/draft-core.js"), D = require("../app/draft/draft-data.js");
const R = require("../app/shared-value/lineup-restate.js");
const arg = (n) => { const i = process.argv.indexOf("--" + n); return i < 0 ? null : process.argv[i + 1]; };
const SEASON = 2026, SKILL = ["QB", "RB", "WR", "TE"];
const FP = "https://www.fantasypros.com/nfl/rankings/";
const FILES = { "espn.json": [ESPN_URL(SEASON), { "X-Fantasy-Filter": ESPN_FILTER }], "espn_settings.json": [ESPN_URL(SEASON).replace("kona_player_info", "mSettings")],
  "fp_one.html": [FP + "half-point-ppr-cheatsheets.php"], "fp_superflex.html": [FP + "half-point-ppr-superflex-cheatsheets.php"] };
if (arg("fetch")) {
  for (const [name, [url, headers]] of Object.entries(FILES)) {
    const r = await fetch(url, { headers: { "User-Agent": "Mozilla/5.0", ...(headers || {}) } });
    if (!r.ok) throw new Error(`${name}: HTTP ${r.status}`);
    fs.writeFileSync(path.join(arg("fetch"), name), await r.text());
    await new Promise((ok) => setTimeout(ok, 5000)); // FantasyPros' robots.txt asks for a pause
  }
  process.exit(0);
}
const read = (f) => fs.readFileSync(path.join(arg("dir"), f), "utf8");
const repo = (f) => JSON.parse(fs.readFileSync(new URL("../" + f, import.meta.url), "utf8"));
const lineup = E.preseasonLineup(repo("config/lineup_parameters.json"));
const doc = JSON.parse(read("espn.json")), settings = JSON.parse(read("espn_settings.json")).settings;

// The lineup ESPN's lists are made for, from its own default league.
const n = (id) => settings.rosterSettings.lineupSlotCounts[id] || 0;
const ESPN_LEAGUE = { teams: settings.size, slots: { QB: n(0), RB: n(2), WR: n(4), TE: n(6), FLEX: n(23), SUPERFLEX: n(7), K: n(17), DST: n(16), BN: n(20) } };
const POS = { 1: "QB", 2: "RB", 3: "WR", 4: "TE" }, STAT = { pass_yds: 3, pass_tds: 4, ints: 20, rush_yds: 24, rush_tds: 25, rec: 53, rec_yds: 42, rec_tds: 43, fum_lost: 72 };
const id = (name, pos) => D.normName(name) + "|" + pos;
const pos = {}, names = {}, proj = {}, one = {}, sf = {}, rankOne = {};
doc.players.forEach(({ player: p }) => {
  const ps = POS[p.defaultPositionId], r = p.draftRanksByRankType || {};
  if (!ps) return;
  const k = id(p.fullName, ps);
  pos[k] = ps; names[k] = p.fullName;
  const s = (p.stats || []).find((x) => x.seasonId === SEASON && x.statSourceId === 1 && x.statSplitTypeId === 0);
  if (s && s.stats) proj[k] = Object.fromEntries(Object.entries(STAT).map(([f, i]) => [f, s.stats[i] || 0]));
  if (r.PPR) { one[k] = r.PPR.auctionValue; rankOne[k] = r.PPR.rank; }
  if (r.SUPERFLEX) sf[k] = r.SUPERFLEX.auctionValue;
});
if (arg("bundle")) {
  Object.keys(proj).forEach((k) => delete proj[k]);
  JSON.parse(fs.readFileSync(arg("bundle"), "utf8")).players.forEach((p) => { if (p.proj && SKILL.includes(p.pos)) { const k = id(p.name, p.pos); pos[k] = p.pos; proj[k] = p.proj; } });
}
const pointsIn = (scoring) => Object.fromEntries(Object.entries(proj).map(([k, s]) => [k, E.fantasyPoints(s, E.SCORING_PRESETS[scoring]) / 17]));
const restate = (list, rank, league, scoring, floor = 1, from = ESPN_LEAGUE.slots) =>
  R.restate({ list, rank, floor, pos, points: pointsIn(scoring), from, league, lineup, build: E._valueBuild });
const withSlots = (league, slots) => ({ ...league, slots: { ...league.slots, ...slots } });

// ---- statistics over the players either list prices above $1
const f2 = (x) => (x == null || !isFinite(x) ? "-" : x.toFixed(2));
const mean = (a) => a.reduce((t, x) => t + x, 0) / a.length;
const score = (got, want, keys) => { const e = keys.map((k) => (got[k] || 0) - want[k]); return { n: e.length, rmse: Math.sqrt(mean(e.map((x) => x * x))), miss: mean(e), mae: mean(e.map(Math.abs)) }; };
const above = (l, ps) => Object.keys(l).filter((k) => pos[k] === ps).reduce((t, k) => t + Math.max(0, l[k] - 1), 0);
const row = (...c) => console.log("| " + c.join(" | ") + " |");

console.log(`ESPN's own league: ${JSON.stringify(ESPN_LEAGUE)}; projections for ${Object.keys(proj).length} players`);
const want = Object.fromEntries(Object.entries(sf).filter(([, v]) => v != null));
const pool = Object.keys(want).filter((k) => one[k] != null && (one[k] > 1 || want[k] > 1));
const methods = { today: one, method: restate(one, rankOne, withSlots(ESPN_LEAGUE, { QB: 2 }), "ppr").prices,
  "method, superflex spot": restate(one, rankOne, withSlots(ESPN_LEAGUE, { SUPERFLEX: 1 }), "ppr").prices, swap: want };
console.log("\n## ESPN one-QB list -> superflex list, 10 teams, PPR");
row("", "Position", "Players", "RMSE", "Average miss", "Mean absolute miss", "$ above $1", "ESPN superflex $ above $1"); row(..."--------".split("").map(() => "---"));
const S = {};
Object.entries(methods).forEach(([m, l]) => [...SKILL, "All"].forEach((ps) => {
  const keys = pool.filter((k) => ps === "All" || pos[k] === ps), s = score(l, want, keys), tot = (x) => (ps === "All" ? SKILL : [ps]).reduce((t, q) => t + above(x, q), 0);
  (S[m] = S[m] || {})[ps] = s;
  row(m, ps, s.n, f2(s.rmse), f2(s.miss), f2(s.mae), tot(l).toFixed(0), tot(want).toFixed(0));
}));
const t = S.today, g = S.method;
const marks = { "1 QB RMSE at most half of today's": g.QB.rmse <= t.QB.rmse / 2, "2 QB average miss within $3": Math.abs(g.QB.miss) <= 3, "3 QB mean absolute miss at most $5": g.QB.mae <= 5,
  "4 RB, WR and TE RMSE each no worse than today": ["RB", "WR", "TE"].every((p) => g[p].rmse <= t[p].rmse), "5 average miss over all players within $1": Math.abs(g.All.miss) <= 1 };
console.log("\n## Marks"); Object.entries(marks).forEach(([k, v]) => console.log(`${v ? "MET   " : "MISSED"} ${k}`));
if (process.argv.includes("--players")) {
  console.log("\n## By player: one-QB, method, ESPN superflex");
  SKILL.forEach((ps) => pool.filter((k) => pos[k] === ps).sort((a, b) => want[b] - want[a]).forEach((k) => console.log(ps, names[k].padEnd(24), one[k], f2(methods.method[k]), want[k])));
}

// ---- second check: charts in the repo with their own one-QB and two-QB values
console.log("\n## Trade charts, 12 teams, half PPR: QB share of the value above waivers");
row("Chart", "One-QB chart", "Shared engine today, one-QB chart at two QBs", "Method", "The chart's own two-QB values", "Method closer?"); row(..."------".split("").map(() => "---"));
const src = repo("data/fixtures/current/comparison-sources-data.json").sources, byKey = repo("data/fixtures/current/comparison-sources-data.json").player_keys;
const info = Object.fromEntries(repo("data/fixtures/current/players.json").players.map((p) => [p.player_key, p]));
const CHART = { teams: 12, slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, BN: 7 } }, CHART2 = withSlots(CHART, { QB: 2 });
const pts = pointsIn("half"), rostered = (L) => R.curves(pts, pos, L, lineup, E._valueBuild).rostered, W1 = rostered(CHART), W2 = rostered(CHART2);
const floors = (l, W) => Object.fromEntries(SKILL.map((p) => { const v = Object.keys(l).filter((k) => pos[k] === p).map((k) => l[k]).sort((a, b) => b - a); return [p, v.length ? v[Math.min(W[p], v.length - 1)] : 0]; }));
const share = (l, f) => { const s = SKILL.map((p) => Object.keys(l).filter((k) => pos[k] === p).reduce((q, k) => q + Math.max(0, l[k] - f[p]), 0)); return s[0] / s.reduce((a, b) => a + b, 0); };
let closer = 0, charts = 0;
[["cbs", "half_12"], ["fantasycalc", "half_12_qb1"], ["fantasypros", "half_12"], ["usatoday", "half_12"]].forEach(([name, combo]) => {
  const c = src[name].combos[combo], l1 = {}, l2 = {};
  const take = (from, to) => Object.entries(from).forEach(([slug, v]) => { const p = info[byKey[slug]]; if (p && SKILL.includes(p.pos)) { const k = id(p.name, p.pos); pos[k] = p.pos; to[k] = Number(v); } });
  take(c.native, l1); take(c.native, l2); take(c.native_superflex, l2);
  const fl = floors(l1, W1), got = R.restate({ list: l1, floor: fl, pos, points: pts, from: CHART.slots, league: CHART2, lineup, build: E._valueBuild }).prices;
  const a = share(l1, fl), b = share(l1, floors(l1, W2)), m = share(got, fl), w = share(l2, floors(l2, W2)), ok = Math.abs(m - w) < Math.abs(b - w);
  charts += 1; if (ok) closer += 1;
  row(name, ...[a, b, m, w].map((x) => (100 * x).toFixed(1) + "%"), ok ? "yes" : "no");
});
console.log(`MARK 6 ${closer >= 3 ? "MET" : "MISSED"}: closer on ${closer} of ${charts}`);

// ---- the draft board: Should sell before the first sale, half PPR, the board's own code
const toRows = (o) => ({ passing_yards: o.pass_yds, passing_tds: o.pass_tds, interceptions: o.ints, rushing_yards: o.rush_yds, rushing_tds: o.rush_tds, receptions: o.rec, receiving_yards: o.rec_yds, receiving_tds: o.rec_tds, fumbles_lost: o.fum_lost });
const bundle = D.assemble({ season: SEASON, pulls: ["espn", "fantasypros_ecr"].map((source) => ({ source, status: "ok", season: SEASON, pull_date: "2027-01-01" })),
  projections: Object.entries(proj).map(([k, o]) => ({ player_key: "p:" + k, player_name: names[k] || k.split("|")[0], position: k.split("|")[1], ...toRows(o) })),
  market: [...parseFpEcr(read("fp_one.html"), "HALF", SEASON).rows, ...parseEspn(doc, SEASON).rows] });
const sfRank = Object.fromEntries(parseFpEcr(read("fp_superflex.html"), "HALF", SEASON).rows.filter((r) => SKILL.includes(r.pos)).map((r) => [id(r.player_name, r.pos), r.rank_overall]));
function board(slots, teams, how) {
  const L = C.defaultLeague(); Object.assign(L.slots, slots);
  L.teams = Array.from({ length: teams }, (_, i) => ({ name: "Team " + (i + 1), budget: 200 }));
  const s = C.normalizeState(C.newState(L)), model = C.buildModel(bundle, s.league, s.overrides, repo("config/lineup_parameters.json"));
  if (how !== "today") {
    const ecr = {}, espn = {}, espnRank = {}, p2 = {}, curve = [];
    bundle.players.filter((p) => SKILL.includes(p.pos)).forEach((p) => {
      const k = id(p.name, p.pos); p2[p.key] = p.pos;
      const r = how === "swap" ? sfRank[k] : p.ecr.HALF && p.ecr.HALF.rank, d = how === "swap" ? sf[k] : p.espn.PPR;
      if (r != null) ecr[p.key] = r;
      if (d != null) { espn[p.key] = d; if (d > 0) curve.push(d); }
      if (rankOne[k] != null) espnRank[p.key] = rankOne[k];
    });
    let market = E.rankImpliedDollars(ecr, curve), platform = espn;
    if (how === "method") {
      const P = {}; bundle.players.forEach((p) => { const k = id(p.name, p.pos); if (pts[k] != null && p2[p.key]) P[p.key] = pts[k]; });
      const go = (list, rank) => R.restate({ list, rank, floor: 1, pos: p2, points: P, from: ESPN_LEAGUE.slots, league: model.league, lineup, build: E._valueBuild }).prices;
      market = go(market, ecr); platform = go(platform, espnRank);
    }
    const a = E.roomPrices(market, model.league), b = E.roomPrices(platform, model.league);
    model.prices = { ...model.prices, market: a.dollars, platform: b.dollars };
    if (a.published) model.prices.published = { market: a.published, platform: b.published }; else delete model.prices.published;
  }
  const b = C.board(s, model), es = C.engineState(s, model, b.derived), out = {};
  Object.keys(model.pos).filter((k) => SKILL.includes(model.pos[k])).forEach((k) => { out[id(model.players[k].name, model.pos[k])] = { pos: model.pos[k], sell: E.opponentModel(es, k, {}).clearing, bid: b.rows[k].buyLimit }; });
  return out;
}
const NAMED = ["Josh Allen|QB", "Joe Burrow|QB", "Patrick Mahomes|QB", "Baker Mayfield|QB", "Jahmyr Gibbs|RB", "Justin Jefferson|WR", "Puka Nacua|WR", "Trey McBride|TE"].map((x) => id(...x.split("|")));
const sums = (b) => SKILL.map((p) => Object.values(b).filter((r) => r.pos === p).reduce((q, r) => q + Math.max(0, (r.sell || 1) - 1), 0));
const show = (b, k) => (b[k] && b[k].sell != null ? "$" + Math.round(b[k].sell) : "-");
const shapes = [["Two QB", { QB: 2 }, 12], ["Superflex", { SUPERFLEX: 1 }, 12], ["Three WR", { WR: 3 }, 12], ["Two QB, 8 teams", { QB: 2 }, 8], ["Two QB, 14 teams", { QB: 2 }, 14]];
shapes.forEach(([label, slots, teams]) => {
  const qb = /QB|flex/i.test(label), hows = qb ? ["today", "method", "swap"] : ["today", "method"], b = hows.map((h) => board(slots, teams, h)), base = board({}, teams, "today");
  console.log(`\n## Should sell before the first sale: ${label}, ${teams} teams, half PPR`);
  row("Player", "One QB, today", ...hows); row("---", "---", ...hows.map(() => "---"));
  NAMED.forEach((k) => row(names[k] || k, show(base, k), ...b.map((x) => show(x, k))));
  SKILL.forEach((p, i) => row(`${p}: total above $1`, "$" + sums(base)[i].toFixed(0), ...b.map((x) => "$" + sums(x)[i].toFixed(0))));
  row("All", ...[base, ...b].map((x) => "$" + sums(x).reduce((a, c) => a + c, 0).toFixed(0)));
  const moved = Object.keys(b[0]).filter((k) => b[0][k].bid !== b[1][k].bid).length;
  console.log(`Bid to differs between today and the method for ${moved} players`);
});
[8, 10, 12, 14].forEach((teams) => { const a = board({}, teams, "today"), b = board({}, teams, "method"); console.log(`One QB, ${teams} teams: Should sell differs for ${Object.keys(a).filter((k) => a[k].sell !== b[k].sell).length} of ${Object.keys(a).length} players`); });
