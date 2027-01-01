// Scores the rival-based price range, "Open at" and "no rival left" on real
// auctions and in simulated rooms (JEG-2372, round 2).
//   DATA=<folder with auctions.json, raw.json> BUNDLE_2026=<JEG-2288 bundle> \
//     node tools/draft_rival_range_test.mjs counts|real|after  (under a minute)
//     node tools/draft_rival_range_test.mjs sim yahoo|espn 0.6|1 200
// after: checks added once the scores were seen. counts: how often each rule speaks and how wide it is, never how it did. Used
// to write the plan. Reads only; prints counts and averages.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { E, SKILL } from "./draft_price_rules.mjs";
import { deal, random, scoreD } from "./draft_price_tests.mjs";
import { asPublished } from "./draft_inflation_rules.mjs";
import { spread } from "./draft_range_test.mjs";
import { RivalRoom } from "./draft_rival_range_rules.mjs";

const M = createRequire(import.meta.url)("../app/draft/draft-mock.js");
const mean = xs => xs.reduce((t, x) => t + x, 0) / xs.length, round = (x, d = 2) => (Number.isFinite(x) ? +x.toFixed(d) : null), pct = f => x => 100 * mean(x.map(r => +f(r)));
const RANGES = ["A", "B"], OPENS = { A: [2, false], B: [3, true] }, NONE = ["strict", "dollar", "spare"];
const by = (rows, g) => { const o = {}; rows.forEach(r => (o[g(r)] ||= []).push(r)); return o; };
const each = (rows, f) => { const g = by(rows, r => r.auction), n = Object.keys(g); return n.length > 1 ? { ...Object.fromEntries(n.map(a => [a, f(g[a])])), both: f(rows) } : f(rows); };
const show = x => console.log(JSON.stringify(x, null, 1).replace(/\[\s+([^\[\]{}]+?)\s+\]/g, (_, y) => `[${y.replace(/\s+/g, " ")}]`));

// What every rule says from one seat (null: an observer, all 12 teams rivals).
export function says(room, k, me) {
  const b = me == null ? null : room.row(k, me).buy;
  return { id: me, b, range: Object.fromEntries(RANGES.map(v => [v, room.range(k, me, v === "B")])),
    ...(me != null && { open: Object.fromEntries(Object.entries(OPENS).map(([v, [deep, next]]) => [v, room.openAt(k, me, b, deep, next)])), none: Object.fromEntries(NONE.map(r => [r, room.noRival(k, me, r)])) }) };
}
const setup = (auction, site, top) => new RivalRoom(auction, { lists: Object.fromEntries([["market", "market"], ["platform", site]].map(([x, from]) => [x, asPublished(auction.prices[from], top[x]).map])) });
export function walk(auction, id, top, site = "platform") {
  const room = setup(auction, site, top), out = [];
  auction.sales.filter(s => s.keeper).forEach(s => room.sell(s));
  room.open();
  auction.sales.forEach((s, n) => {
    if (s.keeper) return;
    if (SKILL.includes(s.pos)) {
      const k = s.key, r = room.row(k, null);
      out.push({ n, auction: id, buyer: s.buyer, price: s.price, pos: s.pos, clr: Math.max(1, r.clr), avg: (r.mkt + r.plt) / 2, ...says(room, k, null), fits: room.canRoster(room.teams[s.buyer], s.pos),
        seats: room.teams.filter(t => t.mb >= 1 && room.canRoster(t, s.pos)).map(t => says(room, k, t.id)),
        teams: room.teams.filter(t => room.canRoster(t, s.pos) && t.mb >= s.price).map(t => { const q = room.need(t, k); return { id: t.id, why: q.open ? "open" : q.beats ? "better" : "none" }; }) });
    }
    room.sell(s);
  });
  return out;
}
function inputs() {
  const read = f => JSON.parse(fs.readFileSync(f, "utf8")), A = read(path.join(process.env.DATA, "auctions.json")), raw = read(path.join(process.env.DATA, "raw.json")), skill = read(process.env.BUNDLE_2026).players.filter(p => SKILL.includes(p.pos));
  const espn = f => Math.max(...skill.map(p => p.espn[f] || 0)), site = k => Math.max(...raw[k].filter(r => SKILL.includes(r.pos)).map(r => r.site));
  return { A, top: { uso25: { market: espn("PPR"), platform: site("site25") }, uso26: { market: espn("PPR"), platform: site("yahoo26") }, espn: { market: espn("PPR"), platform: espn("PPR") }, keeper: { market: espn("STD"), platform: espn("STD") } } };
}
function rooms() {
  const { A, top } = inputs();
  return { yahoo: [...walk(A.uso25, "uso25", top.uso25), ...walk(A.uso26, "uso26", top.uso26)], espn: walk(A.uso26, "uso26", top.espn, "espn"),
    keeper: Array.from({ length: 20 }, (_, i) => walk(deal(A.keeper, 100 + i), "keeper", top.keeper)) };
}
const shown = v => x => x.filter(r => r.range[v].low >= 2); // nobody can sell under a $1 low end
const BANDS = [["$30+", 30, 1e9], ["$10-29", 10, 30], ["$5-9", 5, 10], ["under $5", 0, 5]];
const banded = (x, f) => Object.fromEntries(BANDS.map(([b, lo, hi]) => { const y = x.filter(r => r.clr >= lo && r.clr < hi); return [b, y.length ? [y.length, ...[].concat(f(y))] : [0]]; }));
const wide = v => x => mean(x.map(r => r.range[v].high - r.range[v].low));
const opens = (x, v) => x.map(r => ({ ...r, s: r.seats.map(s => s.open[v]).filter(o => o > 1) })).filter(r => r.s.length);
const signal = (x, rule, all) => x.map(r => ({ ...r, seats: r.seats.map(s => { const q = s.none[rule]; return { ...s, q: q && (all || q.at <= s.b) ? { ...q, k: 0 } : null }; }) }));
const fires = x => x.filter(r => r.seats.some(s => s.q && s.id !== r.buyer));

