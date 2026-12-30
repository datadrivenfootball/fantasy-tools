// The roster planner's plan breakeven as a bid rule (JEG-2288). Simulator only:
// no page reads this file.
//
// Ported from the draft tool prototype (artifact PSx75tKEoijD4VCreWeHuS,
// "Roster planner": planCache, bestPlan, planWith, decide, heat), 2026-12-29.
// Same algorithm and constants; only the bookkeeping is faster (one sort per
// fill, indexes instead of keys). In short:
//   cost       what beating the best rival should take now (opponent model's
//              costToWin) x room heat (paid / expected so far, by position then
//              tier, shrunk by n / (n + 3), held to 0.6-1.6)
//   best plan  the most of our value that fills every open slot at those costs
//              within our budget: greedy on value - lambda x cost, lambda
//              bisected until it fits, then swaps that spend what is left
//   breakeven  the highest price at which the best plan with him is worth at
//              least the best plan without him, capped at our max bid and at
//              the best rival's max bid + $1
// "Value" is our pre-draft dollar price. benchWeight: what a bench seat's value
// counts for. 1 is the prototype as it stands (Jeremy, 2026-11-28: bench follows
// DDF site logic); 0.5 is the version behind the first 241.1 vs 225.6 result.
// Differences from the prototype: tiers come from the page's own tiersOf (the
// prototype used imported ones) and there is no past-auction tendency prior.
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const E = require(path.join(ROOT, "app", "draft", "draft-engine.js"));
const C = require(path.join(ROOT, "app", "draft", "draft-core.js"));

const POOL = 230; // the prototype plans over the top 230 players by any price
const INFEASIBLE = -1e6;

// The open slot a player at pos uses up. team.starts (leagues with RB/WR or
// WR/TE slots) says he starts once a WR moves over: that takes the WR's new slot.
const FLEXES = ["RBWR", "WRTE", "FLEX"];
const takes = (slot, pos) => slot === pos || (E.FLEX_ELIGIBLE[slot] || []).includes(pos);
export function planSlot({ open, starts }, pos) {
  if (open[pos] > 0) return pos;
  return FLEXES.find(s => open[s] > 0 && takes(s, pos)) || (starts && starts[pos] && FLEXES.find(s => open[s] > 0))
    || (open.BN > 0 ? "BN" : null);
}
// Every way a team's empty starting seats can be left, in a league with RB/WR or
// WR/TE slots: the same starters fit more than one way (a WR sits in either), and
// which seat stays empty decides who can still start. starting: their positions.
export function openings(slots, starting) {
  const own = {}, n = k => slots[k] || 0, over = [];
  ["QB", "RB", "WR", "TE"].forEach(p => { own[p] = n(p); });
  starting.forEach(p => { if (own[p] > 0) own[p] -= 1; else over.push(p); });
  const out = [];
  for (let a = 0; a <= n("RBWR"); a += 1) for (let b = 0; b <= n("WRTE"); b += 1) {
    const c = over.length - a - b;
    if (c < 0 || c > n("FLEX") || E.fillLineup({ RBWR: a, WRTE: b, FLEX: c }, over).slots.includes(null)) continue;
    out.push({ ...own, RBWR: n("RBWR") - a, WRTE: n("WRTE") - b, FLEX: n("FLEX") - c });
  }
  return out;
}
const slotsLeft = open => Object.values(open).reduce((a, n) => a + Math.max(0, n), 0);

// Best plan for open slots and a budget. pool: {n, pos[], val[], cost[]};
// exclude: a pool index to leave out (-1 for none).
export function bestPlan(pool, open, budget, exclude, benchWeight) {
  const { n, pos, val, cost } = pool;
  const order = (w, lam) => {
    const score = new Float64Array(n), idx = [];
    for (let i = 0; i < n; i += 1) { score[i] = w * val[i] - lam * cost[i]; if (i !== exclude) idx.push(i); }
    return idx.sort((a, b) => (score[b] - score[a]) || cost[a] - cost[b]);
  };
  const fill = lam => {
    const used = new Uint8Array(n), picks = [];
    let spent = 0, value = 0, short = 0;
    const starters = order(1, lam), bench = benchWeight === 1 ? starters : order(benchWeight, lam);
    const take = (list, slot, want, w, ok) => {
      let left = want;
      for (let i = 0; i < list.length && left > 0; i += 1) {
        const k = list[i];
        if (used[k] || !ok(pos[k])) continue;
        used[k] = 1; left -= 1;
        picks.push({ k, slot, v: w * val[k], c: cost[k] });
        spent += cost[k]; value += w * val[k];
      }
      // Nobody left in the pool for a slot: a $1 player from outside it, worth nothing to us.
      if (left > 0) { spent += left; short += left; }
    };
    if (E.hasNarrowFlex(open)) {
      // The flexes overlap, so take the best lineup whole, then count what it left empty.
      const at = E.fillLineup({ ...open, SUPERFLEX: 0 }, starters.map(k => pos[k])).slots;
      ["QB", "RB", "WR", "TE", ...FLEXES].forEach(s => { const his = starters.filter((_, i) => at[i] === s); take(his, s, open[s] || 0, 1, () => true); });
    } else {
      ["QB", "RB", "WR", "TE"].forEach(p => take(starters, p, open[p] || 0, 1, q => q === p));
      take(starters, "FLEX", open.FLEX || 0, 1, q => q !== "QB");
    }
    take(bench, "BN", open.BN || 0, benchWeight, () => true);
    return { picks, spent, value, short, fits: spent <= budget };
  };
  let plan = fill(0);
  if (!plan.fits) {
    let lo = 0, hi = 6, ok = null;
    for (let i = 0; i < 16; i += 1) { const mid = (lo + hi) / 2, f = fill(mid); if (f.fits) { ok = f; hi = mid; } else lo = mid; }
    plan = ok || fill(1000);
  }
  if (plan.fits) {
    const used = new Uint8Array(n);
    plan.picks.forEach(p => { used[p.k] = 1; });
    for (let it = 0; it < 40; it += 1) {
      const left = budget - plan.spent;
      let best = null, bestScore = 0;
      plan.picks.forEach((pk, i) => {
        const w = pk.slot === "BN" ? benchWeight : 1;
        for (let k = 0; k < n; k += 1) {
          if (used[k] || k === exclude) continue;
          const q = pos[k];
          if (!(pk.slot === "BN" || takes(pk.slot, q))) continue;
          const dc = cost[k] - pk.c, dv = w * val[k] - pk.v;
          if (dv > 0.05 && dc <= left && (!best || dv - 0.001 * dc > bestScore)) { best = { i, k, dc, dv, w }; bestScore = dv - 0.001 * dc; }
        }
      });
      if (!best) break;
      const old = plan.picks[best.i];
      used[old.k] = 0; used[best.k] = 1;
      plan.picks[best.i] = { k: best.k, slot: old.slot, v: best.w * val[best.k], c: cost[best.k] };
      plan.spent += best.dc; plan.value += best.dv;
    }
  }
  if (!plan.fits || budget < slotsLeft(open)) return { picks: plan.picks, spent: plan.spent, value: INFEASIBLE, fits: false };
  return plan;
}

