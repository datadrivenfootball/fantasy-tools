// Scores the board mockup's price rules on real auctions (JEG-2290). Plan:
// docs/draft-tool/learnings/2026-12-29-jeg-2290-price-tests-plan.md.
//
//   node tools/draft_price_tests.mjs replay uso26|uso25|uso26espn|keeper   (one each, side by side; about a minute)
//   node tools/draft_price_tests.mjs score                                 (writes scores.json)
//   node tools/draft_price_tests.mjs after                                 (checks added after the scores were seen)
//
// Reads data/private/jeg2290/auctions.json (draft_price_prep.mjs) and writes
// beside it. Prints counts and averages only.
import fs from "node:fs";
import path from "node:path";
import { CHANCE, NEED, Room, SKILL, roomPrice } from "./draft_price_rules.mjs";

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const DIR = path.join(ROOT, "data", "private", "jeg2290");
const GRID = Array.from({ length: 21 }, (_, i) => i / 20);
const read = f => JSON.parse(fs.readFileSync(path.join(DIR, f), "utf8"));
function random(seed) {
  let a = seed >>> 0;
  return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

// ---------------------------------------------------------------- replay
// Keeper league: deal the sales with no known buyer to teams with the money and the slot.
function deal(auction, seed) {
  const u = random(seed), size = Object.values(auction.league.slots).reduce((t, n) => t + n, 0), max = size - 2;
  for (let attempt = 0; attempt < 500; attempt += 1) {
    const T = Array.from({ length: 12 }, () => ({ n: 0, spent: 0, skill: 0, K: 0, DST: 0 }));
    const add = (t, s) => { t.n += 1; t.spent += s.price; if (SKILL.includes(s.pos)) t.skill += 1; else t[s.pos] += 1; };
    auction.sales.forEach(s => { if (s.buyer != null) add(T[s.buyer], s); });
    const loose = auction.sales.map((s, i) => i).filter(i => auction.sales[i].buyer == null).sort((a, b) => auction.sales[b].price - auction.sales[a].price || a - b);
    const to = {};
    const ok = loose.every(i => {
      const s = auction.sales[i];
      const can = T.map((t, j) => j).filter(j => T[j].n < size && T[j].spent + s.price + (size - T[j].n - 1) <= 200 && (SKILL.includes(s.pos) ? T[j].skill < max : T[j][s.pos] < 1));
      const any = can.length ? can : T.map((t, j) => j).filter(j => T[j].n < size && T[j].spent + s.price + (size - T[j].n - 1) <= 200);
      if (!any.length) return false;
      const j = any[Math.floor(u() * any.length)];
      add(T[j], s); to[i] = j;
      return true;
    });
    if (ok) return { ...auction, sales: auction.sales.map((s, i) => (i in to ? { ...s, buyer: to[i], dealt: true } : s)) };
  }
  throw new Error("no way to deal the sales");
}

const quantiles = Array.from({ length: 200 }, (_, i) => { // normal quantiles, by bisection
  const p = (i + 0.5) / 200; let lo = -5, hi = 5;
  for (let j = 0; j < 50; j += 1) { const m = (lo + hi) / 2, t = 1 / (1 + 0.2316419 * Math.abs(m)); const d = 0.3989423 * Math.exp(-m * m / 2) * t * (0.3193815 + t * (-0.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274)))); if ((m > 0 ? 1 - d : d) < p) lo = m; else hi = m; }
  return (lo + hi) / 2;
});

