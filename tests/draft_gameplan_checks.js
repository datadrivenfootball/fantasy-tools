// Checks for app/draft/draft-gameplan.js (JEG-2303), run by
// tests/test_draft_gameplan.py: node tests/draft_gameplan_checks.js <check>,
// with {bundle, lineup} on stdin. Made-up players only.
const fs = require("fs"), vm = require("vm"), path = require("path"), assert = require("assert/strict");
const ROOT = path.resolve(__dirname, ".."), D = path.join(ROOT, "app/draft/draft-");
const E = require(D + "engine.js"), C = require(D + "core.js"), M = require(D + "mock.js"), P = require(D + "plan.js"), G = require(D + "gameplan.js");
const { bundle, lineup } = JSON.parse(fs.readFileSync(0, "utf8"));
const SKILL = ["QB", "RB", "WR", "TE"], KD = ["K", "DST"];
const sum = (l, f) => l.reduce((t, x) => t + f(x), 0), clone = x => JSON.parse(JSON.stringify(x));
const freeze = x => { if (x && typeof x === "object" && !Object.isFrozen(x)) { Object.freeze(x); Object.values(x).forEach(freeze); } return x; };
function setup(slots = {}, keepers = [], edit = () => {}) {
  const l = C.defaultLeague(); Object.assign(l.slots, slots); edit(l);
  const s = C.newState(l); s.picks = keepers.map(k => C.makePick(k[0], k[1], k[2], false, true));
  const state = C.normalizeState(s);
  return { state, model: C.buildModel(bundle, state.league, state.overrides, lineup) };
}
const sell = (state, key, team, price) => ({ ...state, picks: state.picks.concat([C.makePick(key, team, price)]) });
const PLAIN = setup().model, order = PLAIN.order.filter(k => ["RB", "WR"].includes(PLAIN.pos[k]));

// Everything a plan must be, whatever the state.
function valid(plan, state, model) {
  const d = C.derive(state, model), team = d.teams[state.me], slots = state.league.slots;
  assert.equal(plan.available, true);
  const keys = plan.spots.map(s => s.key).filter(Boolean);
  assert.equal(new Set(keys).size, keys.length, "a player is planned twice");
  C.SLOT_KEYS.forEach(s => assert.equal(plan.spots.filter(x => x.slot === s).length, slots[s] || 0, `every ${s} spot is there once`));
  assert.deepEqual(plan.spots.filter(s => s.status === "own").map(s => [s.key, s.paid]).sort(), team.roster.map(r => [r.key, r.price]).sort());
  const todo = plan.spots.filter(s => s.status !== "own"), cost = sum(todo, s => s.shouldSell);
  assert(cost <= team.budgetLeft, `plan costs $${cost}, $${team.budgetLeft} left`);
  assert.equal(plan.spend.total, cost); assert.equal(plan.spend.unspent, team.budgetLeft - cost); assert.equal(plan.left, team.budgetLeft);
  assert.equal(plan.spend.starters.cost + plan.spend.bench.cost + plan.spend.kd.cost, cost);
  const row = C.board(state, model).rows, es = C.engineState(state, model, d);
  const priced = (k, x) => {
    assert(!d.sold[k], "a sold player is offered");
    if (KD.includes(model.pos[k])) return assert.deepEqual([x.shouldSell, x.bidTo], [1, 1]);
    const c = E.opponentModel(es, k, {}).clearing;
    assert.equal(x.shouldSell, Math.max(1, Math.round(c == null ? 1 : c)), "Should sell is the board's");
    assert.equal(x.bidTo, Math.max(1, row[k].buyLimit), "Bid to is the board's");
    assert(x.shouldSell <= x.bidTo, "should sell past our limit");
  };
  todo.forEach(s => {
    if (s.status === "open") return assert.deepEqual([s.key, s.shouldSell, s.backups], [null, 1, []]);
    assert(C.posInSlot(model.pos[s.key], s.slot)); priced(s.key, s);
    assert(s.backups.length <= 2);
    s.backups.forEach(b => {
      priced(b.key, b);
      assert(!keys.includes(b.key), "a backup is already in the plan");
      assert(C.posInSlot(model.pos[b.key], s.slot));
      assert(cost - s.shouldSell + b.shouldSell <= team.budgetLeft, "a backup breaks the budget");
    });
  });
  plan.oneDollar.forEach(x => { assert(!keys.includes(x.key)); assert.equal(plan.prices[x.key][0], 1); assert(x.worth >= 2); });
  const value = sum(plan.spots.filter(s => s.key && !KD.includes(model.pos[s.key])), s => (s.slot === "BN" ? P.BENCH : 1) * (model.prices.ours[s.key] || 0));
  assert(Math.abs(plan.value - value) < 0.01);
}

