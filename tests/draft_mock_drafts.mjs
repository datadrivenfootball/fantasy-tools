// Whole mock drafts through app/draft/draft-mock.js alone, for
// tests/test_draft_mock.py (JEG-2365). Made-up players only.
import assert from "node:assert/strict";
import fs from "node:fs";
import { createRequire } from "node:module";
import vm from "node:vm";
import * as SIM from "../tools/draft_sim.mjs";
import { planSlot as plannerSlot } from "../tools/draft_planner.mjs";
import { pool } from "./draft_mock_sim.mjs";

const require = createRequire(import.meta.url);
const E = require("../app/draft/draft-engine.js"), M = require("../app/draft/draft-mock.js");
const P = pool(), pos = Object.fromEntries(Object.entries(P.players).map(([k, p]) => [k, p.pos]));
const prices = { ours: P.ours, market: P.market, platform: P.platform, source: P.source, ecrRank: P.ecrRank };
const league = (teams, slots, more) => ({ teams, budget: 200, minBid: 1, slots, ...more });
const STANDARD = { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, SUPERFLEX: 0, K: 1, DST: 1, BN: 5 };
const freeze = x => { if (x && typeof x === "object" && !Object.isFrozen(x)) { Object.freeze(x); Object.values(x).forEach(freeze); } return x; };
const spots = slots => Object.values(slots).reduce((a, b) => a + b, 0);

// The person drafting: his price for a player, held to what he can pay.
const wants = (s, key) => (s.teams[s.me].open.BN > 0 || M.planSlot(s.teams[s.me], pos[key]) ? Math.min(E.maxBid(s.teams[s.me], s.league), Math.floor(P.market[key] || 1)) : 0);
const pick = s => M.rivalOrder(s.available.filter(k => M.planSlot(s.teams[s.me], pos[k])), prices)[0];
function draft(o, edit = s => s, Mock = M) {
  let s = edit(freeze(Mock.start({ league: league(12, STANDARD), prices, pos, me: 3, seed: 7, ...o })));
  while (s.nominator != null) {
    const key = s.nominator === s.me ? pick(s) : Mock.rivalNomination(s);
    const sale = freeze(Mock.auction(s, key, Mock.canBid(s, s.me, key) ? wants(s, key) : null));
    s = edit(freeze(Mock.record(s, sale)));
  }
  return s;
}

const keep = rows => rows.map(([key, team, price]) => ({ key, team, price }));
const KEPT = keep([["1031", 0, 41], ["1032", 1, 20], ["1101", 1, 30], ["1102", 2, 55], ["1001", 5, 12], ["1033", 5, 9]]);
const SHAPES = {
  standard: {},
  keepers: { keepers: KEPT },
  "10 teams, 2 QB": { league: league(10, { QB: 2, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 0, DST: 1, BN: 6 }) },
  "10 teams, superflex": { league: league(10, { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 2, SUPERFLEX: 1, K: 0, DST: 0, BN: 4, IR: 2 }), keepers: KEPT },
  "8 teams, RB/WR, WR/TE and superflex": { league: league(8, { QB: 1, RB: 1, WR: 1, TE: 1, RBWR: 2, WRTE: 1, FLEX: 1, SUPERFLEX: 1, K: 1, DST: 1, BN: 3 }, { budget: 100 }), keepers: KEPT },
  "own budgets, no bench": { league: league(4, { ...STANDARD, BN: 0 }), budgets: [200, 150, 260, 90] },
  "$2 minimum": { league: league(6, STANDARD, { minBid: 2 }) },
  "too few QBs": { league: league(12, { ...STANDARD, QB: 3, BN: 0 }) },
};

