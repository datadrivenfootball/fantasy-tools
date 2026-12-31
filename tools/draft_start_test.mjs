// Scores starting prices without the 10-team stretch on real auctions (JEG-2353).
//   BUNDLE_2026=<JEG-2288 bundle> node tools/draft_start_test.mjs score    the auctions
//   BUNDLE_2026=<JEG-2288 bundle> node tools/draft_start_test.mjs checks   room sizes, budgets, keepers, late draft, our prices
// Reads data/private/jeg2290/ (auctions.json, raw.json). Prints counts and averages only.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { E, Room, SKILL } from "./draft_price_rules.mjs";
import { deal, interval } from "./draft_price_tests.mjs";
import { asPublished, pricer, room as money } from "./draft_inflation_rules.mjs";
import { walk as before } from "./draft_inflation_test.mjs";
import { forBudget, startPrices } from "./draft_start_rules.mjs";

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const C = require(path.join(ROOT, "app", "draft", "draft-core.js"));
const DATA = path.join(ROOT, "data", "private"), read = f => JSON.parse(fs.readFileSync(f, "utf8"));
const mean = xs => xs.reduce((t, x) => t + x, 0) / xs.length, round = (x, d = 2) => (Number.isFinite(x) ? +x.toFixed(d) : null);
const SOURCES = ["market", "platform"], RULES = ["B", "P", "Q", "E"], SEED = 2353;
const rmse = f => x => Math.sqrt(mean(x.map(r => (r[f] - r.price) ** 2))), bias = f => x => mean(x.map(r => r[f] - r.price));
const line = (x, F = RULES) => Object.fromEntries(F.map(f => [f, [round(rmse(f)(x)), round(bias(f)(x))]]));
const cut = (rows, g) => Object.fromEntries([...new Set(rows.map(g))].sort().map(k => { const x = rows.filter(r => g(r) === k); return [k, { n: x.length, ...line(x) }]; }));
const band = v => (v >= 30 ? "4 $30+" : v >= 10 ? "3 $10-29" : v >= 2 ? "2 $2-9" : "1 $1");
const show = x => console.log(JSON.stringify(x, null, 1).replace(/\[\s+([^\[\]]+?)\s+\]/g, (_, y) => `[${y.replace(/\s+/g, " ")}]`));

// One auction -> a row per sale with each rule's "Should sell".
export function walk(auction, id, { top, site = "platform" }) {
  const r = new Room(auction, { platform: site }), out = [], held = {}, start = {}, gap = {};
  const list = Object.fromEntries(SOURCES.map(x => [x, forBudget(asPublished(r.prices[x], top[x]).map, auction.league.budget)]));
  auction.sales.forEach((s, n) => {
    if (s.keeper || !SKILL.includes(s.pos)) { r.sell(s); return; }
    const st = r.state(null).s, k = s.key, row = { n, auction: id, buyer: s.buyer, price: s.price, pos: s.pos };
    SOURCES.forEach(x => {
      held[x] ??= money(st, r.prices[x]).factor;
      start[x] ??= { P: startPrices("P", st, list[x]), Q: startPrices("Q", st, list[x]) };
    });
    const has = SOURCES.filter(x => r.prices[x][k] != null), use = has.length ? has : SOURCES;
    const price = { B: (x, q) => pricer("B", st, r.prices[x], { held: held[x] })(q) ?? 1, E: null };
    ["P", "Q"].forEach(f => { price[f] = (x, q) => start[x][f].map[q] ?? start[x][f].unlisted; });
    const live = Object.fromEntries(use.map(x => [x, pricer("E", st, r.prices[x], { published: list[x] })]));
    price.E = (x, q) => live[x](q);
    RULES.forEach(f => { const v = mean(use.map(x => price[f](x, k))); row[f] = Math.max(1, r.clearing(k, (t, q) => v * (q.c === 3 ? 1 : 0.6))); });
    const left = money(st, r.prices.market);
    ["B", "P", "Q"].forEach(f => { row[`gap${f}`] = Math.abs(st.available.map(q => price[f]("market", q) - 1).sort((a, b) => b - a).slice(0, left.openValuedSlots).reduce((t, v) => t + v, 0) - left.surplusLeft); });
    row.start = mean(use.map(x => price.B(x, k)));
    row.listed = has.length ? mean(has.map(x => list[x][k])) : 1;
    // The board's own engine, fed the new maps: the form a win ships in.
    const broke = r.teams.some(t => Object.values(t.open).reduce((a, b) => a + b, 0) !== r.size - t.L.length);
    if (!broke) ["P", "Q"].forEach(f => {
      if (f === "P" && !has.length) return; // P also needs a price for players on no list
      const s2 = { ...st, prices: { ...st.prices, market: start.market[f].map, platform: start.platform[f].map }, heldFactors: { market: 1, platform: 1 } };
      const got = Math.max(1, E.opponentModel(s2, k).clearing ?? 1);
      if (Math.abs(got - row[f]) > 1e-6) throw new Error(`rule ${f} is not the engine's price at sale ${n} of ${id}: ${got} ${row[f]}`);
    });
    out.push(row);
    r.sell(s);
  });
  out.add = Object.fromEntries(SOURCES.map(x => [x, { held: round(held[x], 3), P: round(start[x].P.add), Q: round(start[x].Q.add), listed: Object.keys(list[x]).length }]));
  return out;
}
const squared = (f, g) => x => mean(x.map(r => (r[f] - r.price) ** 2 - (r[g] - r.price) ** 2));
const versus = (x, f, g) => { const d = y => rmse(f)(y) - rmse(g)(y);
  return { squared: round(squared(f, g)(x)), ci: interval(x, squared(f, g), SEED), rmse: round(d(x)), rmseCI: interval(x, d, SEED) }; };
