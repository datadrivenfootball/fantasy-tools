// Draft tool Phase 0: seeded auction simulator (JEG-1667). Engine and tools
// only, no UI. Runs many 12-team auctions per push-floor policy with the same
// seeds (common random numbers), so policies differ only by our bids.
//
// Usage:
//   node tools/draft_sim.mjs --fp fp.json --vegas vegas.json --espn espn.json \
//     --ecr-dir <dir> [--actuals weekly_actuals.csv] [--drafts 200] [--seed 1] \
//     [--rivals varied|calibrated|old] > sim.json
//
// League: Jeremy's 2026 auction league settings (12 teams, half PPR with
// Yahoo scoring, QB/2RB/3WR/TE/FLEX/K/DEF/5 bench). Budget $200 is assumed.
// K and DEF are $1 slots: their $2 is taken off each budget up front.
// Prices: the engine's ours (by availability: Vegas prop per stat, else the
// FantasyPros projection, else market), market (FantasyPros 2026 ECR on
// ESPN's curve) and platform (ESPN 2026 values), all 2026 data.
//
// Rivals live in app/draft/draft-mock.js (JEG-2365), which the page can load:
// this file decides only what we bid and nominate, and scores the result.
// Each rival's limit for a player = room price now (engine opponent
// model, market/platform blend, inflated) x its own seeded noise (lognormal,
// sigma 0.2) x need (1 starting slot, 0.6 bench only), capped at its max bid
// and at what it lets itself spend with a reserve kept per other open slot.
// By default each rival draws its own reserve (mean $4) and likes some players
// (VARIED_RIVAL_BIDS; JEG-2111). --rivals calibrated keeps $4 for every rival
// (EVEN_RIVAL_BIDS, fitted to USO 2026 prices; JEG-1979).
// Rivals nominate by a two-exponential draw on rank among the players they
// can roster (NOM_DRAW, fitted to the USO 2026 auction's real nomination
// order by tools/draft_nom_calibrate.mjs; JEG-1739).
// Sale: the highest limit wins at the runner-up's limit + $1 (English
// auction); ties break by seed.
//
// We use the engine: nominations from nominationPlays, bids by policy:
//   walkaway  bid to walk-away on everyone (league price, no push logic)
//   A         walk-away on targets and neutrals, push floor A on fades
//   B         our roster value (buy limit) on everyone
//   C         B on targets; B plus bounded overreach (push floor C) otherwise
//   plan      the roster planner's breakeven (draft_planner.mjs, JEG-2288);
//             our nominations stay the engine's, so only the bid differs
//   agent     bids come from policy.agent({prices, me}) -> {bid(key), sale(sale)},
//             told of every sale (the Game plan test, draft_gameplan_room.mjs)
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { buildPrices, ecrRanks, espnTable } from "./draft_backtest.mjs";
import { realizedPoints } from "./draft_outcome.mjs";
import { createPlanner } from "./draft_planner.mjs";

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const E = require(path.join(ROOT, "app", "draft", "draft-engine.js"));
// The rivals, their constants and the seeded draws (JEG-2365): one definition,
// shared with the page's mock drafts.
const M = require(path.join(ROOT, "app", "draft", "draft-mock.js"));
export const { NOM_DRAW, rivalOrder, rankDraw, rivalCap, rivalReserve, uniform,
  OLD_RIVAL_BIDS, EVEN_RIVAL_BIDS, VARIED_RIVAL_BIDS, RIVAL_BID_MODELS, DEFAULT_RIVALS } = M;
const { TENDENCY_SIGMA, gauss, openTotal } = M;

// Policy = bid rule + which inflation factor sets our walk-away.
export const POLICIES = [
  { name: "walkaway-room", rule: "walkaway", factor: "room" },
  { name: "walkaway", rule: "walkaway", factor: "personal" },
  { name: "A", rule: "A", factor: "personal" },
  { name: "B", rule: "B", factor: "personal" },
  { name: "C", rule: "C", factor: "personal" },
  // Spend-down (JEG-1739): room + (personal - room) x share of our roster
  // filled, so we start on the room's factor and move to personal as we
  // fill. Tested with both the plain walk-away and push floor B, as is room
  // inflation under B.
  { name: "walkaway-spenddown", rule: "walkaway", factor: "spenddown" },
  { name: "B-room", rule: "B", factor: "room" },
  { name: "B-spenddown", rule: "B", factor: "spenddown" },
];
// Spend-down factor: the room factor at an empty roster, the personal
// factor at a full one, linear in the share of our slots filled.
export function spendDownFactor(room, personal, share) {
  if (room == null || personal == null) return personal ?? room;
  return room + (personal - room) * share;
}

