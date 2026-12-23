// Rival nomination calibration for the auction simulator (JEG-1739). Reads a
// real auction's results page, in sale order (= nomination order), and
// measures where each nominated player ranked, in the order the simulator's
// rivals see (rivalOrder), among the skill players still unsold. Fits the
// simulator's two-exponential rank draw (draft_sim.mjs NOM_DRAW) by maximum
// likelihood.
//
// Usage:
//   node tools/draft_nom_calibrate.mjs --fp fp.json --vegas vegas.json \
//     --espn espn.json --ecr-dir <dir> \
//     --paste tests/fixtures/draft_auction_paste/uso_xviii_2026_raw.txt > nom.json
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { buildPrices, ecrRanks, espnTable } from "./draft_backtest.mjs";
import { rivalOrder } from "./draft_sim.mjs";

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const A = require(path.join(ROOT, "app", "draft", "auction-paste.js"));

// Ranks (0 = first in the rivals' order) of each nominated player among the
// unsold pool, ordered as the simulator's rivals order it (rivalOrder).
// The roster filter the simulator also applies is left out: the paste does
// not say who nominated. Players outside the pool are skipped.
export function nominationRanks(saleKeys, ordered) {
  let left = [...ordered];
  const ranks = [];
  saleKeys.forEach(k => {
    const i = left.indexOf(k);
    if (i === -1) return;
    ranks.push({ rank: i, poolSize: left.length });
    left = left.filter(x => x !== k);
  });
  return ranks;
}

// Truncated geometric probability of rank i with half-life h, pool n.
function geo(i, h, n) {
  const q = Math.exp(-Math.LN2 / h);
  return q ** i * (1 - q) / (1 - q ** n);
}

// Log-likelihood under the simulator's draw: with probability w a short
// half-life (the room's next star), else a long one (sleepers and fades).
export function logLik(ranks, { w, short, long }) {
  return ranks.reduce((t, r) => t + Math.log(w * geo(r.rank, short, r.poolSize) + (1 - w) * geo(r.rank, long, r.poolSize)), 0);
}

// Grid maximum likelihood; w = 1 is the single exponential.
export function fitMixture(ranks) {
  let best = { ll: -Infinity };
  for (let w = 0.05; w <= 1.0001; w += 0.05) {
    for (let short = 0.5; short <= 10; short += 0.5) {
      for (let long = 2; long <= 120; long += 2) {
        if (long <= short) continue;
        const m = { w: Math.round(w * 100) / 100, short, long };
        const ll = logLik(ranks, m);
        if (ll > best.ll) best = { ...m, ll };
      }
    }
  }
  return best;
}

export function fitSingle(ranks) {
  let best = { ll: -Infinity };
  for (let h = 0.5; h <= 200; h += 0.5) {
    const ll = logLik(ranks, { w: 1, short: h, long: h });
    if (ll > best.ll) best = { halfLife: h, ll };
  }
  return best;
}

function main() {
  const a = {};
  const argv = process.argv.slice(2);
  for (let i = 0; i < argv.length; i += 2) a[argv[i].replace(/^--/, "")] = argv[i + 1];
  const league = { teams: 12, budget: 200, minBid: 1, scoring: "yahoo_half", ecr: "half",
    slots: { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, K: 1, DST: 1, BN: 5 } };
  const prices = buildPrices({ league, fp: JSON.parse(fs.readFileSync(a.fp, "utf8")),
    vegas: JSON.parse(fs.readFileSync(a.vegas, "utf8")), espn: espnTable(JSON.parse(fs.readFileSync(a.espn, "utf8"))),
    ecr: ecrRanks(path.join(a["ecr-dir"], "ecr_half.html")) });
  const rows = Object.entries(prices.players).map(([key, p]) => ({ player_key: key, name: p.name, pos: p.pos, team: "" }));
  const res = A.parse(fs.readFileSync(a.paste, "utf8"), rows, { budget: 200 });
  const ranks = nominationRanks(res.sales.map(s => String(s.key)), rivalOrder(Object.keys(prices.players), prices));
  const fit = fitMixture(ranks), single = fitSingle(ranks);
  const bands = [[0, 0], [1, 2], [3, 9], [10, 19], [20, 49], [50, Infinity]];
  // Expected band shares under the fit, at each nomination's pool size.
  const expected = (lo, hi) => ranks.reduce((t, r) => {
    let p = 0;
    for (let i = lo; i <= Math.min(hi, r.poolSize - 1); i += 1) p += fit.w * geo(i, fit.short, r.poolSize) + (1 - fit.w) * geo(i, fit.long, r.poolSize);
    return t + p;
  }, 0) / ranks.length;
  const share = bands.map(([lo, hi]) => ({ band: `${lo}-${hi === Infinity ? "" : hi}`,
    observed: ranks.filter(r => r.rank >= lo && r.rank <= hi).length / ranks.length, fitted: expected(lo, hi) }));
  process.stdout.write(JSON.stringify({ sales: res.sales.length, ranked: ranks.length, unread: res.unread.length,
    mixture: fit, single, meanRank: ranks.reduce((t, r) => t + r.rank, 0) / ranks.length,
    medianRank: ranks.map(r => r.rank).sort((x, y) => x - y)[Math.floor(ranks.length / 2)],
    // The old rule (uniform among the top 3) could not reach a rank above 2.
    top3Share: ranks.filter(r => r.rank <= 2).length / ranks.length,
    bands: share, ranks: ranks.map(r => r.rank) }, null, 1));
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname)) main();