function inputs() {
  const A = read(path.join(DATA, "jeg2290", "auctions.json")), raw = read(path.join(DATA, "jeg2290", "raw.json")), bundle = read(process.env.BUNDLE_2026);
  const skill = bundle.players.filter(p => SKILL.includes(p.pos));
  return { A, raw, bundle, skill, espn: f => Math.max(...skill.map(p => p.espn[f] || 0)), site: k => Math.max(...raw[k].filter(r => SKILL.includes(r.pos)).map(r => r.site)) };
}

// backtest.md counts 27 keepers for $683, the paste marks 25 for $595. Take every pair
// of sales that would close the gap as keepers too and rescore, first deal.
function pairs(a, top) {
  const kept = a.sales.filter(s => s.keeper), short = 683 - kept.reduce((t, s) => t + s.price, 0), rest = a.sales.filter(s => !s.keeper && SKILL.includes(s.pos)), got = [];
  rest.forEach((x, i) => rest.slice(i + 1).forEach(y => {
    if (kept.length !== 25 || x.price + y.price !== short) return;
    const sales = deal(a, 100).sales.map(s => (s.key === x.key || s.key === y.key ? { ...s, keeper: true } : s));
    const rows = walk({ ...a, sales: [...sales.filter(s => s.keeper), ...sales.filter(s => !s.keeper)] }, "keeper", { top });
    got.push(Object.fromEntries(["B", "P", "Q"].map(f => [f, rmse(f)(rows)])));
  }));
  const span = f => [round(Math.min(...got.map(f))), round(Math.max(...got.map(f)))];
  return { pairs: got.length, B: span(r => r.B), P: span(r => r.P), Q: span(r => r.Q), "Q minus B": span(r => r.Q - r.B), "P minus B": span(r => r.P - r.B), "Q minus P": span(r => r.Q - r.P) };
}

