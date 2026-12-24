// Rival bid calibration for the auction simulator (JEG-1979). Joins a
// real auction's results page to the simulator's market bands and grids the
// rivals' cash reserve and dollar noise (draft_sim.mjs RIVAL_BIDS).
//
// Fit on the cheap bands only (FIT_BANDS). The $15-35 and $35+ bands are held
// out: reported, never scored.
//
// Usage:
//   node tools/draft_noise_calibrate.mjs --fp fp.json --vegas vegas.json \
//     --espn espn.json --ecr-dir <dir> \
//     --paste tests/fixtures/draft_auction_paste/uso_xviii_2026_raw.txt \
//     [--reserve 0,2,4] [--dollar 0,1.5,3] [--drafts 20] [--seed 101] > noise.json
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { buildPrices, ecrRanks, espnTable } from "./draft_backtest.mjs";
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
  const league = JSON.parse(fs.readFileSync(path.join(ROOT, "tools", "draft_leagues", "uso-season-xviii-2026.json"), "utf8"));
  const prices = buildPrices({ league, fp: JSON.parse(fs.readFileSync(a.fp, "utf8")),
    vegas: JSON.parse(fs.readFileSync(a.vegas, "utf8")), espn: espnTable(JSON.parse(fs.readFileSync(a.espn, "utf8"))),
    ecr: ecrRanks(path.join(a["ecr-dir"], "ecr_half.html")) });
  const rows = Object.entries(prices.players).map(([key, p]) => ({ player_key: key, name: p.name, pos: p.pos, team: "" }));
  const res = A.parse(fs.readFileSync(a.paste, "utf8"), rows, { budget: league.budget });
  const sales = res.sales.filter(s => prices.players[String(s.key)]).map(s => ({ key: String(s.key), price: Number(s.price) }));
  const real = salesByBand(sales, prices.market);
  const drafts = Number(a.drafts || 20), seed = Number(a.seed || 101);
  const policy = POLICIES.find(p => p.name === "B");
  const grid = [];
  list(a.reserve, "0,2,4,6").forEach(reserve => list(a.dollar, "0,1,2,3").forEach(dollarSd => {
    const rivalBids = { ...OLD_RIVAL_BIDS, dollarSd, reserve };
    const bands = simBands(Array.from({ length: drafts }, (_, d) => simulate({ prices, league, policy, draft: d, seed, rivalBids })));
    grid.push({ reserve, dollarSd, score: fitScore(bands, real), bands });
  }));
  grid.sort((x, y) => x.score - y.score);
  process.stdout.write(JSON.stringify({ drafts, seed, fitBands: FIT_BANDS, unread: res.unread.length, real, best: grid[0], grid }, null, 1));
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname)) main();
