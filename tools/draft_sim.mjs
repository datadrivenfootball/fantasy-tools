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
// Rivals: each rival's limit for a player = room price now (engine opponent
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
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { buildPrices, ecrRanks, espnTable } from "./draft_backtest.mjs";
import { realizedPoints } from "./draft_outcome.mjs";
import { createPlanner, planSlot } from "./draft_planner.mjs";

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const E = require(path.join(ROOT, "app", "draft", "draft-engine.js"));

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
// Rival nomination draw over rank (0 = first in rivalOrder among players the
// nominator can roster): with probability w, P(i) ~ 2^(-i / short) (the
// room's next star), else P(i) ~ 2^(-i / long) (sleepers, fades, roster
// fillers). Fitted by maximum likelihood to the 159 skill-player
// nominations of the USO 2026 auction (tools/draft_nom_calibrate.mjs,
// 2026-12-16): log-likelihood -568.0 against -604.6 for one exponential
// (half-life 11.5). One league, one season.
export const NOM_DRAW = { w: 0.85, short: 5.5, long: 46 };

// The order rivals see: market dollars, then platform dollars, then FP ECR
// rank. Both dollar curves stop near the 120th player, so without the ECR
// rank the cheap end would be ordered by key, i.e. at random.
export function rivalOrder(keys, prices) {
  const m = k => prices.market[k] || 0, p = k => prices.platform[k] || 0;
  const r = k => (prices.ecrRank && prices.ecrRank[k] != null ? prices.ecrRank[k] : Infinity);
  return [...keys].sort((a, b) => m(b) - m(a) || p(b) - p(a) || r(a) - r(b) || (a < b ? -1 : a > b ? 1 : 0));
}

// Index drawn from ranked candidates 0..n-1 with weight 2^(-i / halfLife),
// for a uniform u in [0, 1).
export function rankDraw(n, u, halfLife) {
  if (n <= 0) return -1;
  const q = Math.exp(-Math.LN2 / halfLife);
  let left = u * (1 - q ** n) / (1 - q);
  for (let i = 0; i < n; i += 1) { left -= q ** i; if (left < 0) return i; }
  return n - 1;
}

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
// How rivals bid (JEG-1979). A rival's limit is
//   need x (room price x lognormal(sigma) x tendency + normal(dollarSd)),
// raised to what he set aside for one slot if he likes the player (like),
// and capped by his max bid and by rivalCap(his reserve).
//   sigma     relative spread of opinion, the same at every price
//   dollarSd  whole-dollar spread on top; 0, see below
//   reserve   dollars a rival keeps back for each other open slot, on average
//   varied    each rival draws his own reserve per draft (exponential with
//             that mean: many keep little, a few keep a lot); false = all equal
//   like      chance that a rival likes a given player and will pay up to one
//             slot's reserve for him, whatever the published price
// The cheap end was a cash problem, not a noise problem: with no reserve half
// the rivals are down to a $1-2 max bid when most $1-5 players come up, and
// no noise can lift a bid past that. reserve 4 is fitted to the unpriced,
// $1-5 and $5-15 bands of the USO 2026 auction (109 sales) by
// tools/draft_noise_calibrate.mjs, 2026-12-23; 3.75 fits about as well. With
// the reserve in place a dollarSd of 1.5 fits no better, so it stays 0.
// VARIED_RIVAL_BIDS (JEG-2111, 2026-12-26): with one equal reserve the top
// rivals still held $13-16 bids after 135 sales (USO $2-4) and players with no
// price anywhere sold for $1. Varying the reserve fixes the first, like the
// second. Closer to both real auctions, and the default since 2026-12-26
// (Jeremy): see docs/draft-tool/engine.md, "Reserves that vary by rival".
export const OLD_RIVAL_BIDS = { sigma: 0.2, dollarSd: 0, reserve: 0, varied: false, like: 0 }; // before JEG-1979
export const EVEN_RIVAL_BIDS = { ...OLD_RIVAL_BIDS, reserve: 4 };
export const VARIED_RIVAL_BIDS = { ...EVEN_RIVAL_BIDS, varied: true, like: 0.3 };
export const RIVAL_BID_MODELS = { old: OLD_RIVAL_BIDS, calibrated: EVEN_RIVAL_BIDS, varied: VARIED_RIVAL_BIDS };
export const DEFAULT_RIVALS = "varied";
// Bots are not the engine's opponent model (review of f662c66): each bot has
// its own market/platform blend (uniform 0-1; the model assumes 0.5) and its
// own position tendencies (lognormal, sigma 0.1), drawn per draft.
const TENDENCY_SIGMA = 0.1;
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