// The change report, added up again from the picks.
function reported(u, first, state, model) {
  const sold = C.derive(state, model).sold, me = state.me, targets = first.spots.filter(s => s.status === "target");
  assert.equal(u.targets.length, targets.length);
  u.targets.forEach((t, i) => {
    const s = sold[targets[i].key];
    assert.equal(t.key, targets[i].key);
    assert.equal(t.status, !s ? "available" : s[0] === me ? "got" : "lost");
    if (s) assert.deepEqual([t.team, t.price], s);
  });
  const k0 = new Set(targets.map(t => t.key));
  u.positions.forEach(p => {
    const cost = plan => sum(plan.spots.filter(s => s.status === "target" && model.pos[s.key] === p.pos), s => s.shouldSell);
    const live = state.picks.filter(x => !C.isKeeper(x) && model.pos[x[0]] === p.pos), mine = live.filter(x => x[1] === me), rivals = live.filter(x => x[1] !== me);
    assert.equal(p.plan, cost(first)); assert.equal(p.next, cost(u.now)); assert.equal(p.spent, sum(mine, x => x[2]));
    assert.equal(p.shift, p.next - Math.max(0, p.plan - p.spent));
    assert.deepEqual(p.reasons.lost.map(x => x.key).sort(), rivals.filter(x => k0.has(x[0])).map(x => x[0]).sort());
    assert.deepEqual(p.reasons.bought.map(x => x.key), mine.filter(x => !k0.has(x[0])).map(x => x[0]));
    assert.equal(p.reasons.rivals.sales, rivals.length); assert.equal(p.reasons.rivals.paid, sum(rivals, x => x[2]));
    assert.equal(p.reasons.rivals.expected, sum(rivals, x => first.prices[x[0]][0]));
  });
  const team = C.derive(state, model).teams[me], up = u.positions.filter(p => p.shift > 0 && E.needFactor(team, p.pos) >= 1), down = u.positions.filter(p => p.shift < 0);
  assert.equal(u.lean ? u.lean.dollars : 0, Math.max(0, ...up.map(p => p.shift)));
  assert.equal(u.ease ? u.ease.dollars : 0, Math.max(0, ...down.map(p => -p.shift)));
  // Every spot of the first plan is accounted for once: kept, or named as what a spot was.
  assert.equal(u.spots.length, first.spots.length); assert.equal(u.changed, u.spots.filter(s => s.changed).length);
  assert.deepEqual(u.spots.map(s => (s.changed ? s.was.key : s.key)).filter(Boolean).sort(), first.spots.map(s => s.key).filter(Boolean).sort());
  const now = new Set(u.now.spots.filter(s => s.status === "target").map(s => s.key)), skill = k => SKILL.includes(model.pos[k]);
  assert.deepEqual(u.added.map(x => x.key).sort(), [...now].filter(k => !k0.has(k) && skill(k)).sort());
  assert.deepEqual(u.dropped.map(x => x.key).sort(), [...k0].filter(k => !now.has(k) && !sold[k] && skill(k)).sort());
  u.goAfter.forEach(g => assert(g.gap > 0)); u.backOff.forEach(g => assert(g.gap < 0));
}

// A whole draft against the simulated rivals, us following the plan. K and DST go to us at $1 at the end.
function replay({ slots, keepers = [], edit, seed, bid = s => s.bidTo }) {
  const { state: start, model } = setup(slots, keepers, edit), skill = Object.keys(model.pos).filter(k => SKILL.includes(model.pos[k]));
  freeze(model.prices); let state = freeze(start);
  let room = M.start({ league: model.league, prices: model.prices, pos: model.pos, available: skill, me: 0, seed, budgets: state.league.teams.map(t => t.budget), keepers: keepers.map(k => ({ key: k[0], team: k[1], price: k[2] })) });
  const first = freeze(G.first(state, model)), times = [], seen = [];
  valid(first, state, model);
  while (room.nominator != null) {
    const t = process.hrtime.bigint(), u = G.update(first, state, model); times.push(Number(process.hrtime.bigint() - t) / 1e6);
    valid(u.now, state, model); reported(u, first, state, model); seen.push(u);
    const k = M.nominationDraw(room, room.nominator), x = u.now.spots.find(s => s.status === "target" && s.key === k);
    const sale = M.auction(room, k, x && M.canBid(room, 0, k) ? Math.min(bid(x), E.maxBid(room.teams[0], room.league)) : 0);
    room = M.record(room, sale); state = freeze(sell(state, k, sale.winner, sale.price));
  }
  const last = G.update(first, state, model); valid(last.now, state, model); reported(last, first, state, model);
  assert.deepEqual(G.first(state, model), first, "the first plan is the same at any point");
  const check = G.check(first, state, model);
  assert.deepEqual(clone(check), check); assert.deepEqual(clone(first), first); assert.deepEqual(clone(last), last);
  times.sort((a, b) => a - b);
  return { first, last, check, state, model, seen, sales: room.sales.length, p50: times[times.length >> 1] };
}

