// Scores each rival's limit (draft_rival_limits.mjs) on real auctions (JEG-2372).
//   DATA=<folder with auctions.json, raw.json> BUNDLE_2026=<JEG-2288 bundle> \
//     node tools/draft_rival_limits_test.mjs counts|score|after yahoo|espn|keeper
// counts: group sizes and how far the rule is from today's model, never how it did;
// used to write the plan. after: added once the scores were seen; it explains and decides nothing.
// Reads only; prints counts and averages, never a name.
import fs from "node:fs";
import path from "node:path";
import { E, SKILL } from "./draft_price_rules.mjs";
import { deal } from "./draft_price_tests.mjs";
import { asPublished } from "./draft_inflation_rules.mjs";
import { LiveRoom } from "./draft_range_rules.mjs";
import { spread } from "./draft_range_test.mjs";
import { readRoom, rivalLimits, startingValues } from "./draft_rival_limits.mjs";

const mean = xs => xs.reduce((t, x) => t + x, 0) / xs.length, round = (x, d = 2) => (Number.isFinite(x) ? +x.toFixed(d) : null);
const show = x => console.log(JSON.stringify(x, null, 1).replace(/\[\s+([^\[\]{}]+?)\s+\]/g, (_, y) => `[${y.replace(/\s+/g, " ")}]`));
const STAR = 30, FEW = 2; // dollars: a star's list price; the least a bench-level player lists at

const listsOf = (a, site, top) => Object.fromEntries([["market", "market"], ["platform", site]].map(([x, from]) => [x, asPublished(a.prices[from], top[x]).map]));
function opened(a, site, top) {
  const room = new LiveRoom(a, { lists: listsOf(a, site, top) });
  a.sales.filter(s => s.keeper).forEach(s => room.sell(s));
  return room.open();
}
// How close each list's opening price came to what players on both lists sold for.
// The draft site's weight is its closeness over the two together (1 / squared miss).
export function siteWeight(a, site, top) {
  const room = opened(a, site, top), rows = a.sales.filter(s => !s.keeper && SKILL.includes(s.pos)).map(s => ({ p: s.price, r: room.row(s.key, null) })).filter(x => x.r.onBoth);
  const miss = f => mean(rows.map(x => (x.r[f] - x.p) ** 2)), m = miss("mkt"), s = miss("plt");
  return { weight: (1 / s) / (1 / s + 1 / m), consensus: Math.sqrt(m), site: Math.sqrt(s), players: rows.length };
}
const asState = room => { const now = room.engineState(null); return { ...now, teams: now.teams.map(t => ({ ...t, roster: room.teams[t.id].L.map(x => ({ key: x.k, pos: x.pos })) })) }; };
// One auction -> a row per scored sale: today's model and the rule, before he sold.
export function walk(a, id, top, site, weight) {
  const room = opened(a, site, top), { market, platform } = room.prices, price = {}, flat = {};
  new Set([...Object.keys(market), ...Object.keys(platform)]).forEach(k => {
    const m = market[k] ?? platform[k], p = platform[k] ?? market[k];
    price[k] = m * (1 - weight) + p * weight; flat[k] = (m + p) / 2;
  });
  const value = startingValues(a.league, price, a.pos), out = [];
  // Levels come from the 50/50 list price when nobody is sold, so no rule sets them.
  const order = Object.keys(flat).filter(k => SKILL.includes(a.pos[k])).sort((x, y) => flat[y] - flat[x] || (x < y ? -1 : 1));
  const all = Object.fromEntries(Object.entries(a.league.slots).map(([s, n]) => [s, n * a.league.teams])), at = E.fillLineup(all, order.map(k => a.pos[k])).slots;
  const bench = new Set(order.filter((k, i) => !at[i] && flat[k] >= FEW)), stars = order.filter(k => flat[k] >= STAR), starters = order.filter((k, i) => at[i]), T = a.league.teams;
  const opening = readRoom(asState(room), value, price);
  a.sales.forEach((s, n) => {
    if (s.keeper) return;
    if (SKILL.includes(s.pos)) {
      const k = s.key, { s: now, c } = room.state(null), old = E.opponentModel(now, k, { cache: c });
      const at2 = readRoom(asState(room), value, price), q = rivalLimits(at2, k), first = rivalLimits(opening, k);
      out.push({ n, auction: id, buyer: s.buyer, dealt: !!s.dealt, price: s.price, pos: s.pos, list: flat[k] ?? 1, clr: Math.max(1, old.clearing ?? 1), sells: q.sells ? q.sells.price : 1, wins: q.wins ? q.wins.price : 1,
        bench: bench.has(k), startersLeft: starters.filter(x => !room.gone.has(x)).length / T, first: first.sells.price, firstRole: first.rivals[0].role, starsLeft: stars.filter(x => !room.gone.has(x)).length, stars: stars.length, role: q.rivals[0] && q.rivals[0].role,
        oldOrder: old.rivals.map(r => r.id), order: q.rivals.map(r => r.id), rivals: q.rivals, blend: price[k] ?? 1, rate: at2.rate, oldTie: old.rivals.filter(r => r.estimate > old.w1 - 1e-6).length, tie: q.rivals.filter(r => r.limit > q.rivals[0].limit - 0.01).length });
    }
    room.sell(s);
  });
  return out;
}