// What squeezing would have done, given the last other team's limit H.
function squeezeCase(room, k, me, card, sale) {
  const { at: p } = card.squeeze, b = card.b, P = sale.price, r = card.r, seat = room.teams[me];
  const base = Math.max(P, b + 1), rival = card.squeeze.who, rows = room.rows(me, k), own = room.own(seat);
  const without = room.plan(rows, own, seat.left).v;
  const memoStuck = {}, memoGain = {};
  const stuck = x => (memoStuck[x] ??= (() => {
    const role = card.squeeze.role, mine = room.o0(k) === 1 ? 1 : r.ours, o = { ...own, [r.pos]: (own[r.pos] || 0) + 1 };
    const overNow = role.c === 2 ? room.row(k, me) && liveOurs(room, role.over.k, me) : 0;
    const add = role.c === 3 ? mine : role.c === 2 ? mine - overNow + 0.35 * overNow : 0.35 * mine;
    return add + room.plan(rows, o, seat.left - x).v - without;
  })());
  // The rival ends up paying p + 1 instead of base: our plan's value after each.
  const after = paid => {
    const t = room.teams[rival];
    if (t.mb < paid) return null;
    t.L.push({ k, pos: r.pos, p: paid }); room.gone.add(k); room.refresh();
    const v = room.plan(room.rows(me), own, seat.left).v;
    t.L.pop(); room.gone.delete(k); room.refresh();
    return v;
  };
  const gain = () => (memoGain.v ??= (() => { if (p + 1 <= base) return 0; const x = after(p + 1), y = after(base); return x == null || y == null ? 0 : x - y; })());
  const outcome = H => (H > p ? { s: 0, v: gain(), d: Math.max(0, p + 1 - base) } : H > b ? { s: 1, v: stuck(Math.min(p, H + 1)), d: 0 } : { s: 0, v: 0, d: 0 });
  if (sale.buyer === me) { const o = outcome(P - 1), o2 = outcome(P); return { seen: true, best: o, middle: o, worst: o2, b, p, P }; }
  if (P > p) return { past: true, best: { s: 0, v: 0, d: 0 }, middle: { s: 0, v: 0, d: 0 }, worst: { s: 0, v: 0, d: 0 }, b, p, P };
  const mb = room.teams[sale.buyer].mb, mid = Math.min(r.mkt, r.plt);
  let H = quantiles.map(z => Math.floor(Math.min(mb, mid * Math.exp(0.2 * z)))).filter(h => h >= P);
  if (!H.length) H = [P];
  const all = H.map(outcome), mean = f => all.reduce((t, o) => t + f(o), 0) / all.length;
  return { best: mb > p ? outcome(p + 1) : outcome(mb), middle: { s: mean(o => o.s), v: mean(o => o.v), d: mean(o => o.d) }, worst: outcome(Math.max(P, Math.min(p, mb))), b, p, P };
}
const liveOurs = (room, k, me) => { const { c } = room.state(me); return 1 + Math.max(0, room.o0(k) - 1) * (c.ours.personalFactor ?? c.ours.factor); };

function replay(auction, opts = {}) {
  const room = new Room(auction, opts), out = [];
  auction.sales.forEach((s, n) => {
    if (s.keeper) { room.sell(s); return; }
    if (!SKILL.includes(s.pos)) { room.sell(s); return; }
    const k = s.key, r = room.row(k, null), avg = (r.mkt + r.plt) / 2, start = avg;
    const rec = { n, pos: s.pos, price: s.price, buyer: s.buyer, dealt: !!s.dealt, mkt: r.mkt, plt: r.plt, avg, clr: Math.max(1, r.clr), room: roomPrice(room, r), start, worth: auction.worth[k] ?? 1, key: k };
    // B: every team that has the slot and the money for the price paid.
    rec.teams = room.teams.filter(t => room.canRoster(t, s.pos) && t.mb >= s.price).map(t => ({ id: t.id, mb: t.mb, c: room.role(t, k, false).c, cf: room.role(t, k, false, room.cutFlex).c }));
    const br = room.role(room.teams[s.buyer], k, false);
    rec.has = br.has ?? null;
    // F: clearing under each stand-in for the percentages.
    rec.need = { today: NEED.percent(0.6)(room, k), role: NEED.role()(room, k), adds: NEED.adds()(room, k), grid: GRID.map(x => NEED.percent(x)(room, k)) };
    const both = r.model.roomPrice != null, m = both && room.prices.market[k] ? r.mkt : r.model.roomPrice ?? 1, p = both && room.prices.platform[k] ? r.plt : r.model.roomPrice ?? 1;
    const blend = v => room.clearing(k, (t, q) => v * (q.c === 3 ? 1 : 0.6));
    rec.blend = { site: blend(p), consensus: blend(m), lower: blend(Math.min(m, p)), grid: GRID.map(x => blend(m * (1 - x) + p * x)) };
    // C, D, E: from every seat that could roster him.
    rec.seats = room.teams.filter(t => t.mb >= 1 && room.canRoster(t, s.pos)).map(t => {
      const c = room.card(k, t.id), V = c.V;
      const seat = { id: t.id, b: c.b, o: c.o, f: c.f, e: c.e, avg: (c.r.mkt + c.r.plt) / 2 };
      if (c.q) seat.q = { k: c.q.k, at: c.q.at, last: V.length > 0 && V[0].id === s.buyer };
      if (c.squeeze) seat.sq = squeezeCase(room, k, t.id, c, s);
      return seat;
    });
    out.push(rec);
    room.sell(s);
  });
  return out;
}

