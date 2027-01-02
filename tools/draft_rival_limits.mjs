// The most each rival should pay for a player, from what he adds to that team's
// finished roster (JEG-2372). Pure: no DOM, clock or network; same state, same
// answer. Not loaded by any page.
// Plan: docs/draft-tool/learnings/2027-01-01-jeg-2372-rival-limits-plan.md
//
//   limit = $1 + (what he adds) x (the team's dollars per point), up to its max bid
//
// state: {league, me, teams: [{id, budgetLeft, open, starts?, roster: [{key, pos}]}],
//   available: [key], pos: {key: pos}}. open and starts as in draft-engine.js.
// A "point" is $1 of list price above the minimum, for a player who starts.
import { createRequire } from "node:module";
const E = createRequire(import.meta.url)("../app/draft/draft-engine.js");

const SKILL = ["QB", "RB", "WR", "TE"], STARTS = [...SKILL, "RBWR", "WRTE", "FLEX"];
// Share of games missed, top 156 players, 2018, 2020 and 2024 (JEG-2288 round 2 plan, section 1).
export const MISSED = { QB: 0.09, RB: 0.21, WR: 0.16, TE: 0.20 };
const BYE = 1 / 17; // one bye in the 17 fantasy weeks
const EPS = 1e-9, sum = xs => xs.reduce((t, x) => t + x, 0);

// What a backup counts for against a starter: the chance that at least `depth` of
// the n starters at his position are out, over the share of games a starter plays.
// The source's own sum. For 2 RB, 3 WR, 1 TE, 1 QB it gives its 0.60, 0.65, 0.32, 0.17 within 0.03.
export function backupShare(pos, n, depth) {
  const out = MISSED[pos] + BYE;
  let p = 0, c = 1;
  for (let i = 0; i <= n; i += 1) { if (i >= depth) p += c * out ** i * (1 - out) ** (n - i); c = c * (n - i) / (i + 1); }
  return Math.min(1, p / (1 - MISSED[pos]));
}