function inputs() {
  if (!process.env.DATA || !process.env.BUNDLE_2026) throw new Error("set DATA and BUNDLE_2026");
  const read = f => JSON.parse(fs.readFileSync(f, "utf8")), A = read(path.join(process.env.DATA, "auctions.json")), raw = read(path.join(process.env.DATA, "raw.json")), skill = read(process.env.BUNDLE_2026).players.filter(p => SKILL.includes(p.pos));
  const espn = f => Math.max(...skill.map(p => p.espn[f] || 0)), site = k => Math.max(...raw[k].filter(r => SKILL.includes(r.pos)).map(r => r.site));
  const top = { uso25: { market: espn("PPR"), platform: site("site25") }, uso26: { market: espn("PPR"), platform: site("yahoo26") }, espn: { market: espn("PPR"), platform: espn("PPR") }, keeper: { market: espn("STD"), platform: espn("STD") } };
  // Each auction's weight is fitted on a different auction.
  const w = { uso25: siteWeight(A.uso26, "platform", top.uso26), uso26: siteWeight(A.uso25, "platform", top.uso25), espn: siteWeight(deal(A.keeper, 100), "platform", top.keeper), keeper: siteWeight(A.uso26, "espn", top.espn) };
  return { A, top, w };
}
function rooms(which) {
  const { A, top, w } = inputs();
  if (which === "yahoo") return { w, d: [[...walk(A.uso25, "uso25", top.uso25, "platform", w.uso25.weight), ...walk(A.uso26, "uso26", top.uso26, "platform", w.uso26.weight)]] };
  if (which === "espn") return { w, d: [walk(A.uso26, "uso26", top.espn, "espn", w.espn.weight)] };
  return { w, d: Array.from({ length: 5 }, (_, i) => walk(deal(A.keeper, 100 + i), "keeper", top.keeper, "platform", w.keeper.weight)) };
}

// ---------------------------------------------------------------- groups, fixed in the plan
const early = r => r.startersLeft >= 1, GROUPS = {
  "all sales": () => true,
  "a. bench-level, a star left": r => r.bench && r.starsLeft > 0,
  "a, wider. bench-level, a better starter left for every team": r => r.bench && early(r),
  "b. bench-level, later than that": r => r.bench && !early(r),
  "c. listed at $30 or more": r => r.list >= 30,
  "$10-29": r => r.list >= 10 && r.list < 30, "$5-9": r => r.list >= 5 && r.list < 10, "$2-4": r => r.list >= 2 && r.list < 5, "under $2": r => r.list < 2 };
