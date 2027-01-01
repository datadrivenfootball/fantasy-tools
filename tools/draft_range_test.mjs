// Scores the blend, the Floor, "Open at" and "rivals left" on real auctions at the
// board's current prices (JEG-2372).
//   BUNDLE_2026=<JEG-2288 bundle> node tools/draft_range_test.mjs blend|range|rivals|after
// after: checks added once the scores were seen. They explain and decide nothing.
// Reads data/private/jeg2290/ (auctions.json, raw.json). Prints counts and averages only.
import fs from "node:fs";
import path from "node:path";
import { Room, SKILL } from "./draft_price_rules.mjs";
import { deal, random, scoreC, scoreD, solve } from "./draft_price_tests.mjs";
import { asPublished } from "./draft_inflation_rules.mjs";
import { LiveRoom, lowEnd, lowShare, openAt, rivalsLeft } from "./draft_range_rules.mjs";

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const DIR = path.join(ROOT, "data", "private", "jeg2290"), read = f => JSON.parse(fs.readFileSync(f, "utf8"));
const mean = xs => xs.reduce((t, x) => t + x, 0) / xs.length, round = (x, d = 2) => (Number.isFinite(x) ? +x.toFixed(d) : null);
const rmse = f => x => Math.sqrt(mean(x.map(r => (r[f] - r.price) ** 2))), bias = f => x => mean(x.map(r => r[f] - r.price));
const GRID = Array.from({ length: 21 }, (_, i) => i / 20), RULES = ["half", "lower", "consensus", "site"], SEED = 2372, DRAWS = 2000;
const show = x => console.log(JSON.stringify(x, null, 1).replace(/\[\s+([^\[\]{}]+?)\s+\]/g, (_, y) => `[${y.replace(/\s+/g, " ")}]`));
const by = (rows, g) => { const o = {}; rows.forEach(r => (o[g(r)] ||= []).push(r)); return o; };

// Bootstrap inside each auction, by buying team and by sale. level: 0.95 or 0.975.
export function spread(rows, f, level = 0.95) {
  const run = key => {
    const groups = Object.values(by(rows, r => r.auction)).map(g => Object.values(by(g, key))), u = random(SEED), got = [];
    for (let i = 0; i < DRAWS; i += 1) {
      const v = f(groups.flatMap(g => g.flatMap(() => g[Math.floor(u() * g.length)])));
      if (Number.isFinite(v)) got.push(v);
    }
    got.sort((a, b) => a - b);
    return [(1 - level) / 2, (1 + level) / 2].map(q => round(got[Math.floor(got.length * q)]));
  };
  return { team: run(r => r.buyer), sale: run(r => r.n) };
}
const each = (rows, f) => { const g = by(rows, r => r.auction); return Object.keys(g).length > 1 ? { ...Object.fromEntries(Object.entries(g).map(([a, x]) => [a, f(x)])), both: f(rows) } : f(rows); };

