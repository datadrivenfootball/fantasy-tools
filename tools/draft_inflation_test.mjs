// Scores the live-inflation candidates on real auctions (JEG-2311).
//   node tools/draft_inflation_test.mjs score      prints averages, writes data/private/jeg2311/scores.json
// Reads data/private/jeg2290/ (auctions.json, raw.json) and the 2026 bundle of
// JEG-2288 (BUNDLE_2026=<path>). Prints counts and averages only.
import fs from "node:fs";
import path from "node:path";
import { Room, SKILL } from "./draft_price_rules.mjs";
import { deal, interval } from "./draft_price_tests.mjs";
import { asPublished, pricer, RULES, room as money } from "./draft_inflation_rules.mjs";

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const DATA = path.join(ROOT, "data", "private"), read = f => JSON.parse(fs.readFileSync(f, "utf8"));
const mean = xs => xs.reduce((t, x) => t + x, 0) / xs.length, round = (x, d = 2) => (Number.isFinite(x) ? +x.toFixed(d) : null);
const SOURCES = ["market", "platform"];

// What players a source prices at $1 or not at all really cost above $1, and K/DEF.
export function cheapCost(auctions, source) {
  const s = auctions.flatMap(a => a.sales.filter(x => !x.keeper).map(x => ({ ...x, pre: a.prices[source][x.key] ?? 1 })));
  const over = x => mean(x.map(r => r.price - 1));
  return { cheap: over(s.filter(r => SKILL.includes(r.pos) && r.pre <= 1)), minBid: over(s.filter(r => !SKILL.includes(r.pos))) };
}
// One auction -> a row per sale with every rule's price.
export function walk(auction, id, { cost, top, site = "platform" }) {
  const r = new Room(auction, { platform: site }), out = [], held = {};
  const pub = Object.fromEntries(SOURCES.map(s => [s, asPublished(r.prices[s], top[s])]));
  auction.sales.forEach((s, n) => {
    if (s.keeper || !SKILL.includes(s.pos)) { r.sell(s); return; }
    const k = s.key, st = r.state(null).s, row = { n, auction: id, buyer: s.buyer, price: s.price, pos: s.pos };
    const m0 = Object.fromEntries(SOURCES.map(x => [x, r.prices[x]]));
    SOURCES.forEach(x => { held[x] ??= money(st, m0[x]).factor; });
    const has = SOURCES.filter(x => m0[x][k] != null), use = has.length ? has : SOURCES;
    RULES.forEach(rule => {
      const f = Object.fromEntries(SOURCES.map(x => [x, pricer(rule, st, m0[x], { held: held[x], cost: cost[x], published: pub[x].map })]));
      // As the engine: the average, or the one source that has a price for him now.
      const got = use.map(x => f[x](k)).filter(v => v != null), v = got.length ? mean(got) : 1;
      row[rule] = Math.max(1, r.clearing(k, (t, q) => v * (q.c === 3 ? 1 : 0.6)));
      if (rule === "D") row.add = mean(use.map(x => f[x].add));
      const left = money(st, m0.market), sum = st.available.map(x => (f.market(x) ?? 1) - 1).sort((a, b) => b - a).slice(0, left.openValuedSlots).reduce((t, x) => t + x, 0);
      row[`gap${rule}`] = sum - left.surplusLeft;
    });
    row.start = mean(use.map(x => 1 + ((m0[x][k] ?? 1) - 1) * held[x]));
    const engine = r.row(k, null);
    // A team that broke the roster rule has more open slots than spots; the engine and the mockup count its money differently.
    const broke = r.teams.some(t => Object.values(t.open).reduce((a, b) => a + b, 0) !== r.size - t.L.length);
    if (!broke && Math.abs(Math.max(1, engine.clr) - row.A) > 1e-6) throw new Error(`rule A is not the engine's price at sale ${n} of ${id}`);
    out.push(row);
    r.sell(s);
  });
  return out;
}
const rmse = f => x => Math.sqrt(mean(x.map(r => (r[f] - r.price) ** 2))), bias = f => x => mean(x.map(r => r[f] - r.price));
const cut = (rows, g) => Object.fromEntries([...new Set(rows.map(g))].sort().map(k => { const x = rows.filter(r => g(r) === k); return [k, { n: x.length, ...Object.fromEntries(RULES.map(f => [f, [round(rmse(f)(x)), round(bias(f)(x))]])) }]; }));
const band = v => (v >= 30 ? "4 $30+" : v >= 10 ? "3 $10-29" : v >= 2 ? "2 $2-9" : "1 $1");
// Slope through 0 of (paid - start) on a rule's move: 1 = the move is right, 0 = no use.
const slope = move => x => x.reduce((t, r) => t + move(r) * (r.price - r.start), 0) / x.reduce((t, r) => t + move(r) ** 2, 0);

