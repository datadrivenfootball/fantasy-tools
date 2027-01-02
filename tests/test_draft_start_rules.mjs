// node --test tests/test_draft_start_rules.mjs   (JEG-2353)
import test from "node:test";
import assert from "node:assert/strict";
import { E } from "../tools/draft_price_rules.mjs";
import { forBudget, openingDollars, startPrices } from "../tools/draft_start_rules.mjs";

const slots = { QB: 0, RB: 2, WR: 0, TE: 0, FLEX: 0, SUPERFLEX: 0, K: 1, DST: 0, BN: 0 };
const league = { teams: 2, budget: 50, minBid: 1, slots };
const state = (left, open = slots, available = ["a", "b", "c", "d", "e"]) => ({ league, me: 0, teams: [0, 1].map(id => ({ id, budgetLeft: left, open: { ...open } })), available, pos: { a: "RB", b: "RB", c: "RB", d: "RB", e: "RB" } });
const list = { a: 41, b: 21, c: 11 }; // $70 above $1; d and e are on no list
const near = (x, y) => assert.ok(Math.abs(x - y) < 1e-9, `${x} is not ${y}`);

test("P spreads the extra money over every spot, Q over listed players", () => {
  const s = state(50); // 100 - 6 spots = $94 above $1, so $24 extra over 4 spots or 3 players
  const p = startPrices("P", s, list), q = startPrices("Q", s, list);
  assert.deepEqual([p.add, p.map.a, p.map.c, p.unlisted], [6, 47, 17, 7]);
  assert.deepEqual([q.add, q.map.a, q.map.c, q.unlisted], [8, 49, 19, 1]);
});
test("a short room takes equal dollars off, never below $1", () => {
  const s = state(23); // $40 of money for $70 of value
  for (const f of ["P", "Q"]) {
    const x = startPrices(f, s, list);
    near(x.map.a + x.map.b + x.map.c - 3, 40);
    near(x.add, -10); near(x.map.c, 1); assert.equal(x.unlisted, 1);
  }
});
test("a player the cut would take under $1 stops at $1", () => {
  const s = state(15); // $24 of money: a and b give up $18 each, and c ($11) would be at -$7
  for (const f of ["P", "Q"]) assert.deepEqual([startPrices(f, s, list).add, startPrices(f, s, list).map], [-18, { a: 23, b: 3, c: 1 }]);
});
test("more players listed than spots: only the ones who fill the room count", () => {
  const s = state(50, { ...slots, RB: 1 }); // 2 spots, $96 above $1, a and b hold $60
  assert.equal(openingDollars("Q", s, list), 18); assert.equal(openingDollars("P", s, list), 18);
});
test("cheap keepers raise the dollars, and a list with nobody left does not break", () => {
  const after = state(45, { ...slots, RB: 1 }, ["c", "d", "e"]); // a and b kept at $5
  assert.ok(openingDollars("P", after, list) > openingDollars("P", state(50), list));
  assert.ok(Number.isFinite(startPrices("Q", state(45, { ...slots, RB: 1 }, ["d", "e"]), list).add));
});
test("a $200 list is scaled to the budget first, and $1 players drop off it", () => {
  assert.deepEqual(forBudget({ a: 41, z: 1, y: 0 }, 200), { a: 41 });
  near(forBudget({ a: 41 }, 100).a, 1 + 40 * 99 / 199);
});
test("the board's own engine reads the new prices, and ours do not move", () => {
  const s = state(50), ours = { a: 45, b: 25, c: 15, d: 13 }, source = { a: "proj", b: "proj", c: "market", d: "proj" };
  const q = startPrices("Q", s, list), old = E.rescaleDollars(list, league), held = { market: 1, platform: 1 };
  const was = { ...s, heldFactors: held, prices: { ours, source, market: old, platform: old } }, now = { ...was, prices: { ours, source, market: q.map, platform: q.map } };
  assert.equal(E.opponentModel(now, "a").roomPrice, 49);
  for (const k of ["a", "b", "c", "d"]) for (const f of ["ours", "oursInflated", "buyLimit"]) assert.equal(E.boardRow(now, k)[f], E.boardRow(was, k)[f]);
  near(old.a, 1 + 40 * 94 / 70); // rescaleDollars still stretches: market-only players (fixedDollars) keep it
});