// One auction -> a row per scored sale. live false: JEG-2290's prices, as it drew the rules.
export function walk(auction, id, { site = "platform", top, live = true, blank, seats = true, worth = auction.worth }) {
  const lists = live && Object.fromEntries([["market", "market"], ["platform", site]].map(([x, from]) => [x, asPublished(auction.prices[from], top[x]).map]));
  const room = live ? new LiveRoom(auction, { lists, blank }) : Object.assign(new Room(auction, { platform: site }), { squeeze: () => null });
  const kept = auction.sales.filter(s => s.keeper), out = [];
  kept.forEach(s => room.sell(s));
  if (live) room.open();
  auction.sales.forEach((s, n) => {
    if (s.keeper) return;
    if (SKILL.includes(s.pos)) out.push(record(room, s, n, id, worth, seats));
    room.sell(s);
  });
  return out;
}
function record(room, s, n, id, worth, seats) {
  const k = s.key, r = room.row(k, null), p = r.model.roomPrice ?? 1, two = r.onBoth ?? (room.prices.market[k] != null && room.prices.platform[k] != null);
  const m = two ? r.mkt : p, d = two ? r.plt : p, at = v => Math.max(1, room.clearing(k, (t, q) => v * (q.c === 3 ? 1 : 0.6)));
  const row = { n, auction: id, buyer: s.buyer, price: s.price, pos: s.pos, key: k, mkt: r.mkt, plt: r.plt, avg: (r.mkt + r.plt) / 2, clr: Math.max(1, r.clr), onConsensus: r.onConsensus, onBoth: r.onBoth, worth: worth[k] ?? 1,
    half: at((m + d) / 2), lower: at(Math.min(m, d)), consensus: at(m), site: at(d), grid: GRID.map(x => at(m * (1 - x) + d * x)) };
  // A team over a position limit is counted differently by the two (JEG-2353 skips it too).
  row.broke = room.teams.some(t => Object.values(t.open).reduce((a, b) => a + b, 0) !== room.size - t.L.length);
  if (!row.broke && r.onConsensus !== undefined && Math.abs(row.half - row.clr) > 1e-9) throw new Error(`50/50 is not the engine's price at sale ${n} of ${id}`);
  row.fits = room.canRoster(room.teams[s.buyer], s.pos);
  if (seats) row.seats = room.teams.filter(t => t.mb >= 1 && room.canRoster(t, s.pos)).map(t => {
    const c = room.card(k, t.id), N = room.pays(k, t.id, 2, 3), avg = (c.r.mkt + c.r.plt) / 2;
    const flag = q => q && { k: q.k, at: q.at, last: c.V.length > 0 && c.V[0].id === s.buyer };
    const wide = flag(rivalsLeft(c.V, avg, t.mb, Infinity));
    // Every team with the money and a slot, not only the ones the mockup says want him.
    const able = room.teams.filter(x => x.id !== t.id && x.mb > 0 && room.canRoster(x, s.pos)).map(x => ({ id: x.id, mb: x.mb })).sort((x, y) => y.mb - x.mb);
    const any = rivalsLeft(able, avg, t.mb, c.b);
    return { id: t.id, b: c.b, o: c.o, avg, any: any && { ...any, last: able.length > 0 && able[0].id === s.buyer }, second: N[1] ? N[1].mb : null, q: flag(c.q), wide };
  });
  return row;
}

function inputs() {
  const A = read(path.join(DIR, "auctions.json")), raw = read(path.join(DIR, "raw.json")), skill = read(process.env.BUNDLE_2026).players.filter(p => SKILL.includes(p.pos));
  const espn = f => Math.max(...skill.map(p => p.espn[f] || 0)), site = k => Math.max(...raw[k].filter(r => SKILL.includes(r.pos)).map(r => r.site));
  const top = { uso25: { market: espn("PPR"), platform: site("site25") }, uso26: { market: espn("PPR"), platform: site("yahoo26") }, espn: { market: espn("PPR"), platform: espn("PPR") }, keeper: { market: espn("STD"), platform: espn("STD") } };
  const go = opts => ({
    yahoo: [...walk(A.uso25, "uso25", { ...opts, top: top.uso25 }), ...walk(A.uso26, "uso26", { ...opts, top: top.uso26 })],
    espn: walk(A.uso26, "uso26", { ...opts, top: top.espn, site: "espn" }),
    keeper: Array.from({ length: 20 }, (_, i) => walk(deal(A.keeper, 100 + i), "keeper", { ...opts, top: top.keeper, worth: A.uso26.worth })) });
  return { A, go };
}
// JEG-2353's scores for the prices now on the board, or nothing here means anything.
function known(d) {
  const line = x => [round(rmse("half")(x)), round(bias("half")(x))], got = { uso25: line(d.yahoo.filter(r => r.auction === "uso25")), uso26: line(d.yahoo.filter(r => r.auction === "uso26")), both: line(d.yahoo), espn: line(d.espn),
    keeper: [round(mean(d.keeper.map(rmse("half")))), round(mean(d.keeper.map(bias("half"))))] };
  const want = { uso25: [3.94, -0.25], uso26: [3.47, -0.09], both: [3.71, -0.17], espn: [4.2, 0.1], keeper: [4.51, -0.37] };
  if (JSON.stringify(got) !== JSON.stringify(want)) throw new Error(`the board's prices moved: ${JSON.stringify(got)}`);
  return { ...got, "sales with a broken roster": { yahoo: d.yahoo.filter(r => r.broke).length, keeper: keeps(d, x => x.filter(r => r.broke).length) } };
}
const keeps = (d, f) => round(mean(d.keeper.map(f)));

