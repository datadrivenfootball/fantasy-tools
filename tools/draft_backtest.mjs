// Draft tool Phase 0 backtest (JEG-1667): price error by position against
// real 2026 auctions. Reads local input files (kept out of the repo: they
// hold third-party data) and prints a JSON report.
//
// Usage:
//   node tools/draft_backtest.mjs --fp fp.json --vegas vegas.json \
//     --espn espn_2026.json --ecr-dir <dir with ecr_{standard,half,ppr}.html> \
//     [--auction name=file.json:league.json ...] > report.json
//
// Inputs:
//   fp     FantasyPros 2026 season projections, one snapshot: [{key, name,
//          pos, team, pass_yds, pass_tds, ints, rush_yds, rush_tds, rec,
//          rec_yds, rec_tds, fum_lost}]
//   vegas  2026 season prop lines: [{name, team, market, line}]
//   espn   ESPN kona_player_info for 2026 (platform values, AAV)
//   ecr    FantasyPros 2026 draft ECR pages (ecrData embedded in the HTML)
//   auction  [{name, price, keeper}] sales, with a league JSON
//            {teams, budget, minBid, scoring, slots}
//
// Predictors, each priced for the auction's league before any sale:
//   ours      DDF draft value in $, by source availability (Vegas prop per
//             stat, else FP projection, else FP ECR market), not averaged
//   market    FP ECR mapped onto ESPN's published dollar curve
//   platform  ESPN's published auction values
// The player set and prices are the board's (2026-11-30): the inputs become
// the rows the board reads, DraftData.assemble joins them (market-only
// players included, two books averaged), and buildPrices mirrors
// draft-core buildModel (tests/test_draft_engine.py BoardEqualsBacktest).
// Keepers are treated as already sold: predictions are inflated by the
// draft-start inflation of each price map (engine.inflation).
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { parseEspn, parseFpEcr, SEASON } from "../supabase/functions/draft-pull/parse.js";

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const E = require(path.join(ROOT, "app", "draft", "draft-engine.js"));
const DATA = require(path.join(ROOT, "app", "draft", "draft-data.js"));
const LINEUP = JSON.parse(fs.readFileSync(path.join(ROOT, "config", "lineup_parameters.json"), "utf8"));
const SKILL = ["QB", "RB", "WR", "TE"];

function args() {
  const a = process.argv.slice(2), out = { auction: [] };
  for (let i = 0; i < a.length; i += 2) {
    const k = a[i].replace(/^--/, "");
    if (k === "auction") out.auction.push(a[i + 1]); else out[k] = a[i + 1];
  }
  return out;
}
const readJson = f => JSON.parse(fs.readFileSync(f, "utf8"));

// Backtests and the outcome test price from the preseason snapshot only
// (Opus review of f47cb6739): the newest FP snapshot is mid-season
// (2026-10-05), which is what public.draft_projections_latest serves to the
// live tool. Export rows with their snapshot_date, e.g.
//   select f.snapshot_date, f.player_key as key, ... from
//   public.fp_season_projections f where f.snapshot_date = '2026-09-11'
//   select snapshot_date, player_name as name, team, market, line from
//   public.vegas_season_totals where snapshot_date = '2026-09-12'
// A row dated any other day is refused; rows with no date are assumed to be
// the preseason export and say so on stderr.
export const PRESEASON = { fp: "2026-09-11", vegas: "2026-09-12" };

export function checkSnapshot(rows, kind, want = PRESEASON[kind]) {
  const dates = new Set(rows.map(r => r.snapshot_date).filter(Boolean).map(d => String(d).slice(0, 10)));
  const wrong = [...dates].filter(d => d !== want);
  if (wrong.length) throw new Error(`${kind} rows are from ${wrong.join(", ")}; backtests use the preseason snapshot ${want}`);
  if (rows.some(r => !r.snapshot_date)) {
    return `${kind}: ${rows.filter(r => !r.snapshot_date).length} rows carry no snapshot_date; assumed ${want}`;
  }
  return null;
}