const auctions = x => [...new Set(x.map(r => r.auction))];
const each = (x, f) => (auctions(x).length > 1 ? { ...Object.fromEntries(auctions(x).map(a => [a, f(x.filter(r => r.auction === a))])), both: f(x) } : f(x));

function counts(which) {
  const { w, d: [x] } = rooms(which), gap = y => [y.length, round(mean(y.map(r => r.list))), round(mean(y.map(r => r.sells - r.clr))), round(Math.sqrt(mean(y.map(r => (r.sells - r.clr) ** 2))))];
  show({ "draft site's weight, from the other auction": Object.fromEntries(Object.entries(w).map(([k, v]) => [k, round(v.weight)])), stars: each(x, y => y[0].stars),
    "sales, average list price, rule minus today, RMS gap": Object.fromEntries(Object.entries(GROUPS).map(([g, f]) => [g, each(x, y => gap(y.filter(f)))])),
    "by fifth of the draft": [0, 1, 2, 3, 4].map(i => gap(x.filter(r => Math.floor(r.n / 36.01) === i))),
    "bench-level players whose top rival would start him, early and late": [0, 1].map(l => { const y = x.filter(r => r.bench && early(r) === !l); return [y.filter(r => r.role === "starts").length, y.length]; }),
    "the same bench-level players if nominated first: started by top rival, average price then, average when they really came up": (y => [y.filter(r => r.firstRole === "starts").length, y.length, round(mean(y.map(r => r.first))), round(mean(y.map(r => r.sells)))])(x.filter(r => r.bench)),
    "teams tied for top, today and the rule": [round(mean(x.map(r => r.oldTie)), 1), round(mean(x.map(r => r.tie)), 1)], "largest gaps": x.map(r => [round(r.sells - r.clr, 1), round(r.list, 1), r.n]).sort((p, q) => Math.abs(q[0]) - Math.abs(p[0])).slice(0, 12) });
}

// ---------------------------------------------------------------- scores
const rmse = f => x => Math.sqrt(mean(x.map(r => (r[f] - r.price) ** 2))), bias = f => x => mean(x.map(r => r[f] - r.price)), better = x => rmse("sells")(x) - rmse("clr")(x);
const KNOWN = { yahoo: [3.71, -0.17], espn: [4.2, 0.1] };
const named = (f, n) => x => mean(x.map(r => +r[f].slice(0, n).includes(r.buyer))), luck = n => x => mean(x.map(r => Math.min(1, n / Math.max(1, r.order.length))));
function score(which) {
  const { w, d } = rooms(which), x = d[0], ci = (y, f) => (y.length > 9 ? spread(y, f) : null);
  const got = [round(rmse("clr")(x)), round(bias("clr")(x))];
  if (KNOWN[which] && KNOWN[which].some((v, i) => Math.abs(v - got[i]) > 0.0001)) throw new Error(`today's model moved: ${got}`);
  if (which === "keeper") {
    const avg = f => round(mean(d.map(f)));
    return show({ weight: round(w.keeper.weight), today: [avg(rmse("clr")), avg(bias("clr"))], rule: [avg(rmse("sells")), avg(bias("sells"))], "by deal, rule minus today": d.map(y => round(better(y))) });
  }
  const line = y => (y.length ? { n: y.length, today: [round(rmse("clr")(y)), round(bias("clr")(y))], rule: [round(rmse("sells")(y)), round(bias("sells")(y))], minus: round(better(y)) } : { n: 0 });
  show({ weight: w, "typical miss (RMSE), bias": Object.fromEntries(Object.entries(GROUPS).map(([g, f]) => { const y = x.filter(f); return [g, { ...each(y, line), "rule minus today": ci(y, better), "rule's bias": ci(y, bias("sells")), "today's bias": ci(y, bias("clr")) }]; })),
    "who bought, % of sales": Object.fromEntries([1, 2].map(n => [`top ${n}`, Object.fromEntries([["all", () => true], ["$2 or more", r => r.price >= 2]].map(([g, f]) => { const y = x.filter(f); return [g, { n: y.length, rule: each(y, z => round(100 * named("order", n)(z), 1)), today: each(y, z => round(100 * named("oldOrder", n)(z), 1)), chance: round(100 * luck(n)(y), 1), "rule minus today": ci(y, z => 100 * (named("order", n)(z) - named("oldOrder", n)(z))), "rule minus chance": ci(y, z => 100 * (named("order", n)(z) - luck(n)(z))) }]; }))])),
    "price paid over our highest limit, % (the limit was too low)": each(x, y => round(100 * mean(y.map(r => +(r.price > r.wins - 1 + 0.5))), 1)), "costs to win minus sells": round(mean(x.map(r => r.wins - r.sells))) });
}