// Price bands (market dollars) for the cheap-end diagnostics.
export const BANDS = [["unpriced", 0, 0], ["$1-5", 0, 5], ["$5-15", 5, 15], ["$15-35", 15, 35], ["$35+", 35, Infinity]];
export const bandOf = v => (!(v > 0) ? 0 : BANDS.findIndex(([, lo, hi], i) => i > 0 && v > lo && v <= hi));
const STARTERS = { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1 };
// The truth world (delta review of f0fcfb1): each player's true value is
// drawn first, around the mean of ours and market (lognormal, sigma 0.25);
// ours and market are then each an independent estimate of it (lognormal,
// sigma 0.2 each), and the draft runs on those estimates. The truth judge
// scores our lineup by the true values, so ours can be wrong and lose.
const TRUTH_SIGMA = 0.25, ESTIMATE_SIGMA = 0.2;

export function truthWorld(prices, seed, draft) {
  const ln = (sd, ...p) => Math.exp(sd * gauss(seed, draft, ...p) - sd * sd / 2);
  const truth = {}, ours = {}, market = {}, platform = {};
  Object.keys(prices.players).forEach(k => {
    const o = prices.ours[k] || 0, m = prices.market[k] || 0;
    const base = o && m ? (o + m) / 2 : (o || m);
    if (!base) return;
    truth[k] = base * ln(TRUTH_SIGMA, k, "truth");
    ours[k] = truth[k] * ln(ESTIMATE_SIGMA, k, "ours-est");
    market[k] = truth[k] * ln(ESTIMATE_SIGMA, k, "market-est");
    platform[k] = market[k];
  });
  return { ...prices, ours, market, platform, values: truth, truth };
}

// Best lineup value of a roster under one value map. slots: only for a league
// with RB/WR or WR/TE slots; every other one uses STARTERS.
export function starterValue(roster, pos, val, slots) {
  if (slots) {
    const list = roster.slice().sort((a, b) => (val[b] || 0) - (val[a] || 0)), at = E.fillLineup(slots, list.map(k => pos[k])).slots;
    return list.reduce((t, k, i) => t + (at[i] ? val[k] || 0 : 0), 0);
  }
  const byPos = { QB: [], RB: [], WR: [], TE: [] };
  roster.forEach(k => byPos[pos[k]] && byPos[pos[k]].push(k));
  Object.values(byPos).forEach(l => l.sort((a, b) => (val[b] || 0) - (val[a] || 0)));
  let total = 0;
  const left = [];
  ["QB", "RB", "WR", "TE"].forEach(p => {
    byPos[p].forEach((k, i) => { if (i < STARTERS[p]) total += val[k] || 0; else if (p !== "QB") left.push(k); });
  });
  left.sort((a, b) => (val[b] || 0) - (val[a] || 0)).slice(0, STARTERS.FLEX).forEach(k => { total += val[k] || 0; });
  return total;
}

