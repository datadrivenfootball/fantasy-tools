// The price-range rules on the board's current prices (JEG-2372). Not loaded by
// any page. Plan: docs/draft-tool/learnings/2026-12-31-jeg-2372-price-range-plan.md
//
// Room (draft_price_rules.mjs) prices with live inflation. LiveRoom prices as the
// board does since JEG-2353: published lists plus opening dollars, held all draft.
import { E, Room } from "./draft_price_rules.mjs";

const LISTS = ["market", "platform"];
export const RANGE_MIN = 5; // the improved rules say nothing under this "Should sell"

export class LiveRoom extends Room {
  // lists: {market, platform}, published $200 dollars. blank: "other" uses the list
  // a player is on when he is missing from one, "one" counts the missing price as $1.
  constructor(auction, { lists, blank = "other" }) {
    const two = Object.fromEntries(LISTS.map(x => [x, E.roomPrices(lists[x], auction.league)]));
    if (LISTS.some(x => !two[x].published)) throw new Error("a room under 10 teams still opens on stretched prices");
    super({ ...auction, prices: { ours: auction.prices.ours, market: two.market.dollars, platform: two.platform.dollars } });
    this.prices.published = Object.fromEntries(LISTS.map(x => [x, two[x].published]));
    this.blank = blank; this.held = null; this.refresh();
  }
  // Call when every keeper is on his team and nobody has been sold.
  open() {
    const start = this.engineState(null);
    this.held = Object.fromEntries(LISTS.map(x => [x, { add: E.openingDollars(start, this.prices.published[x]) }]));
    this.refresh();
    return this;
  }
  engineState(me) {
    return { league: this.a.league, me, teams: this.teams.map(t => ({ id: t.id, budgetLeft: t.left, open: t.open })),
      available: this.keys.filter(k => !this.gone.has(k)), pos: this.a.pos, prices: this.prices, ...(this.held && { heldFactors: this.held }) };
  }
  state(me) {
    if (!this.held) throw new Error("open() the room first");
    const id = me == null ? "none" : me;
    if (!this.cache.has(id)) { const s = this.engineState(me ?? null); this.cache.set(id, { s, c: E.boardCache(s) }); }
    return this.cache.get(id);
  }
  row(k, me) {
    const { s, c } = this.state(me), b = E.boardRow(me == null ? { ...s, me: this.teams[0].id } : s, k, c), model = E.opponentModel(s, k, { cache: c });
    const m = b.marketInflated, p = b.platformInflated, fill = this.blank === "other";
    const r = { k, pos: this.a.pos[k], mkt: m ?? (fill ? p : null) ?? 1, plt: p ?? (fill ? m : null) ?? 1, clr: model.clearing ?? 1, model, onConsensus: m != null, onBoth: m != null && p != null };
    if (me != null) { r.buy = b.buyLimit; r.ours = b.oursInflated ?? 1; }
    return r;
  }
  squeeze() { return null; } // dropped by JEG-2290, and slow
}

// Share q of the players at RANGE_MIN or more sold under this share of "Should sell".
export function lowShare(rows, q) {
  const x = rows.filter(r => r.clr >= RANGE_MIN).map(r => r.price / r.clr).sort((a, b) => a - b), at = q * (x.length - 1), i = Math.floor(at);
  return x[i] + (at - i) * ((x[i + 1] ?? x[i]) - x[i]);
}
export const lowEnd = (clearing, share) => (clearing >= RANGE_MIN ? Math.max(1, Math.floor(share * clearing + 1e-6)) : null);
// "Open at" under any cap: rival2 is the second-best interested rival's most, null with fewer than two.
export const openAt = (cap, rival2, bidTo) => Math.max(1, Math.min(bidTo, rival2 == null || cap == null ? 0 : Math.floor(Math.min(cap, rival2) + 1e-6) - 1));
// "No rival left" (k 0) / "1 rival left" (k 1): {k, at}, or null. V: interested rivals, most money first.
// limit: our Bid to as drawn, or Infinity for the wider sample.
export function rivalsLeft(V, room, money, limit) {
  for (let k = 0; k < 2; k += 1) {
    const top = V[k] ? V[k].mb : 0;
    if ((k < 1 || V.length > k) && top + 1 <= Math.min(limit, money) && top < room) return { k, at: top + 1 };
  }
  return null;
}