// One planner per draft: it remembers what each sale was expected to cost, for
// room heat. state is the engine's live state (draft_sim.mjs).
export function createPlanner(prices, pos, { benchWeight = 1 } = {}) {
  const ours = k => Math.max(0, prices.ours[k] || 0);
  const market = k => prices.market[k] || 0;
  const top = k => Math.max(ours(k), market(k), prices.platform[k] || 0);
  const tiers = C.tiersOf(prices.ours, pos);
  const inPool = new Set(Object.keys(pos).map((k, i) => [k, i]).sort((a, b) => top(b[0]) - top(a[0]) || a[1] - b[1]).slice(0, POOL).map(x => x[0]));
  const sold = []; // {pos, tier, price, base}
  const ratio = (list, none) => { const e = list.reduce((a, s) => a + s.base, 0); return e ? list.reduce((a, s) => a + s.price, 0) / e : none; };
  function heat(ps, tier) {
    const at = sold.filter(s => s.pos === ps);
    const hp = 1 + (ratio(at, 1) - 1) * at.length / (at.length + 3);
    const tl = tier ? at.filter(s => s.tier === tier) : [];
    const h = tl.length ? hp + (ratio(tl, 1) - hp) * tl.length / (tl.length + 3) : hp;
    return Math.max(0.6, Math.min(1.6, h));
  }
  // Expected cost to win him before room heat. Players nobody prices cost $1.
  const rawCost = (state, k, cache) => (ours(k) >= 1 || market(k) >= 2 ? E.pushFloors(state, k, { cache }).costToWin : 1);
  function plan(state, cache) {
    const keys = state.available.filter(k => inPool.has(k)), heats = {};
    const cost = keys.map(k => {
      const id = `${pos[k]}|${tiers[k] || ""}`;
      heats[id] ??= heat(pos[k], tiers[k]);
      return Math.max(1, Math.round(rawCost(state, k, cache) * heats[id]));
    });
    return { keys, n: keys.length, pos: keys.map(k => pos[k]), val: keys.map(ours), cost };
  }
  return {
    heat, plan,
    record(state, k, price, cache) {
      sold.push({ pos: pos[k], tier: tiers[k], price, base: Math.max(1, Math.round(rawCost(state, k, cache))) });
    },
    // The bid: 0 when he adds nothing at $1, so we let him go.
    breakeven(state, k, cache) {
      const me = state.teams.find(t => t.id === state.me), slot = planSlot(me, pos[k]);
      if (!slot) return 0;
      const pool = plan(state, cache), at = pool.keys.indexOf(k);
      // The seats left without him and with him: one way, or every way with RB/WR or WR/TE slots.
      let before = [me.open], after = [{ ...me.open, [slot]: me.open[slot] - 1 }];
      if (E.hasNarrowFlex(state.league.slots)) {
        const seats = (list, bn) => openings(state.league.slots, list).map(o => ({ ...me.open, ...o, BN: bn }));
        const starting = me.starting || [], bn = me.open.BN || 0;
        before = seats(starting, bn);
        after = slot === "BN" ? seats(starting, bn - 1) : seats(starting.concat(pos[k]), bn);
      }
      const best = (opens, budget) => Math.max(...opens.map(open => bestPlan(pool, open, budget, at, benchWeight).value));
      const without = best(before, me.budgetLeft);
      const his = (slot === "BN" ? benchWeight : 1) * ours(k);
      const gain = p => his + best(after, me.budgetLeft - p) - without;
      const cap = Math.min(E.maxBid(me, state.league), E.boardRow(state, k, cache).rivalCeiling + 1);
      if (!(gain(1) >= 0)) return 0;
      let lo = 1, hi = Math.max(1, cap);
      while (lo < hi) { const mid = Math.ceil((lo + hi) / 2); if (gain(mid) >= 0) lo = mid; else hi = mid - 1; }
      return lo;
    },
  };
}