// Deterministic per-(draft, team, player) random numbers: the same rival
// noise in every policy.
function hash32(str) {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < str.length; i += 1) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
  return h >>> 0;
}
function mulberry32(a) {
  return () => {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
export const uniform = (...parts) => mulberry32(hash32(parts.join("|")))();
function gauss(...parts) {
  const u1 = Math.max(1e-12, uniform(...parts, "a")), u2 = uniform(...parts, "b");
  return Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
}

// Inverse standard normal (Acklam's rational approximation, |error| < 1.2e-9).
function invNorm(p) {
  const a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239];
  const b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572];
  const c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783];
  const d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416];
  const lo = 0.02425;
  if (p < lo) { const q = Math.sqrt(-2 * Math.log(p)); return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1); }
  if (p > 1 - lo) return -invNorm(1 - p);
  const q = p - 0.5, r = q * q;
  return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
}
// Expected second-largest of n standard normals (Blom). Rival noise is
// shifted down by this so the expected runner-up limit equals the room price:
// rooms pay about market on average (backtest), not market plus the noise.
function runnerUpShift(n) {
  return n >= 2 ? invNorm((n - 1 - 0.375) / (n + 0.25)) : 0;
}

// The most a rival lets himself bid: he keeps `reserve` dollars for each other
// open slot. Once he is short of that he spreads what is left evenly over his
// open slots. reserve 0 leaves only the league's max bid.
// Whole dollars only, so a fractional reserve (a calibration candidate) can't
// put cents into bids and budgets.
export function rivalCap(budgetLeft, open, reserve) {
  if (!reserve) return Infinity;
  return Math.max(Math.floor(budgetLeft - reserve * (open - 1)), Math.floor(budgetLeft / open));
}