function whole(name) {
  const o = SHAPES[name], full = o.league || league(12, STANDARD);
  for (const seed of [7, 8, 9]) {
    const s = draft({ ...o, seed }), minSlots = full.slots.K + full.slots.DST, kept = o.keepers || [];
    const paid = s.teams.map((_, id) => [...s.sales, ...kept].filter(x => x.team === id).reduce((t, x) => t + x.price, 0));
    const sold = [...s.sales, ...kept].map(x => x.key);
    assert.equal(new Set(sold).size, sold.length, "sold twice");
    assert.deepEqual(s.rosters.flat().sort(), sold.slice().sort());
    assert.equal(s.available.length + sold.length, Object.keys(pos).length);
    s.sales.forEach(x => assert.ok(x.price >= full.minBid && Number.isInteger(x.price)));
    s.teams.forEach((t, id) => {
      const budget = (o.budgets ? o.budgets[id] : full.budget) - minSlots * full.minBid, open = M.openTotal(t);
      assert.equal(t.budgetLeft, budget - paid[id]);
      assert.ok(t.budgetLeft >= open * full.minBid, "overspent");
      assert.equal(s.rosters[id].length + open, spots(s.league.slots));
      assert.ok(Object.values(t.open).every(n => n >= 0));
      // Everyone on the roster has a slot: he starts, or he is one of the bench.
      const line = E.fillLineup(s.league.slots, s.rosters[id].map(k => pos[k]));
      assert.ok(line.slots.filter(x => !x).length <= s.league.slots.BN, "more bench players than bench slots");
      // Full, or nobody left fits.
      assert.ok(open === 0 || !s.available.some(k => E.canRoster(t, pos[k])), "a team stopped early");
      // Every rival fills up here. This test's own bidder is naive and once waits until the QBs are gone.
      if (name !== "too few QBs" && id !== s.me) assert.equal(open, 0);
    });
    assert.deepEqual(draft({ ...o, seed }), s, "the same seed must repeat the draft");
    assert.notDeepEqual(draft({ ...o, seed: seed + 100 }).sales, s.sales);
    assert.notDeepEqual(draft({ ...o, seed, draft: 1 }).sales, s.sales);
  }
  return name;
}

function held() {
  // A state that carries the board's held multipliers, as DraftCore.engineState makes it.
  const factors = { market: 0.5, platform: 0.5 }, hold = s => freeze({ ...s, heldFactors: factors });
  const live = draft({}), withHeld = draft({}, hold);
  assert.deepEqual(withHeld.sales, live.sales);
  // The check can fail: the engine does read the field, and rivals given those multipliers would bid otherwise.
  const s = M.start({ league: league(12, STANDARD), prices, pos, me: 3, seed: 7 });
  assert.equal(E.boardCache(hold(s)).market.factor, 0.5);
  assert.notEqual(M.liveFactors(hold(s)).market.factor, 0.5);
  assert.notDeepEqual(M.rivalLimits(s, "1031", { market: { factor: 0.5 }, platform: { factor: 0.5 } }), M.rivalLimits(s, "1031"));
}