export function readPreseason(a) {
  const fp = readJson(a.fp), vegas = readJson(a.vegas);
  [checkSnapshot(fp, "fp"), checkSnapshot(vegas, "vegas")].filter(Boolean)
    .forEach(note => process.stderr.write(`Check: ${note}\n`));
  return { fp, vegas };
}

// Nicknames a source spells differently (checked by hand against FP names).
const NAME_ALIASES = { "kenny gainwell": "kenneth gainwell" };

export function normName(s) {
  const n = normBase(s);
  return NAME_ALIASES[n] || n;
}

function normBase(s) {
  return String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "")
    .replace(/[.'’]/g, "").replace(/-/g, " ").replace(/\b(jr|sr|ii|iii|iv|v)\b/g, "")
    .replace(/\s+/g, " ").trim();
}

// The JSON object starting at text[start] (string-aware brace matching).
function balancedObject(text, start) {
  let depth = 0, inStr = false, esc = false;
  for (let i = start; i < text.length; i += 1) {
    const c = text[i];
    if (inStr) { if (esc) esc = false; else if (c === "\\") esc = true; else if (c === '"') inStr = false; continue; }
    if (c === '"') inStr = true;
    else if (c === "{") depth += 1;
    else if (c === "}" && --depth === 0) return text.slice(start, i + 1);
  }
  throw new Error("unbalanced JSON object");
}

// rows: the page as the daily pull stores it (draft_market_values rows).
export function ecrRanks(file) {
  const t = fs.readFileSync(file, "utf8");
  const m = /ecrData\s*=\s*/.exec(t);
  const d = JSON.parse(balancedObject(t, m.index + m[0].length));
  const out = new Map();
  d.players.filter(p => SKILL.includes(p.player_position_id))
    .forEach(p => out.set(normName(p.player_name), Number(p.rank_ecr)));
  return { ranks: out, lastUpdated: d.last_updated, year: d.year, scoring: d.scoring,
    rows: parseFpEcr(t, d.scoring, Number(d.year)).rows };
}

// The table (one item per player) feeds the AAV sales; table.rows carries
// the pull's rows (one per player per format) for buildPrices.
const ESPN_POS = { 1: "QB", 2: "RB", 3: "WR", 4: "TE", 5: "K", 16: "DST" };
export function espnTable(doc) {
  const table = doc.players.map(r => r.player).map(p => ({
    name: normName(p.fullName), pos: ESPN_POS[p.defaultPositionId],
    std: p.draftRanksByRankType?.STANDARD?.auctionValue ?? null,
    ppr: p.draftRanksByRankType?.PPR?.auctionValue ?? null,
    aav: p.ownership?.auctionValueAverage ?? null,
  }));
  table.rows = parseEspn(doc, SEASON).rows;
  return table;
}

const STAT_COLUMNS = { pass_yds: "passing_yards", pass_tds: "passing_tds", ints: "interceptions",
  rush_yds: "rushing_yards", rush_tds: "rushing_tds", rec: "receptions", rec_yds: "receiving_yards",
  rec_tds: "receiving_tds", fum_lost: "fumbles_lost" };
const ECR_FORMAT = { standard: "STD", half: "HALF", ppr: "PPR" };
const byText = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

// The board's player set from the backtest's inputs: the rows the board
// reads from Supabase, joined by DraftData.assemble (the board's own code).
// So a market-only player (an ECR or ESPN row with no projection) is a
// player here too, and two books' lines for one market are averaged.
export function boardBundle({ fp, vegas, espn, ecr }) {
  const projections = fp.map(r => Object.assign({ player_key: r.key, player_name: r.name, position: r.pos, team: r.team || "" },
    Object.fromEntries(Object.entries(STAT_COLUMNS).map(([k, col]) => [col, r[k]]))));
  // The board's query order: source, scoring, source_player_id.
  const market = [...((ecr && ecr.rows) || []), ...((espn && espn.rows) || [])]
    .sort((a, b) => byText(a.source, b.source) || byText(a.scoring, b.scoring) || byText(a.source_player_id, b.source_player_id));
  const lines = vegas.map(v => ({ player_key: v.player_key ?? null, player_name: v.name, market: v.market, line: v.line }));
  return DATA.assemble({ projections, market, vegas: lines });
}

// Prices for one league, shaped line for line as app/draft/draft-core.js
// buildModel shapes the board's (mirrored, not imported: buildModel has no
// vegasScale switch). tests/test_draft_engine.py BoardEqualsBacktest pins
// the two equal.
export function buildPrices({ league, fp, vegas, espn, ecr, vegasScale }) {
  const bundle = boardBundle({ fp, vegas, espn, ecr });
  // league.ecr names the published format closest to the league's scoring
  // (the board: rec 0.75+ PPR, 0.25+ Half); ESPN publishes STD and PPR only.
  const fmt = ECR_FORMAT[league.ecr] || "PPR", efmt = league.ecr === "standard" ? "STD" : "PPR";
  const players = {}, byName = new Map(), proj = {}, vegasStats = {}, ecrByKey = {}, platformRaw = {}, curve = [];
  let marketOnly = 0;
  bundle.players.forEach(p => {
    if (!SKILL.includes(p.pos)) return;
    players[p.key] = { pos: p.pos, name: p.name };
    if (!byName.has(normName(p.name))) byName.set(normName(p.name), p.key);
    if (p.proj) proj[p.key] = p.proj; else marketOnly += 1;
    if (p.vegas) { const s = E.vegasStatLine(p.vegas, p.proj); if (s) vegasStats[p.key] = s; }
    if (p.ecr[fmt] && p.ecr[fmt].rank != null) ecrByKey[p.key] = p.ecr[fmt].rank;
    const d = p.espn[efmt];
    if (d != null) { platformRaw[p.key] = d; if (d > 0) curve.push(d); }
  });
  const fpMarketRaw = E.rankImpliedDollars(ecrByKey, curve);
  const build = E.ddfDraftValues({ league, players, projections: { fp: proj }, vegas: vegasStats,
    markets: { fp_ecr: fpMarketRaw }, lineupConfig: LINEUP, vegasScale });
  return {
    players, byName, values: build.values,
    ours: E.ourPrices(build, league),
    market: E.roomPrices(fpMarketRaw, league).dollars,
    platform: E.roomPrices(platformRaw, league).dollars,
    // FP ECR rank by key: the simulator's rivals order players the dollar
    // curves leave unpriced by it (JEG-1739).
    ecrRank: ecrByKey,
    method: build.pipeline.method, source: build.source, sourceCounts: build.counts,
    vegasFactors: build.vegasFactors, vegasFactorN: build.vegasFactorN,
    vegasFactorBasis: build.vegasFactorBasis, vegasFactorPooledN: build.vegasFactorPooledN,
    coverage: { fp: Object.keys(proj).length, marketOnly, vegas: Object.keys(vegasStats).length,
      ecr: Object.keys(ecrByKey).length, platform: Object.keys(platformRaw).length },
  };
}

// scale: multiply predictions by this before scoring (1 = raw dollars).
function summarize(rows, field, scale = 1) {
  const byPos = {};
  rows.forEach(r => {
    const e = r[field] * scale - r.actual;
    const s = (byPos[r.pos] ||= { n: 0, abs: 0, bias: 0 });
    s.n += 1; s.abs += Math.abs(e); s.bias += e;
    const t = (byPos.ALL ||= { n: 0, abs: 0, bias: 0 });
    t.n += 1; t.abs += Math.abs(e); t.bias += e;
  });
  const out = {};
  Object.entries(byPos).forEach(([p, s]) => { out[p] = { n: s.n, mae: s.abs / s.n, bias: s.bias / s.n }; });
  return out;
}

// A saved sale's player key, or undefined (unmatched). An unread sale
// (unread: true, from the paste tool) is never looked up by name: the paste
// already found no single player for it (Opus review of aa52d6dc6).
export function saleKey(sale, byName) {
  return sale.unread ? undefined : byName.get(normName(sale.name));
}

function backtest(name, sales, league, inputs) {
  const prices = buildPrices({ league, ...inputs });
  const sh = E.leagueShape(league);
  const matched = [], unmatched = [], keepers = [];
  sales.forEach(s => {
    const k = saleKey(s, prices.byName);
    const row = { key: k, name: s.name, price: Number(s.price), keeper: !!s.keeper };
    if (row.keeper) keepers.push(row);
    if (!k) { if (!row.keeper) unmatched.push(s.name); return; }
    row.pos = prices.players[k].pos;
    if (!row.keeper) matched.push(row);
  });
  // Draft-start state: keepers sold; every other slot open.
  const keptMoney = keepers.reduce((t, r) => t + r.price, 0);
  const state = {
    league, me: "room",
    teams: [{ id: "room", budgetLeft: sh.teams * sh.budget - keptMoney,
      open: { BN: sh.teams * sh.valuedSlotsPerTeam - keepers.length, K: sh.teams * sh.slots.K, DST: sh.teams * sh.slots.DST } }],
    available: Object.keys(prices.players).filter(k => !keepers.some(r => r.key === k)),
    pos: Object.fromEntries(Object.entries(prices.players).map(([k, p]) => [k, p.pos])),
  };
  const factors = {};
  const rows = matched.map(r => ({ name: r.name, pos: r.pos, actual: r.price, src: prices.source[r.key] || null }));
  ["ours", "market", "platform"].forEach(f => {
    const inf = E.inflation(state, prices[f]);
    factors[f] = inf.factor;
    matched.forEach((r, i) => {
      const p = prices[f][r.key];
      rows[i][f] = p ? E.inflatedPrice(p, inf.factor, sh.minBid) : sh.minBid;
    });
  });
  return { name, league, method: prices.method, sourceCounts: prices.sourceCounts, coverage: prices.coverage,
    sales: sales.length, keepers: keepers.length, keeperDollars: keptMoney,
    scored: rows.length, unmatched, inflationAtStart: factors,
    error: Object.fromEntries(["ours", "market", "platform"].map(f => [f, summarize(rows, f)])),
    // Shape only: each predictor scaled so its total over the scored players
    // equals what the room paid for them (removes a level mismatch).
    errorScaled: Object.fromEntries(["ours", "market", "platform"].map(f => {
      const paid = rows.reduce((t, r) => t + r.actual, 0), pred = rows.reduce((t, r) => t + r[f], 0);
      return [f, summarize(rows, f, pred > 0 ? paid / pred : 1)];
    })),
    rows };
}

function main() {
  const a = args();
  const { fp, vegas } = readPreseason(a);
  const espn = espnTable(readJson(a.espn));
  const ecrFor = sc => ecrRanks(path.join(a["ecr-dir"], `ecr_${sc}.html`));
  const reports = [];
  a.auction.forEach(spec => {
    const [name, rest] = spec.split("=");
    const [salesFile, leagueFile] = rest.split(":");
    const league = readJson(leagueFile);
    reports.push(backtest(name, readJson(salesFile), league,
      { fp, vegas, espn, ecr: ecrFor(league.ecr) }));
  });
  // ESPN average auction values: the mean price across real 2026 ESPN
  // auctions, in ESPN's default auction league (10 teams, $200, PPR).
  const espnLeague = { teams: 10, budget: 200, minBid: 1, scoring: "ppr", ecr: "ppr",
    slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DST: 1, BN: 7 } };
  const aavSales = espn.filter(p => SKILL.includes(p.pos) && p.aav >= 1)
    .map(p => ({ name: p.name, price: p.aav, keeper: false }));
  const espnRep = backtest("ESPN 2026 average auction values", aavSales, espnLeague,
    { fp, vegas, espn, ecr: ecrFor("ppr") });
  // ESPN's published values against ESPN's own rooms is not an independent
  // test (rooms anchor on the values shown), so the platform column is left out.
  delete espnRep.error.platform; delete espnRep.errorScaled.platform;
  reports.push(espnRep);
  const ecrMeta = ["standard", "half", "ppr"].map(sc => { const e = ecrFor(sc); return { scoring: e.scoring, year: e.year, lastUpdated: e.lastUpdated }; });
  process.stdout.write(JSON.stringify({ generated: new Date().toISOString(), data: "2026 data", ecr: ecrMeta,
    curveNote: "ours (market chart) and market map FantasyPros ranks onto ESPN's published dollar curve, so against ESPN's own average prices they are not independent of ESPN",
    reports }, null, 1));
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname)) main();