// ---------------------------------------------------------------- counts, for the plan
function counts() {
  const d = rooms(), go = x => ({
    players: each(x, y => y.length),
    range: Object.fromEntries(RANGES.map(v => { const y = shown(v)(x); return [v, { shown: each(y, z => z.length), "average width": each(y, z => round(wide(v)(z))), "width 0, %": round(pct(r => r.range[v].high === r.range[v].low)(y), 1), "Should sell under it, over it": [y.filter(r => r.clr < r.range[v].low).length, y.filter(r => r.clr > r.range[v].high + 1e-6).length], "width by band": banded(y, z => round(wide(v)(z))), "low as a share of Should sell": round(mean(y.map(r => r.range[v].low)) / mean(y.map(r => r.clr))) }]; })),
    open: Object.fromEntries(Object.keys(OPENS).map(v => { const y = opens(x, v); return [v, { shown: each(y, z => z.length), "share of Should sell": round(mean(y.map(r => mean(r.s))) / mean(y.map(r => r.clr))), "seats where it says more than $1, %": round(100 * mean(x.flatMap(r => r.seats.map(s => +(s.open[v] > 1)))), 1) }]; })),
    none: Object.fromEntries(NONE.map(n => [n, { players: each(fires(signal(x, n, true)), y => y.length), "within Bid to": each(fires(signal(x, n, false)), y => y.length) }])) });
  show({ yahoo: go(d.yahoo), espn: go(d.espn), "keeper, first deal": go(d.keeper[0]) });
}

