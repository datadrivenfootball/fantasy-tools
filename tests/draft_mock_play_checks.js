// Checks for app/draft/draft-mock-play.js (JEG-2402), run by
// tests/test_draft_mock_play.py: node tests/draft_mock_play_checks.js <check>,
// with {bundle, lineup} on stdin. Made-up players only. No plan number is
// written down here: the planner may change (JEG-2398).
const fs = require("fs"), vm = require("vm"), path = require("path"), assert = require("assert/strict");
const ROOT = path.resolve(__dirname, ".."), D = path.join(ROOT, "app/draft/draft-");
const E = require(D + "engine.js"), C = require(D + "core.js"), M = require(D + "mock.js"), G = require(D + "gameplan.js"), Play = require(D + "mock-play.js");
const { bundle, lineup } = JSON.parse(fs.readFileSync(0, "utf8"));
const SKILL = ["QB", "RB", "WR", "TE"];
const clone = x => JSON.parse(JSON.stringify(x));
const freeze = x => { if (x && typeof x === "object" && !Object.isFrozen(x)) { Object.freeze(x); Object.values(x).forEach(freeze); } return x; };
const build = state => C.buildModel(bundle, state.league, state.overrides, lineup);
function setup(edit = () => {}, picks = []) {
  const l = C.defaultLeague(); edit(l);
  const s = C.newState(l); s.picks = picks.map(p => C.makePick(p[0], p[1], p[2], false, p[3] === "kept"));
  const state = freeze(C.normalizeState(s));
  return { state, model: build(state) };
}
const PLAIN = setup().model, at = pos => PLAIN.order.filter(k => PLAIN.pos[k] === pos);

// Us: bid up to the plan's Bid to on its targets, and put up the dearest player.
function choose(mock) {
  const t = Play.next(mock), key = t.ours ? t.nominable[0] : t.key;
  const spot = mock.plan.spots.find(s => s.status === "target" && s.key === key);
  const max = t.ours ? E.maxBid(mock.room.teams[mock.room.me], mock.room.league) : t.maxBid;
  return { key, bid: spot && M.canBid(mock.room, mock.room.me, key) ? Math.min(spot.bidTo, max) : 0 };
}
function play(mock, stop = Infinity) {
  while (!Play.next(mock).done && mock.choices.length < stop) mock = Play.step(mock, choose(mock));
  return mock;
}
const begin = (s, seed = 11, more = {}) => Play.start(s.state, s.model, { seed, ...more });

// A finished mock under the league's own rules, counted from its picks.
function legal(mock, model) {
  const { state } = mock, league = state.league, d = C.derive(state, model), keys = state.picks.map(p => p[0]);
  assert.equal(new Set(keys).size, keys.length, "a player is on two rosters");
  d.teams.forEach((t, i) => {
    assert(t.budgetLeft >= 0, `team ${i} is over budget`);
    assert.equal(t.budget, league.teams[i].budget);
    assert.equal(t.overflow, 0, `team ${i} has a player with no spot`);
    C.SLOT_KEYS.forEach(s => assert.equal(t.open[s] || 0, 0, `team ${i} has an open ${s}`));
    assert.equal(t.roster.length, C.rosterSpots(league));
  });
}

// Each sale against the money and spots the team had just before it.
function priced(mock) {
  let m = mock;
  while (m.before) {
    const was = m.before.room, sale = m.last, team = was.teams[sale.winner];
    assert(Number.isInteger(sale.price) && sale.price >= was.league.minBid);
    assert(sale.price <= E.maxBid(team, was.league), "sold over the max bid");
    assert(M.canBid(was, sale.winner, sale.key), "sold to a team with no spot");
    assert.equal(sale.nominator, was.nominator);
    m = m.before;
  }
}

