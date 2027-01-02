// node --test tests/test_draft_rival_limits.mjs   (JEG-2372; made-up players)
import test from "node:test";
import assert from "node:assert/strict";
import { backupShare, readRoom, rivalLimits, startingValues, worth, shape } from "../tools/draft_rival_limits.mjs";

const near = (x, y, e = 1e-9) => assert.ok(Math.abs(x - y) <= e, `${x} is not ${y}`);
const ZERO = { QB: 0, RB: 0, WR: 0, TE: 0, FLEX: 0, SUPERFLEX: 0, K: 0, DST: 0, BN: 0 };
// Three teams, $48, two RB spots and two bench spots. The list prices add up to the
// room's $144:
const LIST = { Star: 29, Ace: 26, Bolt: 21, Cobb: 16, Dunn: 13, Eads: 11, Vance: 8, Foy: 6, Gill: 5, Hart: 4, Ives: 3, Jett: 2 };
const league = { teams: 3, budget: 48, minBid: 1, slots: { ...ZERO, RB: 2, BN: 2 } };
const pos = Object.fromEntries(Object.keys(LIST).map(k => [k, "RB"])), value = new Map(Object.entries(LIST).map(([k, p]) => [k, p - 1]));
function state(sales = [], { me = null, lg = league, at = pos } = {}) {
  const spots = Object.values(lg.slots).reduce((t, n) => t + n, 0);
  const teams = Array.from({ length: lg.teams }, (_, id) => {
    const roster = sales.filter(s => s[1] === id).map(s => ({ key: s[0], pos: at[s[0]] })), open = { ...lg.slots };
    roster.forEach(x => { const s = [x.pos, "RBWR", "WRTE", "FLEX", "BN"].find(q => open[q] > 0 && (q === x.pos || q === "BN" || { RBWR: "RB WR", WRTE: "WR TE", FLEX: "RB WR TE" }[q]?.includes(x.pos))); open[s] -= 1; });
    assert.equal(Object.values(open).reduce((t, n) => t + n, 0), spots - roster.length);
    return { id, roster, open, budgetLeft: lg.budget - sales.filter(s => s[1] === id).reduce((t, s) => t + s[2], 0) };
  });
  return { league: lg, me, teams, available: Object.keys(at).filter(k => !sales.some(s => s[0] === k)), pos: at };
}
const ask = (k, sales, opts) => rivalLimits(readRoom(state(sales, opts), value, LIST), k);
// Everyone above Vance is gone, and team 2 still has an RB spot to fill.
const LATE = [["Star", 0, 29], ["Ace", 1, 26], ["Bolt", 2, 21], ["Cobb", 0, 16], ["Dunn", 1, 13], ["Eads", 1, 5]];

