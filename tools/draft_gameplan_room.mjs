// Our seat in the Game plan test (JEG-2399): which plan it reads and what it
// bids. Everything else (rivals, nominations, sales) is simulate()'s, as in
// JEG-2288. Plan: docs/draft-tool/learnings/2027-01-01-jeg-2303-game-plan-test-plan.md
//
// Every sale is mirrored onto a board state, so Should sell, Bid to and the Game
// plan are the page's own code reading the page's own state.
//
//   follow  replanned after every sale
//   stick   the plan before the draft, never changed
//   bidto   no plan: Bid to for everyone
//
// follow and stick run the same lines below; only REPLAN differs.
import path from "node:path";
import { createRequire } from "node:module";
import { simulate } from "./draft_sim.mjs";

const require = createRequire(import.meta.url), APP = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..", "app", "draft");
const [E, C, G] = ["engine", "core", "gameplan"].map(f => require(path.join(APP, `draft-${f}.js`)));
export const ARMS = { follow: "Follow", stick: "Stick", bidto: "Bid to" };
export const BLOCK = 30, BLOCKS = 6; // sales per block; 12 teams x 13 skill spots = 156 sales

// The model for this draft's prices. In a made-up world truthWorld() redraws
// every price but leaves the real published lists in place, and Should sell
// reads those first. So they are dropped there, and the board holds its opening
// multiplier on the drawn prices instead of opening dollars on the real lists.
export function modelFor(model, prices) {
  if (!prices.truth) return model;
  const { ours, market, platform, source } = prices;
  return { ...model, prices: { ours, market, platform, source } };
}

const lost = (s, gone) => !s.key || gone(s.key);
const empty = (s, gone) => lost(s, gone) && s.backups.every(b => gone(b.key));

// The plan's bidding rule (section 1). spots: the plan's spots still open.
// gone(key): sold. limit: his Bid to now, at least $1, because a spot has to be
// filled (DraftGamePlan does the same). Of several spots a rule allows, he takes
// the dearest. -> {rule, spot, bid} or null (pass)
export function decide(spots, key, pos, limit, gone) {
  const own = spots.find(s => s.key === key);
  if (own) return { rule: 1, spot: own, bid: limit };
  const dead = spots.filter(s => lost(s, gone)).sort((a, b) => b.shouldSell - a.shouldSell);
  const backup = dead.find(s => s.backups.some(b => b.key === key));
  if (backup) return { rule: 2, spot: backup, bid: limit };
  const any = dead.find(s => empty(s, gone) && C.posInSlot(pos, s.slot));
  return any ? { rule: 3, spot: any, bid: Math.min(limit, any.shouldSell) } : null;
}

// A plan's spots still open after the sales since it was made. A player we got
// closes the spot he was bid on for. One we got without a bid (we nominated him,
// passed, and so did the room) closes the cheapest spot he fits.
// -> {open, misfits: buys that fit no open spot, unbid: [[key, spot he closed]]}
export function openSpots(plan, at, sales, me, pos) {
  const sold = new Set(sales.slice(0, at).map(x => x.key));
  let open = plan.spots.filter(s => s.status !== "own" && s.slot !== "K" && s.slot !== "DST"), misfits = 0;
  const unbid = [];
  sales.slice(at).forEach(x => {
    if (x.team === me) {
      const d = decide(open, x.key, pos[x.key], 1, k => sold.has(k)), cheap = open.slice().sort((a, b) => a.shouldSell - b.shouldSell);
      const fits = cheap.find(s => C.posInSlot(pos[x.key], s.slot));
      if (!d && !fits) misfits += 1;
      const taken = d ? d.spot : fits || cheap[0];
      if (!d && taken) unbid.push([x.key, taken]);
      open = open.filter(s => s !== taken);
    }
    sold.add(x.key);
  });
  return { open, misfits, unbid };
}

// The plan to read after n sales, and the sale it was made at.
export const REPLAN = {
  follow: (state, model, first, n) => ({ plan: n ? G.plan(state, model) : first, at: n }),
  stick: (_state, _model, first) => ({ plan: first, at: 0 }),
};
// For the check that two arms with the same plan draft the same roster: Follow,
// planning again after every sale, but always from the draft before its first sale.
export const SAME = (state, model) => ({ plan: G.first(state, model), at: 0 });
const must = x => { if (!x.available) throw new Error(`no Game plan: ${x.reason}`); return x; };