// ---------------------------------------------------------------- scoring
const mean = xs => xs.reduce((t, x) => t + x, 0) / xs.length;
const round = (x, d = 2) => (x == null || !Number.isFinite(x) ? null : +x.toFixed(d));
const DRAWS = 2000;
// Bootstrap by buying team within each auction. f(rows) -> number.
function interval(rows, f, seed = 2290) {
  const groups = {};
  rows.forEach(r => { ((groups[r.auction] ||= {})[r.buyer] ||= []).push(r); });
  const u = random(seed), got = [];
  for (let i = 0; i < DRAWS; i += 1) {
    const pick = [];
    Object.values(groups).forEach(g => { const c = Object.values(g); for (let j = 0; j < c.length; j += 1) pick.push(...c[Math.floor(u() * c.length)]); });
    const v = f(pick);
    if (Number.isFinite(v)) got.push(v);
  }
  got.sort((a, b) => a - b);
  return [round(got[Math.floor(got.length * 0.025)]), round(got[Math.floor(got.length * 0.975)])];
}
const each = (rows, f) => ({ ...Object.fromEntries([...new Set(rows.map(r => r.auction))].map(a => [a, f(rows.filter(r => r.auction === a))])), both: f(rows) });
const rmse = f => rows => round(Math.sqrt(mean(rows.map(r => (f(r) - r.price) ** 2))));
const bias = f => rows => round(mean(rows.map(r => f(r) - r.price)));
const BAND = [["$30+", 30, 1e9], ["$10-29", 10, 30], ["$2-9", 2, 10], ["$1", 0, 2]];

function scoreA(rows) {
  const P = { engine: r => r.clr, consensus: r => r.mkt, site: r => r.plt, average: r => r.avg };
  const out = { n: each(rows, x => x.length) };
  for (const [n, f] of Object.entries(P)) {
    out[n] = { rmse: each(rows, rmse(f)), bias: each(rows, bias(f)), biasCI: interval(rows, x => mean(x.map(r => f(r) - r.price))),
      byPaid: Object.fromEntries(BAND.map(([b, lo, hi]) => { const x = rows.filter(r => r.price >= lo && r.price < hi); return [b, [x.length, rmse(f)(x), bias(f)(x)]]; })) };
  }
  for (const n of ["consensus", "site", "average"]) {
    const gap = x => mean(x.map(r => (r.clr - r.price) ** 2 - (P[n](r) - r.price) ** 2));
    out[`squared error, engine minus ${n}`] = { ...each(rows, x => round(gap(x))), ci: interval(rows, gap) };
  }
  return out;
}

