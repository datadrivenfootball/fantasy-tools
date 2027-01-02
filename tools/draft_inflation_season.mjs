// Does our Bid to share the live-inflation fault? Season points under three
// ways of moving our own price during a draft (JEG-2311, plan section 6).
//   SEASON_TOOLS=<JEG-2288 worktree> node tools/draft_inflation_season.mjs rooms            which simulated rivals look most like USO 2026
//   SEASON_TOOLS=... node tools/draft_inflation_season.mjs run <main rivals: A|B|D>         every chunk, 4 at a time; resumes
//   SEASON_TOOLS=... node tools/draft_inflation_season.mjs summary <main rivals>
// JEG-2288's simulator and judge run unchanged: only the engine functions that
// set our price and the rivals' prices are swapped, in memory. Numbers only are saved.
import { spawn } from "node:child_process";
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { oursNow, perSpot, room as money } from "./draft_inflation_rules.mjs";

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), ".."), FROM = process.env.SEASON_TOOLS || ROOT;
const E = createRequire(import.meta.url)(path.join(FROM, "app", "draft", "draft-engine.js"));
const from = f => import(path.join(FROM, "tools", f));
const { simulate, truthWorld } = await from("draft_sim.mjs");
const { claimOrder, LEAGUE, madeUpSeason, market, REAL, realSeason, worldPoints } = await from("draft_season_data.mjs");
const { playSeason, prepareSeason } = await from("draft_season_judge.mjs");
const DIR = path.join(ROOT, "data", "private", "jeg2311"), RUNS = path.join(DIR, "season");
export const ARMS = ["today", "held", "spot"], SEEDS = [231101, 231102], CHUNK = 25, SEASONS = 10;
const mean = xs => xs.reduce((t, x) => t + x, 0) / xs.length;
const orig = { inflation: E.inflation, inflatedPrice: E.inflatedPrice, pushFloors: E.pushFloors };

// Swap the pricing for one draft. arm: ours; rivals: A today, B held, D per spot.
export function withRules(arm, rivals, f) {
  E.inflation = (state, map) => {
    const i = orig.inflation(state, map);
    if (map === state.prices.ours || rivals === "A") return i;
    if (rivals === "B") return { ...i, factor: 1 }; // no keepers here, so the first sale's multiplier is 1
    const r = money(state, map);
    return { ...i, factor: { add: perSpot(r.prices, r.surplusLeft) } };
  };
  E.inflatedPrice = (price, factor, minBid) => (factor && typeof factor === "object" ? Math.max(minBid, (price ?? minBid) + factor.add) : orig.inflatedPrice(price, factor, minBid));
  E.pushFloors = (state, key, opts) => {
    // The market side only labels the row; our limit comes from our price alone.
    const flat = { factor: 1, personalFactor: 1 }, p = state.prices.ours[key];
    if (arm === "today" || p == null) return orig.pushFloors(state, key, { ...opts, cache: { ours: opts.cache.ours, market: flat, platform: flat } });
    const now = { ...state, prices: { ...state.prices, ours: { [key]: oursNow(arm, state, state.prices.ours, p) } } };
    return orig.pushFloors(now, key, { ...opts, cache: { ours: flat, market: flat, platform: flat } });
  };
  try { return f(); } finally { Object.assign(E, orig); }
}
const POLICY = { name: "B", rule: "B", factor: "personal" };
export const draftOnce = (world, seed, d, arm, rivals) => withRules(arm, rivals, () => simulate({ prices: market(world.startsWith("real") ? Number(world.slice(4)) : 2026).prices,
  league: LEAGUE, policy: POLICY, draft: d, seed, truth: world === "wrong" }));