// ---------------------------------------------------------------- added after the scores
// Which half of the rule misses? The same limits with one part switched off. None of
// these is a candidate: they were run after the scores, on the same sales.
function after(which) {
  const { d: [x] } = rooms(which), sell = f => r => { const w = r.rivals.map(t => Math.min(t.maxBid, Math.max(1, 1 + f(t, r)))).sort((a, b) => b - a); return w.length > 1 ? Math.min(w[0], w[1] + 1) : 1; };
  const PARTS = { "roles only, every dollar per point as at the start": (t, r) => t.adds, "roles and the room's rate, no team rates": (t, r) => t.adds * r.rate, "money only, everyone counts him in full": (t, r) => (r.blend - 1) * t.rate, "neither: the weighted list price, capped at max bids": (t, r) => r.blend - 1 };
  Object.entries(PARTS).forEach(([g, f]) => x.forEach(r => { r[g] = sell(f)(r); }));
  // How far prices moved with the room's rate: 1 = all the way, as the rule says; 0 = not at all.
  const y = x.filter(r => r.blend >= 2), slope = z => { const m = z.map(r => [(r.blend - 1) * (r.rate - 1), r.price - r.blend]); return m.reduce((t, [a, b]) => t + a * b, 0) / m.reduce((t, [a]) => t + a * a, 0); };
  const fifth = r => Math.min(4, Math.floor(r.n / 36)), line = f => z => [round(rmse(f)(z)), round(bias(f)(z))];
  show({ "miss, bias": { today: each(x, line("clr")), "the rule": each(x, line("sells")), ...Object.fromEntries(Object.keys(PARTS).map(g => [g, { score: each(x, line(g)), "minus today": spread(x, z => rmse(g)(z) - rmse("clr")(z)) }])) },
    "room's rate by fifth of the draft": each(x, z => [0, 1, 2, 3, 4].map(i => round(mean(z.filter(r => fifth(r) === i).map(r => r.rate))))), "by fifth: today, the rule": [0, 1, 2, 3, 4].map(i => { const z = x.filter(r => fifth(r) === i); return [...line("clr")(z), ...line("sells")(z)]; }),
    "how far prices followed the room's rate": { share: each(y, z => round(slope(z))), ci: spread(y, slope) },
    "buyer's own role, sales of $2 or more": Object.fromEntries(["starts", "bench"].map(g => { const z = x.filter(r => r.price >= 2 && r.rivals.some(t => t.id === r.buyer)); return [g, { bought: z.filter(r => r.rivals.find(t => t.id === r.buyer).role === g).length, "even chance": round(z.reduce((t, r) => t + r.rivals.filter(q => q.role === g).length / r.rivals.length, 0), 1) }]; })),
    "buyer was the richest team that could bid, %": round(100 * mean(x.map(r => +(r.rivals.length > 0 && r.rivals.slice().sort((a, b) => b.maxBid - a.maxBid)[0].id === r.buyer))), 1) });
}

if (path.resolve(process.argv[1] || "") === path.resolve(new URL(import.meta.url).pathname)) {
  const [cmd, which] = process.argv.slice(2), go = { counts, score, after }[cmd];
  if (!go || !["yahoo", "espn", "keeper"].includes(which)) throw new Error("counts, score or after, then yahoo, espn or keeper");
  go(which);
}
