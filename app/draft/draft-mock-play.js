// DDF draft tool, playing a mock auction (JEG-2402). Pure functions: no DOM, no
// network, no clock, no unseeded randomness. Runs in the browser
// (window.DraftMockPlay) and under Node (require). No page loads it yet. It
// returns facts and dollars as plain data; the wording belongs to the screen.
//
//   mock = DraftMockPlay.start(state, model, {seed})  the plan first, then the room
//   turn = DraftMockPlay.next(mock)                   who nominates, and whom
//   mock = DraftMockPlay.step(mock, {key, bid})       one sale; bid 0 or none: pass
//   mock = DraftMockPlay.undo(mock)
//   save = DraftMockPlay.record(mock, model)          plain data, with the result
//   mock = DraftMockPlay.load(save, model)            the same mock again
//   DraftMockPlay.compare(mock, model)                against the first plan
//
// The rivals and the sale are DraftMock's, the plan and the result are
// DraftGamePlan's. This file joins them and keeps the mock's own DraftCore
// state. Of the real draft's state it reads the league, our team, the keepers,
// the value overrides and ourFactor: never a sale, never the past auctions,
// and it writes nothing. No argument is changed in place.
(function (root) {
"use strict";
const node = typeof require === "function";
const E = root.DraftEngine || (node ? require("./draft-engine.js") : null);
const C = root.DraftCore || (node ? require("./draft-core.js") : null);
const M = root.DraftMock || (node ? require("./draft-mock.js") : null);
const G = root.DraftGamePlan || (node ? require("./draft-gameplan.js") : null);

const KIND = "ddf-mock", KD = ["K", "DST"], SKILL = E.FLEX_ELIGIBLE.SUPERFLEX;
const none = reason => ({ available: false, reason });
const clone = x => JSON.parse(JSON.stringify(x));
const cents = x => Math.round(x * 100) / 100 || 0;

// The settings of the real draft, as a state of the mock's own.
function setupState(state) {
  return C.normalizeState(clone({ v: 1, league: state.league, me: state.me, picks: state.picks.filter(C.isKeeper),
    overrides: state.overrides || {}, pie: state.pie, ourFactor: state.ourFactor, snake: state.snake }));
}

const ecrRank = (model, k) => {
  const r = ((model.players[k] || {}).ecr || {})[model.formats.ecr];
  return r && r.rank != null ? r.rank : null;
};

// What the rivals draft from. A player nobody ranks has no entry.
function rivalPrices(model) {
  const p = model.prices, ranks = {};
  Object.keys(model.pos).forEach(k => { const r = ecrRank(model, k); if (r != null) ranks[k] = r; });
  return { ours: p.ours, market: p.market, platform: p.platform, source: p.source, ecrRank: ranks };
}

// Changes when anything the rivals draft from changes (FNV-1a).
function fingerprint(model) {
  const p = rivalPrices(model), get = (map, k) => (map && map[k] != null ? map[k] : null);
  const text = JSON.stringify(Object.keys(model.pos).sort().map(k =>
    [k, model.pos[k], get(p.ours, k), get(p.market, k), get(p.platform, k), get(p.ecrRank, k)]));
  let h = 2166136261 >>> 0;
  for (let i = 0; i < text.length; i += 1) { h ^= text.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
  return h.toString(16);
}

// Kickers and defenses nobody kept, best expert rank first, unranked last.
function specialistOrder(model) {
  const out = {}, rank = k => { const r = ecrRank(model, k); return r == null ? Infinity : r; };
  KD.forEach(pos => {
    out[pos] = model.order.filter(k => model.pos[k] === pos).map((k, i) => ({ k, i, r: rank(k) }))
      .sort((a, b) => (a.r === b.r ? a.i - b.i : a.r - b.r)).map(x => x.k);
  });
  return out;
}

// Nobody bids on kickers or defenses (DraftMock takes their minimum bids off
// every budget up front). Once the auction is over each open K and DST spot is
// filled at that minimum, in seat order. A spot stays open if none are left.
function fillSpecialists(mock) {
  if (mock.room.nominator != null) return mock;
  const { state, room } = mock, slots = state.league.slots, taken = new Set(state.picks.map(p => p[0]));
  const added = [];
  state.league.teams.forEach((_, team) => {
    KD.forEach(pos => {
      let open = (slots[pos] || 0) - state.picks.filter(p => p[1] === team && room.pos[p[0]] === pos).length;
      mock.specialistOrder[pos].forEach(key => {
        if (open <= 0 || taken.has(key)) return;
        taken.add(key); open -= 1;
        added.push([key, team, state.league.minBid]);
      });
    });
  });
  return { ...mock, specialists: added, state: { ...state, picks: state.picks.concat(added.map(a => C.makePick(...a))) } };
}

// A mock from a setup state, its plan already made.
function open(setup, model, plan, o) {
  const league = setup.league;
  let room;
  try {
    room = M.start({ league: { ...model.league, budget: league.budget }, prices: rivalPrices(model), pos: model.pos,
      me: setup.me, seed: o.seed, draft: o.draft, first: o.first == null ? undefined : o.first,
      budgets: league.teams.map(t => t.budget), rivalBids: M.RIVAL_BID_MODELS[o.rivals],
      keepers: setup.picks.map(p => ({ key: p[0], team: p[1], price: p[2] })) });
  } catch (e) {
    if (/^keeper /.test(e.message)) return none("keepers");
    throw e;
  }
  // Keepers left a team without the minimum bid for each open spot: it could
  // never fill its roster, so there is no mock to play.
  if (room.teams.some(t => t.budgetLeft < M.openTotal(t) * league.minBid)) return none("keepers");
  return fillSpecialists({ available: true, seed: o.seed, draft: o.draft, first: o.first, rivals: o.rivals,
    fingerprint: fingerprint(model), setup, plan, specialistOrder: specialistOrder(model), room, state: setup,
    choices: [], specialists: [], last: null, before: null });
}

// Start a mock.
//   state, model  DraftCore's. The model must be built from this league and
//                 these overrides.
//   opts.seed     required: a whole number or text
//   opts.first    seat that nominates first (default: drawn from the seed)
//   opts.draft    another draft from the same seed (default 0)
//   opts.rivals   a DraftMock rival model's name (default DraftMock's)
//   opts.tendencyFor  the room heat before the first sale, for the plan, as
//                 DraftGamePlan.first takes it
// -> {available: true, plan, room: DraftMock's state, state: the mock's
//    DraftCore state, choices, specialists, last: the sale just made}, or
//    {available: false, reason}: DraftGamePlan's reasons, or "keepers".
function start(state, model, opts = {}) {
  const seed = opts.seed;
  if (!(Number.isInteger(seed) || (typeof seed === "string" && seed))) throw new Error("a mock draft needs a seed: a whole number or text");
  const rivals = opts.rivals || M.DEFAULT_RIVALS;
  if (!Object.prototype.hasOwnProperty.call(M.RIVAL_BID_MODELS, rivals)) throw new Error("no rival model called " + rivals);
  const why = G.unavailable(state, model);
  if (why) return none(why);
  const setup = setupState(state);
  const plan = G.first(setup, model, opts.tendencyFor ? { tendencyFor: opts.tendencyFor } : undefined);
  if (!plan.available) return plan;
  return open(setup, model, plan, { seed, draft: opts.draft == null ? 0 : opts.draft, first: opts.first == null ? null : opts.first, rivals });
}

// The sale that is up.
// -> {done: true} or {done: false, sale: 1 for the first, nominator, ours,
//    key: the rival's player (null when the nomination is ours), canBid (null
//    until there is a player), maxBid, minBid, nominable: [keys we can put up,
//    board order] on our turn}
function next(mock) {
  const room = mock.room;
  if (room.nominator == null) return { done: true };
  const me = room.teams[room.me], ours = room.nominator === room.me;
  const key = ours ? null : M.rivalNomination(room);
  const canBid = ours ? null : M.canBid(room, room.me, key);
  return { done: false, sale: room.sales.length + 1, nominator: room.nominator, ours, key, canBid,
    maxBid: canBid === false || !M.openTotal(me) ? 0 : Math.max(0, E.maxBid(me, room.league)), minBid: room.league.minBid,
    nominable: ours ? nominable(room) : [] };
}

// Our turn: everyone left we have a spot for, dearest on our board first.
function nominable(room) {
  const me = room.teams[room.me], ours = room.prices.ours;
  const price = k => (ours[k] == null ? -1 : ours[k]);
  return room.available.filter(k => M.planSlot(me, room.pos[k]))
    .sort((a, b) => price(b) - price(a) || (a < b ? -1 : 1));
}

// One sale. choice.bid is the most we will pay (0 or none: pass); the price is
// one minimum bid over the next limit. choice.key is the player we nominate, on
// our turn only; on a rival's turn it may be left out, and must match if given.
// When we nominate, pass and nobody bids, he is ours at the minimum.
// Throws on a bid over our max, and when the auction is over.
function step(mock, choice = {}) {
  const t = next(mock);
  if (t.done) throw new Error("the draft is over");
  if (t.ours && choice.key == null) throw new Error("it is our nomination: choice.key names the player");
  if (!t.ours && choice.key != null && choice.key !== t.key) throw new Error("the nomination is " + t.key + ", not " + choice.key);
  const key = t.ours ? choice.key : t.key, bid = choice.bid == null ? 0 : choice.bid;
  const sale = M.auction(mock.room, key, bid);
  return fillSpecialists({ ...mock, room: M.record(mock.room, sale),
    state: { ...mock.state, picks: mock.state.picks.concat([C.makePick(key, sale.winner, sale.price)]) },
    choices: mock.choices.concat({ key, bid: bid < t.minBid ? 0 : bid }), last: sale, before: mock });
}

// The mock before the last step; the mock itself when nothing has been done.
function undo(mock) { return mock.before || mock; }

// The mock against its first plan: DraftGamePlan.check. Our prices are all it
// values a roster with, and it counts a player without one as nothing, so with
// any such player roster and difference are null here: pricedRoster is the
// total of the others, and unpriced names who is left out.
function compare(mock, model) {
  const c = G.check(mock.plan, mock.state, model);
  if (!c.available) return c;
  const unpriced = c.roster.filter(r => SKILL.includes(model.pos[r.key]) && model.prices.ours[r.key] == null).map(r => r.key);
  const roster = cents(c.value.roster);
  return { ...c, value: { plan: c.value.plan, roster: unpriced.length ? null : roster,
    difference: unpriced.length ? null : c.value.difference, pricedRoster: roster, unpriced } };
}

// Everything to save, finished or not: what it takes to play it again (seed,
// setup, our choices), what happened (sales, specialists), the first plan and
// the result. It can be read without a model. model: the one it was played on.
function record(mock, model) {
  if (fingerprint(model) !== mock.fingerprint) throw new Error("not the model this mock was played on");
  return clone({ kind: KIND, v: 1, seed: mock.seed, draft: mock.draft, first: mock.first, rivals: mock.rivals,
    fingerprint: mock.fingerprint, setup: mock.setup, plan: mock.plan, choices: mock.choices,
    sales: mock.room.sales, specialists: mock.specialists, done: mock.room.nominator == null, result: compare(mock, model) });
}

const isRecord = r => !!r && r.kind === KIND && r.v === 1 && !!r.setup && !!r.plan && Array.isArray(r.choices) && Array.isArray(r.sales);

// The DraftCore state to build a saved mock's model from (league, overrides).
function stateOf(saved) { return isRecord(saved) ? setupState(saved.setup) : null; }

// A saved mock, played again from its seed and our choices. model: built from
// stateOf(saved). -> the mock (with undo), or {available: false, reason}:
//   bad_record      not a saved mock
//   prices_changed  the prices or ranks moved since it was played
//   replay_differs  the same prices gave other sales: the rivals or rules changed
// The saved record still reads as it was in both of the last two cases.
function load(saved, model) {
  if (!isRecord(saved) || !Object.prototype.hasOwnProperty.call(M.RIVAL_BID_MODELS, saved.rivals)) return none("bad_record");
  const setup = setupState(saved.setup), why = G.unavailable(setup, model);
  if (why) return none(why);
  if (fingerprint(model) !== saved.fingerprint) return none("prices_changed");
  let mock = open(setup, model, clone(saved.plan), saved);
  if (!mock.available) return mock;
  try {
    saved.choices.forEach(c => { mock = step(mock, c); });
  } catch (e) {
    return none("replay_differs");
  }
  return JSON.stringify(mock.room.sales) === JSON.stringify(saved.sales) ? mock : none("replay_differs");
}

const DraftMockPlay = { start, next, step, undo, compare, record, load, stateOf };
root.DraftMockPlay = DraftMockPlay;
if (typeof module !== "undefined" && module.exports) module.exports = DraftMockPlay;
})(typeof globalThis !== "undefined" ? globalThis : this);