const CHECKS = {
  fullDraft() {
    const s = setup();
    assert.equal(s.state.league.teams.length, 12);
    [11, 12, 13].forEach(seed => {
      const first = begin(s, seed), done = play(first);
      assert.equal(first.available, true);
      assert.deepEqual(done.plan, G.first(s.state, s.model), "the plan is the one from before the draft");
      assert.deepEqual(Play.next(done), { done: true });
      assert.throws(() => Play.step(done, { bid: 1 }), /over/);
      legal(done, s.model); priced(done);
      assert.equal(done.specialists.length, 24);
      assert(done.specialists.every(x => x[2] === s.state.league.minBid));
      assert(done.choices.some(c => c.bid > 0) && done.state.picks.some(p => p[1] === 0));
    });
  },

  otherLeagues() {
    const kept = [[at("RB")[1], 0, 30, "kept"], [at("WR")[2], 3, 41, "kept"], [at("K")[0], 2, 3, "kept"], [at("DST")[1], 0, 0, "kept"]];
    const shapes = [
      setup(() => {}, kept),
      setup(l => { l.teams.length = 10; l.teams[0].budget = 150; l.slots.WR = 3; l.slots.BN = 0; }),
      setup(l => { l.slots.FLEX = 0; l.slots.RBWR = 1; l.slots.WRTE = 1; }, kept),
      setup(l => { l.teams.length = 10; l.teams[4].budget = 260; l.slots.K = 0; }),
    ];
    shapes.forEach(s => { const done = play(begin(s)); legal(done, s.model); priced(done); });
  },

  sameSeed() {
    const s = setup(), a = play(begin(s)), b = play(begin(s));
    assert.deepEqual(a.room.sales, b.room.sales); assert.deepEqual(a.state, b.state);
    assert.deepEqual(Play.record(a, s.model), Play.record(b, s.model));
    assert.notDeepEqual(play(begin(s, 12)).room.sales, a.room.sales);
    assert.notDeepEqual(play(begin(s, 11, { draft: 1 })).room.sales, a.room.sales);
    assert.equal(Play.next(begin(s, 11, { first: 5 })).nominator, 5);
  },

  ourTurn() {
    const s = setup(), m = begin(s, 11, { first: 0 }), t = Play.next(m);
    assert.deepEqual([t.ours, t.key, t.canBid, t.sale, t.minBid], [true, null, null, 1, 1]);
    assert(t.nominable.every(k => SKILL.includes(s.model.pos[k])));
    assert.equal(t.maxBid, E.maxBid(m.room.teams[0], m.room.league));
    // The league's max bid: $200 less $1 for each other spot, kickers and defenses too.
    assert.equal(t.maxBid, s.state.league.budget - (C.rosterSpots(s.state.league) - 1));
    assert.throws(() => Play.step(m, { bid: 5 }), /choice\.key/);
    assert.throws(() => Play.step(m, { key: t.nominable[0], bid: t.maxBid + 1 }), /max bid/);
    const all = Play.step(m, { key: t.nominable[0], bid: t.maxBid });
    assert.equal(all.last.winner, 0); assert(all.last.price <= t.maxBid);
    // Our pick of a player nobody wants, passed: ours at the minimum if no rival bids.
    const cheap = t.nominable[t.nominable.length - 1], passed = Play.step(m, { key: cheap });
    assert.deepEqual(passed.choices, [{ key: cheap, bid: 0 }]);
    if (passed.last.bids.length === 1 && passed.last.winner === 0) assert.equal(passed.last.price, 1);
    const theirs = begin(s, 11, { first: 1 }), u = Play.next(theirs);
    assert.deepEqual([u.ours, u.canBid, u.nominable], [false, true, []]);
    assert.throws(() => Play.step(theirs, { key: u.key === t.nominable[0] ? cheap : t.nominable[0] }), /nomination is/);
    assert.notEqual(Play.step(theirs).last.winner, 0);
  },

  undo() {
    const s = setup(), start = begin(s);
    assert.equal(Play.undo(start), start);
    const five = play(start, 5), copy = clone(five.state), six = Play.step(five, choose(five));
    assert.equal(Play.undo(six), five);
    assert.deepEqual(five.state, copy, "a step changed the mock before it");
    assert.deepEqual(Play.step(Play.undo(six), choose(five)).last, six.last);
    // Undoing the last sale takes the kickers and defenses back out.
    const done = play(start), back = Play.undo(done);
    assert.deepEqual([back.specialists, Play.next(back).done], [[], false]);
    assert.deepEqual(Play.step(back, done.choices[done.choices.length - 1]).state, done.state);
    // Another bid after an undo gives another draft from there.
    let m = five; while (!Play.next(m).done) m = Play.step(m, { key: Play.next(m).ours ? Play.next(m).nominable[0] : undefined });
    assert.notDeepEqual(m.room.sales, done.room.sales);
  },

  saveAndReload() {
    const s = setup(() => {}, [[at("RB")[1], 0, 30, "kept"]]);
    [7, Infinity].forEach(stop => {
      const m = play(begin(s), stop), saved = JSON.parse(JSON.stringify(Play.record(m, s.model)));
      assert.equal(saved.done, stop === Infinity);
      const model = build(Play.stateOf(saved)), back = Play.load(saved, model);
      assert.equal(back.available, true);
      assert.deepEqual([back.room.sales, back.state, back.plan, back.choices, back.specialists], [m.room.sales, m.state, m.plan, m.choices, m.specialists]);
      assert.deepEqual(Play.record(back, model), saved);
      assert.deepEqual(play(back).room.sales, play(m).room.sales);
      assert.deepEqual(Play.undo(back).choices, m.choices.slice(0, -1));
    });
    const saved = clone(Play.record(play(begin(s)), s.model)), why = (r, model = s.model) => Play.load(r, model).reason;
    assert.equal(why({}), "bad_record"); assert.equal(why(null), "bad_record"); assert.equal(why({ ...saved, rivals: "none" }), "bad_record");
    assert.equal(Play.stateOf({}), null);
    const moved = { ...s.model, prices: { ...s.model.prices, market: { ...s.model.prices.market, [at("RB")[3]]: 1 } } };
    assert.equal(why(saved, moved), "prices_changed");
    assert.throws(() => Play.record(play(begin(s), 2), moved), /not the model/);
    const other = clone(saved); other.sales[3].price += 1;
    assert.equal(why(other), "replay_differs");
    const bad = clone(saved); bad.choices[3] = { key: bad.choices[3].key, bid: 100000 };
    assert.equal(why(bad), "replay_differs");
  },

  compare() {
    const s = setup(), done = play(begin(s)), got = Play.compare(done, s.model), want = G.check(done.plan, done.state, s.model);
    assert.equal(got.available, true);
    assert.deepEqual([got.landed, got.miss, got.targets, got.openSpots], [want.landed, want.miss, want.targets, 0]);
    assert.deepEqual(got.value, { ...want.value, pricedRoster: want.value.roster, unpriced: [] });
    assert.equal(got.landed.got, done.plan.spots.filter(x => x.status === "target" && SKILL.includes(s.model.pos[x.key]) && done.state.picks.some(p => p[0] === x.key && p[1] === 0)).length);
    assert.equal(got.miss.sales, done.room.sales.filter(x => done.plan.prices[x.key] && s.model.prices.ours[x.key] != null).length);
    assert.deepEqual(Play.record(done, s.model).result, got);
    const early = Play.compare(begin(s), s.model);
    assert.deepEqual([early.miss.average, early.landed.got], [null, 0]); assert(early.openSpots > 0);
    // A player of ours with no price: no roster total, never one that counts him as 0.
    const mine = done.state.picks.find(p => p[1] === 0 && SKILL.includes(s.model.pos[p[0]]))[0], ours = { ...s.model.prices.ours };
    delete ours[mine];
    const holed = Play.compare(done, { ...s.model, prices: { ...s.model.prices, ours } });
    assert.deepEqual([holed.value.roster, holed.value.difference, holed.value.unpriced], [null, null, [mine]]);
    assert(holed.value.pricedRoster <= got.value.roster);
  },

  // Sales, past auctions and the saved link of the real draft play no part and stay as they were.
  realDraftUntouched() {
    const clean = setup(() => {}, [[at("RB")[1], 0, 30, "kept"]]);
    const real = clone(clean.state);
    real.picks.push(C.makePick(at("RB")[0], 0, 60), C.makePick(at("WR")[0], 2, 55));
    real.tend = [{ label: "2025", budget: 200, QB: [10], RB: [60], WR: [50], TE: [20] }];
    const before = JSON.stringify(real); freeze(real);
    const model = freeze(build(real)), m = play(Play.start(real, model, { seed: 11 }));
    assert.equal(JSON.stringify(real), before);
    assert.deepEqual(m.state, play(begin(clean)).state);
    assert(!("tend" in m.setup) && !("tend" in m.state));
    assert.equal(m.setup.picks.length, 1);
    const saved = JSON.stringify(Play.record(m, model));
    assert(!saved.includes('"tend"'));
  },

  notAvailable() {
    const ask = (edit, extra = {}, picks) => { const s = setup(edit, picks); return Play.start({ ...s.state, ...extra }, s.model, { seed: 1 }); };
    const no = reason => ({ available: false, reason });
    assert.deepEqual(ask(l => { l.slots.QB = 2; }), no("two_qb"));
    assert.deepEqual(ask(l => { l.slots.SUPERFLEX = 1; }), no("superflex"));
    assert.deepEqual(ask(l => { l.minBid = 2; }), no("min_bid"));
    assert.deepEqual(ask(() => {}, { snake: { draftType: "snake", draftOrder: [], thirdRoundReversal: false } }), no("snake"));
    // Keepers that leave a team short of $1 a spot, or that don't fit.
    assert.deepEqual(ask(() => {}, {}, [[at("RB")[0], 3, 199, "kept"]]), no("keepers"));
    assert.deepEqual(ask(() => {}, {}, [[at("K")[0], 3, 1, "kept"], [at("K")[1], 3, 1, "kept"]]), no("keepers"));
    assert.deepEqual(ask(() => {}, {}, [[at("RB")[0], 0, 190, "kept"]]), no("no_money"));
    const s = setup();
    assert.throws(() => Play.start(s.state, s.model), /seed/);
    assert.throws(() => Play.start(s.state, s.model, { seed: 1, rivals: "mine" }), /rival model/);
  },

  // The browser loads the same files with no require, no storage, no network, no clock and no Math.random.
  browser() {
    const box = vm.createContext({ console }), files = ["app/trade-value-chart/assets/value-model.js", ...["engine", "core", "mock", "plan", "gameplan", "mock-play"].map(f => `app/draft/draft-${f}.js`)];
    vm.runInContext("const no = () => { throw new Error('not allowed'); }; Math.random = no; globalThis.Date = no; for (const k of ['localStorage','sessionStorage','fetch','XMLHttpRequest','document','indexedDB']) Object.defineProperty(globalThis, k, { get: no });", box);
    files.forEach(f => vm.runInContext(fs.readFileSync(path.join(ROOT, f), "utf8"), box));
    const s = setup();
    box.input = JSON.stringify({ state: s.state, model: s.model });
    const out = vm.runInContext(`(() => { const i = JSON.parse(input); let m = DraftMockPlay.start(i.state, i.model, { seed: 11 });
      while (!DraftMockPlay.next(m).done) { const t = DraftMockPlay.next(m); m = DraftMockPlay.step(m, { key: t.ours ? t.nominable[0] : t.key }); }
      return JSON.stringify(DraftMockPlay.record(m, i.model)); })()`, box);
    let m = begin(s); while (!Play.next(m).done) { const t = Play.next(m); m = Play.step(m, { key: t.ours ? t.nominable[0] : t.key }); }
    assert.deepEqual(JSON.parse(out), Play.record(m, s.model));
  },
};
CHECKS[process.argv[2]](); process.stdout.write(JSON.stringify("ok"));
