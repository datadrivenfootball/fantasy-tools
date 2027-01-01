// Starting prices that are not stretched from a 10-team list (JEG-2353). Not
// loaded by any page. Plan: docs/draft-tool/learnings/2026-12-31-jeg-2353-starting-prices-plan.md
//
// A list is {key: published dollars above $1}; state is the engine's draft state
// when the first player is sold, keepers taken.
//   P  every open spot gets the same dollars, so a player on no list is $1 plus them
//   Q  only players a list prices above $1 get them; the rest stay at $1
import { perSpot, room } from "./draft_inflation_rules.mjs";

// Both published lists assume $200 a team.
export function forBudget(list, budget, minBid = 1) {
  const f = (budget - minBid) / (200 - minBid);
  return Object.fromEntries(Object.entries(list).filter(([, v]) => v > minBid).map(([k, v]) => [k, minBid + (v - minBid) * f]));
}
// Dollars each spot (P) or each listed player (Q) gets when the draft opens.
export function openingDollars(rule, state, list) {
  const r = room(state, list), listed = r.prices.filter(v => v > 1);
  return perSpot(rule === "Q" && listed.length ? listed : r.prices, r.surplusLeft);
}
// -> {add, map, unlisted}: map prices the listed players, unlisted is anyone else.
export function startPrices(rule, state, list) {
  const add = openingDollars(rule, state, list);
  return { add, map: Object.fromEntries(Object.entries(list).map(([k, v]) => [k, Math.max(1, v + add)])),
    unlisted: rule === "P" ? Math.max(1, 1 + add) : 1 };
}