// ---------------------------------------------------------------- 1. blend
function blend({ go }) {
  const d = go({ seats: false }), old = go({ seats: false, live: false }), out = { check: known(d) };
  const line = (x, F = RULES) => Object.fromEntries(F.map(f => [f, each(x, y => [round(rmse(f)(y)), round(bias(f)(y))])]));
  const sq = f => x => mean(x.map(r => (r[f] - r.price) ** 2 - (r.half - r.price) ** 2)), gap = f => x => rmse(f)(x) - rmse("half")(x);
  const best = x => { const e = GRID.map((_, i) => mean(x.map(r => (r.grid[i] - r.price) ** 2))); return e.indexOf(Math.min(...e)); };
  const versus = x => Object.fromEntries(RULES.slice(1).map(f => { const l = f === "lower" ? 0.95 : 0.975; return [f, { rmse: each(x, y => round(gap(f)(y))), rmseCI: spread(x, gap(f), l), squared: round(sq(f)(x)), squaredCI: spread(x, sq(f), l) }]; }));
  out["rmse, bias"] = { yahoo: line(d.yahoo), espn: line(d.espn), keeper: Object.fromEntries(RULES.map(f => [f, [keeps(d, rmse(f)), keeps(d, bias(f))]])) };
  out["minus 50/50"] = { yahoo: versus(d.yahoo), espn: versus(d.espn), "keeper, first deal": versus(d.keeper[0]) };
  const of = a => d.yahoo.filter(r => r.auction === a), pick = { uso25: best(of("uso26")), uso26: best(of("uso25")) };
  d.yahoo.forEach(r => { r.fit = r.grid[pick[r.auction]]; });
  out["best draft-site share"] = { "from the other auction": Object.fromEntries(Object.entries(pick).map(([a, i]) => [a, GRID[i]])), minusHalf: each(d.yahoo, y => round(gap("fit")(y))), ci: spread(d.yahoo, gap("fit")),
    "seen, ESPN USO 2026": [GRID[best(d.espn)], round(Math.sqrt(Math.min(...GRID.map((_, i) => mean(d.espn.map(r => (r.grid[i] - r.price) ** 2))))) - rmse("half")(d.espn))],
    "seen, keeper first deal": GRID[best(d.keeper[0])] };
  const band = r => (r.half >= 30 ? "4 $30+" : r.half >= 10 ? "3 $10-29" : r.half >= 2 ? "2 $2-9" : "1 $1");
  const cut = (x, g) => Object.fromEntries(Object.entries(by(x, g)).sort().map(([k, y]) => [k, { n: y.length, ...Object.fromEntries(RULES.map(f => [f, [round(rmse(f)(y)), round(bias(f)(y))]])) }]));
  out.cuts = { yahoo: { band: cut(d.yahoo, band), pos: cut(d.yahoo, r => r.pos) }, espn: { band: cut(d.espn, band), pos: cut(d.espn, r => r.pos) } };
  out["moved by $0.50 or more"] = Object.fromEntries(["yahoo", "espn"].map(s => [s, Object.fromEntries(RULES.slice(1).map(f => [f, d[s].filter(r => Math.abs(r[f] - r.half) >= 0.5).length]))]));
  out["old prices"] = { yahoo: line(old.yahoo), espn: line(old.espn), keeper: Object.fromEntries(RULES.map(f => [f, [keeps(old, rmse(f)), keeps(old, bias(f))]])) };
  show(out);
}