test("the backup shares come from the missed-game rates, and match the source within 0.03", () => {
  near(backupShare("RB", 1, 1), (0.21 + 1 / 17) / 0.79);
  [["RB", 2, 1, 0.60], ["RB", 2, 2, 0.09], ["WR", 3, 1, 0.65], ["WR", 3, 2, 0.15], ["TE", 1, 1, 0.32], ["QB", 1, 1, 0.17]].forEach(([p, n, d, v]) => near(backupShare(p, n, d), v, 0.03));
});
test("a roster is worth its starters in full and its backups by how often they start", () => {
  near(worth(shape(league), [{ pos: "RB", v: 5 }, { pos: "RB", v: 20 }, { pos: "RB", v: 10 }]), 30 + 5 * backupShare("RB", 2, 1));
});
test("a bench-level player nominated first adds bench value, though every starting spot is empty", () => {
  const q = ask("Vance", []);
  assert.deepEqual(q.rivals.map(r => r.role), ["bench", "bench", "bench"]);
  near(q.rivals[0].adds, 7 * backupShare("RB", 2, 1));
});
test("the same player late, with the better ones gone, is a starter for the team that still needs one", () => {
  const first = ask("Vance", []), late = ask("Vance", LATE);
  assert.equal(late.wins.team, 2); assert.equal(late.rivals[0].role, "starts");
  near(late.rivals[0].adds, 7 - 5 + 5 * backupShare("RB", 2, 1)); // without him Foy, a 5, starts
  assert.ok(late.rivals[0].adds > first.rivals[0].adds);
  assert.deepEqual(late.rivals.slice(1).map(r => r.role), ["bench", "bench"]);
});
test("a team short of money fills its two spots with two different players", () => {
  const s = state(); s.teams[2].budgetLeft = 20; // $9 a spot: Vance and Foy are the best it can afford
  const poor = rivalLimits(readRoom(s, value, LIST), "Star").rivals.find(r => r.id === 2);
  near(poor.adds, 28 + 7 + 5 * backupShare("RB", 2, 1) - (7 + 5)); // not Vance twice
});
test("players of equal value give the same answer whatever order they were bought in", () => {
  const sh = shape({ ...league, slots: { ...ZERO, RB: 1, WR: 1, FLEX: 1, BN: 2 } });
  const own = [["a", "RB", 20], ["b", "RB", 10], ["c", "WR", 20], ["d", "WR", 10]].map(([key, p, v]) => ({ key, pos: p, v })), him = { key: "x", pos: "RB", v: 9 };
  const gain = o => worth(sh, [...o, him]) - worth(sh, o), swap = [own[2], own[3], own[0], own[1]];
  near(gain(own), gain(swap)); near(gain(own), gain(own.slice().reverse())); near(worth(sh, own), worth(sh, swap));
});
test("the two prices: $1 past the second-highest limit, never past the highest; and $1 past the highest", () => {
  const q = ask("Vance", LATE), [a, b] = q.rivals;
  near(q.sells.price, Math.min(a.limit, b.limit + 1)); near(q.wins.price, a.limit + 1);
  assert.equal(q.sells.team, b.id); assert.equal(q.wins.team, a.id);
});
test("we are not our own rival, and one rival alone pays $1", () => {
  assert.ok(ask("Vance", LATE, { me: 2 }).rivals.every(r => r.id !== 2));
  const two = { ...league, teams: 2 };
  const q = ask("Star", [], { me: 0, lg: two });
  assert.equal(q.rivals.length, 1); assert.equal(q.sells.price, 1);
});
test("no spot he can take means out, and nobody passes his max bid", () => {
  const full = [["Foy", 0, 1], ["Gill", 0, 1], ["Hart", 0, 1], ["Ives", 0, 1], ["Ace", 1, 45]], q = ask("Star", full);
  assert.deepEqual(q.rivals.map(r => r.id).sort(), [1, 2]);
  assert.equal(q.rivals.find(r => r.id === 1).maxBid, 1); assert.equal(q.rivals.find(r => r.id === 1).limit, 1);
  q.rivals.forEach(r => assert.ok(r.limit >= 1 && r.limit <= r.maxBid));
});
test("the same state gives the same answer, whatever order the players and teams come in", () => {
  const s = state(LATE), t = { ...s, available: s.available.slice().reverse(), teams: s.teams.slice().reverse() };
  assert.deepEqual(rivalLimits(readRoom(s, value, LIST), "Vance"), rivalLimits(readRoom(t, value, LIST), "Vance"));
});
test("a player worth nothing goes for $1", () => {
  const at = { ...pos, Nobody: "RB" };
  assert.equal(rivalLimits(readRoom(state([], { at }), value, LIST), "Nobody").sells.price, 1);
});

// Ten teams with every kind of spot: in an empty room the rule gives the list back.
const P = ["RB", "WR", "WR", "RB", "WR", "TE", "RB", "WR", "QB"], BIG = { ...ZERO, QB: 1, RB: 2, WR: 2, TE: 1, K: 1, DST: 1, BN: 5 };
function big(extra) {
  const lg = { teams: 10, budget: 200, minBid: 1, slots: { ...BIG, ...extra } }, at = {}, price = {}, size = Object.values(lg.slots).reduce((t, n) => t + n, 0);
  for (let i = 0; i < 110; i += 1) { const k = `p${String(i).padStart(3, "0")}`; at[k] = P[i % 9]; price[k] = Math.exp(-i / 26); }
  const f = lg.teams * (lg.budget - size) / Object.values(price).reduce((t, x) => t + x, 0);
  Object.keys(price).forEach(k => { price[k] = 1 + f * price[k]; });
  return { lg, at, price, value: startingValues(lg, price, at) };
}
[["FLEX", { FLEX: 1 }, 0.1], ["RB/WR and WR/TE", { RBWR: 1, WRTE: 1 }, 2], ["all three", { RBWR: 1, WRTE: 1, FLEX: 1 }, 0.5]].forEach(([name, extra, within]) => {
  test(`${name}: an empty room gives back the list price, within $${within}`, () => {
    const b = big(extra), room = readRoom(state([], { lg: b.lg, at: b.at }), b.value, b.price);
    Object.keys(b.price).forEach(k => near(rivalLimits(room, k).sells.price, b.price[k], within));
  });
});
test("keepers: cheap ones leave more money, so everyone else costs more", () => {
  const b = big({ FLEX: 1 }), keep = c => Object.keys(b.price).slice(0, 10).map((k, i) => [k, i, c * b.price[k]]);
  const at = c => rivalLimits(readRoom(state(keep(c), { lg: b.lg, at: b.at }), b.value, b.price), "p010").sells.price;
  assert.ok(at(0.5) > at(1) && at(1) > at(1.4));
});
test("superflex and two-QB leagues are not available", () => {
  [{ SUPERFLEX: 1 }, { QB: 2 }].forEach(x => {
    const lg = { ...league, slots: { ...league.slots, ...x } };
    assert.deepEqual(rivalLimits(readRoom(state([], { lg }), value, LIST), "Star"), { available: false, rivals: [], sells: null, wins: null });
  });
});