// ---------------------------------------------------------------- real sales
const LEVEL = 0.975; // two versions of each rule are tried
const under = v => r => r.price < r.range[v].low, over = v => r => r.price > r.range[v].high, inside = v => r => !under(v)(r) && !over(v)(r);
function rangeScore(x, v) {
  const y = shown(v)(x), three = z => [pct(under(v))(z), pct(inside(v))(z), pct(over(v))(z)].map(q => round(q, 1));
  return { players: each(y, z => z.length), "under, inside, over %": each(y, three), underCI: spread(y, pct(under(v)), LEVEL), insideCI: spread(y, pct(inside(v)), LEVEL), overCI: spread(y, pct(over(v)), LEVEL), width: each(y, z => round(wide(v)(z))), "by Should sell": banded(y, three), "$5 or more": each(y.filter(r => r.clr >= 5), three),
    "not shown (low end $1): players, over %": [x.length - y.length, round(pct(over(v))(x.filter(r => r.range[v].low < 2)), 1)],
    "from seats that did not buy him": seatRange(x, v) };
}
function seatRange(x, v) { // the card's own view: our team is not a rival
  const y = x.map(r => ({ r, s: r.seats.filter(s => s.id !== r.buyer && s.range[v].low >= 2) })).filter(q => q.s.length), f = g => round(100 * mean(y.map(({ r, s }) => mean(s.map(q => +g(r.price, q.range[v]))))), 1);
  return [y.length, f((p, q) => p < q.low), f((p, q) => p >= q.low && p <= q.high), f((p, q) => p > q.high)];
}
// A flat band round "Should sell" with the same share under and over in the other
// auction: what the rejected percentage would have needed to do as well.
function flat(from, x, v) {
  const a = shown(v)(from), q = a.map(r => r.price / r.clr).sort((m, n) => m - n), cut = p => q[Math.min(q.length - 1, Math.max(0, Math.round(p * q.length)))], lo = cut(mean(a.map(r => +under(v)(r)))), hi = cut(1 - mean(a.map(r => +over(v)(r))));
  const y = shown(v)(x).map(r => ({ ...r, range: { flat: { low: Math.max(1, Math.floor(lo * r.clr)), high: Math.ceil(hi * r.clr) } } }));
  return { shares: [round(lo), round(hi)], "under, inside, over %": [under, inside, over].map(f => round(pct(f("flat"))(y), 1)), width: round(wide("flat")(y)) };
}
function openScore(x, v) {
  const y = opens(x, v), more = r => mean(r.s.map(o => +(o > r.price))), much = r => mean(r.s.map(o => Math.max(0, o - r.price)));
  return { players: each(y, z => z.length), "overpaid, %": each(y, z => round(100 * mean(z.map(more)), 1)), overCI: spread(y, z => 100 * mean(z.map(more)), LEVEL), "average overpay": each(y, z => round(mean(z.map(much)))), "worst overpay": Math.max(0, ...y.flatMap(r => r.s.map(o => o - r.price))),
    "share of the price": each(y, z => round(mean(z.map(r => mean(r.s))) / mean(z.map(r => r.price)))), "by Should sell, overpaid %": banded(y, z => round(100 * mean(z.map(more)), 1)) };
}
function noneScore(x, rule, all, ci = true) {
  const rows = signal(x, rule, all), d = scoreD(rows, ci ? (y, f) => spread(y, f, LEVEL) : () => null)["No rival left"];
  const hit = fires(rows).map(r => ({ ...r, s: r.seats.filter(s => s.q && s.id !== r.buyer) })), sure = r => mean(r.s.map(s => +(r.price < s.q.at && !s.q.out.includes(r.buyer))));
  return { ...d, "right, and the buyer was not one we counted out, %": hit.length ? [round(100 * mean(hit.map(sure)), 1), ci && spread(hit, y => 100 * mean(y.map(sure)), LEVEL)] : null, prices: hit.length ? [round(mean(hit.map(r => r.price))), round(mean(hit.map(r => mean(r.s.map(s => s.q.at)))))] : null };
}
// Did teams with no reason to bid buy less often than an even chance among teams that could?
function reasons(x) {
  const y = x.filter(r => r.price >= 2 && r.teams.length > 1 && r.teams.some(t => t.id === r.buyer)), lift = why => z => { let got = 0, want = 0; z.forEach(r => { want += r.teams.filter(t => t.why === why).length / r.teams.length; got += +(r.teams.find(t => t.id === r.buyer).why === why); }); return got / want; };
  return { sales: y.length, ...Object.fromEntries(["open", "better", "none"].map(w => [w, { bought: y.filter(r => r.teams.find(t => t.id === r.buyer).why === w).length, lift: each(y, z => round(lift(w)(z))), ci: spread(y, lift(w)) }])) };
}
function real() {
  const d = rooms(), sq = x => [Math.sqrt(mean(x.map(r => (r.clr - r.price) ** 2))), mean(x.map(r => r.clr - r.price))].map(v => round(v));
  const check = { ...each(d.yahoo, sq), espn: sq(d.espn), keeper: [0, 1].map(i => round(mean(d.keeper.map(x => sq(x)[i])))) }, want = { uso25: [3.94, -0.25], uso26: [3.47, -0.09], both: [3.71, -0.17], espn: [4.2, 0.1], keeper: [4.51, -0.37] };
  // Keeper league: the engine and JEG-2372's copy differ on about 2 sales a deal, so allow $0.02.
  if (Object.keys(want).some(a => want[a].some((v, i) => Math.abs(v - check[a][i]) > (a === "keeper" ? 0.0201 : 0.0001)))) throw new Error(`the board's prices moved: ${JSON.stringify(check)}`);
  const of = a => d.yahoo.filter(r => r.auction === a), keep = f => { const g = d.keeper.map(f).filter(z => z != null); return g[0].map((_, i) => round(mean(g.map(z => z[i]).filter(Number.isFinite)), 1)); };
  show({ check,
    range: Object.fromEntries(RANGES.map(v => [v, { yahoo: rangeScore(d.yahoo, v), espn: rangeScore(d.espn, v), "keeper: players, under, inside, over, width": keep(x => { const y = shown(v)(x); return [y.length, pct(under(v))(y), pct(inside(v))(y), pct(over(v))(y), wide(v)(y)]; }),
      "flat band instead": { uso25: flat(of("uso26"), of("uso25"), v), uso26: flat(of("uso25"), of("uso26"), v), espn: flat(of("uso25"), d.espn, v) } }])),
    openAt: Object.fromEntries(Object.keys(OPENS).map(v => [v, { yahoo: openScore(d.yahoo, v), espn: openScore(d.espn, v), "keeper: players, overpaid %, overpay": keep(x => { const y = opens(x, v); return [y.length, 100 * mean(y.map(r => mean(r.s.map(o => +(o > r.price))))), mean(y.map(r => mean(r.s.map(o => Math.max(0, o - r.price)))))]; }) }])),
    noRival: Object.fromEntries(NONE.map(n => [n, { "any seat with the money": { yahoo: noneScore(d.yahoo, n, true), espn: noneScore(d.espn, n, true) }, "within Bid to": { yahoo: noneScore(d.yahoo, n, false), espn: noneScore(d.espn, n, false) },
      "keeper: players, right %": keep(x => { const q = noneScore(x, n, true, false); return q.right ? [q.players.both ?? q.players, q.right.both ?? q.right] : [0, NaN]; }) }])),
    "who buys, sales of $2 or more": { yahoo: reasons(d.yahoo), espn: reasons(d.espn) } });
}