const CLASS = ["set", "thin", "better", "open"];
function lifts(rows, f = "c") {
  const got = [0, 0, 0, 0], want = [0, 0, 0, 0], seen = [0, 0, 0, 0];
  rows.forEach(r => r.teams.forEach(t => { want[t[f]] += 1 / r.teams.length; seen[t[f]] += 1; if (t.id === r.buyer) got[t[f]] += 1; }));
  return { got, want, seen, lift: got.map((g, i) => g / want[i]) };
}
// Conditional logit: features per team, gradient ascent with a small ridge.
function fit(rows, feat, dims) {
  let w = Array(dims).fill(0);
  for (let it = 0; it < 60; it += 1) {
    const g = w.map(x => -0.02 * x), H = w.map((_, i) => w.map((__, j) => (i === j ? 0.02 : 0)));
    rows.forEach(r => {
      const X = r.teams.map(feat), e = X.map(x => Math.exp(x.reduce((t, v, i) => t + v * w[i], 0))), z = e.reduce((t, v) => t + v, 0), m = Array(dims).fill(0);
      X.forEach((x, i) => x.forEach((v, d) => { m[d] += v * e[i] / z; }));
      const b = X[r.teams.findIndex(t => t.id === r.buyer)];
      for (let d = 0; d < dims; d += 1) { g[d] += b[d] - m[d]; for (let q = 0; q < dims; q += 1) { let c = 0; X.forEach((x, i) => { c += e[i] / z * x[d] * x[q]; }); H[d][q] += c - m[d] * m[q]; } }
    });
    const step = solve(H, g);
    w = w.map((x, i) => x + step[i]);
    if (Math.max(...step.map(Math.abs)) < 1e-8) break;
  }
  return w;
}
function solve(A, b) {
  const n = b.length, M = A.map((r, i) => [...r, b[i]]);
  for (let i = 0; i < n; i += 1) {
    let p = i; for (let j = i; j < n; j += 1) if (Math.abs(M[j][i]) > Math.abs(M[p][i])) p = j;
    [M[i], M[p]] = [M[p], M[i]];
    for (let j = 0; j < n; j += 1) if (j !== i) { const q = M[j][i] / M[i][i]; for (let c = i; c <= n; c += 1) M[j][c] -= q * M[i][c]; }
  }
  return M.map((r, i) => r[n] / r[i]);
}
const loss = (r, feat, w) => { const e = r.teams.map(t => Math.exp(feat(t).reduce((s, v, i) => s + v * w[i], 0))); return -Math.log(e[r.teams.findIndex(t => t.id === r.buyer)] / e.reduce((s, v) => s + v, 0)); };
const FEAT = {
  "open or not": [t => [+(t.c === 3)], 1], "four classes": [t => [+(t.c === 3), +(t.c === 2), +(t.c === 1)], 3],
  "money": [t => [Math.log(t.mb)], 1], "open + money": [t => [+(t.c === 3), Math.log(t.mb)], 2], "four + money": [t => [+(t.c === 3), +(t.c === 2), +(t.c === 1), Math.log(t.mb)], 4],
  "four, flex cutoff": [t => [+(t.cf === 3), +(t.cf === 2), +(t.cf === 1)], 3],
};
function scoreB(all) {
  const rows = all.filter(r => r.teams.some(t => t.id === r.buyer) && r.teams.length > 1), names = [...new Set(rows.map(r => r.auction))];
  const show = x => { const l = lifts(x); return Object.fromEntries(CLASS.map((c, i) => [c, [l.got[i], round(l.want[i], 1), round(l.lift[i])]])); };
  const out = { n: each(rows, x => x.length), "lift [bought, expected, ratio]": each(rows, show), liftCI: {}, ratioToSet: {} };
  CLASS.forEach((c, i) => { out.liftCI[c] = interval(rows, x => lifts(x).lift[i]); if (i) out.ratioToSet[c] = [round(lifts(rows).lift[i] / lifts(rows).lift[0]), interval(rows, x => { const l = lifts(x).lift; return l[i] / l[0]; })]; });
  const rest = x => { const l = lifts(x); return l.lift[3] / ((l.got[0] + l.got[1] + l.got[2]) / (l.want[0] + l.want[1] + l.want[2])); };
  out.openToRest = [round(rest(rows)), interval(rows, rest)];
  const thinToBetter = x => { const l = lifts(x).lift; return l[2] / l[1]; };
  out.betterToThin = [round(thinToBetter(rows)), interval(rows, thinToBetter)];
  for (const [n, sub] of [["priced $5+", rows.filter(r => r.avg >= 5)], ["priced under $5", rows.filter(r => r.avg < 5)]]) out[`lift, ${n}`] = { n: sub.length, ...show(sub) };
  if (names.length === 2) {
    const L = {};
    for (const [m, [f, d]] of Object.entries(FEAT)) names.forEach((a, i) => { const w = fit(rows.filter(r => r.auction === names[1 - i]), f, d); rows.filter(r => r.auction === a).forEach(r => { (r.loss ||= {})[m] = loss(r, f, w); }); });
    rows.forEach(r => { r.loss.even = Math.log(r.teams.length); });
    ["even", ...Object.keys(FEAT)].forEach(m => { L[m] = each(rows, x => round(mean(x.map(r => r.loss[m])), 4)); });
    out["log loss on the other auction"] = L;
    for (const [a, b] of [["four classes", "open or not"], ["four + money", "open + money"], ["open or not", "even"], ["open + money", "money"], ["four, flex cutoff", "four classes"]]) {
      const g = x => mean(x.map(r => r.loss[a] - r.loss[b]));
      const ci = interval(rows, x => 1000 * g(x));
      out[`${a} minus ${b} (thousandths)`] = { ...each(rows, x => round(1000 * g(x), 1)), ci };
    }
  }
  const cls = r => r.teams.find(t => t.id === r.buyer).c;
  out.paidOverAverage = Object.fromEntries(CLASS.map((c, i) => { const x = rows.filter(r => cls(r) === i); const f = y => { const z = y.filter(r => cls(r) === i); return z.length ? mean(z.map(r => r.price - r.avg)) : NaN; }; return [c, x.length ? [x.length, round(f(x)), interval(rows, f)] : [0]]; }));
  return out;
}