function score() {
  const A = read(path.join(DATA, "jeg2290", "auctions.json")), raw = read(path.join(DATA, "jeg2290", "raw.json"));
  const bundle = read(process.env.BUNDLE_2026 || path.join(DATA, "jeg2288", "bundle_2026.json"));
  const espn = f => Math.max(...bundle.players.filter(p => SKILL.includes(p.pos)).map(p => p.espn[f] || 0));
  const site = k => Math.max(...raw[k].filter(r => SKILL.includes(r.pos)).map(r => r.site));
  const costs = (from, s = "platform") => ({ market: cheapCost(from, "market"), platform: cheapCost(from, s) });
  const u25 = walk(A.uso25, "uso25", { cost: costs([A.uso26]), top: { market: espn("PPR"), platform: site("site25") } });
  const u26 = walk(A.uso26, "uso26", { cost: costs([A.uso25]), top: { market: espn("PPR"), platform: site("yahoo26") } });
  const live = walk(A.uso26, "uso26", { cost: costs([A.uso25], "espn"), top: { market: espn("PPR"), platform: espn("PPR") }, site: "espn" });
  const both = [...u25, ...u26];
  const keep = Array.from({ length: 20 }, (_, i) => walk(deal(A.keeper, 100 + i), "keeper", { cost: costs([A.uso25, A.uso26]), top: { market: espn("STD"), platform: espn("STD") } }));
  const line = x => Object.fromEntries(RULES.map(f => [f, [round(rmse(f)(x)), round(bias(f)(x))]]));
  const versus = (f, g) => { const gap = x => mean(x.map(r => (r[f] - r.price) ** 2 - (r[g] - r.price) ** 2)), d = x => rmse(f)(x) - rmse(g)(x);
    return { squared: round(gap(both)), ci: interval(both, gap, 2311), rmse: round(d(both)), rmseCI: interval(both, d, 2311) }; };
  const out = { cost: { from25: costs([A.uso25]), from26: costs([A.uso26]) },
    "rmse, bias": { uso25: line(u25), uso26: line(u26), pooled: line(both), keeper: Object.fromEntries(RULES.map(f => [f, [rmse, bias].map(g => round(mean(keep.map(g(f)))))])), "uso26, ESPN as the site": line(live) },
    biasCI: Object.fromEntries(RULES.map(f => [f, interval(both, bias(f), 2311)])),
    versusA: Object.fromEntries(["B", "C", "D", "E"].map(f => [f, versus(f, "A")])),
    versusB: Object.fromEntries(["C", "D", "E"].map(f => [f, versus(f, "B")])),
    "E versus D": versus("E", "D"),
    "start price": cut(both, r => band(r.start)), "price paid": cut(both, r => band(r.price)), position: cut(both, r => r.pos), "fifth of the draft": cut(both, r => `${Math.min(5, 1 + Math.floor(r.n / 36))}`),
    "keeper, fifth": cut(keep[0], r => `${Math.min(5, 1 + Math.floor((r.n - 25) / 28.6))}`), "keeper, start price": cut(keep[0], r => band(r.start)),
    "dollars the prices miss the room's money by (average size, consensus)": Object.fromEntries(RULES.map(f => [f, round(mean(both.map(r => Math.abs(r[`gap${f}`]))), 0)])),
    "how much of the move was right": Object.fromEntries([["A multiplies", r => r.A - r.B], ["D adds", r => r.D - r.B]].map(([n, m]) => [n, { pooled: round(slope(m)(both)), ci: interval(both, slope(m), 2311), uso25: round(slope(m)(u25)), uso26: round(slope(m)(u26)) }])) };
  fs.mkdirSync(path.join(DATA, "jeg2311"), { recursive: true });
  fs.writeFileSync(path.join(DATA, "jeg2311", "scores.json"), JSON.stringify(out, null, 1));
  console.log(JSON.stringify(out, null, 1).replace(/\[\s+([^\[\]]+?)\s+\]/g, (_, x) => `[${x.replace(/\s+/g, " ")}]`));
}
if (path.resolve(process.argv[1] || "") === path.resolve(new URL(import.meta.url).pathname)) {
  if (process.argv[2] !== "score") throw new Error("score");
  score();
}
