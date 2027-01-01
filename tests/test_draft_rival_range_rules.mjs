// node --test tests/test_draft_rival_range_rules.mjs   (JEG-2372, round 2)
import test from "node:test";
import assert from "node:assert/strict";
import { RivalRoom, stops } from "../tools/draft_rival_range_rules.mjs";
import { simulated } from "../tools/draft_rival_range_test.mjs";

// Ten teams, $200, two RB, a FLEX and two bench spots. Prices are set by hand
// after open(), so every number below can be checked on paper.
const SLOTS = { QB: 0, RB: 2, WR: 0, TE: 0, FLEX: 1, SUPERFLEX: 0, K: 0, DST: 0, BN: 2 };
const keys = Array.from({ length: 60 }, (_, i) => `r${String(i).padStart(2, "0")}`);
const auction = { league: { teams: 10, budget: 200, minBid: 1, slots: SLOTS }, pos: Object.fromEntries(keys.map(k => [k, "RB"])), prices: { ours: Object.fromEntries(keys.map((k, i) => [k, Math.max(1, 60 - i)])) } };
const A = i => Math.max(1, 60 - 2 * i), B = i => Math.max(1, 50 - i); // the two lists
function room(teams = 10) {
  const list = f => Object.fromEntries(keys.map((k, i) => [k, f(i)]));
  const r = new RivalRoom({ ...auction, league: { ...auction.league, teams } }, { lists: { market: list(A), platform: list(B) } }).open();
  return r;
}
const sell = (r, i, buyer, price) => r.sell({ key: keys[i], buyer, price, pos: "RB" });

test("where bidding stops: the second-best plus $1, never over the best, $1 with one left", () => {
  assert.deepEqual([stops([20, 12, 3]), stops([12, 12]), stops([9]), stops([])], [13, 12, 1, 1]);
});
test("the range runs from the lower list to the higher one when every team has room", () => {
  const r = room(), k = keys[4], [m, p] = r.now.map(x => x[k]);
  const a = r.range(k, null, false), b = r.range(k, null, true);
  assert.equal(a.low, Math.floor(Math.min(m, p))); assert.equal(a.high, Math.ceil(Math.max(m, p)));
  assert.equal(b.low, Math.floor(Math.min(...r.now.map(x => x[keys[5]])))); // the next one down
  assert.equal(b.high, Math.ceil(Math.max(...r.now.map(x => x[keys[3]])))); // the next one up
  assert.ok(a.low <= a.sell && a.sell <= a.high);
});
test("the best player has nobody above him, and the last one's next is $1", () => {
  const r = room();
  assert.equal(r.nextUp[0][keys[0]], r.now[0][keys[0]]);
  const last = Object.keys(r.now[0]).sort((a, b) => r.now[0][a] - r.now[0][b] || (a < b ? 1 : -1))[0];
  assert.equal(r.nextDown[0][last], 1);
});
test("money: a rival keeps what his other starting spots cost, and $1 for the bench", () => {
  const r = room(), cost = r.startCost(), t = r.teams[0];
  // 30 open starting spots, so the last starter is the 20th for RB and the 30th for FLEX.
  const left = keys.map(k => r.low(k)).sort((a, b) => b - a);
  assert.equal(cost.RB, left[19]); assert.equal(cost.FLEX, left[29]);
  assert.ok(Math.abs(r.spare(t, "RB") - (200 - cost.RB - cost.FLEX - 2)) < 1e-9); assert.ok(r.spare(t, "RB") < t.mb);
});
test("a full lineup: he adds his price over the cheapest starter, or nothing", () => {
  const r = room(); [[0, 50], [6, 40], [20, 5]].forEach(([i, p]) => sell(r, i, 3, p));
  const t = r.teams[3], n = r.need(t, keys[10]), worse = r.need(t, keys[30]);
  assert.equal(n.open, false); assert.equal(n.beats, true);
  assert.ok(Math.abs(n.adds - (r.low(keys[10]) - r.low(keys[20]))) < 1e-9);
  assert.deepEqual([worse.beats, worse.adds], [false, 0]);
  assert.equal(r.need(r.teams[1], keys[30]).open, true);
});
test("open at: $1 under the second or third rival, never over Bid to, $1 without them", () => {
  const r = room(), k = keys[4], w = r.least(k, 0), x = r.least(k, 0, r.nextDown);
  assert.equal(r.openAt(k, 0, 99, 2, false), Math.floor(w[1]) - 1);
  assert.equal(r.openAt(k, 0, 99, 3, true), Math.floor(x[2]) - 1);
  assert.equal(r.openAt(k, 0, 12, 2, false), 12); assert.equal(r.openAt(k, 0, 99, 11, false), 1); assert.equal(r.openAt(k, 0, 0, 2, false), 1);
});
test("no rival left: full lineups nobody would change count as out, unless every team is counted", () => {
  const r = room();
  // Every rival has three starters better than keys[40]; team 0 has none.
  for (let t = 1; t < 10; t += 1) for (let j = 0; j < 3; j += 1) sell(r, (t - 1) * 3 + j, t, 30);
  const k = keys[28];
  assert.ok(r.low(k) > 2 && r.low(k) < 100);
  assert.equal(r.noRival(k, 0, "strict"), null, "they all have $109 left");
  const q = r.noRival(k, 0, "dollar");
  assert.equal(q.at, 2); assert.equal(q.out.length, 9);
  assert.equal(r.noRival(k, 0, "spare"), null, "their lineups are full, so all their money is spare");
});
test("no rival left: one rival who would start him is counted at all his money", () => {
  const r = room();
  for (let t = 1; t < 10; t += 1) for (let j = 0; j < (t === 1 ? 2 : 3); j += 1) sell(r, (t - 1) * 3 + j, t, t === 1 ? 95 : 30);
  const q = r.noRival(keys[28], 0, "dollar");
  assert.equal(q.at, r.teams[1].mb + 1);
});
test("simulated rooms know the rivals' real limits and put the engine's share back", () => {
  const a = { ...auction, league: { ...auction.league, slots: { ...SLOTS, RB: 1, FLEX: 0, BN: 4 } }, prices: { ours: auction.prices.ours, market: Object.fromEntries(keys.map((k, i) => [k, A(i)])), platform: Object.fromEntries(keys.map((k, i) => [k, B(i)])) } };
  const top = { market: 60, platform: 50 }, x = simulated(a, top, "platform", 1, 2), y = simulated(a, top, "platform", 1, 2);
  assert.deepEqual(x, y); assert.ok(x.length > 30);
  x.forEach(r => { assert.ok(r.price <= Math.max(1, r.best)); if (r.bestOut != null) assert.ok(r.best >= 1); assert.ok(r.range.A.low <= r.range.A.high); });
  const z = simulated(a, top, "platform", 0.6, 2);
  assert.notDeepEqual(x.map(r => r.best), z.map(r => r.best));
});