function scoreC(rows, ci = interval) {
  const says = rows.map(r => ({ ...r, s: r.seats.filter(x => x.o > 1) })).filter(r => r.s.length);
  const over = r => mean(r.s.map(x => +(x.o > r.price))), much = r => mean(r.s.map(x => Math.max(0, x.o - r.price)));
  const out = { openAt: { sales: each(says, x => x.length), overpaidShare: each(says, x => round(100 * mean(x.map(over)), 1)), shareCI: ci(says, x => 100 * mean(x.map(over))),
    averageOverpay: each(says, x => round(mean(x.map(much)))), overpayCI: ci(says, x => mean(x.map(much))),
    openAtAsShareOfPrice: round(mean(says.map(r => mean(r.s.map(x => x.o)))) / mean(says.map(r => r.price))),
    byPaid: Object.fromEntries(BAND.slice(0, 3).map(([b, lo, hi]) => { const x = says.filter(r => r.avg >= lo && r.avg < hi); return [b, [x.length, x.length ? round(100 * mean(x.map(over)), 1) : null, x.length ? round(mean(x.map(much))) : null]]; })),
    // Same test for a plain "$1 under the lower of the two prices", ignoring rivals.
    plain: each(rows.filter(r => Math.floor(Math.min(r.mkt, r.plt)) - 1 > 1), x => [x.length, round(100 * mean(x.map(r => +(Math.floor(Math.min(r.mkt, r.plt)) - 1 > r.price))), 1)]) } };
  const priced = rows.filter(r => Math.floor(r.mkt + 1e-6) >= 2), under = r => r.price < Math.floor(r.mkt + 1e-6);
  const band = r => BAND.findIndex(([, lo, hi]) => r.mkt >= lo && r.mkt < hi);
  const edge = (g, only) => x => {
    let t = 0, n = 0;
    [0, 1, 2].forEach(b => { const y = x.filter(r => band(r) === b && (only == null || b === only)), u = y.filter(under), o = y.filter(r => !under(r)); if (u.length && o.length) { t += u.length * (mean(u.map(g)) - mean(o.map(g))); n += u.length; } });
    return n ? t / n : NaN;
  };
  const got = r => r.worth - r.price;
  out.floor = { sales: each(priced, x => x.length), underShare: each(priced, x => round(100 * mean(x.map(r => +under(r))), 1)), averageDiscount: each(priced.filter(under), x => round(mean(x.map(r => r.mkt - r.price)))) };
  if (rows.some(r => r.worth !== 1)) Object.assign(out.floor, {
    worthMinusPrice: { under: each(priced.filter(under), x => round(mean(x.map(got)))), rest: each(priced.filter(r => !under(r)), x => round(mean(x.map(got)))) },
    edgeWithinBand: each(priced, x => round(edge(got)(x))), edgeCI: ci(priced, edge(got)), worthOnlyEdge: each(priced, x => round(edge(r => r.worth)(x))), worthOnlyCI: ci(priced, edge(r => r.worth)),
    byBand: Object.fromEntries([0, 1, 2].map(b => { const y = priced.filter(r => band(r) === b); return [BAND[b][0], [y.length, y.filter(under).length, round(edge(got, b)(y))]]; })) });
  return out;
}

function scoreD(rows, ci = interval) {
  const out = {};
  for (const [name, kind] of [["No rival left", 0], ["1 rival left", 1]]) {
    const hit = rows.map(r => ({ ...r, s: r.seats.filter(x => x.q && x.q.k === kind && x.id !== r.buyer) })).filter(r => r.s.length);
    const right = r => mean(r.s.map(x => +(r.price < x.q.at || (kind === 1 && x.q.last))));
    const band = r => (r.avg >= 10 ? 2 : r.avg >= 5 ? 1 : r.avg >= 2 ? 0 : -1);
    const edge = x => {
      let t = 0, n = 0;
      [0, 1, 2].forEach(b => {
        let a = 0, aw = 0, c = 0, cw = 0;
        x.filter(r => band(r) === b).forEach(r => { const seats = r.seats.filter(y => y.id !== r.buyer); if (!seats.length) return; const f = mean(seats.map(y => +(!!y.q && y.q.k === kind))), any = mean(seats.map(y => +!!y.q)), d = r.avg - r.price; a += f * d; aw += f; c += (1 - any) * d; cw += 1 - any; });
        if (aw > 0 && cw > 0) { t += aw * (a / aw - c / cw); n += aw; }
      });
      return n ? t / n : NaN;
    };
    const big = hit.filter(r => r.avg >= 2);
    out[name] = { players: each(hit, x => x.length), seatShare: round(100 * hit.reduce((t, r) => t + r.s.length, 0) / rows.reduce((t, r) => t + r.seats.filter(x => x.id !== r.buyer).length, 0), 1),
      right: hit.length ? each(hit, x => round(100 * mean(x.map(right)), 1)) : null, rightCI: hit.length ? ci(hit, x => 100 * mean(x.map(right))) : null,
      playersAt2OrMore: each(big, x => x.length), rightAt2OrMore: big.length ? each(big, x => round(100 * mean(x.map(right)), 1)) : null,
      discount: big.length ? each(big, x => round(mean(x.map(r => r.avg - r.price)))) : null, discountOverNoSignal: each(rows, x => round(edge(x))), ci: ci(rows, edge) };
    if (kind === 1) { const strict = r => mean(r.s.map(x => +(r.price < x.q.at))); out[name].wouldHaveWonAtShownPrice = hit.length ? each(hit, x => round(100 * mean(x.map(strict)), 1)) : null; }
  }
  return out;
}

