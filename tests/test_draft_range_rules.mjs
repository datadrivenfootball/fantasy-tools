// node --test tests/test_draft_range_rules.mjs   (JEG-2372)
import test from "node:test";
import assert from "node:assert/strict";
import { LiveRoom, lowEnd, lowShare, openAt, rivalsLeft } from "../tools/draft_range_rules.mjs";
import { edge, spread } from "../tools/draft_range_test.mjs";

// Ten teams, $20, one RB and one bench spot: $180 above $1 for 20 spots.
const SLOTS = { QB: 0, RB: 1, WR: 0, TE: 0, FLEX: 0, SUPERFLEX: 0, K: 0, DST: 0, BN: 1 }, TEAMS = 10;
const keys = Array.from({ length: 24 }, (_, i) => `r${i}`);
const auction = (teams = TEAMS) => ({ league: { teams, budget: 20, minBid: 1, slots: SLOTS }, pos: Object.fromEntries(keys.map(k => [k, "RB"])), prices: { ours: Object.fromEntries(keys.map(k => [k, 5])) } });
const list = n => Object.fromEntries(keys.slice(0, n).map((k, i) => [k, 101 - i])); // published on a $200 budget
const near = (x, y) => assert.ok(Math.abs(x - y) < 1e-9, `${x} is not ${y}`);
const room = opts => new LiveRoom(auction(), { lists: { market: list(20), platform: list(10) }, ...opts }).open();

test("prices are the published list plus opening dollars that spend the room's money", () => {
  const r = room(), total = keys.slice(0, 20).reduce((t, k) => t + r.row(k, null).mkt - 1, 0);
  near(total, 180);
  near(r.row("r0", null).mkt - r.row("r1", null).mkt, 19 / 199); // the list's own gap at this budget, not stretched
});
test("they are held: a sale far off the price moves nobody else's", () => {
  const r = room(), was = r.row("r5", 3), ours = r.state(3).c.ours.factor;
  r.sell({ key: "r0", buyer: 1, price: 1, pos: "RB" });
  const now = r.row("r5", 3);
  assert.deepEqual([now.mkt, now.plt], [was.mkt, was.plt]);
  assert.notEqual(r.state(3).c.ours.factor, ours); // ours still moves with the money
});
test("keepers set the opening dollars, so the room must be opened after them", () => {
  const r = new LiveRoom(auction(), { lists: { market: list(20), platform: list(10) } });
  assert.throws(() => r.row("r0", null), /open\(\)/);
  r.sell({ key: "r0", buyer: 0, price: 1, pos: "RB" });
  assert.ok(r.open().row("r1", null).mkt > room().row("r1", null).mkt, "a cheap keeper leaves more money");
});
test("a player on one list uses that list, or $1 the mockup's way", () => {
  const r = room(), m = r.row("r15", null), one = room({ blank: "one" }).row("r15", null);
  assert.deepEqual([m.onConsensus, m.onBoth], [true, false]);
  assert.equal(m.plt, m.mkt); assert.equal(m.model.roomPrice, m.mkt); assert.equal(one.plt, 1);
  assert.deepEqual([r.row("r22", null).mkt, r.row("r22", null).onConsensus], [1, false]);
});
test("rooms under 10 teams are refused: they still open on stretched prices", () => {
  assert.throws(() => new LiveRoom(auction(8), { lists: { market: list(16), platform: list(16) } }), /under 10/);
});
test("low end: a share of Should sell, nothing under $5", () => {
  assert.deepEqual([lowEnd(20, 0.86), lowEnd(5, 0.86), lowEnd(4.99, 0.86)], [17, 4, null]);
  const rows = [0.5, 0.6, 0.7, 0.8, 0.9, 1].map(x => ({ clr: 10, price: 10 * x })).concat({ clr: 2, price: 0 });
  near(lowShare(rows, 0.2), 0.6); near(lowShare(rows, 0.1), 0.55);
});
test("open at: $1 under the cap or the second rival, never over Bid to", () => {
  assert.equal(openAt(20, 30, 50), 19); assert.equal(openAt(20, 12, 50), 11); assert.equal(openAt(20, 30, 8), 8);
  assert.equal(openAt(20, null, 50), 1); assert.equal(openAt(null, 30, 50), 1); assert.equal(openAt(1, 1, 50), 1);
});
test("rivals left: the top rival out of money, else the second, and only under the room's price", () => {
  const V = [{ mb: 9 }, { mb: 4 }];
  assert.deepEqual(rivalsLeft(V, 12, 50, 10), { k: 0, at: 10 });
  assert.deepEqual(rivalsLeft(V, 12, 50, 9), { k: 1, at: 5 });
  assert.equal(rivalsLeft(V, 12, 50, 4), null); assert.deepEqual(rivalsLeft(V, 12, 50, Infinity), { k: 0, at: 10 });
  assert.equal(rivalsLeft(V, 4, 50, 50), null); assert.equal(rivalsLeft([{ mb: 9 }], 5, 50, 5), null, "one rival is not a second rival");
});
test("the mockup's own card gives the same two answers", () => {
  const r = room();
  [["r0", 1, 17], ["r1", 2, 17], ["r2", 3, 12]].forEach(([key, buyer, price]) => r.sell({ key, buyer, price, pos: "RB" }));
  keys.slice(3).forEach(k => { const c = r.card(k, 0), N = r.pays(k, 0, 2, 3), q = rivalsLeft(c.V, (c.r.mkt + c.r.plt) / 2, r.teams[0].mb, c.b);
    assert.equal(openAt(Math.min(c.r.mkt, c.r.plt), N[1] ? N[1].mb : null, c.b), c.o);
    assert.deepEqual(q && [q.k, q.at], c.q && [c.q.k, c.q.at]); });
});
test("the Floor's edge is the gap in worth minus price, not the gap in Consensus", () => {
  const rows = Array.from({ length: 80 }, (_, i) => { const mkt = 10 + i % 40, low = i % 3 === 0, pos = ["QB", "RB", "WR", "TE"][i % 4]; return { auction: i < 40 ? "uso25" : "uso26", n: i, buyer: i % 12, pos, mkt, price: mkt + (low ? -3 : 3), worth: 0.8 * mkt + (low ? 1 : 3) }; });
  assert.ok(Math.abs(edge(rows) - 4) < 1e-3); // 6 cheaper, worth 2 less
  const s = spread(rows, x => x.reduce((t, r) => t + r.worth, 0) / x.length);
  assert.ok(s.team[0] < s.team[1] && s.sale[0] < s.sale[1]);
});
