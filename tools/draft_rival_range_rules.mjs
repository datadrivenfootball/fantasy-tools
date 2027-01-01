// A price range, "Open at" and "no rival left" from what each rival would pay
// (JEG-2372, round 2). Not loaded by any page. No percentages. Plan, with every
// constant named: docs/draft-tool/learnings/2027-01-01-jeg-2372-rival-prices-plan.md
import { E } from "./draft_price_rules.mjs";
import { LiveRoom } from "./draft_range_rules.mjs";

const LISTS = ["market", "platform"], FLEX = ["RB", "WR", "TE"], EPS = 1e-6;
const down = v => Math.max(1, Math.floor(v + EPS)), up = v => Math.max(1, Math.ceil(v - EPS));
const fits = (spot, pos) => spot === pos || (spot === "FLEX" && FLEX.includes(pos));
const starting = spot => spot !== "BN" && spot !== "K" && spot !== "DST";

export class RivalRoom extends LiveRoom {
  open() {
    super.open();
    // Each list's price for everyone on it. Held all draft, so worked out once.
    this.now = LISTS.map(x => Object.fromEntries(Object.keys(this.prices.published[x]).map(k => [k, Math.max(1, this.prices.published[x][k] + this.held[x].add)])));
    // The same lists with each player at the price of the next one down (or up) at his position.
    const step = by => this.now.map(list => {
      const out = {}, at = {};
      Object.keys(list).sort((a, b) => list[b] - list[a] || (a < b ? -1 : 1)).forEach(k => (at[this.a.pos[k]] ||= []).push(k));
      Object.values(at).forEach(ks => ks.forEach((k, i) => { const n = ks[i + by]; out[k] = n ? list[n] : by > 0 ? 1 : list[k]; }));
      return out;
    });
    this.nextDown = step(1); this.nextUp = step(-1);
    return this;
  }
  refresh() { super.refresh(); this.marks = null; }
  on(lists, k) { const v = lists.map(x => x[k]).filter(x => x != null); return v.length ? v : [1]; }
  low(k, lists = this.now) { return Math.min(...this.on(lists, k)); }
  high(k, lists = this.now) { return Math.max(...this.on(lists, k)); }

  // What an open starting spot costs to fill: the price of the last player who
  // would still start if the room filled every open starting spot, best first.
  startCost() {
    if (this.marks) return this.marks;
    const need = { QB: 0, RB: 0, WR: 0, TE: 0, FLEX: 0 }, out = {};
    this.teams.forEach(t => Object.keys(need).forEach(s => { need[s] += t.open[s] || 0; }));
    const left = {};
    this.keys.filter(k => !this.gone.has(k)).forEach(k => (left[this.a.pos[k]] ||= []).push(this.low(k)));
    Object.values(left).forEach(x => x.sort((a, b) => b - a));
    ["QB", ...FLEX].forEach(p => { out[p] = need[p] ? (left[p] || [])[need[p] - 1] ?? 1 : 1; });
    const rest = FLEX.flatMap(p => (left[p] || []).slice(need[p])).sort((a, b) => b - a);
    out.FLEX = need.FLEX ? rest[need.FLEX - 1] ?? 1 : 1;
    return (this.marks = out);
  }
  // Money he can put on a player here and still fill his other starting spots at
  // that cost, with $1 for every other spot. Never over his max bid, never under $1.
  spare(t, pos) {
    const open = { ...t.open }, cost = this.startCost();
    const spot = open[pos] > 0 ? pos : FLEX.includes(pos) && open.FLEX > 0 ? "FLEX" : "BN";
    open[spot] -= 1;
    const rest = Object.entries(open).reduce((s, [x, n]) => s + n * (starting(x) ? cost[x] ?? 1 : 1), 0);
    return Math.max(1, Math.min(t.mb, t.left - rest));
  }
  // His own roster: open = a starting spot he fits is open. adds = what the
  // player's price is over the cheapest starter he could replace (0 or less: none).
  need(t, k, lists = this.now) {
    const pos = this.a.pos[k];
    if (t.up.some(q => !q.x && q.n !== "BN" && fits(q.n, pos))) return { open: true };
    const mine = t.up.filter(q => q.x && q.n !== "BN" && fits(q.n, pos)).map(q => q.x.k);
    // A list that misses one of the two says nothing about them, so it is skipped.
    const gaps = mine.flatMap(s => LISTS.map((_, i) => (lists[i][k] == null ? null : lists[i][k] - (this.now[i][s] ?? 1))).filter(v => v != null));
    const over = mine.length ? Math.max(0, this.low(k, lists) - Math.min(...mine.map(s => this.low(s)))) : 0;
    return { open: false, adds: over, beats: gaps.some(v => v > EPS) };
  }
  rivals(k, me) { return this.teams.filter(t => t.id !== me && t.mb >= 1 && this.canRoster(t, this.a.pos[k])); }

  // The least each rival should go to, most first. lists: now, or nextDown.
  least(k, me, lists = this.now) {
    return this.rivals(k, me).map(t => { const n = this.need(t, k, lists); return Math.max(1, Math.min(this.spare(t, this.a.pos[k]), n.open ? this.low(k, lists) : n.adds)); }).sort((a, b) => b - a);
  }
  // The most: everyone with a spot is in at the higher list, up to his max bid.
  most(k, me, lists = this.now) { return this.rivals(k, me).map(t => Math.min(t.mb, this.high(k, lists))).sort((a, b) => b - a); }

  // {low, high} in whole dollars, next: lists read one place either way. sell is
  // the board's own "Should sell" (it has a 50/50 and a 0.6), only for comparison.
  range(k, me, next) {
    const a = this.least(k, me, next ? this.nextDown : this.now), b = this.most(k, me, next ? this.nextUp : this.now);
    return { low: down(stops(a.slice(1))), sell: this.sells(k, me), high: up(stops(b)) };
  }
  sells(k, me) { const { s, c } = this.state(me); return Math.max(1, E.opponentModel(s, k, { cache: c }).clearing ?? 1); }
  // $1 under what `deep` rivals should each reach, never over Bid to, at least $1.
  openAt(k, me, bidTo, deep, next) {
    const w = this.least(k, me, next ? this.nextDown : this.now)[deep - 1];
    return Math.max(1, Math.min(bidTo, w == null ? 1 : down(w) - 1));
  }
  // $ that buys him because no rival should top it, or null. A rival with no
  // open starting spot who beats none of his starters on either list is out:
  // he gets "dollar" ($1) or "spare" (what his own starting spots leave him).
  // "strict": nobody is out. The result's out: who was, with the money to top us.
  noRival(k, me, rule) {
    const bar = this.low(k), money = this.teams[me].mb, pos = this.a.pos[k];
    const all = this.rivals(k, me).map(t => { const n = this.need(t, k), out = rule !== "strict" && !n.open && !n.beats; return { t, out, top: !out ? t.mb : rule === "spare" ? down(this.spare(t, pos)) : 1 }; });
    const top = Math.max(0, ...all.map(x => x.top)), at = top + 1;
    return at <= money && at < bar ? { at, out: all.filter(x => x.out && x.t.mb >= at).map(x => x.t.id) } : null;
  }
}
// Where bidding stops among these limits (most first): the second-best plus $1,
// never over the best; $1 when one or none is left.
export const stops = w => (w.length > 1 ? Math.min(w[0], w[1] + 1) : 1);
