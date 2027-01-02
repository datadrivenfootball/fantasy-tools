// DDF draft tool, the Game plan (JEG-2303). Pure functions: no DOM, no network,
// no clock, no randomness. Runs in the browser (window.DraftGamePlan) and under
// Node (require). No page loads it yet. It returns facts and dollars as plain
// data; the wording belongs to the screen.
//
//   first = DraftGamePlan.first(state, model)          the plan before the draft
//   view  = DraftGamePlan.update(first, state, model)  the plan now, what moved
//   check = DraftGamePlan.check(first, state, model)   a mock against its plan
//
// state and model are DraftCore's. Nothing is remembered between calls, so an
// undo gives what the draft gave before the sale.
//
// The plan is the roster planner's (DraftPlan.bestPlan), bench weight included.
// Two inputs differ from the number on the card, so the screen adds up and
// agrees with the board: a player costs what the board says he Should sell for,
// and only players who should sell at or under our Bid to are in the pool.
(function (root) {
"use strict";
const node = typeof require === "function";
const E = root.DraftEngine || (node ? require("./draft-engine.js") : null);
const C = root.DraftCore || (node ? require("./draft-core.js") : null);
const P = root.DraftPlan || (node ? require("./draft-plan.js") : null);

const SKILL = E.FLEX_ELIGIBLE.SUPERFLEX, KD = ["K", "DST"];
const sum = (list, f) => list.reduce((t, x) => t + f(x), 0);
const whole = x => Math.round(x) || 0; // never -0
const cents = x => Math.round(x * 100) / 100 || 0;
const none = reason => ({ available: false, reason });

// Why there is no plan for this league, or null.
function unavailable(state, model) {
  if (state.snake) return "snake";
  // Should sell comes from one-QB drafts, so with two it prices QBs far too low
  // and everyone else past our limit (learnings, JEG-2303).
  if (model.league.slots.QB >= 2) return "two_qb";
  if (P.covers(model.league, "RB")) return null;
  if (model.league.slots.SUPERFLEX > 0) return "superflex";
  return E.leagueShape(model.league).minBid !== 1 ? "min_bid" : "not_covered";
}

const ours = (model, k) => Math.max(0, model.prices.ours[k] || 0);
// What we can offer: a spot has to be filled, so $1 even when Bid to is 0.
const bidTo = limit => Math.max(1, limit);

// Should sell and Bid to for every QB, RB, WR and TE left, as the board has
// them. -> {key: [Should sell, Bid to]}
function look(es, opts) {
  const cache = E.boardCache(es), out = {};
  es.available.forEach(k => {
    if (!SKILL.includes(es.pos[k])) return;
    const m = E.opponentModel(es, k, { cache, tendencyFor: opts.tendencyFor });
    out[k] = [Math.max(1, Math.round(m.clearing == null ? 1 : m.clearing)), E.boardRow(es, k, cache).buyLimit];
  });
  return out;
}

// What a roster is worth to us: starters in full, the bench at the planner's weight.
const worth = (list, model) => cents(sum(list, x => (KD.includes(model.pos[x.key]) ? 0 : (x.slot === "BN" ? P.BENCH : 1) * ours(model, x.key))));

// Seats for a whole roster, the best lineup first. -> {seats: [{key, slot, price}], open}
function seat(state, model, list) {
  const a = C.assignSlots(state.league.slots, list, model.pos, o => ours(model, o.key));
  return { seats: a.assigned, open: a.open };
}

// Kickers or defenses still there, best expert rank first.
function specialists(model, available, pos) {
  const rank = k => { const r = ((model.players[k] || {}).ecr || {})[model.formats.ecr]; return r && r.rank != null ? r.rank : Infinity; };
  return available.filter(k => model.pos[k] === pos).map((k, i) => ({ k, i, r: rank(k) })).sort((a, b) => (a.r === b.r ? a.i - b.i : a.r - b.r)).map(x => x.k);
}

// Player groups: position and tier, by the average of Bid to minus Should sell.
// A $1 player nobody prices says nothing about his group.
function groupsOf(prices, model, me) {
  const by = {};
  Object.keys(prices).forEach(k => {
    const pos = model.pos[k], tier = model.tiers[k], [sell, limit] = prices[k];
    if (tier == null || (whole(ours(model, k)) <= 1 && sell <= 1) || !E.canRoster(me, pos)) return;
    const g = by[`${pos}|${tier}`] ??= { pos, tier, total: 0, players: [] };
    g.total += limit - sell;
    g.players.push({ key: k, shouldSell: sell, bidTo: limit });
  });
  return Object.values(by).map(g => ({ pos: g.pos, tier: g.tier, gap: g.total / g.players.length,
    players: g.players.sort((a, b) => ours(model, b.key) - ours(model, a.key) || (a.key < b.key ? -1 : 1)) }));
}

// The plan for a state: our players, and a target for every open spot with the
// money left. opts.tendencyFor: the board's room heat when past auctions are
// loaded, as the page passes it to Should sell.
// -> {available: true, left, spots: [{slot, status: "own"|"target"|"open", key,
//     paid | shouldSell, bidTo, worth, backups: [{key, shouldSell, bidTo}]}],
//     spend: {starters, bench, kd: {n, cost}, total, unspent}, value,
//     oneDollar: [{key, worth}], prices: {key: [Should sell, Bid to]}, groups}
// "open": nobody left fits the spot, so $1 stays set aside for it.
function plan(state, model, opts = {}) {
  const why = unavailable(state, model);
  if (why) return none(why);
  const derived = C.derive(state, model), es = C.engineState(state, model, derived);
  const st = P.planState(state, model, derived), me = st.teams[state.me], team = derived.teams[state.me];
  // me.open and me.budgetLeft have K and DST taken out, with $1 each.
  if (me.budgetLeft < sum(Object.values(me.open), n => Math.max(0, n))) return none("no_money");
  const prices = look(es, opts), sell = k => prices[k][0], limit = k => bidTo(prices[k][1]);
  const keys = Object.keys(prices).filter(k => sell(k) <= limit(k)).sort((a, b) => ours(model, b) - ours(model, a) || (a < b ? -1 : 1));
  const pool = { n: keys.length, pos: keys.map(k => model.pos[k]), val: keys.map(k => ours(model, k)), cost: keys.map(sell) };
  // With RB/WR or WR/TE slots the open seats can be left in more than one way.
  const opens = E.hasNarrowFlex(st.league.slots) ? P.openings(st.league.slots, me.starting).map(o => ({ ...me.open, ...o })) : [me.open];
  const best = opens.map(open => P.bestPlan(pool, open, me.budgetLeft, -1, P.BENCH)).reduce((a, b) => (b.value > a.value ? b : a));
  const picks = best.picks.slice().sort((a, b) => a.c - b.c);
  // No plan fits: leave the dearest spots open until the rest do.
  const planned = () => sum(picks, p => p.c) + sum(Object.values(me.open), n => Math.max(0, n)) - picks.length;
  while (planned() > me.budgetLeft) picks.pop();
  const chosen = picks.map(p => ({ key: keys[p.k], price: null }));
  const kd = {};
  KD.forEach(pos => {
    kd[pos] = specialists(model, derived.available, pos);
    kd[pos].splice(0, Math.max(0, team.open[pos] || 0)).forEach(k => chosen.push({ key: k, price: null }));
  });
  const owned = team.roster.map(r => ({ key: r.key, price: r.price }));
  const { seats, open } = seat(state, model, owned.concat(chosen)), taken = new Set(seats.map(x => x.key));
  const unspent = me.budgetLeft - planned();
  // A backup fits the spot and the plan's money, and should sell under our limit.
  const backups = x => {
    const pos = model.pos[x.key];
    if (KD.includes(pos)) return kd[pos].slice(0, 2).map(k => ({ key: k, shouldSell: 1, bidTo: 1 }));
    const fits = k => !taken.has(k) && sell(k) <= sell(x.key) + unspent && (x.slot === "BN" ? model.pos[k] === pos : C.posInSlot(model.pos[k], x.slot));
    return keys.filter(fits).slice(0, 2).map(k => ({ key: k, shouldSell: sell(k), bidTo: limit(k) }));
  };
  const spots = [];
  C.SLOT_KEYS.forEach(slot => {
    seats.filter(x => x.slot === slot).sort((a, b) => ours(model, b.key) - ours(model, a.key)).forEach(x => {
      if (x.price != null) return spots.push({ slot, status: "own", key: x.key, paid: x.price });
      const skill = prices[x.key];
      spots.push({ slot, status: "target", key: x.key, shouldSell: skill ? sell(x.key) : 1, bidTo: skill ? limit(x.key) : 1, worth: whole(ours(model, x.key)), backups: backups(x) });
    });
    for (let i = 0; i < open[slot]; i += 1) spots.push({ slot, status: "open", key: null, shouldSell: 1, bidTo: 1, worth: 0, backups: [] });
  });
  const todo = spots.filter(s => s.status !== "own"), part = f => { const l = todo.filter(f); return { n: l.length, cost: sum(l, s => s.shouldSell) }; };
  const total = sum(todo, s => s.shouldSell);
  return { available: true, left: team.budgetLeft, spots,
    spend: { starters: part(s => s.slot !== "BN" && !KD.includes(s.slot)), bench: part(s => s.slot === "BN"), kd: part(s => KD.includes(s.slot)), total, unspent },
    value: worth(seats, model),
    // Players we like who should go for $1, past the ones in the plan.
    oneDollar: keys.filter(k => !taken.has(k) && sell(k) === 1 && whole(ours(model, k)) > 1 && E.canRoster(es.teams[state.me], model.pos[k])).map(k => ({ key: k, worth: whole(ours(model, k)) })),
    prices, groups: groupsOf(prices, model, es.teams[state.me]) };
}

// The plan before the draft: keepers are in, nothing has sold. Any point of the
// draft gives the same answer while the league, keepers and prices stay as they
// were. opts.tendencyFor must then be the heat before the first sale.
function first(state, model, opts) {
  return plan({ ...state, picks: state.picks.filter(C.isKeeper) }, model, opts);
}

const targetsOf = p => p.spots.filter(s => s.status === "target");
// What became of a player. -> {status: "got"|"lost"|"available", team, price}
function fate(key, sold, me) {
  const s = sold[key];
  return !s ? { status: "available" } : { status: s[0] === me ? "got" : "lost", team: s[0], price: s[1] };
}

// Each spot now, with the first plan's player it took over from (was).
function pair(firstPlan, now, model, sold, me) {
  const before = firstPlan.spots.slice(), was = now.spots.map(() => null);
  const pos = s => (s.key ? model.pos[s.key] : s.slot);
  const match = f => now.spots.forEach((s, i) => {
    if (was[i]) return;
    const at = before.findIndex(b => f(s, b));
    if (at !== -1) was[i] = before.splice(at, 1)[0];
  });
  match((s, b) => s.key && s.key === b.key);
  match((s, b) => s.slot === b.slot && pos(s) === pos(b));
  match((s, b) => pos(s) === pos(b));
  match((s, b) => s.slot === b.slot);
  match(() => true);
  return now.spots.map((s, i) => {
    const b = was[i];
    if (!b || b.key === s.key) return { ...s, changed: false, was: null };
    return { ...s, changed: true, was: { slot: b.slot, key: b.key, shouldSell: b.shouldSell, bidTo: b.bidTo, ...(b.key ? fate(b.key, sold, me) : {}) } };
  });
}

// Money by position against the first plan.
//   plan   what the first plan meant to spend, keepers left out
//   spent  what we have paid since
//   next   Recommended now: what the plan spends from here
//   shift  next - max(0, plan - spent)
function byPosition(firstPlan, now, sales, model, me) {
  const k0 = new Set(targetsOf(firstPlan).map(s => s.key));
  const spend = (p, pos) => sum(targetsOf(p).filter(s => model.pos[s.key] === pos), s => s.shouldSell);
  return SKILL.map(pos => {
    const here = sales.filter(x => x.pos === pos), mine = here.filter(x => x.team === me), rivals = here.filter(x => x.team !== me);
    const was = spend(firstPlan, pos), spent = sum(mine, x => x.price), next = spend(now, pos), known = rivals.filter(x => x.expected != null);
    const facts = x => ({ key: x.key, team: x.team, price: x.price, expected: x.expected });
    return { pos, plan: was, spent, next, shift: next - Math.max(0, was - spent),
      reasons: {
        lost: rivals.filter(x => k0.has(x.key)).sort((a, b) => b.price - a.price).map(facts),
        bought: mine.filter(x => !k0.has(x.key)).map(facts),
        rivals: { sales: known.length, paid: sum(known, x => x.price), expected: sum(known, x => x.expected),
          perSale: known.length ? whole(sum(known, x => x.price - x.expected) / known.length) : 0 } } };
  });
}

// Lean into the biggest rise where we still have a starting spot open; ease off
// the biggest fall. -> {lean, ease}: {pos, dollars} or null
function headline(positions, me) {
  const top = (list, by) => list.reduce((a, x) => (!a || by(x) > by(a) ? x : a), null), say = x => (x ? { pos: x.pos, dollars: Math.abs(x.shift) } : null);
  return { lean: say(top(positions.filter(x => x.shift > 0 && E.needFactor(me, x.pos) >= 1), x => x.shift)),
    ease: say(top(positions.filter(x => x.shift < 0), x => -x.shift)) };
}

// Groups under our limit (after) and over it (off), widest first. isNew: before
// the draft the same group was not on that side.
function groupSides(firstPlan, now) {
  const before = {}, side = g => Math.sign(Math.round(g));
  firstPlan.groups.forEach(g => { before[`${g.pos}|${g.tier}`] = g.gap; });
  const on = s => now.groups.filter(g => side(g.gap) === s).sort((a, b) => s * (b.gap - a.gap)).map(g => {
    const b = before[`${g.pos}|${g.tier}`];
    return { pos: g.pos, tier: g.tier, gap: whole(g.gap), gapBefore: b == null ? null : whole(b), isNew: b == null || side(b) !== s, players: g.players };
  });
  return { goAfter: on(1), backOff: on(-1) };
}

// Players who joined the plan, and first-plan targets who left it unsold.
// reason.code for added:   price_fell {from, to}, replaces {key, team, price} (the
//                          lost target whose spot he takes), limit_rose {from, to}, fits_money
//            for dropped:  no_spot, starters_set {from, to: Bid to}, past_limit,
//                          price_rose {from, to}, money_elsewhere
function moves(firstPlan, now, spots, model, sold, me) {
  const t0 = targetsOf(firstPlan), t1 = targetsOf(now), k0 = new Set(t0.map(s => s.key)), k1 = new Set(t1.map(s => s.key));
  const skill = s => SKILL.includes(model.pos[s.key]);
  const row = (key, a, b, reason) => ({ key, shouldSell: b[0], bidTo: bidTo(b[1]), shouldSellBefore: a[0], bidToBefore: bidTo(a[1]), reason });
  const added = spots.filter(s => s.status === "target" && skill(s) && !k0.has(s.key)).map(s => {
    const b = now.prices[s.key], a = firstPlan.prices[s.key] || b;
    if (b[0] < a[0]) return row(s.key, a, b, { code: "price_fell", from: a[0], to: b[0] });
    if (s.was && s.was.status === "lost") return row(s.key, a, b, { code: "replaces", key: s.was.key, team: s.was.team, price: s.was.price });
    return row(s.key, a, b, b[1] > a[1] ? { code: "limit_rose", from: bidTo(a[1]), to: bidTo(b[1]) } : { code: "fits_money" });
  });
  const dropped = t0.filter(s => skill(s) && !k1.has(s.key) && !sold[s.key] && now.prices[s.key]).map(s => {
    const a = firstPlan.prices[s.key], b = now.prices[s.key], pos = model.pos[s.key];
    if (!E.canRoster(me, pos)) return row(s.key, a, b, { code: "no_spot" });
    if (E.needFactor(me, pos) < 1) return row(s.key, a, b, { code: "starters_set", from: bidTo(a[1]), to: bidTo(b[1]) });
    if (b[0] > bidTo(b[1])) return row(s.key, a, b, { code: "past_limit" });
    return row(s.key, a, b, b[0] > a[0] ? { code: "price_rose", from: a[0], to: b[0] } : { code: "money_elsewhere" });
  });
  return { added, dropped };
}

// Sales so far at QB, RB, WR and TE, keepers left out, with what the first plan
// expected (null when he had no price then).
function salesOf(firstPlan, state, model) {
  return state.picks.filter(p => !C.isKeeper(p) && SKILL.includes(model.pos[p[0]]))
    .map(p => ({ key: p[0], pos: model.pos[p[0]], team: p[1], price: p[2], expected: firstPlan.prices[p[0]] ? firstPlan.prices[p[0]][0] : null }));
}

// The plan now against the first one.
// -> {available: true, now: plan, spots: now's spots + {changed, was}, changed: n,
//     targets: [{key, slot, shouldSell, bidTo, status, team, price}], positions,
//     lean, ease, goAfter, backOff, added, dropped}
function update(firstPlan, state, model, opts) {
  if (!firstPlan.available) return firstPlan;
  const now = plan(state, model, opts);
  if (!now.available) return now;
  const derived = C.derive(state, model), me = derived.teams[state.me];
  const positions = byPosition(firstPlan, now, salesOf(firstPlan, state, model), model, state.me);
  const spots = pair(firstPlan, now, model, derived.sold, state.me);
  return { available: true, now, spots, changed: spots.filter(s => s.changed).length, targets: fates(firstPlan, derived.sold, state.me), positions,
    ...headline(positions, me), ...groupSides(firstPlan, now), ...moves(firstPlan, now, spots, model, derived.sold, me) };
}
const fates = (firstPlan, sold, me) => targetsOf(firstPlan).map(s => ({ key: s.key, slot: s.slot, shouldSell: s.shouldSell, bidTo: s.bidTo, ...fate(s.key, sold, me) }));

// A mock draft against its first plan: plain data, to save and compare later.
// Right at any point of a draft; openSpots says how much is still to come.
// Kickers and defenses are left out, because nobody bids on them.
//   landed  targets we got, of how many
//   miss    sales: how many; average: dollars off the expected price, either way;
//           bias: the same with its sign, above 0 when the room paid more
//   value   our prices, starters in full and the bench at the planner's weight
function check(firstPlan, state, model) {
  if (!firstPlan.available) return firstPlan;
  const why = unavailable(state, model);
  if (why) return none(why);
  const derived = C.derive(state, model), me = derived.teams[state.me], skill = k => SKILL.includes(model.pos[k]);
  // A player is priced by us when ours[k] is not null/undefined; a real $0 or $1 price counts.
  const priced = k => model.prices.ours[k] != null;
  // The miss is the sale against Should sell, so it needs no price of ours.
  const sales = salesOf(firstPlan, state, model), known = sales.filter(x => x.expected != null), mean = f => (known.length ? cents(sum(known, f) / known.length) : null);
  const targets = fates(firstPlan, derived.sold, state.me).filter(t => skill(t.key));
  const expected = Object.fromEntries(sales.map(x => [x.key, x.expected]));
  const roster = me.roster.filter(r => r.slot !== "OVER");
  // A missing price is never $0: he is left out of the roster's total, and with him
  // out it can't be set against the plan, so the difference is null.
  const unpricedKeys = roster.filter(r => skill(r.key) && !priced(r.key)).map(r => r.key);
  const counted = roster.filter(r => skill(r.key) && priced(r.key)), got = unpricedKeys.length && !counted.length ? null : worth(counted, model);
  return { available: true, v: 1, league: { teams: state.league.teams.length, budget: me.budget, slots: { ...state.league.slots } },
    openSpots: sum(SKILL.concat(Object.keys(E.FLEX_ELIGIBLE), "BN"), s => me.open[s] || 0), moneyLeft: me.budgetLeft,
    landed: { got: targets.filter(t => t.status === "got").length, of: targets.length }, targets,
    miss: { sales: known.length, average: mean(x => Math.abs(x.price - x.expected)), bias: mean(x => x.price - x.expected) },
    value: { plan: firstPlan.value, roster: got, difference: unpricedKeys.length ? null : cents(got - firstPlan.value) },
    roster: roster.map(r => ({ key: r.key, slot: r.slot, paid: r.price, expected: expected[r.key] == null ? null : expected[r.key] })),
    unpriced: { count: unpricedKeys.length, keys: unpricedKeys } };
}

const DraftGamePlan = { unavailable, plan, first, update, check };
root.DraftGamePlan = DraftGamePlan;
if (typeof module !== "undefined" && module.exports) module.exports = DraftGamePlan;
})(typeof globalThis !== "undefined" ? globalThis : this);