// One rival's reserve for a draft, from a uniform u in [0, 1).
export function rivalReserve(u, { reserve, varied }) {
  return varied ? -reserve * Math.log(1 - u) : reserve;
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
  const state = {
    league: simLeague, me,
    teams: Array.from({ length: teams }, (_, id) => ({ id, budgetLeft: simLeague.budget, open: { ...simLeague.slots } })),
    // Every projected player is draftable; unpriced ones go for about $1.
    available: Object.keys(prices.players),
    pos, prices: { ours: prices.ours, market: prices.market, platform: prices.platform, source: prices.source },
    ourFactor: pol.factor,
    // Buy-limit options under test (JEG-2287); undefined = the board's rules.
    // A planner's benchWeight is its own; the engine's stays at its default, or the prices it plans on would move.
    upgradeRule: pol.upgradeRule, budgetRule: pol.budgetRule, benchWeight: policy === "plan" ? undefined : pol.benchWeight,
  };
  const rosters = Array.from({ length: teams }, () => []);
  state.myRoster = rosters[me];
  const ours = { buys: [], pushWins: 0, aboveValue: 0, aboveValueDollars: 0, aboveWalkAway: 0, drained: 0 };
  const rivalSales = [];
  const sales = [];
  const maxBids = {};
  const planner = policy === "plan" ? createPlanner(prices, pos, { benchWeight: pol.benchWeight }) : null;
  const reserves = state.teams.map(t => rivalReserve(uniform(seed, draft, t.id, "reserve"), rivalBids));
  // One more player for a team, already on its roster.
  const fill = (t, slot) => {
    if (!narrow) { t.open[slot] -= 1; return; }
    const has = rosters[t.id].slice().sort((a, b) => (prices.ours[b] || 0) - (prices.ours[a] || 0)).map(k => pos[k]);
    const line = E.fillLineup(simLeague.slots, has);
    Object.keys(t.open).forEach(s => { t.open[s] = simLeague.slots[s] - line.slots.filter(x => x === s).length; });
    t.open.BN -= line.slots.filter(x => !x).length;
    t.starts = line.starts;
    t.starting = has.filter((_, i) => line.slots[i]);
  };
  if (narrow) state.teams.forEach(t => { t.starts = E.fillLineup(simLeague.slots, []).starts; });
  let nominator = Math.floor(uniform(seed, draft, "first") * teams);
  const openTotal = t => Object.values(t.open).reduce((a, b) => a + b, 0);
  // A team that still has open slots but no player left who fits them can
  // neither nominate nor buy (a real league fills it from waivers).
  const canStillBuy = t => openTotal(t) > 0 && state.available.some(k => planSlot(t, pos[k]));
  keepers.forEach(k => {
    const t = state.teams[(k.team + draft) % teams];
    const slot = planSlot(t, pos[k.key]);
    t.budgetLeft -= k.price;
    rosters[t.id].push(k.key);
    fill(t, slot);
    state.available = state.available.filter(x => x !== k.key);
  });
  let guard = 0;
  while (state.teams.some(canStillBuy) && guard < 1000) {
    if (checkpoints.includes(sales.length)) {
      maxBids[sales.length] = state.teams.filter(t => openTotal(t) > 0).map(t => E.maxBid(t, simLeague)).sort((a, b) => b - a);
    }
    guard += 1;
    while (!canStillBuy(state.teams[nominator])) nominator = (nominator + 1) % teams;
    const nomTeam = state.teams[nominator];
    let key;
    if (nominator === me) {
      const plays = E.nominationPlays(state, { limit: 1 });
      key = plays.length ? plays[0].key : null;
    }
    if (!key) {
      const can = rivalOrder(state.available.filter(k => planSlot(nomTeam, pos[k])), prices);
      const h = uniform(seed, draft, guard, "nom-mix") < NOM_DRAW.w ? NOM_DRAW.short : NOM_DRAW.long;
      key = can[rankDraw(can.length, uniform(seed, draft, guard, "nom"), h)];
    }
    if (!key) break;
    const cache = { ours: E.inflation(state, state.prices.ours), market: E.inflation(state, state.prices.market),
      platform: E.inflation(state, state.prices.platform) };
    const model = E.opponentModel(state, key, { cache });
    const bids = [];
    const nRivals = state.teams.filter(t => t.id !== me && openTotal(t) > 0 && planSlot(t, pos[key])).length;
    const shift = runnerUpShift(nRivals);
    state.teams.forEach(t => {
      if (openTotal(t) === 0 || !planSlot(t, pos[key])) return;
      const mb = E.maxBid(t, simLeague);
      if (mb < simLeague.minBid) return;
      let limit;
      let mode = "buy";
      if (t.id === me) {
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
        const row = pf;
        if (policy === "walkaway") limit = row.walkAway;
        else if (policy === "A") { limit = pf.classification === "fade" ? (pf.pushFloor.A || 0) : row.walkAway; mode = pf.classification === "fade" ? "push" : "buy"; }
        else if (policy === "B") limit = pf.buyLimit;
        else if (policy === "plan") limit = planner.breakeven(state, key, cache);
        else { limit = pf.classification === "target" ? pf.buyLimit : (pf.pushFloor.C || 0); mode = (pf.pushFloor.C || 0) > pf.buyLimit ? "push" : "buy"; }
        // Bid level (JEG-2284): our limit times pol.scale, never past our max bid.
        if (pol.scale != null && pol.scale !== 1) limit = Math.min(mb, Math.round((limit || 0) * pol.scale));
        bids.push({ id: t.id, limit: Math.max(0, limit), mode, value: pf.rosterValue, walkAway: pf.walkAway });
      } else {
        const need = E.needFactor(t, pos[key]);
        const noise = Math.exp(rivalBids.sigma * (gauss(seed, draft, t.id, key) - shift));
        const blend = uniform(seed, draft, t.id, "blend");
        const tend = Math.exp(TENDENCY_SIGMA * gauss(seed, draft, t.id, pos[key], "tend"));
        const mk = E.inflatedPrice(prices.market[key], cache.market.factor, simLeague.minBid);
        const pl = E.inflatedPrice(prices.platform[key], cache.platform.factor, simLeague.minBid);
        const room = mk != null && pl != null ? mk * (1 - blend) + pl * blend : (mk ?? pl ?? simLeague.minBid);
        // Math.round (vs floor) spreads bids on cheap players across a 2-unit
        // range instead of collapsing them to a single integer.
        const dollars = rivalBids.dollarSd ? rivalBids.dollarSd * gauss(seed, draft, t.id, key, "dollar") : 0;
        const likes = rivalBids.like > 0 && uniform(seed, draft, t.id, key, "like") < rivalBids.like;
        const wants = likes ? Math.floor(Math.min(reserves[t.id], t.budgetLeft / openTotal(t))) : 0;
        limit = Math.min(mb, rivalCap(t.budgetLeft, openTotal(t), reserves[t.id]), Math.max(wants, Math.round(room * noise * need * tend + dollars * need)));
        if (t.id === nominator) limit = Math.max(limit, simLeague.minBid);
        bids.push({ id: t.id, limit: Math.max(0, limit) });
      }
    });
    const live = bids.filter(b => b.limit >= simLeague.minBid);
    if (!live.length) {
      // Nobody will pay $1: the nominator takes him at $1 if it can.
      live.push({ id: nominator, limit: simLeague.minBid });
    }
    live.sort((a, b) => b.limit - a.limit || uniform(seed, draft, guard, a.id) - uniform(seed, draft, guard, b.id));
    const win = live[0];
    const second = live.length > 1 ? live[1].limit : 0;
    const price = Math.max(simLeague.minBid, Math.min(win.limit, second + simLeague.minBid));
    const team = state.teams[win.id];
    const slot = planSlot(team, pos[key]);
    if (planner) planner.record(state, key, price, cache);
    team.budgetLeft -= price;
    rosters[win.id].push(key);
    fill(team, slot);
    sales.push({ key, band: bandOf(realPrices.market[key]), price, ours: win.id === me });
    state.available = state.available.filter(k => k !== key);
    if (win.id !== me && live.length > 1 && live[1].id === me) {
      // We set the price: what the winner would have paid without us.
      const third = live.length > 2 ? live[2].limit : 0;
      const without = Math.max(simLeague.minBid, Math.min(win.limit, third + simLeague.minBid));
      ours.drained += price - without;
    }
    if (win.id === me) {
      ours.buys.push({ key, price });
      if (price > win.walkAway) ours.aboveWalkAway += 1;
      if (win.mode === "push") ours.pushWins += 1;
      if (price > win.value + 1e-9) { ours.aboveValue += 1; ours.aboveValueDollars += price - win.value; }
    } else {
      rivalSales.push({ key, price });
    }
    nominator = (nominator + 1) % teams;
  }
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
    sales: guard, poolLeft: state.available.length,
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