// ---------------------------------------------------------------- added after the scores
// Explains them and decides nothing.
function after() {
  const d = rooms(), wrong = (x, rule) => { const hit = fires(signal(x, rule, true)), bad = hit.filter(r => r.seats.some(s => s.q && s.id !== r.buyer && r.price >= s.q.at)), out = r => r.seats.some(s => s.q && s.q.out.includes(r.buyer)), fair = hit.filter(r => r.fits);
    return { players: hit.length, misses: bad.length, "buyer had no spot under the roster rule": bad.filter(r => !r.fits).length, "buyer was counted out": bad.filter(r => r.fits && out(r)).length, prices: bad.map(r => r.price).sort((a, b) => a - b), "right without the roster-rule buyers, %": [fair.length, noneScore(fair, rule, true, false).right, spread(fair, y => noneScore(y, rule, true, false).right?.both ?? noneScore(y, rule, true, false).right, LEVEL)] }; };
  // A flat band as wide as ours on average, its share picked on these same sales (which flatters it).
  const same = (x, v) => { const y = shown(v)(x), want = wide(v)(y), at = h => y.map(r => ({ ...r, range: { flat: { low: Math.max(1, Math.floor(r.clr * (1 - h))), high: Math.ceil(r.clr * (1 + h)) } } })); let h = 0; while (wide("flat")(at(h)) < want) h += 0.0025; const z = at(h); return { share: round(h, 3), inside: [round(pct(inside(v))(y), 1), round(pct(inside("flat"))(z), 1)], "ours minus flat": spread(y.map((r, i) => ({ ...r, flat: z[i] })), g => 100 * mean(g.map(r => +inside(v)(r) - +inside("flat")(r.flat))), 0.95) }; };
  const size = (x, v) => { const y = opens(x, v), bad = y.flatMap(r => r.s.filter(o => o > r.price).map(o => o - r.price)); return { "seats overpaid": bad.length, "of": y.reduce((t, r) => t + r.s.length, 0), "average when it happens": round(mean(bad)), "players ever overpaid": [y.filter(r => r.s.some(o => o > r.price)).length, y.length] }; };
  const go = x => ({ "no rival, misses": Object.fromEntries(NONE.map(n => [n, wrong(x, n)])), "flat band of the same width": Object.fromEntries(RANGES.map(v => [v, same(x, v)])), "open at": Object.fromEntries(Object.keys(OPENS).map(v => [v, size(x, v)])) });
  show({ yahoo: go(d.yahoo), espn: go(d.espn) });
}