function scoreE(rows) {
  const all = rows.flatMap(r => r.seats.filter(x => x.sq).map(x => ({ ...x.sq, seat: x.id, auction: r.auction, n: r.n, buyer: r.buyer })));
  const drafts = new Set(rows.map(r => r.auction)).size, sum = (f, c) => all.reduce((t, x) => t + f(x[c]), 0);
  const active = all.filter(x => !x.past);
  const worst = w => ({ stuckShare: active.length ? round(100 * active.reduce((t, x) => t + x[w].s, 0) / active.length, 1) : null, stuckValue: round(mean(active.map(x => x[w].v))),
    valueAllFires: round(sum(o => o.v, w) / Math.max(1, all.length)), valuePerTeamDraft: round(sum(o => o.v, w) / (12 * drafts), 3), drainedPerTeamDraft: round(sum(o => o.d, w) / (12 * drafts), 3) });
  return { fires: all.length, players: new Set(all.map(x => `${x.auction}${x.n}`)).size, perTeamDraft: round(all.length / (12 * drafts)), byAuction: each(all, x => x.length), alreadyPast: all.filter(x => x.past).length,
    seenFromBuyer: all.filter(x => x.seen).length, buyerStuck: all.filter(x => x.seen && x.middle.s > 0).length, gapOverLimit: all.length ? round(mean(all.map(x => x.p - x.b))) : null,
    best: worst("best"), middle: worst("middle"), worst: worst("worst"),
    stuckCost: (() => { const s = active.filter(x => x.worst.s > 0); return s.length ? round(mean(s.map(x => x.worst.v))) : null; })(),
    drainGain: (() => { const s = active.filter(x => x.best.s === 0 && x.best.d > 0); return s.length ? [s.length, round(mean(s.map(x => x.best.d))), round(mean(s.map(x => x.best.v)))] : null; })() };
}

function scoreF(rows, books) {
  const names = [...new Set(rows.map(r => r.auction))], out = {};
  const compare = (today, options) => {
    const o = { today: each(rows, rmse(today)) };
    for (const [n, f] of Object.entries(options)) {
      const gap = x => Math.sqrt(mean(x.map(r => (f(r) - r.price) ** 2))) - Math.sqrt(mean(x.map(r => (today(r) - r.price) ** 2)));
      o[n] = { rmse: each(rows, rmse(f)), bias: each(rows, bias(f)), minusToday: each(rows, x => round(gap(x))), ci: interval(rows, gap) };
    }
    return o;
  };
  const other = grid => { // the grid value that fits the other auction best
    if (names.length < 2) return null;
    const best = Object.fromEntries(names.map(a => { const x = rows.filter(r => r.auction !== a), sse = GRID.map((_, i) => mean(x.map(r => (grid(r)[i] - r.price) ** 2))); return [a, sse.indexOf(Math.min(...sse))]; }));
    return { best: Object.fromEntries(names.map(a => [`used on ${a}`, GRID[best[a]]])), f: r => grid(r)[best[r.auction]] };
  };
  const n = other(r => r.need.grid), b = other(r => r.blend.grid);
  out.benchNeed = { ...compare(r => r.need.today, { "F2 role": r => r.need.role, "F3 what he adds": r => r.need.adds, ...(n ? { "F4 fitted elsewhere": n.f } : {}) }), fitted: n && n.best };
  const bench = rows.filter(r => r.teams.every(t => t.c !== 3));
  out.salesWithNoOpenStarter = { n: bench.length, today: rmse(r => r.need.today)(bench), role: rmse(r => r.need.role)(bench), adds: rmse(r => r.need.adds)(bench), averagePaid: round(mean(bench.map(r => r.price))) };
  out.moved = rows.filter(r => Math.abs(r.need.today - r.need.role) > 0.5 || Math.abs(r.need.today - r.need.adds) > 0.5).length;
  out.platformBlend = { ...compare(r => r.need.today, { site: r => r.blend.site, consensus: r => r.blend.consensus, lower: r => r.blend.lower, ...(b ? { "fitted elsewhere": b.f } : {}) }), fitted: b && b.best };
  const cls = r => (r.teams.find(t => t.id === r.buyer) || {}).c;
  const benchBuys = rows.filter(r => cls(r) != null && cls(r) < 3 && r.avg >= 3), startBuys = rows.filter(r => cls(r) === 3 && r.avg >= 3), share = x => x.reduce((t, r) => t + r.price, 0) / x.reduce((t, r) => t + r.avg, 0);
  out.benchBuysPaid = { n: benchBuys.length, shareOfAverage: round(share(benchBuys)), ci: interval(benchBuys, share), startersShare: [startBuys.length, round(share(startBuys))], overHalf: round(100 * mean(benchBuys.map(r => +(r.price > 0.5 * r.avg))), 1) };
  if (books) out.startShare = startShares(rows, books);
  return out;
}

