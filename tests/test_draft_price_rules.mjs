// The mockup's price rules on hand-worked rooms (JEG-2290).
import test from "node:test";
import assert from "node:assert/strict";
import { E, NEED, Room } from "../tools/draft_price_rules.mjs";

// Three teams, $20, QB / RB / FLEX / 2 bench. Consensus and site agree.
const SLOTS = { QB: 1, RB: 1, WR: 0, TE: 0, FLEX: 1, SUPERFLEX: 0, K: 0, DST: 0, BN: 2 };
const value = { q1: 6, q2: 4, q3: 2, r1: 12, r2: 9, r3: 7, r4: 5, r5: 4, r6: 3, r7: 2, w1: 6, w2: 3 };
const auction = () => ({ league: { teams: 3, budget: 20, minBid: 1, slots: SLOTS },
  pos: Object.fromEntries(Object.keys(value).map(k => [k, { q: "QB", r: "RB", w: "WR" }[k[0]]])),
  prices: { ours: { ...value }, market: { ...value }, platform: { ...value } } });
const sell = (room, key, buyer, price) => room.sell({ key, buyer, price, pos: room.a.pos[key] });

test("most a team can bid keeps $1 for every other open spot", () => {
  const room = new Room(auction());
  assert.equal(room.teams[0].mb, 16);
  sell(room, "r1", 0, 12);
  assert.deepEqual([room.teams[0].left, room.teams[0].mb, room.teams[0].open.RB, room.teams[0].open.BN], [8, 5, 0, 2]);
});

test("the four classes", () => {
  const room = new Room(auction()), t = room.teams[0];
  assert.equal(room.role(t, "r2").c, 3);
  sell(room, "r4", 0, 5);
  assert.equal(room.role(t, "r2").c, 3, "flex still open");
  sell(room, "r3", 0, 7);
  const better = room.role(t, "r2");
  assert.deepEqual([better.c, better.over.k], [2, "r4"]);
  assert.equal(room.role(t, "q2").c, 3);
  assert.deepEqual([room.role(t, "r5").c, room.role(t, "r5").want], [1, 2], "r4 is outside the top 3 backs, so two backups wanted");
  sell(room, "r5", 0, 1); sell(room, "r6", 0, 1);
  assert.equal(room.role(t, "r7").c, 0);
});

test("clearing with today's 0.6 equals the engine's", () => {
  const room = new Room(auction());
  [["r1", 0, 12], ["r3", 0, 3], ["r2", 1, 9], ["w1", 2, 6]].forEach(s => sell(room, ...s));
  room.keys.filter(k => !room.gone.has(k)).forEach(k =>
    assert.ok(Math.abs(NEED.percent(0.6)(room, k) - Math.max(1, room.row(k, null).model.clearing)) < 1e-9, k));
});

test("no rival left: the shown price is $1 over what the best rival can pay", () => {
  const room = new Room(auction());
  sell(room, "r1", 1, 16); sell(room, "r2", 2, 16);
  const c = room.card("r3", 0);
  assert.deepEqual(c.q, { c: "v", k: 0, at: 2 });
});

test("limits and inflation come from the engine", () => {
  const room = new Room(auction()), { s, c } = room.state(1), r = room.row("r2", 1);
  assert.equal(r.buy, E.boardRow({ ...s }, "r2", c).buyLimit);
});

test("the plan spends within its money and fills only open spots", () => {
  const room = new Room(auction()), rows = room.rows(0), plan = room.plan(rows, {}, 20);
  assert.ok(plan.L.length <= 3 && plan.L.reduce((t, q) => t + q.c, 0) <= 20);
  assert.ok(room.plan(rows, {}, 10).v <= plan.v + 1e-9);
});