function seasonsFor(world, seed, d) {
  if (world.startsWith("real")) { const s = realSeason(Number(world.slice(4))); s.prepared ||= prepareSeason(s); return [{ season: s.prepared, order: claimOrder(s.weeks, LEAGUE.teams, seed, d, 0) }]; }
  const m = market(2026), w = world === "right" ? { ours: m.prices.ours, truth: m.prices.ours } : truthWorld(m.prices, seed, d), points = worldPoints(m, w.ours, w.truth);
  return Array.from({ length: SEASONS }, (_, s) => { const season = prepareSeason(madeUpSeason(m, points, {}, seed, d, s)); return { season, order: claimOrder(season.weeks, LEAGUE.teams, seed, d, s) }; });
}
function chunk(id) {
  const [world, rivals, seed, start] = id.split("_"), rows = [];
  for (let d = Number(start); d < Number(start) + CHUNK; d += 1) {
    const seasons = seasonsFor(world, Number(seed), d);
    rows.push([d, ...ARMS.flatMap(arm => { const r = draftOnce(world, Number(seed), d, arm, rivals); return [mean(seasons.map(s => playSeason(s.season, r.rosters, s.order, { claims: 1 }).perWeek[r.me])), r.unspent]; })]);
  }
  fs.writeFileSync(path.join(RUNS, `${id}.json`), JSON.stringify(rows));
}
const list = main => {
  const out = [], add = (world, rivals, seed, n) => { for (let i = 0; i < n; i += CHUNK) out.push(`${world}_${rivals}_${seed}_${i}`); };
  SEEDS.forEach(s => { add("wrong", main, s, 300); add("right", main, s, 150); ["A", "B", "D"].filter(r => r !== main).forEach(r => add("wrong", r, s, 100)); });
  REAL.forEach(y => add(`real${y}`, main, SEEDS[0], 100));
  return out;
};
async function run(main) {
  fs.mkdirSync(RUNS, { recursive: true });
  const left = list(main).filter(id => !fs.existsSync(path.join(RUNS, `${id}.json`))), total = left.length;
  let bad = 0;
  await Promise.all(Array.from({ length: 4 }, async () => { while (left.length) { const id = left.shift();
    const code = await new Promise(r => spawn("nice", ["-n", "10", process.execPath, new URL(import.meta.url).pathname, "chunk", id], { stdio: "inherit" }).on("close", r));
    if (code) { bad += 1; console.log("failed", id); } } }));
  console.log(total - bad, "of", total, "chunks done");
}
const stats = x => { const m = mean(x); return { n: x.length, mean: m, se: Math.sqrt(x.reduce((t, v) => t + (v - m) ** 2, 0) / (x.length - 1) / x.length) }; };
const show = s => `${s.mean >= 0 ? "+" : ""}${s.mean.toFixed(2)} +/- ${s.se.toFixed(2)} (${s.n})`;
function summary(main) {
  const all = list(main).map(id => ({ id, rows: JSON.parse(fs.readFileSync(path.join(RUNS, `${id}.json`), "utf8")) }));
  const rows = (w, r, s) => all.filter(c => c.id.startsWith(`${w}_${r}_${s ?? ""}`)).flatMap(c => c.rows);
  ARMS.slice(1).forEach((arm, i) => {
    const d = x => stats(x.map(r => r[3 + 2 * i] - r[1])), real = REAL.map(y => d(rows(`real${y}`, main)).mean);
    console.log(`\n${arm} minus today, points a week`);
    console.log(" values wrong", show(d(rows("wrong", main))), "by seed", SEEDS.map(s => d(rows("wrong", main, s)).mean.toFixed(2)).join(", "));
    console.log(" values right", show(d(rows("right", main))));
    console.log(" real seasons", REAL.map((y, j) => `${y} ${real[j].toFixed(2)}`).join(", "), "average", show(stats(real)));
    ["A", "B", "D"].filter(r => r !== main).forEach(r => console.log(` values wrong, rivals ${r}`, show(d(rows("wrong", r)))));
  });
  console.log("\nunspent dollars, values wrong:", ARMS.map((a, i) => `${a} ${mean(rows("wrong", main).map(r => r[2 + 2 * i])).toFixed(1)}`).join(", "), "| points a week today", mean(rows("wrong", main).map(r => r[1])).toFixed(1));
}

// How far sales land from starting prices, by price band and fifth of the draft.
const BANDS = [30, 10, 2, -1];
function cells(list, start) { // [[key, price]] in sale order -> {cell: [sum, n]}
  const out = {};
  list.forEach(([k, p], i) => { const s = start(k), c = `${BANDS.findIndex(b => s >= b)}-${Math.floor(5 * i / list.length)}`; (out[c] ||= [0, 0])[0] += p - s; out[c][1] += 1; });
  return out;
}
function rooms(drafts = 100) {
  const a = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "private", "jeg2290", "auctions.json"), "utf8")).uso26;
  const start = P => k => { const got = [P.market[k], P.site[k]].filter(v => v != null); return got.length ? mean(got) : 1; };
  const real = cells(a.sales.filter(s => ["QB", "RB", "WR", "TE"].includes(s.pos)).map(s => [s.key, s.price]), start({ market: a.prices.market, site: a.prices.espn }));
  const m = market(2026).prices, st = start({ market: m.market, site: m.platform });
  ["A", "B", "D"].forEach(rivals => {
    const sum = {};
    for (let d = 0; d < drafts; d += 1) Object.entries(cells(draftOnce("right", 1, d, "today", rivals).saleLog.map(s => [s.key, s.price]), st)).forEach(([c, [x, n]]) => { (sum[c] ||= [0, 0])[0] += x; sum[c][1] += n; });
    let gap = 0, n = 0; const row = [];
    Object.entries(real).sort().forEach(([c, [x, w]]) => { const s = sum[c] ? sum[c][0] / sum[c][1] : 0; gap += w * (s - x / w) ** 2; n += w; row.push(`${c}: ${(x / w).toFixed(1)}/${s.toFixed(1)}(${w})`); });
    console.log(`rivals ${rivals}: weighted squared gap ${(gap / n).toFixed(2)}\n   band-fifth USO/sim(sales): ${row.join("  ")}`);
  });
}
if (path.resolve(process.argv[1] || "") === path.resolve(new URL(import.meta.url).pathname)) {
  const [cmd, x] = process.argv.slice(2), go = { rooms: () => rooms(), chunk: () => chunk(x), run: () => run(x), summary: () => summary(x) }[cmd];
  if (!go) throw new Error("rooms, run or summary");
  await go();
}