// How often each drafted player would have been in his buyer's best lineup by weekly projection (no pickups).
function startShares(rows, books) {
  const by = {};
  for (const [a, book] of Object.entries(books)) {
    const { weeks, proj } = book.weekly, S = book.league.slots;
    for (let t = 0; t < 12; t += 1) {
      const mine = rows.filter(r => r.auction === a && r.buyer === t);
      mine.forEach(r => { r.starts = 0; });
      for (let w = 1; w <= weeks; w += 1) {
        const p = r => (proj[r.key] || {})[w] || 0, flex = [];
        SKILL.forEach(pos => { const L = mine.filter(r => r.pos === pos && p(r) > 0).sort((x, y) => p(y) - p(x)); L.slice(0, S[pos]).forEach(r => { r.starts += 1; }); if (pos !== "QB") flex.push(...L.slice(S[pos])); });
        flex.sort((x, y) => p(y) - p(x)).slice(0, S.FLEX).forEach(r => { r.starts += 1; });
      }
      mine.forEach(r => { const c = (r.teams.find(x => x.id === t) || {}).c; if (c == null) return; const id = c === 3 ? "to start" : "bench only"; ((by[id] ||= {})[r.pos] ||= []).push(r.starts / weeks); ((by[id].all ||= [])).push(r.starts / weeks); });
    }
  }
  const show = o => Object.fromEntries(["all", ...SKILL].filter(p => o[p]).map(p => [p, [o[p].length, round(mean(o[p]))]]));
  const s = show(by["to start"]), b = show(by["bench only"]);
  return { toStart: s, benchOnly: b, ratio: Object.fromEntries(Object.keys(b).filter(p => s[p]).map(p => [p, round(b[p][1] / s[p][1])])), planned: CHANCE };
}

