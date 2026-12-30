// Does following the draft tool capture the most DDF value? (JEG-2284)
// Runs the seeded auction simulator (draft_sim.mjs) on a saved page bundle and
// reports, for each bid level, our starters against the other 11 teams.
//   node tools/draft_sim_room.mjs --fetch bundle.json [--snapshot 2026-09-11]   save the page data
//   node tools/draft_sim_room.mjs --bundle bundle.json --drafts 300 --seed 2 \
//     [--weeks 16] [--rivals varied] [--variants "B x1.0,B x1.1"] [--from 0] [--rows rows.json] > out.json
// --from starts at a later draft and --rows saves every draft's scores, so a
// slow variant can run in pieces. "planner" and "planner half-bench" (JEG-2288)
// run only when named.
// Judges: ours (DDF Value), truth (a world where our values can be wrong) and
// realized (2026 points to date, scaled to 17 weeks), starters only.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { simulate, starterValue, RIVAL_BID_MODELS, DEFAULT_RIVALS } from "./draft_sim.mjs";
import { realizedPoints } from "./draft_outcome.mjs";
const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const app = f => require(path.join(ROOT, "app", "draft", f));
const E = app("draft-engine.js"), C = app("draft-core.js"), D = app("draft-data.js");
// The two rows the 2026-09-11 snapshot stores under defenders' keys (JEG-2112).
const MISKEYED = { "2026-09-11|2814|WR|MIN": "Justin Jefferson", "2026-09-11|2925|WR|PHI": "DeVonta Smith" };
const a = {};
for (let i = 2; i < process.argv.length; i += 2) a[process.argv[i].replace(/^--/, "")] = process.argv[i + 1];
if (a.fetch) {
  // --snapshot 2026-09-11: preseason projections, not the page's newest ones,
  // which are from October and already know some 2026 results. Names come from
  // the page's view by player key and position; a key whose position disagrees
  // gets no name, and DraftData.assemble then tries position and team.
  let named = null;
  const get = async (url, opts) => {
    if (!a.snapshot || !String(url).includes("draft_projections_latest")) return fetch(url, opts);
    named ||= new Map();
    const latest = await fetch(url, opts);
    if (!latest.ok) return latest;
    (await latest.clone().json()).forEach(r => named.set(`${r.player_key}|${r.position}`, r.player_name));
    const u = String(url).replace("draft_projections_latest", "fp_season_projections").replace("player_name,", "") + `&snapshot_date=eq.${a.snapshot}`;
    const res = await fetch(u, opts);
    if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
    const keyOf = name => Number([...named].find(([, n]) => n === name)[0].split("|")[0]);
    const rows = (await res.json()).map(r => {
      const fix = MISKEYED[`${a.snapshot}|${r.player_key}|${r.position}|${r.team}`];
      return fix ? { ...r, player_key: keyOf(fix), player_name: fix }
        : { ...r, player_name: named.get(`${r.player_key}|${r.position}`) || null };
    });
    console.error(`${rows.length} rows, unnamed: ${rows.filter(r => !r.player_name).map(r => `${r.player_key} ${r.position} ${r.team} ${r.receiving_yards}`).join("; ")}`);
    return new Response(JSON.stringify(rows), { status: res.status, headers: res.headers });
  };
  const b = await D.loadSupabase({ fetch: get });
  fs.writeFileSync(a.fetch, JSON.stringify(b));
  console.error(JSON.stringify({ season: b.season, asOf: b.asOf, players: b.players.length }, null, 1));
  process.exit(0);
}
const SLOTS = { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, SUPERFLEX: 0, K: 1, DST: 1, BN: 5 };
const LINEUP = JSON.parse(fs.readFileSync(path.join(ROOT, "config", "lineup_parameters.json"), "utf8"));
const bundle = JSON.parse(fs.readFileSync(a.bundle, "utf8"));
const base = C.defaultLeague();
const model = C.buildModel(bundle, { ...base, slots: SLOTS, scoring: { ...E.SCORING_PRESETS.yahoo_half } }, {}, LINEUP);
const skill = Object.keys(model.players).filter(k => ["QB", "RB", "WR", "TE"].includes(model.pos[k]));
const players = Object.fromEntries(skill.map(k => [k, { pos: model.pos[k], name: model.players[k].name }]));
const prices = { players, values: model.values, ...model.prices,
  ecrRank: Object.fromEntries(skill.filter(k => model.players[k].ecr.HALF?.rank != null).map(k => [k, model.players[k].ecr.HALF.rank])) };
