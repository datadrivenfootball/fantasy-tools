// Rival bid calibration for the auction simulator (JEG-1979). Joins a
// real auction's results page to the simulator's market bands and grids the
// rivals' cash reserve, dollar noise and liking chance (draft-mock.js
// EVEN_RIVAL_BIDS and VARIED_RIVAL_BIDS). Also compares late cash (max bids by
// sale count) and splits the unpriced band by whether ESPN lists a value
// (JEG-2111).
//
// Fit on the cheap bands only (FIT_BANDS). The $15-35 and $35+ bands are held
// out: reported, never scored.
//
// Usage:
//   node tools/draft_noise_calibrate.mjs --fp fp.json --vegas vegas.json \
//     --espn espn.json --ecr-dir <dir> \
//     --paste tests/fixtures/draft_auction_paste/uso_xviii_2026_raw.txt \
//     [--reserve 0,2,4] [--dollar 0,1.5,3] [--varied 0,1] [--like 0,0.3]
//     [--drafts 20] [--seed 101] > noise.json
//
// Another real auction, e.g. a keeper league: replace --paste with
//   --league league.json --sales sales.json   [{name, price, keeper, team}]
// team is a 0-based number, needed on keepers only. With no sale order there
// is no late cash to compare. Such files stay out of the repo.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { buildPrices, ecrRanks, espnTable, normName } from "./draft_backtest.mjs";
import { BANDS, OLD_RIVAL_BIDS, POLICIES, bandOf, simulate } from "./draft_sim.mjs";

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const A = require(path.join(ROOT, "app", "draft", "auction-paste.js"));

export const FIT_BANDS = ["unpriced", "$1-5", "$5-15"];

// Real sales by market band: n, mean price and its standard error, the mean
// market price and the share sold at the minimum.
export function salesByBand(sales, market) {
  return Object.fromEntries(BANDS.map(([name], b) => {
    const s = sales.filter(x => bandOf(market[x.key]) === b);
    const n = s.length, mean = f => s.reduce((t, x) => t + f(x), 0) / n;
    if (!n) return [name, { n: 0, meanPrice: null, se: null, meanMarket: null, atMin: null }];
    const m = mean(x => x.price);
    return [name, { n, meanPrice: m, se: n > 1 ? Math.sqrt(s.reduce((t, x) => t + (x.price - m) ** 2, 0) / (n - 1) / n) : null,
      meanMarket: mean(x => market[x.key] || 0), atMin: mean(x => (x.price <= 1 ? 1 : 0)) }];
  }));
}

// Squared band errors in units of the real room's own standard error, over
// the fitted bands only.
export function fitScore(simBands, real, names = FIT_BANDS) {
  return names.reduce((t, b) => t + ((simBands[b].meanPrice - real[b].meanPrice) / real[b].se) ** 2, 0);
}

// The unpriced band in two: players ESPN still lists a value for, and the rest.
export function unpricedSplit(sales, prices) {
  const s = sales.filter(x => bandOf(prices.market[x.key]) === 0);
  const part = l => {
    const n = l.length, m = n ? l.reduce((t, x) => t + x.price, 0) / n : null;
    return { n, meanPrice: m, se: n > 1 ? Math.sqrt(l.reduce((t, x) => t + (x.price - m) ** 2, 0) / (n - 1) / n) : null };
  };
  return { espnValue: part(s.filter(x => prices.platform[x.key] > 0)), noPrice: part(s.filter(x => !(prices.platform[x.key] > 0))) };
}

// Every open team's max bid after each sale count, highest first, from a Yahoo
// results page. Skill players only, as in the simulator: what a team paid for
// K and DEF comes off its budget and slots up front.
export const CHECKPOINTS = [54, 81, 108, 135];
export function realMaxBids(text, { budget, slots }, at = CHECKPOINTS) {
  const rows = [...text.matchAll(/^\d+\.\t(.+?)\t\$(\d+)\t(.+)$/gm)]
    .map(m => ({ kdef: /- (K|DEF)\)/.test(m[1]), price: Number(m[2]), team: m[3].trim() }));
  const size = Object.values(slots).reduce((a, b) => a + b, 0), teams = {}, out = {};
  const pay = r => { teams[r.team].left -= r.price; teams[r.team].open -= 1; };
  rows.forEach(r => { teams[r.team] ||= { left: budget, open: size }; });
  rows.filter(r => r.kdef).forEach(pay);
  rows.filter(r => !r.kdef).forEach((r, i) => {
    pay(r);
    if (at.includes(i + 1)) out[i + 1] = Object.values(teams).filter(t => t.open > 0).map(t => t.left - t.open + 1).sort((a, b) => b - a);
  });
  return out;
}
// Mean of the three highest max bids still open; a missing team counts $0.
export const topThree = bids => [0, 1, 2].reduce((t, i) => t + ((bids && bids[i]) || 0), 0) / 3;