function callersInput() {
  const base = { league: league(12, STANDARD), prices, pos, me: 3, seed: 7 };
  const s = freeze(M.start({ ...base, first: 3 })), rival = freeze(M.start({ ...base, first: 4 }));
  const most = E.maxBid(s.teams[3], s.league);
  assert.equal(most, 186); // $200 less $1 for each of the 14 other spots
  assert.throws(() => M.rivalNomination(s), /our nomination/);
  assert.throws(() => M.auction(s, "1031", most + 1), /over our max bid of \$186/);
  assert.throws(() => M.auction(s, "1031", 10.5), /whole dollars/);
  for (const bad of [-1, NaN, Infinity, "20"]) assert.throws(() => M.auction(s, "1031", bad), /our bid must be dollars/);
  assert.throws(() => M.auction(s, "nobody", 5), /not available/);
  const sale = M.auction(s, "1031", most), after = M.record(s, sale);
  assert.equal(sale.winner, 3);
  assert.equal(sale.price, sale.bids[1].limit + 1);
  assert.deepEqual([after.myRoster, after.nominator, s.sales.length], [["1031"], 4, 0]);
  assert.throws(() => M.auction(after, "1031", 5), /not available/); // sold
  assert.throws(() => M.record(after, sale), /not available/);
  assert.throws(() => M.record(s, { key: "1031", winner: 3, price: most + 1 }), /can't pay/);
  assert.throws(() => M.record(s, { key: "1031", winner: 99, price: 1 }), /can't roster/);
  // A pass is not a bid, and the rivals' limits do not depend on ours.
  const key = M.rivalNomination(rival), pass = M.auction(rival, key, 0), low = M.auction(rival, key, 1);
  assert.ok(!pass.bids.some(b => b.id === 3));
  assert.deepEqual(low.bids.filter(b => b.id !== 3), pass.bids);
  assert.deepEqual(M.auction(rival, key), pass);
  // We nominate someone nobody wants and pass: he is ours at the minimum.
  const two = freeze(M.start({ ...base, league: league(2, STANDARD), me: 0, first: 0, rivalBids: { ...M.OLD_RIVAL_BIDS, sigma: 2 } }));
  const unwanted = two.available.find(k => M.rivalLimits(two, k)[0].limit === 0), taken = M.auction(two, unwanted, 0);
  assert.deepEqual([taken.winner, taken.price], [0, 1]);
  // No slot left for him.
  const qb = freeze(M.start({ ...base, league: league(12, { ...STANDARD, BN: 0 }), first: 3, keepers: keep([["1001", 3, 10]]) }));
  assert.throws(() => M.auction(qb, "1002", 5), /can't nominate/);
  const theirs = freeze(M.start({ ...base, league: league(12, { ...STANDARD, BN: 0 }), first: 4, keepers: keep([["1001", 3, 10]]) }));
  assert.throws(() => M.auction(theirs, "1002", 5), /we can't roster/);
  assert.equal(M.auction(theirs, "1002", 0).bids.some(b => b.id === 3), false);
  // Setup.
  for (const [more, msg] of [[{ me: 12 }, /me must be/], [{ seed: null }, /seed/], [{ first: -1 }, /first must be/], [{ budgets: [1] }, /one entry per team/],
    [{ keepers: keep([["1001", 12, 1]]) }, /team index/], [{ keepers: keep([["1001", 1, 1], ["1001", 2, 1]]) }, /kept twice/],
    [{ league: league(12, { ...STANDARD, BN: 0 }), keepers: keep([["1001", 1, 1], ["1002", 1, 1]]) }, /does not fit/]]) assert.throws(() => M.start({ ...base, ...more }), msg);
}

function oddKeepers() {
  // A kept kicker takes the K slot, not a bench one: only what he cost over $1 comes off.
  for (const slots of [STANDARD, { ...STANDARD, RBWR: 1 }]) {
    const s = M.start({ league: league(12, slots), prices, pos: { ...pos, k1: "K", d1: "DST" }, me: 0, seed: 1, keepers: keep([["k1", 2, 4], ["1031", 2, 30]]) });
    assert.equal(s.teams[2].budgetLeft, 198 - 3 - 30);
    assert.equal(M.openTotal(s.teams[2]), spots(s.league.slots) - 1);
    assert.ok(!s.available.includes("d1")); // nobody drafts K or DST here
  }
  // Keepers that leave a team without $1 per open slot: it sits out, and nobody goes below zero.
  const broke = draft({ keepers: keep([["1031", 2, 195]]) });
  assert.deepEqual([broke.rosters[2], broke.teams[2].budgetLeft], [["1031"], 3]);
  assert.ok(broke.teams.every(t => t.id === 2 || t.budgetLeft >= M.openTotal(t)));
}

// The file as a page runs it: script tags in order, no require, and none of
// the things a pure module must not touch.
function browser() {
  const box = vm.createContext({});
  vm.runInContext("Math.random = () => { throw new Error('Math.random'); }; globalThis.Date = undefined;", box);
  for (const f of ["app/trade-value-chart/assets/value-model.js", "app/draft/draft-engine.js", "app/draft/draft-mock.js"]) {
    vm.runInContext(fs.readFileSync(new URL("../" + f, import.meta.url), "utf8"), box, { filename: f });
  }
  assert.deepEqual(vm.runInContext("typeof require + typeof document + typeof process", box), "undefinedundefinedundefined");
  assert.equal(JSON.stringify(draft({ keepers: KEPT }, s => s, box.DraftMock)), JSON.stringify(draft({ keepers: KEPT })));
}

function oneDefinition() {
  ["NOM_DRAW", "VARIED_RIVAL_BIDS", "EVEN_RIVAL_BIDS", "OLD_RIVAL_BIDS", "RIVAL_BID_MODELS", "DEFAULT_RIVALS", "rivalOrder", "rankDraw", "rivalCap", "rivalReserve", "uniform"]
    .forEach(n => assert.ok(M[n] !== undefined && SIM[n] === M[n], n));
  assert.equal(plannerSlot, M.planSlot);
}

const CHECKS = { held, callersInput, oddKeepers, browser, oneDefinition, ...Object.fromEntries(Object.keys(SHAPES).map(n => [n, () => whole(n)])) }, out = {};
Object.entries(CHECKS).forEach(([n, f]) => { const t = Date.now(); try { f(); out[n] = "ok"; } catch (e) { out[n] = e.stack; } if (process.env.TIMES) console.error(n, Date.now() - t); });
process.stdout.write(JSON.stringify(out));