// ---------------------------------------------------------------- 2, 3. Floor and Open at
const under = r => r.price < Math.floor(r.mkt + 1e-6);
// Worth minus price for players sold under the line, against the rest, adjusting for
// Consensus and its square, position and auction (least squares).
export function edge(rows, line = under) {
  const second = rows.some(r => r.auction !== rows[0].auction), X = rows.map(r => [1, +line(r), r.mkt / 10, (r.mkt / 10) ** 2, +(r.pos === "QB"), +(r.pos === "WR"), +(r.pos === "TE"), ...(second ? [+(r.auction === "uso26")] : [])]);
  const n = X[0].length, A = Array.from({ length: n }, (_, i) => Array.from({ length: n }, (__, j) => X.reduce((t, x) => t + x[i] * x[j], i === j ? 1e-6 : 0)));
  return solve(A, Array.from({ length: n }, (_, i) => X.reduce((t, x, q) => t + x[i] * (rows[q].worth - rows[q].price), 0)))[1];
}
function range({ go }) {
  const d = go({}), old = go({ live: false }), one = go({ blank: "one" }), out = { check: known(d) }, pct = f => x => 100 * mean(x.map(r => +f(r)));
  const listed = x => x.filter(r => r.onConsensus !== false && Math.floor(r.mkt + 1e-6) >= 2);
  const floor = x => { const y = listed(x), g = by(y, r => r.auction); return { players: each(y, z => z.length), "sold under, %": each(y, z => round(pct(under)(z), 1)), underCI: spread(y, pct(under)), "average discount": each(y.filter(under), z => round(mean(z.map(r => r.mkt - r.price)))),
    "edge, adjusted": Object.keys(g).length > 1 ? each(y, z => round(edge(z))) : round(edge(y)), edgeCI: spread(y, edge),
    "edge where Bid to is at or over the Floor": (() => { const z = y.filter(r => mean(r.seats.map(q => +(q.b >= Math.floor(r.mkt + 1e-6)))) >= 0.5); return [z.length, z.length > 20 ? round(edge(z)) : null, z.length > 20 ? spread(z, edge) : null]; })() }; };
  const banded = x => { const f = scoreC(x, spread).floor; return { edge: f.edgeWithinBand, ci: f.edgeCI }; };
  out.floor = { yahoo: { ...floor(d.yahoo), banded: banded(listed(d.yahoo)) }, espn: { ...floor(d.espn), banded: banded(listed(d.espn)) },
    keeper: { "sold under, %": keeps(d, x => pct(under)(listed(x))), "edge, adjusted": keeps(d, x => edge(listed(x))), "first deal": spread(listed(d.keeper[0]), edge) },
    "old prices": { yahoo: { ...floor(old.yahoo), banded: banded(old.yahoo) } } };

  // Shares come from the other auction; ESPN's from USO 2025, the keeper league's from both.
  const of = a => d.yahoo.filter(r => r.auction === a), from = { uso25: of("uso26"), uso26: of("uso25"), keeper: d.yahoo };
  const share = Object.fromEntries(Object.entries(from).map(([a, x]) => [a, { low: lowShare(x, 0.2), open: lowShare(x, 0.1) }]));
  const low = x => x.map(r => ({ ...r, low: lowEnd(r.clr, share[r.auction].low) })).filter(r => r.low != null), below = r => r.price < r.low;
  const lows = x => { const y = low(x); return { players: each(y, z => z.length), "sold under, %": each(y, z => round(pct(below)(z), 1)), ci: spread(y, pct(below)), "low end as a share of the price paid": round(mean(y.map(r => r.low)) / mean(y.map(r => r.price))),
    "by band, %": Object.fromEntries([["$30+", 30, 1e9], ["$10-29", 10, 30], ["$5-9", 5, 10]].map(([b, lo, hi]) => { const z = y.filter(r => r.clr >= lo && r.clr < hi); return [b, [z.length, round(pct(below)(z), 1)]]; })) }; };
  out.lowEnd = { shares: Object.fromEntries(Object.entries(share).map(([a, s]) => [a, [round(s.low, 3), round(s.open, 3)]])), yahoo: lows(d.yahoo), espn: lows(d.espn), keeper: [keeps(d, x => low(x).length), keeps(d, x => pct(below)(low(x)))] };

  const opens = (x, of) => {
    const says = x.map(r => ({ ...r, s: r.seats.map(q => of(q, r)).filter(o => o > 1) })).filter(r => r.s.length), over = r => mean(r.s.map(o => +(o > r.price))), much = r => mean(r.s.map(o => Math.max(0, o - r.price)));
    return { says, over: y => 100 * mean(y.map(over)), much: y => mean(y.map(much)), part: y => mean(y.map(r => mean(r.s))) / mean(y.map(r => r.price)) };
  };
  const drawn = q => q.o, better = (q, r) => openAt(lowEnd(r.clr, 1) == null ? null : share[r.auction].open * r.clr, q.second, q.b);
  const plain = (q, r) => Math.floor(Math.min(r.mkt, r.plt) + 1e-6) - 1;
  const score = (x, f, ci = true) => { const o = opens(x, f); return { players: each(o.says, y => y.length), "overpaid, %": each(o.says, y => round(o.over(y), 1)), ...(ci && { overCI: spread(o.says, o.over) }), "average overpay": each(o.says, y => round(o.much(y))), "share of the price": each(o.says, y => round(o.part(y))),
    "overpaid by Should sell": Object.fromEntries([["$30+", 30, 1e9], ["$10-29", 10, 30], ["$5-9", 5, 10], ["under $5", 0, 5]].map(([b, lo, hi]) => { const y = o.says.filter(r => r.clr >= lo && r.clr < hi); return [b, [y.length, y.length ? round(o.over(y), 1) : null]]; })) }; };
  const deals = f => ["players", "over", "much", "part"].map(m => keeps(d, x => { const o = opens(x, f); return m === "players" ? o.says.length : o[m](o.says); }));
  out.openAt = { drawn: { yahoo: score(d.yahoo, drawn), espn: score(d.espn, drawn), keeper: deals(drawn) }, improved: { yahoo: score(d.yahoo, better), espn: score(d.espn, better), keeper: deals(better) },
    "lower price, no look at rivals": score(d.yahoo, plain, false), "missing price counts as $1": { yahoo: score(one.yahoo, drawn, false), espn: score(one.espn, drawn, false) }, "old prices": { yahoo: score(old.yahoo, drawn), espn: score(old.espn, drawn, false) } };
  show(out);
}

