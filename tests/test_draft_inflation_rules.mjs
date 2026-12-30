// node --test tests/test_draft_inflation_rules.mjs   (JEG-2311)
import test from "node:test";
import assert from "node:assert/strict";
import { asPublished, oursNow, perSpot, pricer } from "../tools/draft_inflation_rules.mjs";

const league = { teams: 2, budget: 50, minBid: 1, slots: { QB: 0, RB: 2, WR: 0, TE: 0, FLEX: 0, SUPERFLEX: 0, K: 1, DST: 0, BN: 0 } };
const open = { QB: 0, RB: 2, WR: 0, TE: 0, FLEX: 0, SUPERFLEX: 0, K: 1, DST: 0, BN: 0 };
const state = (a, b) => ({ league, me: 0, teams: [{ id: 0, budgetLeft: a, open }, { id: 1, budgetLeft: b, open }], available: ["a", "b", "c", "d", "e"], pos: { a: "RB", b: "RB", c: "RB", d: "RB", e: "RB" } });
const map = { a: 41, b: 21, c: 11 }; // d and e have no price

test("the same dollars per spot spend the money exactly", () => {
  assert.equal(perSpot([41, 21, 11, 1], 78), 2);          // 70 of value, 78 of money, 4 spots
  assert.equal(perSpot([41, 21, 11, 1], 40), -10);        // short: 31 + 11 + 1 + 1 leaves 30 + 10 above $1
  assert.ok(Math.abs(perSpot([41, 21, 11, 1], 25) + 17.5) < 1e-12); // 23.5 + 3.5, the third falls to $1
  assert.equal(perSpot([1, 1], 0), 0);
});
test("A multiplies, B holds, C sets money aside, D and E add", () => {
  const s = state(42, 42); // 84 - 6 spots = 78 above $1; value left 70
  assert.ok(Math.abs(pricer("A", s, map)("a") - (1 + 40 * 78 / 70)) < 1e-9);
  assert.equal(pricer("B", s, map, { held: 1.1 })("b"), 23);
  const c = pricer("C", s, map, { cost: { cheap: 2, minBid: 3 } }); // 78 - 1 x 2 - 2 x 3 = 70
  assert.deepEqual([c("a"), c("d")], [41, 3]);
  const d = pricer("D", s, map, { held: 1 });
  assert.deepEqual([d("a"), d("c"), d("d")], [43, 13, 3]);
  const e = pricer("E", s, map, { published: { a: 33, b: 17, c: 9 } }); // 56 of value, 22 over 4 spots
  assert.deepEqual([e("a"), e("d")], [38.5, 6.5]);
});
test("a stretched list goes back to the published one", () => {
  const { scale, map: m } = asPublished({ a: 61, b: 13 }, 51);
  assert.equal(scale, 1.2); assert.equal(m.a, 51); assert.ok(Math.abs(m.b - 11) < 1e-9);
});
test("our price: money per spot against value per spot", () => {
  const s = state(47, 37); // ours: 44 above $1 over 2 spots; value left 70 over 4
  assert.equal(oursNow("spot", s, map, 21), 21 + 22 - 17.5);
  assert.ok(Math.abs(oursNow("today", s, map, 21) - (1 + 20 * 44 / 35)) < 1e-9);
  assert.equal(oursNow("held", s, map, 21), 21);
});