// Added after the scores were seen, so it explains them and decides nothing:
// the same prices without live inflation (fixed at the draft's start), and
// how far each seat gets through the squeeze's conditions.
function afterwards(auctions) {
  const steps = ["seats", "limit of $1+", "price over our limit", "a rival can pay past it", "exactly one can", "the rest stop at or under it", "we could use him", "money still covers the plan"];
  const walk = (a, name) => {
    const room = new Room(a), rows = [], funnel = steps.map(() => 0);
    let at = null;
    a.sales.forEach(s => {
      const k = s.key;
      if (!s.keeper && SKILL.includes(s.pos)) {
        at ||= { ...room.state(null).c };
        const pre = (map, f) => 1 + Math.max(0, (map[k] ?? 1) - 1) * f, m = pre(room.prices.market, at.market.factor), p = pre(room.prices.platform, at.platform.factor), r = room.row(k, null);
        const now = v => room.clearing(k, (t, q) => v * (q.c === 3 ? 1 : 0.6));
        rows.push({ auction: name, buyer: s.buyer, price: s.price, live: Math.max(1, r.clr), fixed: now((m + p) / 2), fixedLower: now(Math.min(m, p)), fixedConsensus: m, fixedSite: p, liveLower: now(Math.min(r.mkt, r.plt)) });
        room.teams.filter(t => t.mb >= 1 && room.canRoster(t, s.pos)).forEach(t => {
          const c = room.card(k, t.id), V = c.V, past = V.filter(v => v.mb > c.b).length;
          const pass = [true, c.b >= 1, Math.min(c.r.mkt, c.r.plt) - 1 > c.b, past >= 1, past === 1, (V[1] ? V[1].mb : 0) + 1 <= c.b, room.role(t, k, true).c > 0, !!c.squeeze];
          for (let i = 0; i < pass.length && pass[i]; i += 1) funnel[i] += 1;
        });
      }
      room.sell(s);
    });
    return { rows, funnel };
  };
  const got = ["uso25", "uso26"].map(n => walk(auctions[n], n)), rows = got.flatMap(g => g.rows);
  const deals = Array.from({ length: 20 }, (_, i) => walk(deal(auctions.keeper, 100 + i), "keeper"));
  const F = ["live", "fixed", "fixedLower", "fixedConsensus", "fixedSite", "liveLower"], gap = (a, b) => x => Math.sqrt(mean(x.map(r => (r[a] - r.price) ** 2))) - Math.sqrt(mean(x.map(r => (r[b] - r.price) ** 2)));
  return { rmseAndBias: Object.fromEntries(F.map(f => [f, { ...each(rows, x => [rmse(r => r[f])(x), bias(r => r[f])(x)]), keeper: [0, 1].map(i => round(mean(deals.map(d => [rmse, bias][i](r => r[f])(d.rows))))) }])),
    "fixed minus live": { ...each(rows, x => round(gap("fixed", "live")(x))), ci: interval(rows, gap("fixed", "live")) },
    "lower minus average, both fixed": { ...each(rows, x => round(gap("fixedLower", "fixed")(x))), ci: interval(rows, gap("fixedLower", "fixed")) },
    squeeze: { steps, uso25: got[0].funnel, uso26: got[1].funnel, keeperAverage: steps.map((_, i) => round(mean(deals.map(d => d.funnel[i])), 1)) } };
}

function book22(rows) {
  const at = f => rows.filter(r => r[f] != null);
  return Object.fromEntries(["value", "site"].map(f => [f, [at(f).length, rmse(r => r[f])(at(f)), bias(r => r[f])(at(f))]]));
}

if (path.resolve(process.argv[1] || "") === path.resolve(new URL(import.meta.url).pathname)) {
  const [cmd, id] = process.argv.slice(2);
  const auctions = read("auctions.json");
  if (cmd === "replay") {
    const t0 = Date.now();
    const got = id === "keeper" ? Array.from({ length: Number(process.argv[4] || 20) }, (_, i) => replay(deal(auctions.keeper, 100 + i)))
      : replay(auctions[id.slice(0, 5)], { platform: id.endsWith("espn") ? "espn" : "platform" });
    fs.writeFileSync(path.join(DIR, `replay_${id}.json`), JSON.stringify(got));
    console.log(id, "done in", Math.round((Date.now() - t0) / 1000), "s");
  } else if (cmd === "score") {
    const load = n => read(`replay_${n}.json`), tag = (rows, a) => rows.map(r => ({ ...r, auction: a }));
    const main = [...tag(load("uso25"), "uso25"), ...tag(load("uso26"), "uso26")];
    const books = { uso25: auctions.uso25, uso26: auctions.uso26 };
    const out = { A: scoreA(main), B: scoreB(main), C: scoreC(main), D: scoreD(main), E: scoreE(main), F: scoreF(main, books) };
    const espn = tag(load("uso26espn"), "uso26");
    out.espnSite = { A: scoreA(espn), D: scoreD(espn), E: scoreE(espn) };
    out.keeper = load("keeper").map((rows, i) => { const x = tag(rows, `k${i}`); return { A: scoreA(x), B: scoreB(x), C: scoreC(x), D: scoreD(x), E: scoreE(x), F: scoreF(x) }; });
    out.book22 = book22(auctions.book22);
    fs.writeFileSync(path.join(DIR, "scores.json"), JSON.stringify(out, null, 1));
    console.log("scored", main.length, "sales; see data/private/jeg2290/scores.json");
  } else if (cmd === "after") {
    console.log(JSON.stringify(afterwards(auctions), null, 1));
  } else throw new Error("replay <auction>, score or after");
}
export { deal, fit, interval, lifts, random, replay, scoreA, scoreB, scoreC, scoreD, scoreE, scoreF, solve, squeezeCase };