function score() {
  const { A, raw, espn, site } = inputs();
  const tops = { uso25: { market: espn("PPR"), platform: site("site25") }, uso26: { market: espn("PPR"), platform: site("yahoo26") }, keeper: { market: espn("STD"), platform: espn("STD") } };
  const u25 = walk(A.uso25, "uso25", { top: tops.uso25 }), u26 = walk(A.uso26, "uso26", { top: tops.uso26 }), both = [...u25, ...u26];
  const live = walk(A.uso26, "uso26", { top: { market: espn("PPR"), platform: espn("PPR") }, site: "espn" });
  const keep = Array.from({ length: 20 }, (_, i) => walk(deal(A.keeper, 100 + i), "keeper", { top: tops.keeper }));
  // The known rules must be JEG-2311's own numbers, sale by sale.
  const cost = { market: { cheap: 0, minBid: 0 }, platform: { cheap: 0, minBid: 0 } };
  [[u25, before(A.uso25, "uso25", { cost, top: tops.uso25 })], [u26, before(A.uso26, "uso26", { cost, top: tops.uso26 })], [keep[0], before(deal(A.keeper, 100), "keeper", { cost, top: tops.keeper })]]
    .forEach(([x, y]) => x.forEach((r, i) => ["B", "E"].forEach(f => { if (Math.abs(r[f] - y[i][f]) > 1e-9) throw new Error(`rule ${f} moved at sale ${r.n}`); })));
  const stars = x => x.filter(r => r.start >= 30), avg = g => round(mean(keep.map(g)));
  const lost = ["site25", "yahoo26"].map((k, i) => raw[k].filter(r => SKILL.includes(r.pos)).map(r => r.site).sort((a, b) => b - a)[Object.keys([A.uso25, A.uso26][i].prices.platform).length]);
  show({ add: { uso25: u25.add, uso26: u26.add, live: live.add, keeper: keep[0].add }, "highest Yahoo price lost": lost,
    "rmse, bias": { uso25: line(u25), uso26: line(u26), pooled: line(both), "uso26, ESPN as the site": line(live),
      keeper: Object.fromEntries(RULES.map(f => [f, [avg(rmse(f)), avg(bias(f))]])) },
    biasCI: Object.fromEntries(["B", "P", "Q"].map(f => [f, interval(both, bias(f), SEED)])),
    "$30+": { n: stars(both).length, uso25: line(stars(u25)), uso26: line(stars(u26)), pooled: line(stars(both)), P: versus(stars(both), "P", "B"), Q: versus(stars(both), "Q", "B"),
      keeper: { n: stars(keep[0]).length, ...Object.fromEntries(RULES.map(f => [f, [avg(x => rmse(f)(stars(x))), avg(x => bias(f)(stars(x)))]])) } },
    "ESPN as the site": { "$30+": { n: stars(live).length, ...line(stars(live)) }, position: cut(live, r => r.pos), "Q versus P": versus(live, "Q", "P") },
    versusB: { P: versus(both, "P", "B"), Q: versus(both, "Q", "B") }, "Q versus P": versus(both, "Q", "P"),
    versusBbyAuction: Object.fromEntries([["uso25", u25], ["uso26", u26], ["ESPN site", live], ["keeper, first deal", keep[0]]].map(([n, x]) => [n, { P: versus(x, "P", "B"), Q: versus(x, "Q", "B") }])),
    "start price": cut(both, r => band(r.start)), "price paid": cut(both, r => band(r.price)), position: cut(both, r => r.pos), "fifth of the draft": cut(both, r => `${Math.min(5, 1 + Math.floor(r.n / 36))}`),
    // Added after the scores: does Q's step between $1 and $2 players show up?
    "listed price, cheap end": Object.fromEntries([["USO", both], ["keeper", keep[0]]].map(([n, x]) => [n, cut(x.filter(r => r.listed < 6), r => (r.listed <= 1 ? "1 not listed" : r.listed < 3 ? "2 under $3" : "3 $3-5"))])),
    "keeper, start price": cut(keep[0], r => band(r.start)),
    "keeper pairs that close the gap to 27 keepers, $683": pairs(A.keeper, tops.keeper),
    "missed the money left by": Object.fromEntries(["B", "P", "Q"].map(f => [f, round(mean(both.map(r => r[`gap${f}`])), 0)])) });
  // 2022, 14 teams: no order, so starting prices only.
  const book = raw.book22.filter(r => SKILL.includes(r.pos)), slots = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: 0, K: 1, DST: 1, BN: 7 };
  const league = { teams: 14, budget: 200, minBid: 1, slots }, l = Object.fromEntries(book.map((r, i) => [i, Number(r.site) || 0]));
  const st = open(league, book.map((_, i) => String(i)), Object.fromEntries(book.map((r, i) => [i, r.pos])));
  const old = E.rescaleDollars(l, league), nu = Object.fromEntries(["P", "Q"].map(f => [f, startPrices(f, st, forBudget(l, 200))]));
  const sold = book.map((r, i) => ({ auction: "book22", buyer: r.buyer, price: r.price, B: old[i] ?? 1, P: nu.P.map[i] ?? nu.P.unlisted, Q: nu.Q.map[i] ?? nu.Q.unlisted, plain: l[i] })).filter(r => r.price);
  const F = ["B", "P", "Q"];
  show({ "2022, 14 teams": { n: sold.length, add: { P: round(nu.P.add), Q: round(nu.Q.add) }, all: line(sold, F), "published at $30+": line(sold.filter(r => r.plain >= 30), F), "published under $10": { n: sold.filter(r => r.plain < 10).length, ...line(sold.filter(r => r.plain < 10), F) }, P: versus(sold, "P", "B"), Q: versus(sold, "Q", "B") } });
}

