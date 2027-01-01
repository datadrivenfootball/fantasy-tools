// Prints one hash per group of simulate() runs, for tests/test_draft_mock.py,
// which holds the hashes recorded before the rivals moved into
// app/draft/draft-mock.js (JEG-2365). The whole JSON result is hashed: rosters,
// every sale and price, unspent money, max bids. Made-up players only.
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import { EVEN_RIVAL_BIDS, OLD_RIVAL_BIDS, POLICIES, VARIED_RIVAL_BIDS, simulate } from "../tools/draft_sim.mjs";

const E = createRequire(import.meta.url)("../app/draft/draft-engine.js");

// The same shape as the other simulator tests' pool, with platform prices that
// differ from market ones, players only one source lists, and expert ranks for
// the unpriced. Repeated multiplication, not Math.pow, so every machine agrees.
export function pool() {
  const p = { players: {}, ours: {}, market: {}, platform: {}, values: {}, realized: {}, source: {}, ecrRank: {} };
  let n = 0;
  for (const [pos, count, top] of [["QB", 30, 40], ["RB", 70, 60], ["WR", 90, 58], ["TE", 45, 35]]) {
    let v = top;
    for (let i = 0; i < count; i += 1, v *= 0.93) {
      const k = String(1000 + (n += 1));
      p.players[k] = { pos, name: pos + i };
      p.ecrRank[k] = i * 4 + (n % 4);
      p.realized[k] = (n * 37) % 41;
      if (v <= 1.5) continue;
      p.ours[k] = v; p.values[k] = v - 1; p.source[k] = "proj";
      if (i % 11 !== 5) p.market[k] = 1 + (v - 1) * (i % 3 ? 1.05 : 0.9);
      if (i % 7 !== 3) p.platform[k] = 1 + (v - 1) * (i % 2 ? 1.1 : 0.85);
    }
  }
  return p;
}

const prices = pool();
const LEAGUE = { teams: 12, budget: 200, minBid: 1, slots: { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, K: 1, DST: 1, BN: 5 } };
const NARROW = { ...LEAGUE, slots: { QB: 1, RB: 2, WR: 1, TE: 1, FLEX: 1, RBWR: 1, WRTE: 1, K: 1, DST: 1, BN: 3 } };
const NO_BENCH = { ...LEAGUE, slots: { QB: 1, RB: 2, WR: 1, TE: 1, FLEX: 0, RBWR: 2, WRTE: 1, K: 1, DST: 1, BN: 0 } };
const KEEPERS = [["1031", 0, 41], ["1032", 1, 20], ["1101", 1, 30], ["1102", 2, 55], ["1001", 5, 12], ["1033", 5, 9], ["1191", 5, 15], ["1150", 9, 1]]
  .map(([key, team, price]) => ({ key, team, price }));
const B = POLICIES.find(p => p.name === "B"), PLAN = { name: "plan", rule: "plan", factor: "personal", benchWeight: 1 };

// Every combination of the lists given: [policies, drafts, seeds, truth, options].
function hash(policies, drafts, seeds, truths, options) {
  const h = createHash("sha256");
  for (const policy of policies) for (const draft of drafts) for (const seed of seeds) for (const truth of truths) {
    h.update(JSON.stringify(simulate({ prices, league: LEAGUE, policy, draft, seed, truth, ...options })));
  }
  return h.digest("hex").slice(0, 16);
}

const BOTH = [false, true];
export const GROUPS = {
  policies: () => hash(POLICIES, [0], [7], BOTH),
  seeds: () => hash([B, POLICIES[6]], [1, 5], [11, 2311], BOTH),
  even: () => hash([POLICIES[1], B], [0, 3], [7], BOTH, { rivalBids: EVEN_RIVAL_BIDS }),
  old: () => hash([POLICIES[1], B], [0, 3], [7], BOTH, { rivalBids: OLD_RIVAL_BIDS }),
  dollarNoise: () => hash([B], [0, 1], [7], [false], { rivalBids: { ...VARIED_RIVAL_BIDS, dollarSd: 1.5, reserve: 3.75 } }),
  keepers: () => hash([B, POLICIES[2]], [0, 1, 8], [7], BOTH, { keepers: KEEPERS, checkpoints: [0, 27, 54, 135] }),
  planner: () => hash([PLAN], [0], [7], BOTH),
  options: () => hash([{ ...B, scale: 0.8 }, { ...B, scale: 1.3 }, { ...B, upgradeRule: true, budgetRule: "need", benchWeight: 0.25 }], [0, 1], [7], [false]),
  narrow: () => hash([B, POLICIES[4]], [0, 1, 2], [7], BOTH, { league: NARROW }),
  narrowKeepers: () => hash([B], [0, 1, 2], [7], BOTH, { league: NO_BENCH, keepers: KEEPERS, checkpoints: [10] }),
  narrowPlanner: () => hash([PLAN], [0], [7], [false], { league: NO_BENCH, teams: 4, keepers: KEEPERS.slice(0, 3) }),
  tenTeams: () => hash([B, POLICIES[0]], [0, 1], [7], BOTH, { teams: 10 }),
  // tools/draft_inflation_season.mjs swaps engine functions in memory; the rivals must see the swap.
  swappedEngine: () => {
    const was = E.inflation;
    E.inflation = (state, map) => (map === state.prices.ours ? was(state, map) : { ...was(state, map), factor: 1 });
    try { return hash([B], [0, 1], [7], [false]); } finally { E.inflation = was; }
  },
};

if (process.argv[1] === new URL(import.meta.url).pathname) {
  const only = process.argv.slice(2), out = {};
  Object.keys(GROUPS).filter(g => !only.length || only.includes(g)).forEach(g => { const t = Date.now(); out[g] = GROUPS[g](); if (process.env.TIMES) console.error(g, Date.now() - t); });
  process.stdout.write(JSON.stringify(out));
}
