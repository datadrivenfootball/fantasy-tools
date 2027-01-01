// The board mockup's price rules (v21, sha256 f160b89c...), copied to node so
// they can be scored on real auctions (JEG-2290). Not loaded by any page.
// Changed from the mockup only where it fixes one league: teams, roster size
// and starting slots come from the league instead of 12 / 15 / 2 WR.
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
export const E = require(path.join(ROOT, "app", "draft", "draft-engine.js"));
export const SKILL = ["QB", "RB", "WR", "TE"];
const FLEX = /RB|WR|TE/;
export const BENCH_WEIGHT = 0.35;
// Chance a backup is needed, by how many he already has (missed games, JEG-2288 round 2 plan).
export const CHANCE = { QB: [0.17], RB: [0.60, 0.09], WR: [0.65, 0.15], TE: [0.32] };

export const starterSlots = slots => ["QB", "RB", "WR", "TE", "FLEX", "K", "DST"].flatMap(p => Array(slots[p] || 0).fill(p));
export const rosterSize = slots => Object.values(slots).reduce((t, n) => t + n, 0);

// One auction, moving sale by sale. Prices are pre-draft; `live` inflates them.
export class Room {
  constructor(auction, { platform = "platform", teams } = {}) {
    this.a = auction; this.slots = auction.league.slots; this.size = rosterSize(this.slots); this.start = starterSlots(this.slots);
    const p = auction.prices;
    const source = Object.fromEntries(Object.keys(auction.pos).map(k => [k, "proj"]));
    this.prices = { ours: p.ours, market: p.market, platform: p[platform], source };
    this.gone = new Set(); this.keys = Object.keys(auction.pos);
    this.teams = Array.from({ length: teams || auction.league.teams }, (_, id) => ({ id, L: [] }));
    this.cut = this.cutoffs(false); this.cutFlex = this.cutoffs(true);
    this.refresh();
  }
  refresh() {
    this.teams.forEach(t => {
      t.left = this.a.league.budget - t.L.reduce((s, x) => s + x.p, 0);
      t.mb = t.L.length < this.size ? t.left - (this.size - t.L.length) + 1 : 0;
      t.up = this.lineup(t);
      const open = { QB: 0, RB: 0, WR: 0, TE: 0, FLEX: 0, SUPERFLEX: 0, K: 0, DST: 0 };
      t.up.forEach(q => { if (!q.x) open[q.n] += 1; });
      open.BN = Math.max(0, this.slots.BN - t.up.filter(q => q.n === "BN").length);
      t.open = open;
    });
    this.cache = new Map();
  }
  sell(sale) {
    this.gone.add(sale.key);
    this.teams[sale.buyer].L.push({ k: sale.key, pos: sale.pos, p: sale.price });
    this.refresh();
  }
  m0(k) { return this.prices.market[k] ?? 1; }
  o0(k) { return this.prices.ours[k] ?? 1; }
  state(me) {
    const id = me == null ? "none" : me;
    if (!this.cache.has(id)) {
      const s = { league: this.a.league, me: me ?? null, teams: this.teams.map(t => ({ id: t.id, budgetLeft: t.left, open: t.open })),
        available: this.keys.filter(k => !this.gone.has(k)), pos: this.a.pos, prices: this.prices };
      const inf = map => E.inflation(s, map);
      this.cache.set(id, { s, c: { ours: inf(this.prices.ours), market: inf(this.prices.market), platform: inf(this.prices.platform) } });
    }
    return this.cache.get(id);
  }
  // {mkt, plt, clr} now; with a seat also ours and buy (the limit).
  row(k, me) {
    const { s, c } = this.state(me), m = E.opponentModel(s, k, { cache: c });
    const up = (map, f) => Math.max(1, E.inflatedPrice(map[k], f, 1) ?? 1);
    const r = { k, pos: this.a.pos[k], mkt: up(this.prices.market, c.market.factor), plt: up(this.prices.platform, c.platform.factor), clr: m.clearing ?? 1, model: m };
    if (me != null) { const b = E.boardRow(s, k, c); r.buy = b.buyLimit; r.ours = b.oursInflated ?? 1; }
    return r;
  }
  lineup(t) {
    const out = this.start.map(n => ({ n, x: null })), rest = [];
    t.L.slice().sort((a, b) => b.p - a.p).forEach(x => {
      const s = out.find(q => q.n === x.pos && !q.x) || (FLEX.test(x.pos) ? out.find(q => q.n === "FLEX" && !q.x) : null);
      if (s) s.x = x; else rest.push(x);
    });
    rest.forEach(x => out.push({ n: "BN", x }));
    return out;
  }
  cutoffs(flex) {
    const by = p => this.keys.filter(k => this.a.pos[k] === p).map(k => this.m0(k)).sort((a, b) => b - a);
    const n = Object.fromEntries(SKILL.map(p => [p, this.a.league.teams * this.slots[p]]));
    if (flex) {
      const next = ["RB", "WR", "TE"].flatMap(p => by(p).slice(n[p]).map(v => [v, p])).sort((a, b) => b[0] - a[0]);
      next.slice(0, this.a.league.teams * this.slots.FLEX).forEach(([, p]) => { n[p] += 1; });
    }
    return Object.fromEntries(SKILL.map(p => [p, by(p)[n[p] - 1] || 0]));
  }
  canRoster(t, pos) { return E.canRoster({ open: t.open }, pos); }
  // 3 open, 2 better than a starter, 1 thin bench, 0 set. `mine` judges on our values.
  role(t, k, mine, cut = this.cut) {
    if (t.L.length >= this.size) return { c: 0 };
    const pos = this.a.pos[k], v = mine ? x => this.o0(x) : x => this.m0(x);
    if (t.up.some(q => !q.x && (q.n === pos || (q.n === "FLEX" && FLEX.test(pos))))) return { c: 3 };
    const w = t.up.filter(q => q.x && (q.n === pos || (q.n === "FLEX" && FLEX.test(pos)))).map(q => q.x).sort((a, b) => v(a.k) - v(b.k))[0];
    const has = t.up.filter(q => q.n === "BN" && q.x.pos === pos).length;
    if (w && Math.round(v(k)) > Math.round(v(w.k))) return { c: 2, over: w, has };
    const weak = t.up.filter(q => q.x && q.n !== "BN" && q.x.pos === pos && !(this.m0(q.x.k) >= cut[pos])).length;
    const want = weak + (/RB|WR/.test(pos) ? 1 : 0);
    return { c: has < want ? 1 : 0, has, want };
  }
  pays(k, me, lo, hi) {
    return this.teams.filter(t => t.id !== me && t.mb > 0).map(t => ({ t, c: this.role(t, k, false).c }))
      .filter(x => x.c >= lo && x.c <= hi).map(x => ({ id: x.t.id, mb: x.t.mb })).sort((a, b) => b.mb - a.mb);
  }
  // The card's prices from one seat: o open at, f floor, e should sell, b bid to.
  card(k, me) {
    const r = this.row(k, me), N = this.pays(k, me, 2, 3), V = this.pays(k, me, 1, 3), b = r.buy, seat = this.teams[me];
    const safe = N.length < 2 ? 0 : Math.floor(Math.min(r.mkt, r.plt, N[1].mb) + 1e-6) - 1;
    const out = { r, V, b, o: Math.max(1, Math.min(b, safe)), f: Math.min(b, Math.max(1, Math.floor(r.mkt + 1e-6))), e: Math.round(r.clr), q: null };
    const room = (r.mkt + r.plt) / 2;
    for (let i = 0; i < 2 && !out.q; i += 1) {
      const top = V[i] ? V[i].mb : 0;
      if ((i < 1 || V.length > i) && top + 1 <= Math.min(b, seat.mb) && top < room) out.q = { c: "v", k: i, at: top + 1 };
    }
    if (!out.q || out.q.k) out.squeeze = this.squeeze(k, me, r, V);
    return out;
  }
  squeeze(k, me, r, V) {
    const seat = this.teams[me], b = r.buy;
    let p = Math.min(Math.floor(Math.min(r.mkt, r.plt, V[0] ? V[0].mb : 0) + 1e-6) - 1, seat.mb);
    const mine = this.role(seat, k, true);
    if (b < 1 || p <= b || (V[1] ? V[1].mb : 0) + 1 > b || !mine.c) return null;
    const own = this.own(seat); own[r.pos] = (own[r.pos] || 0) + 1;
    const rest = this.plan(this.rows(me), own, seat.left).L.filter(q => q.r.k !== k);
    if (mine.c > 2) {
      const same = rest.filter(q => q.s === r.pos || (q.s === "FLEX" && FLEX.test(r.pos)));
      if (same.length) rest.splice(rest.indexOf(same[same.length - 1]), 1);
    }
    const cost = rest.reduce((t, q) => t + q.c, 0), spots = this.size - 1 - seat.L.length - rest.length;
    p = Math.min(p, seat.left - cost - spots);
    return p <= b ? null : { at: p, who: V[0].id, role: mine };
  }
  own(t) { const o = {}; t.L.forEach(x => { o[x.pos] = (o[x.pos] || 0) + 1; }); return o; }
  rows(me, without) {
    return this.keys.filter(k => !this.gone.has(k) && k !== without).map(k => this.row(k, me))
      .map(r => ({ ...r, c: Math.max(1, Math.round(r.clr)) })).filter(r => r.c <= Math.max(1, r.buy));
  }
  // Best starters, then a bench at 0.35 of value, that the money can buy.
  plan(rows, own, left) {
    const S = this.slots;
    let flex = S.FLEX, bn = S.BN;
    const need = {};
    SKILL.forEach(p => {
      const o = own[p] || 0; let x = Math.max(0, o - S[p]);
      need[p] = Math.max(0, S[p] - o);
      if (p !== "QB" && x > 0 && flex) { flex -= 1; x -= 1; }
      bn -= x;
    });
    bn = Math.max(0, bn);
    const kd = (own.K ? 0 : S.K) + (own.DST ? 0 : S.DST);
    const table = (pool, m, cap) => {
      const t = Array.from({ length: m + 1 }, (_, n) => Array.from({ length: cap + 1 }, () => (n ? null : { v: 0, l: null })));
      pool.forEach(r => {
        for (let n = m; n > 0; n -= 1) for (let c = cap; c >= r.c; c -= 1) {
          const q = t[n - 1][c - r.c];
          if (q && (!t[n][c] || q.v + r.ours > t[n][c].v + 1e-9)) t[n][c] = { v: q.v + r.ours, l: [r, q.l] };
        }
      });
      return t;
    };
    const pool = Object.fromEntries(SKILL.map(p => [p, rows.filter(r => r.pos === p).sort((a, b) => b.ours - a.ours)]));
    const starters = hold => {
      const cash = Math.max(0, left - kd - hold);
      const tb = Object.fromEntries(SKILL.map(p => [p, table(pool[p].filter(r => r.c <= r.buy).slice(0, 60), need[p] + (p === "QB" ? 0 : flex), cash)]));
      let top = null;
      (flex ? ["RB", "WR", "TE"] : [""]).forEach(fx => {
        let acc = Array.from({ length: cash + 1 }, () => ({ v: 0, l: [] }));
        SKILL.forEach(p => {
          const n = need[p] + (p === fx ? 1 : 0);
          if (!n) return;
          acc = acc.map((_, b) => {
            let w = null;
            for (let c = 0; c <= b; c += 1) { const x = acc[b - c], q = tb[p][n][c]; if (x && q && (!w || x.v + q.v > w.v)) w = { v: x.v + q.v, l: x.l.concat([q.l]) }; }
            return w;
          });
        });
        const e = acc[cash];
        if (e && (!top || e.v > top.v)) top = e;
      });
      const got = [];
      if (top) top.l.forEach(n => { while (n) { got.push(n[0]); n = n[1]; } });
      const used = {};
      return got.sort((a, b) => b.ours - a.ours).map(r => { used[r.pos] = (used[r.pos] || 0) + 1; return { s: used[r.pos] <= need[r.pos] ? r.pos : "FLEX", r, c: r.c }; });
    };
    const bench = (L, cash) => {
      const has = {}, taken = new Set(L.map(q => q.r.k));
      L.forEach(q => { has[q.r.pos] = (has[q.r.pos] || 0) + 1; });
      let acc = Array.from({ length: bn + 1 }, (_, i) => Array.from({ length: cash + 1 }, () => (i ? null : 0)));
      SKILL.forEach(p => {
        const cap = p === "QB" || p === "TE" ? 1 : 3, most = p === "QB" || p === "TE" ? 2 : 7;
        const m = Math.max(0, Math.min(cap, most - (own[p] || 0) - (has[p] || 0)));
        const t = table(pool[p].filter(r => !taken.has(r.k)).slice(0, 60), m, cash);
        acc = acc.map((_, i) => Array.from({ length: cash + 1 }, (__, b) => {
          let w = null;
          for (let n = 0; n <= Math.min(i, m); n += 1) for (let c = 0; c <= b; c += 1) { const x = acc[i - n][b - c], q = t[n][c]; if (x != null && q && (w == null || x + q.v > w + 1e-9)) w = x + q.v; }
          return w;
        }));
      });
      return acc[bn][cash];
    };
    let best = null;
    const seen = new Set();
    for (let h = bn; h <= bn * 7; h += 1) {
      const L = starters(h), cost = L.reduce((t, q) => t + q.c, 0), v = L.reduce((t, q) => t + q.r.ours, 0), id = `${cost}/${Math.round(v)}`;
      if (!seen.has(id)) {
        seen.add(id);
        const extra = bench(L, Math.max(0, Math.min(90, left - kd - cost)));
        if (extra != null && (!best || v + BENCH_WEIGHT * extra > best.v + 1e-9)) best = { v: v + BENCH_WEIGHT * extra, L };
      }
      if (!bn) break;
    }
    if (best) return best;
    const L = starters(0);
    return { v: L.reduce((t, q) => t + q.r.ours, 0), L };
  }
  // Clearing price with the rivals' limits set by `limit(team, role, prices)`.
  clearing(k, limit) {
    const r = this.row(k, null), pos = this.a.pos[k];
    const w = this.teams.filter(t => t.mb >= 1 && this.canRoster(t, pos)).map(t => Math.min(t.mb, Math.max(1, limit(t, this.role(t, k, false), r)))).sort((a, b) => b - a);
    return w.length ? Math.min(w[0], (w.length > 1 ? w[1] : 1) + 1) : 1;
  }
}

export const chance = (pos, has) => CHANCE[pos][has || 0] || 0;
// Room price for a player already bought, moved by today's inflation.
export function roomOf(room, k) {
  const { c } = room.state(null);
  const got = [[room.prices.market, c.market], [room.prices.platform, c.platform]].map(([m, f]) => E.inflatedPrice(m[k], f.factor, 1)).filter(v => v != null);
  return got.length ? got.reduce((t, v) => t + v, 0) / got.length : 1;
}
export const NEED = {
  percent: x => (room, k) => room.clearing(k, (t, q, r) => roomPrice(room, r) * (q.c === 3 ? 1 : x)),
  role: () => (room, k) => room.clearing(k, (t, q, r) => (q.c ? roomPrice(room, r) : 1)),
  adds: () => (room, k) => room.clearing(k, (t, q, r) => {
    const p = roomPrice(room, r), pos = room.a.pos[k];
    if (q.c === 3) return p;
    if (q.c === 2) { const w = roomOf(room, q.over.k); return Math.max(0, p - w) + w * chance(pos, q.has); }
    return p * chance(pos, q.has);
  }),
};
// The engine's room price: the average, or whichever of the two exists, or $1.
export const roomPrice = (room, r) => r.model.roomPrice ?? 1;