// Everything that depends only on the league's roster spots.
export function shape(league) {
  const slots = league.slots, spots = sum(STARTS.map(s => slots[s] || 0)) + (slots.BN || 0), fit = new Map(), share = new Map();
  const fits = n => {
    const id = SKILL.reduce((t, p) => t * 32 + n[p], 0);
    if (!fit.has(id)) fit.set(id, !E.fillLineup(slots, SKILL.flatMap(p => Array(n[p]).fill(p))).slots.includes(null));
    return fit.get(id);
  };
  const back = (pos, n, d) => { const id = `${pos}${n},${d}`; if (!share.has(id)) share.set(id, backupShare(pos, n, d)); return share.get(id); };
  return { slots, spots, fits, back };
}
// Best lineup from players sorted best first, and the rest.
function lineup(sh, list) {
  const n = { QB: 0, RB: 0, WR: 0, TE: 0 }, start = [], rest = [];
  list.forEach(x => { n[x.pos] += 1; if (sh.fits(n)) start.push(x); else { n[x.pos] -= 1; rest.push(x); } });
  return { n, start, rest };
}
// Equal values go by position, then key, so the order players came in never matters.
const best = list => list.slice().sort((a, b) => b.v - a.v || SKILL.indexOf(a.pos) - SKILL.indexOf(b.pos) || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
// A roster's worth: starters in full, backups by how often each would start.
export function worth(sh, players) {
  const { n, start, rest } = lineup(sh, best(players)), deep = {};
  const bench = rest.map(x => { deep[x.pos] = (deep[x.pos] || 0) + 1; return x.v * sh.back(x.pos, n[x.pos], deep[x.pos]); });
  return sum(start.map(x => x.v)) + sum(bench.sort((a, b) => b - a).slice(0, Math.max(0, sh.spots - start.length)));
}

// Fill every open spot in the room from the pool, best players first: who takes a
// starting spot (and which kind), who takes a bench spot, and who is left over.
function fillRoom(sh, pool, open) {
  const all = Object.fromEntries([...STARTS, "BN"].map(s => [s, sum(open.map(o => o[s] || 0))]));
  const at = E.fillLineup(all, pool.map(x => x.pos)).slots, start = [], left = [];
  pool.forEach((x, i) => (at[i] ? start.push({ ...x, spot: at[i] }) : left.push(x)));
  const use = x => x.v * sh.back(x.pos, Math.max(1, sh.slots[x.pos] || 0), 1);
  const bench = left.slice().sort((a, b) => use(b) - use(a)).slice(0, all.BN).map(x => ({ ...x, spot: "BN" }));
  return { all, start, left, filled: [...start, ...bench].filter(x => x.v > 0) };
}
// The rest of a team's finished roster. The room has as many starters coming as open
// starting spots, so each of its open spots gets one: count the weakest, the least it
// can expect. It must afford him when it spreads its spare money evenly over those
// spots; if it can't, the spot goes down the list to someone it can.
function fill(sh, team, have, count, from, price) {
  const most = 1 + team.spare / Math.max(1, sum(STARTS.map(s => team.open[s] || 0))), { n } = lineup(sh, best(have)), add = [];
  for (const x of from) {
    if (add.length >= count) break;
    if (price(x.key) > most + EPS) continue;
    n[x.pos] += 1;
    if (sh.fits(n)) add.push(x); else n[x.pos] -= 1;
  }
  return [...have, ...add];
}
// What he adds: the finished roster with him less the same roster without him.
//   One of the room's starters still to come: without him one starting spot is a man
//   short and goes to the best player left over, who backs him up when he is there.
//   Anyone else: every starting spot is filled without him, so he is a backup,
//   unless he beats one of this team's own or the team can't afford the spot.
function adds(sh, team, x, room, price) {
  const count = sum(STARTS.map(s => team.open[s] || 0)), coming = room.start.filter(y => y.key !== x.key), left = room.left.filter(y => y.key !== x.key);
  const down = [...coming.slice().reverse(), ...left], { n } = lineup(sh, best(team.own));
  n[x.pos] += 1;
  let base;
  if (count && coming.length < room.start.length && sh.fits(n)) {
    const rest = fill(sh, team, [...team.own, x], count - 1, down, price).filter(y => y !== x);
    // He may already hold a spot: a team short of money goes down into `left` above.
    const held = new Set(rest.map(y => y.key));
    base = fill(sh, team, rest, 1, left.filter(y => !held.has(y.key)), price);
  } else base = fill(sh, team, team.own, count, down, price);
  const withHim = [...base, x];
  return { adds: Math.max(0, worth(sh, withHim) - worth(sh, base)), starts: lineup(sh, best(withHim)).start.includes(x) };
}

// The most value a team's open spots can still take, or `stop` once it gets there.
function mostItCanAdd(sh, team, room, pool, price, stop) {
  const now = worth(sh, fill(sh, team, team.own, sum(STARTS.map(s => team.open[s] || 0)), room.left, price)), rows = Object.fromEntries(SKILL.map(p => [p, pool.filter(x => x.pos === p)])), at = { QB: 0, RB: 0, WR: 0, TE: 0 };
  let seats = sum([...STARTS, "BN"].map(s => team.open[s] || 0)), mine = team.own.slice(), got = 0;
  for (; seats > 0 && got < stop; seats -= 1) {
    const was = worth(sh, mine);
    const next = SKILL.map(p => rows[p][at[p]]).filter(Boolean).map(x => ({ x, g: worth(sh, [...mine, x]) - was })).sort((a, b) => b.g - a.g)[0];
    if (!next || next.g <= 0) break;
    mine.push(next.x); at[next.x.pos] += 1; got = worth(sh, mine) - now;
  }
  return Math.min(got, stop);
}

// A list price is what a player costs a room of average teams, so his bench discount
// is already in it. Take it out once: find the value at which this rule, in an empty
// room, gives back the list price. Then each team's own role can go in.
// price: {key: dollars when nobody is kept}. -> Map key -> value as a starter
export function startingValues(league, price, pos, minBid = 1) {
  const sh = shape(league), list = Object.keys(price).filter(k => SKILL.includes(pos[k]) && price[k] > minBid).map(k => ({ key: k, pos: pos[k], a: price[k] - minBid, v: price[k] - minBid }));
  const size = sum(Object.values(league.slots)), team = { own: [], open: league.slots, spare: league.budget - size * minBid }, open = Array(league.teams).fill(league.slots);
  const order = (a, b) => b.v - a.v || (a.key < b.key ? -1 : 1);
  let moved = Infinity, round = 0;
  for (; round < 80 && moved > 1e-3; round += 1) {
    const full = fillRoom(sh, list.slice().sort(order), open);
    moved = 0;
    list.forEach(x => {
      const at = v => adds(sh, team, { ...x, v }, full, k => price[k]).adds;
      let lo = 0, hi = x.a + 1;
      while (at(hi) < x.a && hi < 1e6) hi *= 2;
      for (let i = 0; i < 30; i += 1) { const mid = (lo + hi) / 2; if (at(mid) < x.a) lo = mid; else hi = mid; }
      const next = x.v + (hi - x.v) / (1 + round / 8); // shorter steps each round, so two players at a cutoff can't swap for ever
      moved = Math.max(moved, Math.abs(next - x.v)); x.next = next;
    });
    list.forEach(x => { x.v = x.next; });
  }
  return Object.assign(new Map(list.map(x => [x.key, x.v])), { rounds: round, moved });
}

// What one state needs once for every player: the room's fill and each team's
// dollars per point. value: startingValues(); price: the same list prices.
export function readRoom(state, value, price, minBid = 1) {
  if ((state.league.slots.SUPERFLEX || 0) > 0 || (state.league.slots.QB || 0) > 1) return null; // not available
  const sh = shape(state.league), v = k => value.get(k) || 0, cost = k => price[k] ?? minBid;
  const teams = state.teams.map(t => {
    const own = t.roster.filter(x => SKILL.includes(x.pos)).map(x => ({ key: x.key, pos: x.pos, v: v(x.key) }));
    const at = E.fillLineup(sh.slots, best(own).map(x => x.pos)).slots, open = { BN: Math.max(0, t.open.BN || 0) };
    STARTS.forEach(s => { open[s] = (sh.slots[s] || 0) - at.filter(q => q === s).length; });
    const all = sum(Object.values(t.open).map(n => Math.max(0, n || 0)));
    return { id: t.id, raw: t, own, open, seats: sum(Object.values(open)), spare: Math.max(0, t.budgetLeft - all * minBid), maxBid: E.maxBid(t, state.league) };
  });
  const pool = state.available.filter(k => SKILL.includes(state.pos[k]) && v(k) > 0).map(k => ({ key: k, pos: state.pos[k], v: v(k) })).sort((a, b) => b.v - a.v || (a.key < b.key ? -1 : 1));
  const buying = teams.filter(t => t.seats > 0 && t.maxBid >= minBid), room = fillRoom(sh, pool, buying.map(t => t.open)), { all, filled } = room;
  // The room's rate: all the spare money over all the value its open spots will take.
  const total = sum(filled.map(x => sum(buying.filter(t => t.open[x.spot] > 0).map(t => t.open[x.spot] * adds(sh, t, x, room, cost).adds)) / all[x.spot]));
  const spare = sum(buying.map(t => t.spare)), rate = total > EPS ? spare / total : 0;
  // A team's own rate: its spare money over the value that money buys at the room's
  // rate, or over the most its open spots can take when that is less.
  buying.forEach(t => { const share = rate > 0 ? t.spare / rate : 0, can = share > EPS ? mostItCanAdd(sh, t, room, pool, cost, share) : 0; t.value = can; t.rate = can > EPS ? t.spare / can : 0; });
  return { sh, state, minBid, v, cost, teams, buying, room, filled, rate, total };
}

// Every rival's limit for one player, highest first, and the two prices.
// -> {rivals: [{id, adds, rate, role, limit, maxBid}], sells: {price, team}, wins: {price, team}}
export function rivalLimits(room, key) {
  if (!room) return { available: false, rivals: [], sells: null, wins: null };
  const { sh, state, minBid } = room, pos = state.pos[key], x = { key, pos, v: room.v(key) };
  const rivals = room.buying.filter(t => t.id !== state.me && E.canRoster(t.raw, pos)).map(t => {
    const his = adds(sh, t, x, room.room, room.cost);
    return { id: t.id, adds: his.adds, rate: t.rate, role: his.starts ? "starts" : "bench", maxBid: t.maxBid, limit: Math.min(t.maxBid, minBid + his.adds * t.rate) };
  }).sort((a, b) => b.limit - a.limit || b.maxBid - a.maxBid || (a.id < b.id ? -1 : 1));
  const [one, two] = rivals;
  return { available: true, rivals,
    // The player goes when the second-highest stops: $1 more than that, never above the highest.
    sells: one ? { price: two ? Math.min(one.limit, two.limit + minBid) : minBid, team: two ? two.id : one.id } : null,
    wins: one ? { price: one.limit + minBid, team: one.id } : null };
}