// model, league: the page's. replan: one of REPLAN, or a test's own.
export function createAgent({ model: base, league, arm, replan = REPLAN[arm] }, { prices, me }) {
  if (!ARMS[arm]) throw new Error(`no arm ${arm}`);
  const model = modelFor(base, prices), pos = model.pos, state = { ...C.newState(league), me }, sales = [];
  const first = must(G.first(state, model)), sold = new Set(), gone = k => sold.has(k), fell = new Set();
  const note = { rule1: 0, rule2: 0, rule3: 0, unbid: 0, fell: 0, targetSales: 0, targetOver: 0, plans: 0 };
  const blocks = Array.from({ length: BLOCKS }, () => ({ n: 0, off: 0, over: 0 }));
  let now = null, last = null; // the spots open for this sale; our last bid
  const read = () => {
    if (now) return now;
    const { plan, at } = replan(state, model, first, sales.length);
    if (plan !== first) note.plans += 1;
    now = openSpots(must(plan), at, sales, me, pos).open;
    now.forEach(s => { if (empty(s, gone)) fell.add(s); });
    return now;
  };
  return {
    first, state, model, sales,
    bid(key) {
      const es = C.engineState(state, model, C.derive(state, model)), most = E.maxBid(es.teams[me], es.league);
      const limit = E.boardRow(es, key).buyLimit; // Bid to, from the board's own row
      const d = arm === "bidto" ? { rule: 0, bid: limit } : decide(read(), key, pos[key], Math.max(1, limit), gone);
      last = d && { key, rule: d.rule, bid: Math.min(most, d.bid) };
      return last ? last.bid : 0;
    },
    sale({ key, team, price }) {
      if (arm !== "bidto") {
        const t = read().find(s => s.key === key);
        if (t) { note.targetSales += 1; note.targetOver += Number(price > t.shouldSell); }
      }
      if (team === me) {
        if (!last || last.key !== key || last.bid < 1) note.unbid += 1;
        else if (last.rule) note[`rule${last.rule}`] += 1;
      }
      // The miss against what the first plan expected, matching DraftGamePlan.check:
      // players we have no current price for are left out (a missing value is never zero).
      const seen = first.prices[key], b = blocks[Math.min(BLOCKS - 1, Math.floor(sales.length / BLOCK))];
      if (seen && model.prices.ours[key] != null) { b.n += 1; b.off += Math.abs(price - seen[0]); b.over += price - seen[0]; }
      sales.push({ key, team, price }); sold.add(key);
      state.picks.push(C.makePick(key, team, price));
      last = now = null;
    },
    // Numbers only: nothing about a player is saved.
    //   rule1-3  buys under each rule; unbid: got by nominating and passing
    //   fell     Stick's spots seen open with target and backups all gone. Follow's
    //            plan is new each sale, so read its rule3 instead.
    //   unbidGot, unbidPlanned  Stick's: our dollars, added up, for the players it got
    //            without a bid, and for those its plan had at the spots they closed
    //            (unbidPlannedN of them). Reported only.
    //   misfits  Stick's buys that fit none of its plan's open spots
    //   target*  sales of a player who was a target then; over: past his Should sell
    report() {
      const c = must(G.check(first, state, model));
      const stick = arm === "stick", { misfits, unbid } = stick ? openSpots(first, 0, sales, me, pos) : { misfits: 0, unbid: [] };
      const ours = k => model.prices.ours[k] || 0, planned = unbid.filter(([, s]) => s.key);
      return { ...note, fell: stick ? fell.size : 0, misfits,
        unbidGot: unbid.reduce((t, [k]) => t + ours(k), 0), unbidPlanned: planned.reduce((t, [, s]) => t + ours(s.key), 0), unbidPlannedN: planned.length,
        landed: c.landed.got, landedOf: c.landed.of, miss: c.miss.average, bias: c.miss.bias, planValue: c.value.plan, rosterValue: c.value.roster, blocks };
    },
  };
}

// One whole draft for one arm. model and league are the page's; prices and
// simLeague are simulate()'s. -> {room: simulate()'s result, agent}
export function draftArm(arm, { model, league, replan, prices, simLeague, draft, seed, truth }) {
  let agent;
  const policy = { rule: "agent", factor: "personal", agent: seat => (agent = createAgent({ model, league, arm, ...(replan && { replan }) }, seat)) };
  return { room: simulate({ prices, league: simLeague, policy, draft, seed, truth }), agent };
}