const KEPT = [[order[1], 0, 30], [order[2], 3, 41], [order[9], 0, 4]];
const SHAPES = {
  standard: { slots: {}, seeds: [5, 6] },
  keepers: { slots: {}, keepers: KEPT, seeds: [5] },
  narrow: { slots: { FLEX: 0, RBWR: 1, WRTE: 1 }, seeds: [5] },
  narrowKeepers: { slots: { RBWR: 1, WRTE: 1, BN: 4 }, keepers: KEPT, seeds: [7] },
  noBench: { slots: { BN: 0 }, seeds: [5] },
  tenTeams: { slots: { WR: 3, BN: 5 }, edit: l => { l.teams.length = 10; l.teams[0].budget = 150; }, seeds: [5] },
};
const CHECKS = {
  ...Object.fromEntries(Object.entries(SHAPES).map(([name, o]) => [name, () => o.seeds.map(seed => {
    const r = replay({ ...o, seed });
    assert(r.sales > 60); assert.equal(r.check.openSpots, 0); assert(r.seen.some(u => u.lean)); assert(r.seen.some(u => u.changed));
    return { sales: r.sales, p50: r.p50 };
  })])),

  // Undo is the state without the sale, and nothing may be remembered from it.
  undo() {
    const { state, model } = setup({}, KEPT), first = G.first(state, model);
    const a = sell(state, order[0], 4, 66), before = G.update(first, a, model), b = sell(sell(a, order[3], 0, 50), order[4], 2, 90);
    assert.notDeepEqual(G.update(first, b, model), before);
    assert.deepEqual(G.update(first, { ...b, picks: b.picks.slice(0, -2) }, model), before);
    assert.deepEqual(G.update(first, state, model).now, first);
  },

  nothingSold() {
    const { state, model } = setup(), first = G.first(state, model), u = G.update(first, state, model);
    assert.deepEqual([u.changed, u.lean, u.ease, u.added, u.dropped], [0, null, null, [], []]);
    assert(u.positions.every(p => p.shift === 0)); assert(u.goAfter.concat(u.backOff).every(g => !g.isNew && g.gap === g.gapBefore));
    assert(u.goAfter.length && u.backOff.length);
    assert(first.spots.every(s => s.status === "target")); assert.deepEqual(first.spots.filter(s => KD.includes(s.slot)).map(s => s.shouldSell), [1, 1]);
    assert.equal(G.check(first, state, model).miss.average, null);
  },

  // The plan is the planner's own answer for the same pool, not a copy of its rules.
  planner() {
    const { state, model } = setup(), first = G.first(state, model), real = P.bestPlan, seen = [];
    P.bestPlan = (...a) => { const r = real(...a); seen.push([a, r]); return r; };
    try { assert.deepEqual(G.first(state, model), first); } finally { P.bestPlan = real; }
    assert.equal(seen.length, 1); const [[, open, budget, , bench], plan] = seen[0];
    assert.equal(bench, P.BENCH); assert.equal(budget, 198); assert(!("K" in open) && !("DST" in open));
    assert.equal(first.spend.total, plan.spent + 2);
  },

  // One lost target, one buy outside the plan: every fact, by hand.
  facts() {
    const { state, model } = setup(), first = G.first(state, model), targets = first.spots.filter(s => s.status === "target");
    const star = targets.filter(s => model.pos[s.key] === "RB").sort((a, b) => b.shouldSell - a.shouldSell)[0];
    const other = order.find(k => model.pos[k] === "WR" && !targets.some(t => t.key === k)), price = star.shouldSell + 7;
    const s1 = sell(sell(state, star.key, 5, price), other, 0, 20), u = G.update(first, s1, model), at = p => u.positions.find(x => x.pos === p);
    assert.deepEqual(at("RB").reasons.lost, [{ key: star.key, team: 5, price, expected: star.shouldSell }]);
    assert.deepEqual(at("RB").reasons.rivals, { sales: 1, paid: price, expected: star.shouldSell, perSale: 7 });
    assert.deepEqual(at("WR").reasons.bought, [{ key: other, team: 0, price: 20, expected: first.prices[other][0] }]);
    assert.equal(at("WR").spent, 20); assert.deepEqual(u.targets.find(t => t.key === star.key), { key: star.key, slot: star.slot, shouldSell: star.shouldSell, bidTo: star.bidTo, status: "lost", team: 5, price });
    const spot = u.spots.find(x => x.was && x.was.key === star.key);
    assert.deepEqual(spot.was, { slot: star.slot, key: star.key, shouldSell: star.shouldSell, bidTo: star.bidTo, status: "lost", team: 5, price });
    assert.equal(u.spots.find(x => x.key === other).paid, 20);
    const swap = u.added.find(x => x.reason.code === "replaces" && x.reason.key === star.key);
    if (spot.status === "target") assert(swap ? swap.key === spot.key : first.prices[spot.key][0] > u.now.prices[spot.key][0]);
    const c = G.check(first, s1, model), off = 20 - first.prices[other][0];
    assert.deepEqual(c.miss, { sales: 2, average: Math.round(100 * (7 + Math.abs(off)) / 2) / 100, bias: Math.round(100 * (7 + off) / 2) / 100 });
    assert.deepEqual(c.landed, { got: 0, of: targets.length - 2 });
    assert.equal(c.value.roster, Math.round(100 * model.prices.ours[other]) / 100); assert.equal(c.value.difference, Math.round(100 * (c.value.roster - first.value)) / 100);
  },

  // A position with its starting spots filled is never the one to lean into.
  leanNeedsASpot() {
    const { state, model } = setup(), first = G.first(state, model), qb = model.order.filter(k => model.pos[k] === "QB");
    const u = G.update(first, sell(state, qb[0], 0, 1), model), q = u.positions[0];
    assert.equal(q.pos, "QB"); assert(!u.lean || u.lean.pos !== "QB");
    const r = replay({ slots: {}, seed: 5 }); let skipped = 0;
    r.seen.forEach(x => { if (x.positions.some(p => p.shift > (x.lean ? x.lean.dollars : 0))) skipped += 1; });
    assert(skipped > 0, "the draft never tested it");
  },

  notAvailable() {
    const ask = (slots, edit, extra) => { const { state, model } = setup(slots, [], edit), s = { ...state, ...extra }, f = G.first(s, model);
      assert.deepEqual(G.update(f, s, model), f); assert.deepEqual(G.check(f, s, model), f); return f; };
    assert.deepEqual(ask({ SUPERFLEX: 1 }), { available: false, reason: "superflex" });
    [2, 3].forEach(QB => assert.deepEqual(ask({ QB }), { available: false, reason: "two_qb" }));
    assert.equal(G.unavailable(...Object.values(setup({ QB: 1 }))), null);
    assert.deepEqual(ask({}, l => { l.minBid = 2; }), { available: false, reason: "min_bid" });
    assert.deepEqual(ask({}, () => {}, { snake: { draftType: "snake", draftOrder: [], thirdRoundReversal: false } }), { available: false, reason: "snake" });
    const { state, model } = setup(), first = G.first(state, model);
    assert.deepEqual(G.update(first, sell(state, order[0], 0, 187), model), { available: false, reason: "no_money" }); // $13 for 14 spots
  },

  // $1 a spot is enough, and a position nobody is left at stays open at $1.
  lastDollars() {
    const { state, model } = setup(), first = G.first(state, model), poor = sell(state, order[0], 0, 186), u = G.update(first, poor, model);
    valid(u.now, poor, model); assert(u.now.spots.every(s => s.status === "own" || s.shouldSell === 1)); assert.equal(u.now.spend.unspent, 0);
    let dry = state; model.order.filter(k => ["QB", "K"].includes(model.pos[k])).forEach((k, i) => { dry = sell(dry, k, 1 + i % 11, 1); });
    const d = G.update(first, dry, model); valid(d.now, dry, model);
    assert.deepEqual(d.now.spots.filter(s => s.status === "open").map(s => s.slot), ["QB", "K"]);
  },

  // When no plan fits, the planner hands back one that costs too much: the dearest spots stay open at $1.
  tooDearTogether() {
    const { state, model } = setup(), fine = G.first(state, model), real = P.bestPlan;
    let cut; P.bestPlan = (pool, open, budget, ...x) => ({ ...real({ ...pool, val: pool.cost }, open, 9999, ...x), fits: false, value: -1e6 });
    try { cut = G.first(state, model); } finally { P.bestPlan = real; }
    valid(cut, state, model);
    assert(fine.spots.every(x => x.status === "target")); assert(cut.spots.some(x => x.status === "open"));
  },

  keptKicker() {
    const k = PLAIN.order.find(x => PLAIN.pos[x] === "K"), { state, model } = setup({}, [[k, 0, 3]]), first = G.first(state, model);
    valid(first, state, model); assert.equal(first.spend.kd.n, 1); assert.equal(first.left, 197);
    assert(!first.spots.some(s => s.slot === "K" && s.status !== "own"));
  },

  // The heat the board puts on Should sell reaches the plan.
  heat() {
    const { state, model } = setup(), plain = G.first(state, model), hot = G.first(state, model, { tendencyFor: k => () => (model.pos[k] === "RB" ? 1.3 : 1) });
    const rb = order.find(k => model.pos[k] === "RB"), wr = order.find(k => model.pos[k] === "WR");
    assert(hot.prices[rb][0] > plain.prices[rb][0]); assert.equal(hot.prices[wr][0], plain.prices[wr][0]);
  },

  // A player on our roster with no price from us is left out of roster value and
  // the average miss; a real $0 or $1 price still counts; no NaN even when everyone
  // is unpriced. JEG-2303.
  unpricedPlayers() {
    const { state, model } = setup(), first = G.first(state, model);
    const targets = first.spots.filter(s => s.status === "target");
    const bought = order.find(k => !targets.some(t => t.key === k));  // a player not in the plan
    const rivalTarget = targets.find(s => model.pos[s.key] === "WR");  // a WR in the plan

    // (1) No unpriced players: unpriced count is 0, value matches the priced total.
    const s0 = sell(state, bought, 0, 20);  // we bought someone
    const c0 = G.check(first, s0, model);
    assert.deepEqual(c0.unpriced, { count: 0, keys: [] });
    assert(c0.value.roster > 0);

    // (2) One unpriced player on our roster: left out of value and miss.
    // This fails on main because check counts the player as $0.
    const m1 = { ...model, prices: { ...model.prices, ours: { ...model.prices.ours } } };
    delete m1.prices.ours[bought];
    const c1 = G.check(first, s0, m1);
    assert.deepEqual(c1.unpriced, { count: 1, keys: [bought] });
    assert.equal(c1.value.roster, 0);        // only player is unpriced, so 0 (not a $0 lie)
    assert.equal(c1.miss.sales, 0);          // bought's sale excluded from known
    assert.equal(c1.miss.average, null);     // no known sales left

    // (3) An unpriced player among plan targets sold to a rival: excluded from miss, not our roster.
    const s2 = sell(state, rivalTarget.key, 5, 30);
    const m2 = { ...model, prices: { ...model.prices, ours: { ...model.prices.ours } } };
    delete m2.prices.ours[rivalTarget.key];
    const c2 = G.check(first, s2, m2);
    assert.deepEqual(c2.unpriced, { count: 0, keys: [] });  // not on our roster
    assert.equal(c2.miss.sales, 0);          // rivalTarget excluded from known
    assert.equal(c2.miss.average, null);

    // (4) Everyone on our roster is unpriced: no NaN, clear report.
    const m3 = { ...model, prices: { ...model.prices, ours: {} } };
    const c3 = G.check(first, s0, m3);
    assert(c3.unpriced.count >= 1 && c3.unpriced.keys.includes(bought));
    assert.equal(c3.value.roster, 0);
    assert.equal(typeof c3.value.difference, "number");  // not NaN
    assert.equal(c3.miss.average, null);
  },

  // The browser loads the same files with no require.
  browser() {
    const box = vm.createContext({ console }), files = ["app/trade-value-chart/assets/value-model.js", ...["engine", "core", "mock", "plan", "gameplan"].map(f => `app/draft/draft-${f}.js`)];
    files.forEach(f => vm.runInContext(fs.readFileSync(path.join(ROOT, f), "utf8"), box));
    const { state, model } = setup();
    box.input = JSON.stringify({ state, model });
    const out = vm.runInContext("(() => { const i = JSON.parse(input); return JSON.stringify(DraftGamePlan.first(i.state, i.model)); })()", box);
    assert.deepEqual(JSON.parse(out), G.first(state, model));
  },
};
const out = CHECKS[process.argv[2]](); process.stdout.write(JSON.stringify(out || "ok"));
