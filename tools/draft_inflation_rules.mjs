// Candidate live-inflation rules for the draft board (JEG-2311). Not loaded by
// any page. Plan: docs/draft-tool/learnings/2026-12-29-jeg-2311-inflation-plan.md
//
// A price map is {key: pre-draft dollars}; a player missing from it counts as
// $1 when money is shared out. state is the engine's draft state.
import { E } from "./draft_price_rules.mjs";

export const RULES = ["A", "B", "C", "D", "E"];

// Dollars to add to each of `prices` so that, never below $1, together they
// spend `surplus` dollars above $1 each. Exact, no search tolerance.
export function perSpot(prices, surplus) {
  const p = [...prices].sort((a, b) => b - a);
  let sum = 0, best = 0;
  for (let n = 1; n <= p.length; n += 1) {
    sum += p[n - 1] - 1;
    best = (surplus - sum) / n;
    // The first n stay above $1 and the rest sit at $1.
    if (n === p.length || p[n] - 1 + best <= 0) return best;
  }
  return best;
}
// Money and spots left, and the prices of the best players who will fill them.
export function room(state, map) {
  const i = E.inflation(state, map), open = i.openValuedSlots;
  const keys = state.available.filter(k => state.pos[k] !== "K" && state.pos[k] !== "DST");
  const prices = keys.map(k => map[k] ?? 1).sort((a, b) => b - a).slice(0, open);
  while (prices.length < open) prices.push(1);
  return { ...i, prices, cheap: prices.filter(v => v <= 1).length, minBidSpots: i.openSlots - open };
}
// -> price(key) under one rule. held: the multiplier at the first sale (B, D).
// cost: {cheap, minBid} dollars above $1 that $1 players and K/DEF really go for (C).
export function pricer(rule, state, map, { held = 1, cost, published } = {}) {
  const up = f => k => (map[k] == null ? null : 1 + Math.max(0, map[k] - 1) * f);
  if (rule === "A") { const f = E.inflation(state, map).factor; return f == null ? () => null : up(f); }
  if (rule === "B") return up(held);
  if (rule === "C") {
    const r = room(state, map), aside = r.cheap * cost.cheap + r.minBidSpots * cost.minBid;
    const f = r.valueLeft > 0 ? Math.max(0, r.surplusLeft - aside) / r.valueLeft : 0;
    return k => (map[k] > 1 ? 1 + (map[k] - 1) * f : 1 + cost.cheap);
  }
  const base = rule === "E" ? published : Object.fromEntries(Object.keys(map).map(k => [k, 1 + (map[k] - 1) * held]));
  const r = room(state, base), add = perSpot(r.prices, r.surplusLeft);
  return Object.assign(k => Math.max(1, (base[k] ?? 1) + add), { add });
}
// A stretched list back to what the source published: rescaleDollars multiplies
// every dollar above $1 by the same number, found from the top price.
export function asPublished(map, topPublished) {
  const k = (Math.max(...Object.values(map)) - 1) / (topPublished - 1);
  return { scale: k, map: Object.fromEntries(Object.keys(map).map(x => [x, 1 + (map[x] - 1) / k])) };
}
// Our own price now, for the Bid to test. today: our money factor; held: no
// change; spot: our money per open spot less the value left per open spot.
export function oursNow(rule, state, map, price) {
  const i = E.inflation(state, map);
  if (rule === "held") return price;
  if (rule === "today") return 1 + Math.max(0, price - 1) * (i.personalFactor ?? i.factor);
  const me = state.teams.find(t => t.id === state.me), o = me.open;
  const all = Object.values(o).reduce((t, n) => t + n, 0), valued = all - (o.K || 0) - (o.DST || 0);
  if (!(valued > 0) || !(i.openValuedSlots > 0)) return price;
  return Math.max(1, price + (me.budgetLeft - all) / valued - i.valueLeft / i.openValuedSlots);
}