// keepers: [{key, team, price}] already rostered; team is an index, rotated by
// draft so no seat always holds the same keepers. checkpoints: sale counts at
// which to record every open team's max bid (result.maxBids).
export function simulate({ prices: realPrices, league, policy: pol, draft, seed, teams = 12, truth = false, rivalBids = RIVAL_BID_MODELS[DEFAULT_RIVALS], keepers = [], checkpoints = [] }) {
  const prices = truth ? truthWorld(realPrices, seed, draft) : realPrices;
  const policy = pol.rule;
  const simLeague = { teams, budget: league.budget - (league.slots.K + league.slots.DST) * league.minBid,
    minBid: league.minBid, slots: { QB: 1, RB: 2, WR: league.slots.WR, TE: 1, FLEX: 1, BN: league.slots.BN } };
  const narrow = E.hasNarrowFlex(league.slots);
  if (narrow) Object.assign(simLeague.slots, { FLEX: league.slots.FLEX || 0, RBWR: league.slots.RBWR || 0, WRTE: league.slots.WRTE || 0 });
  const totalOurSlots = Object.values(simLeague.slots).reduce((a, b) => a + b, 0);
  const pos = Object.fromEntries(Object.entries(prices.players).map(([k, p]) => [k, p.pos]));
  const me = Math.floor(uniform(seed, draft, "me") * teams);
  // Every projected player is draftable; unpriced ones go for about $1.
  let state = { ...M.start({ league: simLeague, pos, me, seed, draft, rivalBids,
    prices: { ours: prices.ours, market: prices.market, platform: prices.platform, source: prices.source, ecrRank: prices.ecrRank },
    keepers: keepers.map(k => ({ key: k.key, price: k.price, team: (k.team + draft) % teams })) }),
  ourFactor: pol.factor,
  // Buy-limit options under test (JEG-2287); undefined = the board's rules.
  // A planner's benchWeight is its own; the engine's stays at its default, or the prices it plans on would move.
  upgradeRule: pol.upgradeRule, budgetRule: pol.budgetRule, benchWeight: policy === "plan" ? undefined : pol.benchWeight };
  const ours = { buys: [], pushWins: 0, aboveValue: 0, aboveValueDollars: 0, aboveWalkAway: 0, drained: 0 };
  const rivalSales = [];
  const sales = [];
  const maxBids = {};
  const planner = policy === "plan" ? createPlanner(prices, pos, { benchWeight: pol.benchWeight }) : null;
  const agent = policy === "agent" ? pol.agent({ prices, me }) : null;
  // Our bid for one player: {limit, mode, value, walkAway}.
  const ourBid = (key, cache) => {
    const mb = E.maxBid(state.teams[me], simLeague);
    let myCache = cache;
    if (pol.factor === "spenddown") {
      // The board reads personalFactor unless ourFactor is "room", so the
      // blend goes there. (Our own nominations, from nominationPlays,
      // still use the plain personal factor.)
      const share = (totalOurSlots - openTotal(state.teams[me])) / totalOurSlots;
      myCache = { ...cache, ours: { ...cache.ours,
        personalFactor: spendDownFactor(cache.ours.factor, cache.ours.personalFactor, share) } };
    }
    const pf = E.pushFloors(state, key, { cache: myCache });
    let limit;
    let mode = "buy";
    if (policy === "walkaway") limit = pf.walkAway;
    else if (policy === "A") { limit = pf.classification === "fade" ? (pf.pushFloor.A || 0) : pf.walkAway; mode = pf.classification === "fade" ? "push" : "buy"; }
    else if (policy === "B") limit = pf.buyLimit;
    else if (policy === "plan") limit = planner.breakeven(state, key, cache);
    else if (policy === "agent") limit = agent.bid(key);
    else { limit = pf.classification === "target" ? pf.buyLimit : (pf.pushFloor.C || 0); mode = (pf.pushFloor.C || 0) > pf.buyLimit ? "push" : "buy"; }
    // Bid level (JEG-2284): our limit times pol.scale, never past our max bid.
    if (pol.scale != null && pol.scale !== 1) limit = Math.min(mb, Math.round((limit || 0) * pol.scale));
    return { limit: Math.max(0, limit), mode, value: pf.rosterValue, walkAway: pf.walkAway };
  };
  while (state.nominator != null) {
    if (checkpoints.includes(sales.length)) {
      maxBids[sales.length] = state.teams.filter(t => openTotal(t) > 0).map(t => E.maxBid(t, simLeague)).sort((a, b) => b - a);
    }
    // With no play of our own to make, we nominate as a rival in our seat would.
    const play = state.nominator === me ? E.nominationPlays(state, { limit: 1 })[0] : null;
    const key = play ? play.key : M.nominationDraw(state, state.nominator);
    const live = M.liveFactors(state), cache = { ours: E.inflation(state, state.prices.ours), ...live };
    const mine = M.canBid(state, me, key) ? ourBid(key, cache) : null;
    const sale = M.auction(state, key, mine && mine.limit, live);
    const { price, bids } = sale, won = sale.winner === me;
    if (planner) planner.record(state, key, price, cache);
    if (agent) agent.sale({ key, team: sale.winner, price });
    state = M.record(state, sale);
    sales.push({ key, band: bandOf(realPrices.market[key]), price, ours: won });
    // We set the price: what the winner would have paid without us.
    if (!won && bids.length > 1 && bids[1].id === me) ours.drained += price - M.priceOf(bids.filter(b => b.id !== me), simLeague.minBid);
    if (won) {
      ours.buys.push({ key, price });
      // Not when we passed on our own nomination and nobody else bid ($1, no bid to judge).
      if (mine.limit >= simLeague.minBid) {
        if (price > mine.walkAway) ours.aboveWalkAway += 1;
        if (mine.mode === "push") ours.pushWins += 1;
        if (price > mine.value + 1e-9) { ours.aboveValue += 1; ours.aboveValueDollars += price - mine.value; }
      }
    } else {
      rivalSales.push({ key, price });
    }
  }
  const { rosters } = state;
  const roster = rosters[me];
  const vals = prices.values, startSlots = narrow ? simLeague.slots : undefined;
  // Independent judges: market dollars, and DDF Value with hidden noise.
  const marketVals = prices.market;
  const truthVals = prices.truth || {};
  // Realized judge (Jeremy, 2026-11-27: "Re-test on 2026 results"): the 2026
  // DDF Value of what each player actually scored (weeks 1-11 scaled to 17),
  // summed over the whole roster, so bench depth counts as well as starters.
  const realVals = prices.realized || {};
  return {
    starterValue: starterValue(roster, pos, vals, startSlots),
    starterMarket: starterValue(roster, pos, marketVals, startSlots),
    starterTruth: starterValue(roster, pos, truthVals, startSlots),
    rosterRealized: roster.reduce((t, k) => t + (realVals[k] || 0), 0),
    starterRealized: starterValue(roster, pos, realVals, startSlots),
    rosterMarket: roster.reduce((t, k) => t + (marketVals[k] || 0), 0),
    rosterValue: roster.reduce((t, k) => t + (vals[k] || 0), 0),
    starterDollars: starterValue(roster, pos, prices.ours, startSlots),
    unspent: state.teams[me].budgetLeft - Object.values(state.teams[me].open).reduce((a, b) => a + b, 0) * simLeague.minBid,
    pushWins: ours.pushWins,
    aboveValue: ours.aboveValue,
    aboveValueDollars: ours.aboveValueDollars,
    rivalOverpay: rivalSales.reduce((t, s) => t + (s.price - (prices.ours[s.key] || 0)), 0),
    drained: ours.drained,
    aboveWalkAway: ours.aboveWalkAway,
    filled: openTotal(state.teams[me]) === 0,
    openLeft: Object.fromEntries(Object.entries(state.teams[me].open).filter(([, v]) => v > 0)),
    // Every team's starters under each judge, for our rank in the room (JEG-2284).
    // rosters: every team's players, for the season judge (JEG-2288).
    rosters,
    me, room: rosters.map(x => ({ ours: starterValue(x, pos, vals, startSlots), market: starterValue(x, pos, marketVals, startSlots),
      truth: starterValue(x, pos, truthVals, startSlots), realized: starterValue(x, pos, realVals, startSlots) })),
    maxBids, saleLog: sales.map(({ key, price, ours: mine }) => ({ key, price, mine })),
    sales: sales.length, poolLeft: state.available.length,
    // Cheap-end diagnostics by real market band: players sold, dollars paid,
    // mean position in the sale order (0 = first sale, 1 = last), our buys.
    bands: BANDS.map((_, b) => {
      const s = sales.map((x, i) => ({ ...x, at: i / Math.max(1, sales.length - 1) })).filter(x => x.band === b);
      return { n: s.length, paid: s.reduce((t, x) => t + x.price, 0), at: s.reduce((t, x) => t + x.at, 0),
        oursN: s.filter(x => x.ours).length, oursPaid: s.filter(x => x.ours).reduce((t, x) => t + x.price, 0) };
    }),
  };
}