// Every team with its full money and an empty roster.
function open(league, available, pos) {
  return { league, me: 0, available, pos, teams: Array.from({ length: league.teams }, (_, id) => ({ id, budgetLeft: league.budget, open: { ...league.slots } })) };
}
function checks() {
  const { skill, bundle } = inputs(), pos = Object.fromEntries(skill.map(p => [p.key, p.pos])), keys = Object.keys(pos);
  const raw = Object.fromEntries(skill.map(p => [p.key, p.espn.PPR || 0])), ranks = [1, 12, 36, 72, 120], problems = [];
  const by = [...keys].sort((a, b) => raw[b] - raw[a]), need = (ok, what) => { if (!ok) problems.push(what); };
  const slots = { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, SUPERFLEX: 0, K: 1, DST: 1, BN: 5 }, out = {};
  const sheet = (league, st, name) => {
    const old = E.rescaleDollars(raw, league), h = money(st, old).factor, list = forBudget(raw, league.budget), here = by.filter(k => st.available.includes(k)), res = { B: ranks.map(n => round(1 + ((old[here[n - 1]] ?? 1) - 1) * h, 1)) };
    ["P", "Q"].forEach(f => {
      const s = startPrices(f, st, list), at = k => s.map[k] ?? s.unlisted, m = money(st, {}), all = by.map(at);
      need(all.every(v => v >= 1), `${name} ${f}: under $1`);
      need(by.every((k, i) => !i || at(k) <= at(by[i - 1]) + 1e-9), `${name} ${f}: order changed`);
      const sum = st.available.map(at).sort((a, b) => b - a).slice(0, m.openValuedSlots).reduce((t, v) => t + v - 1, 0);
      need(Math.abs(sum - m.surplusLeft) <= 1, `${name} ${f}: ${round(sum)} of ${m.surplusLeft}`);
      res[f] = { add: round(s.add), at: ranks.map(n => round(at(here[n - 1]), 1)) };
    });
    return res;
  };
  for (const teams of [8, 10, 12, 14]) { const league = { teams, budget: 200, minBid: 1, slots }; out[`${teams} teams`] = sheet(league, open(league, keys, pos), `${teams} teams`); }
  for (const budget of [100, 300]) { const league = { teams: 12, budget, minBid: 1, slots }; out[`$${budget}`] = sheet(league, open(league, keys, pos), `$${budget}`); }
  // Keepers: two a team, from the 24 best, at half or one and a half times the published price.
  const league = { teams: 12, budget: 200, minBid: 1, slots };
  for (const [name, f] of [["cheap keepers", 0.5], ["dear keepers", 1.5]]) {
    const st = open(league, by.slice(24), pos);
    st.teams.forEach((t, i) => [by[i], by[23 - i]].forEach(k => { t.budgetLeft -= Math.max(1, Math.round(raw[k] * f)); t.open[["RB", "WR"].includes(pos[k]) && t.open[pos[k]] ? pos[k] : "BN"] -= 1; }));
    out[name] = sheet(league, st, name);
  }
  ["P", "Q"].forEach(f => need(out["cheap keepers"][f].add > out["12 teams"][f].add && out["dear keepers"][f].add < out["12 teams"][f].add, `keepers ${f}: wrong way`));
  // Late: one bench spot a team, $1-5 each.
  const start = open(league, keys, pos), none = Object.fromEntries(Object.keys(slots).map(k => [k, 0]));
  const late = { ...start, available: by.slice(100), teams: start.teams.map((t, i) => ({ ...t, budgetLeft: 1 + (i % 5), open: { ...none, BN: 1 } })) };
  out.late = Object.fromEntries(["P", "Q"].map(f => {
    const s = startPrices(f, start, forBudget(raw, 200)), map = f === "P" ? Object.fromEntries(keys.map(k => [k, s.map[k] ?? s.unlisted])) : s.map;
    const got = late.available.map(k => E.opponentModel({ ...late, prices: { market: map, platform: map }, heldFactors: { market: 1, platform: 1 } }, k).clearing);
    need(got.every(v => v >= 1 && v <= 5), `late ${f}`);
    return [f, [round(Math.min(...got)), round(Math.max(...got))]];
  }));
  // Our prices and Bid to, with one star left without a projection so fixedDollars prices him.
  const lineup = read(path.join(ROOT, "config", "lineup_parameters.json")), star = by[2];
  const probe = { ...bundle, players: bundle.players.map(p => (p.key === star ? { ...p, proj: null, vegas: null } : p)) };
  const L = { ...C.defaultLeague(), slots: { ...C.defaultLeague().slots } }, m0 = C.buildModel(probe, L, {}, lineup), shape = { ...m0.league };
  need(m0.prices.source[star] === "market", "the probe player is not priced from fixedDollars");
  const curve = skill.map(p => p.espn[m0.formats.espn] || 0).filter(v => v > 0), ecr = {};
  skill.forEach(p => { const e = p.ecr[m0.formats.ecr]; if (e && e.rank != null) ecr[p.key] = e.rank; });
  const lists = { market: E.rankImpliedDollars(ecr, curve), platform: Object.fromEntries(skill.map(p => [p.key, p.espn[m0.formats.espn] || 0])) };
  const s0 = open(shape, m0.order, m0.pos), mid = { ...s0, available: m0.order.slice(20), teams: s0.teams.map((t, i) => ({ ...t, budgetLeft: t.budgetLeft - 30 - 5 * i, open: { ...t.open, BN: t.open.BN - 1 } })) };
  const rows = (st, prices) => { const s = { ...st, prices, heldFactors: { market: 1, platform: 1 } }; return s.available.filter(k => SKILL.includes(s.pos[k])).map(k => { const b = E.boardRow(s, k), o = E.opponentModel(s, k); return { key: k, ours: b.ours, now: b.oursInflated, bid: b.buyLimit, push: b.pushFloor, sell: o.clearing ?? 1, market: b.marketInflated, site: b.platformInflated }; }); };
  out["our prices"] = { teams: shape.teams, probe: round(m0.prices.ours[star]), "his price if rescaleDollars itself changed": {} };
  // The board before JEG-2353 shipped: both lists stretched.
  const stretched = { ...m0.prices, market: E.rescaleDollars(lists.market, shape), platform: E.rescaleDollars(lists.platform, shape) };
  const was = { s0: rows(s0, stretched), mid: rows(mid, stretched) };
  out["moves at the start"] = {};
  ["P", "Q"].forEach(f => {
    const nu = Object.fromEntries(SOURCES.map(x => [x, startPrices(f, s0, forBudget(lists[x], shape.budget))])), prices = { ...m0.prices, market: nu.market.map, platform: nu.platform.map };
    [["s0", s0], ["mid", mid]].forEach(([n, st]) => rows(st, prices).forEach((r, i) => ["ours", "now", "bid", "push"].forEach(q => need(r[q] === was[n][i][q], `${f} ${n}: ${q} moved`))));
    out["our prices"]["his price if rescaleDollars itself changed"][f] = round(nu.market.map[star]);
    const now = rows(s0, prices), diff = now.map((r, i) => ({ from: was.s0[i].sell, d: r.sell - was.s0[i].sell }));
    out["moves at the start"][f] = Object.fromEntries(["4 $30+", "3 $10-29", "2 $2-9"].map(b => { const x = diff.filter(r => band(r.from) === b); return [b, { n: x.length, average: round(mean(x.map(r => r.d))), most: [round(Math.min(...x.map(r => r.d))), round(Math.max(...x.map(r => r.d)))] }]; }));
  });
  show(out); console.log(problems.length ? `FAILED: ${[...new Set(problems)].join("; ")}` : "every check holds");
}
if (path.resolve(process.argv[1] || "") === path.resolve(new URL(import.meta.url).pathname)) {
  const run = { score, checks }[process.argv[2]];
  if (!run || !process.env.BUNDLE_2026) throw new Error("BUNDLE_2026=<path>, then score or checks");
  run();
}