export function simBands(runs) {
  return Object.fromEntries(BANDS.map(([name], b) => {
    const sum = f => runs.reduce((t, r) => t + r.bands[b][f], 0);
    return [name, { sold: sum("n") / runs.length, meanPrice: sum("n") ? sum("paid") / sum("n") : null }];
  }));
}

function main() {
  const a = {};
  const argv = process.argv.slice(2);
  for (let i = 0; i < argv.length; i += 2) a[argv[i].replace(/^--/, "")] = argv[i + 1];
  const list = (v, d) => String(v ?? d).split(",").map(Number);
  const league = JSON.parse(fs.readFileSync(a.league || path.join(ROOT, "tools", "draft_leagues", "uso-season-xviii-2026.json"), "utf8"));
  const prices = buildPrices({ league, fp: JSON.parse(fs.readFileSync(a.fp, "utf8")),
    vegas: JSON.parse(fs.readFileSync(a.vegas, "utf8")), espn: espnTable(JSON.parse(fs.readFileSync(a.espn, "utf8"))),
    ecr: ecrRanks(path.join(a["ecr-dir"], `ecr_${league.ecr}.html`)) });
  let sales, unread, keepers = [], maxBids = {};
  if (a.sales) {
    const all = JSON.parse(fs.readFileSync(a.sales, "utf8")).map(s => ({ ...s, key: prices.byName.get(normName(s.name)), price: Number(s.price) }));
    const known = all.filter(s => s.key);
    unread = all.length - known.length;
    keepers = known.filter(s => s.keeper);
    if (keepers.some(k => !Number.isInteger(k.team))) throw new Error("every keeper needs a 0-based team number");
    sales = known.filter(s => !s.keeper);
  } else {
    const text = fs.readFileSync(a.paste, "utf8");
    const rows = Object.entries(prices.players).map(([key, p]) => ({ player_key: key, name: p.name, pos: p.pos, team: "" }));
    const res = A.parse(text, rows, { budget: league.budget });
    unread = res.unread.length;
    sales = res.sales.filter(s => prices.players[String(s.key)]).map(s => ({ key: String(s.key), price: Number(s.price) }));
    maxBids = realMaxBids(text, league);
  }
  const real = salesByBand(sales, prices.market);
  const drafts = Number(a.drafts || 20), seed = Number(a.seed || 101);
  const policy = POLICIES.find(p => p.name === "B");
  const grid = [];
  const checkpoints = Object.keys(maxBids).map(Number);
  list(a.reserve, "0,2,4,6").forEach(reserve => list(a.dollar, "0,1,2,3").forEach(dollarSd =>
    list(a.varied, "0").forEach(varied => list(a.like, "0").forEach(like => {
      const rivalBids = { ...OLD_RIVAL_BIDS, dollarSd, reserve, varied: !!varied, like };
      const runs = Array.from({ length: drafts }, (_, d) => simulate({ prices, league, policy, draft: d, seed, rivalBids, keepers, checkpoints }));
      const bands = simBands(runs);
      grid.push({ reserve, dollarSd, varied: !!varied, like, score: fitScore(bands, real), bands,
        unpricedSplit: unpricedSplit(runs.flatMap(r => r.saleLog), prices),
        topThree: Object.fromEntries(checkpoints.map(c => [c, runs.reduce((t, r) => t + topThree(r.maxBids[c]), 0) / drafts])) });
    }))));
  grid.sort((x, y) => x.score - y.score);
  process.stdout.write(JSON.stringify({ drafts, seed, fitBands: FIT_BANDS, unread, keepers: keepers.length, real,
    realUnpricedSplit: unpricedSplit(sales, prices), realMaxBids: maxBids, best: grid[0], grid }, null, 1));
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname)) main();