// Judges: ours and market score the real-price world; truth scores the
// truth world (a separate run with the same seeds).
export const JUDGES = { ours: "starterValue", market: "starterMarket", realized: "rosterRealized" };

// Mean and standard error of the per-draft difference a - b (same seeds).
function paired(a, b, f) {
  const d = a.map((r, i) => r[f] - b[i][f]);
  const m = d.reduce((t, x) => t + x, 0) / d.length;
  const sd = Math.sqrt(d.reduce((t, x) => t + (x - m) ** 2, 0) / Math.max(1, d.length - 1));
  return { mean: m, se: sd / Math.sqrt(d.length) };
}

function summarize(runs) {
  const mean = f => runs.reduce((t, r) => t + r[f], 0) / runs.length;
  const sd = f => { const m = mean(f); return Math.sqrt(runs.reduce((t, r) => t + (r[f] - m) ** 2, 0) / Math.max(1, runs.length - 1)); };
  return {
    drafts: runs.length,
    starterValue: mean("starterValue"), starterValueSd: sd("starterValue"),
    rosterValue: mean("rosterValue"), starterDollars: mean("starterDollars"),
    starterMarket: mean("starterMarket"), starterTruth: mean("starterTruth"), rosterMarket: mean("rosterMarket"),
    rosterRealized: mean("rosterRealized"), starterRealized: mean("starterRealized"),
    unspent: mean("unspent"), pushWins: mean("pushWins"),
    aboveValue: mean("aboveValue"), aboveValueDollars: mean("aboveValueDollars"),
    aboveWalkAway: mean("aboveWalkAway"), drained: mean("drained"),
    rivalOverpay: mean("rivalOverpay"),
    filledShare: runs.filter(r => r.filled).length / runs.length,
    // Per draft: players sold, mean price, mean sale position, our buys.
    bands: Object.fromEntries(BANDS.map(([name], b) => {
      const sum = f => runs.reduce((t, r) => t + r.bands[b][f], 0);
      const n = sum("n");
      return [name, { sold: n / runs.length, meanPrice: n ? sum("paid") / n : null, meanAt: n ? sum("at") / n : null,
        oursBought: sum("oursN") / runs.length, oursPaid: sum("oursPaid") / runs.length }];
    })),
  };
}