// ---------------------------------------------------------------- simulated rooms
// Rivals bid by draft-mock.js. bench: what they pay, as a share, for a bench-only
// player (the mock's own 0.6, or 1). We bid to the board's Bid to. Each answer is
// checked against the rivals' real limits, which no real sale shows.
export function simulated(auction, top, site, bench, drafts, seed = 2372) {
  const out = [], was = E.OPPONENT_DEFAULTS.benchNeed, pos = Object.fromEntries(Object.entries(auction.pos).filter(([, p]) => SKILL.includes(p)));
  const a = { ...auction, pos, prices: { ...auction.prices, platform: auction.prices[site] } };
  for (let d = 0; d < drafts; d += 1) {
    const me = Math.floor(M.uniform(seed, d, "me") * a.league.teams), room = setup(a, "platform", top).open();
    let s = M.start({ league: a.league, prices: { ours: a.prices.ours, market: a.prices.market, platform: a.prices.platform }, pos, me, seed, draft: d }), n = 0;
    while (s.nominator != null) {
      const k = M.nominationDraw(s, s.nominator), can = M.canBid(s, me, k), say = can ? says(room, k, me) : null;
      E.OPPONENT_DEFAULTS.benchNeed = bench;
      const sale = M.auction(s, k, say && say.b); // rivals price live, the board holds its lists
      E.OPPONENT_DEFAULTS.benchNeed = was;
      const w = sale.bids.filter(b => b.id !== me);
      if (say) out.push({ draft: d, n, k, pos: pos[k], ...say, clr: say.range.A.sell, best: w.length ? w[0].limit : 0, price: w.length ? M.priceOf(w, 1) : 1, bestOut: w.length ? w[0].id : null });
      s = M.record(s, sale); room.sell({ key: k, pos: pos[k], price: sale.price, buyer: sale.winner }); n += 1;
    }
  }
  return out;
}
function byDraft(rows, f, drafts) { // interval by draft
  const g = Array.from({ length: drafts }, () => []), u = random(2372), got = [];
  rows.forEach(r => g[r.draft].push(r));
  for (let i = 0; i < 1000; i += 1) { const v = f(g.flatMap(() => g[Math.floor(u() * drafts)])); if (Number.isFinite(v)) got.push(v); }
  got.sort((x, y) => x - y);
  return [round(f(rows), 1), round(got[Math.floor(got.length * 0.0125)], 1), round(got[Math.floor(got.length * 0.9875)], 1)];
}
function sim(site, bench, drafts) {
  const { A, top } = inputs(), from = site === "espn" ? "espn" : "platform", rows = simulated(A.uso26, top[site === "espn" ? "espn" : "uso26"], from, bench, drafts), ci = (x, f) => byDraft(x, pct(f), drafts);
  show({ site, bench, drafts, "players seen from our seat": rows.length, "Should sell, bias": round(mean(rows.map(r => r.clr - r.price))),
    range: Object.fromEntries(RANGES.map(v => { const y = shown(v)(rows); return [v, { "a draft": round(y.length / drafts, 1), under: ci(y, under(v)), inside: ci(y, inside(v)), over: ci(y, over(v)), width: round(wide(v)(y)) }]; })),
    openAt: Object.fromEntries(Object.keys(OPENS).map(v => { const y = rows.filter(r => r.open[v] > 1); return [v, { "a draft": round(y.length / drafts, 1), "cost more than waiting, %": ci(y, r => r.open[v] > r.best + 1), "sold for less, the real-sale measure, %": ci(y, r => r.open[v] > r.price), "average cost": round(mean(y.map(r => Math.max(0, r.open[v] - r.best - 1))), 3), "share of the price": round(mean(y.map(r => r.open[v])) / mean(y.map(r => r.price))) }]; })),
    noRival: Object.fromEntries(NONE.map(n => [n, Object.fromEntries([["any seat with the money", () => true], ["within Bid to", r => r.none[n].at <= r.b]].map(([name, ok]) => { const y = rows.filter(r => r.none[n] && ok(r)); return [name, y.length ? { "a draft": round(y.length / drafts, 1), "nobody would top it, %": ci(y, r => r.best < r.none[n].at), "right by the real-sale measure, %": ci(y.filter(r => r.bestOut != null), r => r.price < r.none[n].at) } : 0]; }))])) });
}

if (path.resolve(process.argv[1] || "") === path.resolve(new URL(import.meta.url).pathname)) {
  const [cmd, site, bench, drafts] = process.argv.slice(2);
  if (!process.env.DATA || !process.env.BUNDLE_2026) throw new Error("set DATA and BUNDLE_2026");
  if (cmd === "counts") counts(); else if (cmd === "real") real(); else if (cmd === "after") after();
  else if (cmd === "sim" && ["yahoo", "espn"].includes(site)) sim(site, Number(bench), Number(drafts));
  else throw new Error("counts, real, after, or sim yahoo|espn 0.6|1 <drafts>");
}