const league = { teams: 12, budget: 200, minBid: 1, scoring: "yahoo_half", ecr: "half", slots: SLOTS };
const weeks = Number(a.weeks || 16);
const pts = realizedPoints(fs.readFileSync(path.join(ROOT, "data", "inputs", "weekly_actuals_2024_2026.csv"), "utf8"), "half_ppr", weeks, new Set(skill));
prices.realized = E.ddfDraftValues({ league, players, projections: { realized: pts }, lineupConfig: LINEUP }).values;
const from = Number(a.from || 0), drafts = Number(a.drafts || 300), seed = Number(a.seed || 2);
const rivalBids = RIVAL_BID_MODELS[a.rivals || DEFAULT_RIVALS];
const ALL = [
  ...[0.8, 0.9, 1, 1.1, 1.2, 1.3].map(s => ({ name: `B x${s.toFixed(1)}`, rule: "B", factor: "personal", scale: s })),
  { name: "walkaway-room", rule: "walkaway", factor: "room" },
  { name: "A", rule: "A", factor: "personal" },
  { name: "planner", rule: "plan", factor: "personal", benchWeight: 1, named: true },
  { name: "planner half-bench", rule: "plan", factor: "personal", benchWeight: 0.5, named: true },
  // JEG-2287 candidates: no bid scale, only how the buy limit values our roster.
  { name: "B need-budget", rule: "B", factor: "personal", budgetRule: "need" },
  { name: "B upgrade", rule: "B", factor: "personal", upgradeRule: true },
  { name: "B upgrade+need", rule: "B", factor: "personal", upgradeRule: true, budgetRule: "need" },
  { name: "B upgrade+need bench 0.25", rule: "B", factor: "personal", upgradeRule: true, budgetRule: "need", benchWeight: 0.25 },
];
const want = a.variants ? a.variants.split(",") : null;
const variants = ALL.filter(v => (want ? want.includes(v.name) : !v.named));
const JUDGE = ["ours", "market", "truth", "realized"];
const stats = xs => { const n = xs.length, m = xs.reduce((t, x) => t + x, 0) / n;
  return { mean: m, se: Math.sqrt(xs.reduce((t, x) => t + (x - m) ** 2, 0) / Math.max(1, n - 1) / n) }; };
const out = {}, raw = {};
for (const v of variants) {
  const rows = [];
  for (let d = from; d < from + drafts; d += 1) {
    const r = simulate({ prices, league, policy: v, draft: d, seed, rivalBids });
    const t = simulate({ prices, league, policy: v, draft: d, seed, rivalBids, truth: true });
    const row = { draft: d, unspent: r.unspent, filled: r.filled, truthUnspent: t.unspent, truthFilled: t.filled };
    for (const j of JUDGE) {
      const src = j === "truth" ? t : r, vals = src.room.map(x => x[j]);
      const mine = vals[src.me], rest = vals.filter((_, i) => i !== src.me);
      row[j] = { mine, rank: 1 + rest.filter(x => x > mine).length, best: Math.max(...rest), mean: rest.reduce((p, c) => p + c, 0) / rest.length };
    }
    rows.push(row);
    if (d === from) row.sample = r.saleLog.filter(s => s.mine).map(s => [players[s.key].name, players[s.key].pos, s.price, +(prices.ours[s.key] || 0).toFixed(1), +(prices.market[s.key] || 0).toFixed(1)]);
  }
  raw[v.name] = rows;
  out[v.name] = { unspent: stats(rows.map(r => r.unspent)).mean, filled: rows.filter(r => r.filled).length / drafts, sample: rows[0].sample,
    ...Object.fromEntries(JUDGE.map(j => [j, { mine: stats(rows.map(r => r[j].mine)), rival: stats(rows.map(r => r[j].mean)).mean,
      bestRival: stats(rows.map(r => r[j].best)).mean, vsBest: stats(rows.map(r => r[j].mine - r[j].best)),
      rank: stats(rows.map(r => r[j].rank)).mean, first: rows.filter(r => r[j].rank === 1).length / drafts,
      top3: rows.filter(r => r[j].rank <= 3).length / drafts }])) };
}
if (a.rows) fs.writeFileSync(a.rows, JSON.stringify(raw));
const ref = raw["B x1.0"];
const vsTool = ref ? Object.fromEntries(variants.map(v => [v.name, Object.fromEntries(JUDGE.map(j =>
  [j, stats(raw[v.name].map((r, i) => r[j].mine - ref[i][j].mine))]))])) : null;
process.stdout.write(JSON.stringify({ drafts, seed, weeks, rivals: a.rivals || DEFAULT_RIVALS, asOf: bundle.asOf, out, vsTool }));