function main() {
  const a = {};
  const argv = process.argv.slice(2);
  for (let i = 0; i < argv.length; i += 2) a[argv[i].replace(/^--/, "")] = argv[i + 1];
  const drafts = Number(a.drafts || 200), seed = Number(a.seed || 1);
  const league = { teams: 12, budget: 200, minBid: 1, scoring: "yahoo_half", ecr: "half",
    slots: { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, K: 1, DST: 1, BN: 5 } };
  const prices = buildPrices({ league, fp: JSON.parse(fs.readFileSync(a.fp, "utf8")),
    vegas: JSON.parse(fs.readFileSync(a.vegas, "utf8")), espn: espnTable(JSON.parse(fs.readFileSync(a.espn, "utf8"))),
    ecr: ecrRanks(path.join(a["ecr-dir"], "ecr_half.html")) });
  // Realized 2026 value for the realized judge, priced at this league.
  const keys = new Set(Object.keys(prices.players));
  const pts = realizedPoints(fs.readFileSync(a.actuals || path.join(ROOT, "data", "inputs", "weekly_actuals_2024_2026.csv"), "utf8"),
    "half_ppr", Number(a.weeks || 11), keys);
  const LINEUP = JSON.parse(fs.readFileSync(path.join(ROOT, "config", "lineup_parameters.json"), "utf8"));
  prices.realized = E.ddfDraftValues({ league, players: prices.players, projections: { realized: pts }, lineupConfig: LINEUP }).values;
  const rivals = a.rivals || DEFAULT_RIVALS, rivalBids = RIVAL_BID_MODELS[rivals];
  if (!rivalBids) throw new Error(`--rivals must be one of ${Object.keys(RIVAL_BID_MODELS).join(", ")}`);
  const results = {}, allRuns = {}, truthRuns = {}, truthResults = {};
  POLICIES.forEach(policy => {
    const runs = [], tr = [];
    for (let d = 0; d < drafts; d += 1) {
      runs.push(simulate({ prices, league, policy, draft: d, seed, rivalBids }));
      tr.push(simulate({ prices, league, policy, draft: d, seed, truth: true, rivalBids }));
    }
    allRuns[policy.name] = runs; truthRuns[policy.name] = tr;
    results[policy.name] = { ...summarize(runs), rule: policy.rule, factor: policy.factor };
    truthResults[policy.name] = summarize(tr);
  });
  // Every policy minus B, under every judge (paired by seed).
  const vsB = {};
  POLICIES.forEach(p => {
    vsB[p.name] = Object.fromEntries(Object.entries(JUDGES).map(([j, f]) => [j, paired(allRuns[p.name], allRuns.B, f)]));
    vsB[p.name].truth = paired(truthRuns[p.name], truthRuns.B, "starterTruth");
  });
  // Factor contrasts under the same rule, every judge (JEG-1739).
  const contrast = (a, b) => {
    const out = Object.fromEntries(Object.entries(JUDGES).map(([j, f]) => [j, paired(allRuns[a], allRuns[b], f)]));
    out.truth = paired(truthRuns[a], truthRuns[b], "starterTruth");
    return out;
  };
  const personalVsRoom = contrast("walkaway", "walkaway-room");
  const contrasts = {
    "walkaway: personal - room": personalVsRoom,
    "walkaway: spenddown - personal": contrast("walkaway-spenddown", "walkaway"),
    "walkaway: spenddown - room": contrast("walkaway-spenddown", "walkaway-room"),
    "B: personal - room": contrast("B", "B-room"),
    "B: spenddown - personal": contrast("B-spenddown", "B"),
    "B: spenddown - room": contrast("B-spenddown", "B-room"),
  };
  process.stdout.write(JSON.stringify({ generated: new Date().toISOString(), data: "2026 data", league,
    drafts, seed, rivals, rivalBids, tendencySigma: TENDENCY_SIGMA, truthSigma: TRUTH_SIGMA,
    estimateSigma: ESTIMATE_SIGMA, opponentDefaults: E.OPPONENT_DEFAULTS, results, truthResults, vsB,
    nomDraw: NOM_DRAW, personalVsRoom, contrasts }, null, 1));
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname)) main();