// ---------------------------------------------------------------- 4. rivals left
function rivals({ go }) {
  const d = go({}), old = go({ live: false }), one = go({ blank: "one" }), wide = x => x.map(r => ({ ...r, seats: r.seats.map(s => ({ ...s, q: s.wide })) }));
  const keeper = f => { const all = d.keeper.map(x => scoreD(f(x), () => null)); return Object.fromEntries(Object.keys(all[0]).map(k => [k, [round(mean(all.map(a => a[k].players.both))), round(mean(all.filter(a => a[k].right).map(a => a[k].right.both)))]])); };
  show({ check: known(d), drawn: { yahoo: scoreD(d.yahoo, spread), espn: scoreD(d.espn, spread), "keeper, players and right": keeper(x => x) },
    "wider sample": { yahoo: scoreD(wide(d.yahoo), spread), espn: scoreD(wide(d.espn), spread), "keeper, players and right": keeper(wide) },
    "missing price counts as $1": scoreD(one.yahoo, () => null), "old prices": scoreD(old.yahoo, () => null) });
}

// ---------------------------------------------------------------- added after the scores
function after({ go }) {
  const d = go({}), x = d.yahoo.filter(r => r.onConsensus && Math.floor(r.mkt + 1e-6) >= 2), of = a => d.yahoo.filter(r => r.auction === a);
  const share = { uso25: lowShare(of("uso26"), 0.2), uso26: lowShare(of("uso25"), 0.2) }, deep = r => { const l = lowEnd(r.clr, share[r.auction]); return l != null && r.price < l; };
  const worthOnly = (y, line) => edge(y.map(r => ({ ...r, worth: r.worth + r.price })), line), group = y => [y.length, round(mean(y.map(r => r.price))), round(mean(y.map(r => r.worth))), round(mean(y.map(r => r.worth - r.price)))];
  const priced = x.filter(r => r.clr >= 5);
  const missed = (rows, q) => rows.filter(r => r.seats.some(s => s[q] && s[q].k === 0 && s.id !== r.buyer && r.price >= s[q].at)), all = (rows, q) => rows.map(r => ({ ...r, seats: r.seats.map(s => ({ ...s, q: s[q] })) }));
  show({ "Floor: players, price, worth, worth minus price": { under: each(x.filter(under), group), rest: each(x.filter(r => !under(r)), group) },
    "worth alone, adjusted": [each(x, y => round(worthOnly(y))), spread(x, y => worthOnly(y))],
    "worth minus price of players under the Floor": spread(x.filter(under), y => mean(y.map(r => r.worth - r.price))),
    "sold under the low end instead": { players: each(priced, y => y.filter(deep).length), edge: each(priced, y => round(edge(y, deep))), ci: spread(priced, y => edge(y, deep)), groups: [group(priced.filter(deep)), group(priced.filter(r => !deep(r)))] },
    "No rival left, misses": Object.fromEntries(["q", "wide"].map(q => { const m = missed(d.yahoo, q); return [q, { players: m.length, "buyer had no slot under the roster rule": m.filter(r => !r.fits).length, prices: m.map(r => r.price).sort((a, b) => a - b) }]; })),
    "counting every team that can roster him": { yahoo: scoreD(all(d.yahoo, "any"), spread), espn: scoreD(all(d.espn, "any"), spread), missesNoSlot: missed(d.yahoo, "any").filter(r => !r.fits).length },
    "sales where the engine and the copy differ by a cent": { yahoo: d.yahoo.filter(r => Math.abs(r.half - r.clr) > 0.01).length, keeper: keeps(d, y => y.filter(r => Math.abs(r.half - r.clr) > 0.01).length) } });
}

if (path.resolve(process.argv[1] || "") === path.resolve(new URL(import.meta.url).pathname)) {
  const run = { blend, range, rivals, after }[process.argv[2]];
  if (!run || !process.env.BUNDLE_2026) throw new Error("BUNDLE_2026=<path>, then blend, range, rivals or after");
  run(inputs());
}
