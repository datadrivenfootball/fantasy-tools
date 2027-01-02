// JEG-2288 round 2: does the roster planner's bid beat the buy limit over a
// managed season? The plan (rules, sizes, seeds) is frozen in
// docs/draft-tool/learnings/2026-12-29-jeg-2288-round-2-plan.md.
//   node tools/draft_season_run.mjs start     run or resume everything, then print the summary
//   node tools/draft_season_run.mjs status    chunks done; never shows a score
//   node tools/draft_season_run.mjs summary   the verdict; refuses until every chunk is in
//   node tools/draft_season_run.mjs time --world wrong --arm buy --drafts 3    speed of ONE arm
//   DRAFT_SEASON_TEST=upgrade node tools/draft_season_run.mjs start    the JEG-2287 test instead of the planner's
//   DRAFT_SEASON_TEST=retest3 (3 WR) or retest2 (2 WR): the JEG-2398 retest on today's prices, in
//     docs/draft-tool/learnings/2027-01-02-jeg-2398-planner-retest-plan.md. Neither shows a score until both are done.
//   node tools/draft_season_run.mjs parity --drafts 6   the simulator's planner and Bid to against the page's own, bid by bid
//   DRAFT_SEASON_SMOKE=1 node tools/draft_season_run.mjs start    proves start, stop and resume; saves no scores
//   node tools/draft_season_run.mjs repeat --seed 2 --from 0    buy limit against round 1's saved drafts
// Stop with Ctrl-C and start again: finished chunks are kept. At most 2
// processes at nice 15, and a chunk starts only when the 1-minute load is
// under 30. Output goes to data/private/jeg2288/runs (git-ignored), or to
// DRAFT_SEASON_OUT, numbers only.
import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import { createRequire } from "node:module";
import os from "node:os";
import path from "node:path";
import { DEFAULT_RIVALS, RIVAL_BID_MODELS, simulate, truthWorld, uniform } from "./draft_sim.mjs";
import { BUNDLE, claimOrder, inputProblems, LEAGUE, madeUpSeason, market, priceErrors, PRIVATE, REAL, realSeason, ROOT, sha256, worldPoints } from "./draft_season_data.mjs";
import { playSeason, prepareSeason } from "./draft_season_judge.mjs";
import { SHAPE, TEST_NAME } from "./draft_season_shape.mjs";

const RETEST = { gain: 1, perSeed: 300, maxPerSeed: 600, key: "set", arms: {
  buy: { name: "Bid to", rule: "B", factor: "personal" },
  set: { name: "Planner, set bench (0.35)", rule: "plan", factor: "personal", benchWeight: 0.35 },
} };
// Several tests share this judge. DRAFT_SEASON_TEST picks one; each has its own
// arms, never-used seeds, pass bar and run folder. "key" is the only arm that
// can pass. The upgrade test's plan is in
// docs/draft-tool/learnings/2026-12-29-jeg-2287-season-retest.md.
export const TESTS = {
  planner: { seeds: [228801, 228802], gain: 1, perSeed: 300, maxPerSeed: 600, key: "set", runs: "runs", arms: {
    buy: { name: "Buy limit", rule: "B", factor: "personal" },
    set: { name: "Planner, set bench (0.35)", rule: "plan", factor: "personal", benchWeight: 0.35 },
    built: { name: "Planner as built", rule: "plan", factor: "personal", benchWeight: 1 },
    half: { name: "Planner, half bench", rule: "plan", factor: "personal", benchWeight: 0.5 },
  } },
  upgrade: { seeds: [228701, 228702], gain: 0.25, perSeed: 600, maxPerSeed: 1200, key: "up", runs: "runs_upgrade", arms: {
    buy: { name: "Buy limit", rule: "B", factor: "personal" },
    up: { name: "Upgrades priced at what they add", rule: "B", factor: "personal", upgradeRule: true },
    buy120: { name: "Buy limit x1.2", rule: "B", factor: "personal", scale: 1.2 },
    up120: { name: "Upgrades, x1.2", rule: "B", factor: "personal", upgradeRule: true, scale: 1.2 },
  } },
  retest3: { ...RETEST, seeds: [239831, 239832], runs: "retest3", with: "retest2" },
  retest2: { ...RETEST, seeds: [239821, 239822], runs: "retest2", with: "retest3" },
};
const TEST = TESTS[TEST_NAME];
if (!TEST) throw new Error(`DRAFT_SEASON_TEST must be one of ${Object.keys(TESTS).join(", ")}`);
export const SEEDS = TEST.seeds, ARMS = TEST.arms;
const KEY = TEST.key, OTHERS = Object.keys(ARMS).filter(a => a !== "buy");
export const PLAN = { gain: TEST.gain, seasons: 10, chunk: 25, perSeed: TEST.perSeed, perReal: 150, oldPerSeed: 150, maxPerSeed: TEST.maxPerSeed, spreadAfter: 50, spreadCap: 7.5,
  claims: [1, 0, 2], maxLoad: 30, processes: 2 };
// DRAFT_SEASON_DRY=<spread> tests the scheduler: made-up scores, no drafts, its
// own folder, no waiting on load.
const DRY = Number(process.env.DRAFT_SEASON_DRY || 0);
// DRAFT_SEASON_SMOKE=1 runs a few real drafts of the buy limit alone, on seeds
// that are not in the test, and saves only that the rosters were filled.
const SMOKE = !!process.env.DRAFT_SEASON_SMOKE;
const OUT = process.env.DRAFT_SEASON_OUT || PRIVATE, runsOf = t => path.join(OUT, SMOKE ? "smoke" : DRY ? `dry${t.with ? `_${t.runs}` : ""}` : t.runs);
const RUNS = runsOf(TEST), SELF = new URL(import.meta.url).pathname;
const CODE = ["tools/draft_season_run.mjs", "tools/draft_season_shape.mjs", "app/draft/draft-mock.js", "tools/draft_season_data.mjs", "tools/draft_season_judge.mjs", "tools/draft_sim.mjs", "tools/draft_planner.mjs", "app/draft/draft-plan.js",
  "app/draft/draft-engine.js", "app/draft/draft-core.js", "config/lineup_parameters.json", "data/inputs/weekly_projections_sleeper.csv.gz",
  "data/inputs/weekly_actuals_nflverse_2015_2025.csv.gz", "data/inputs/weekly_actuals_2024_2026.csv", "data/inputs/espn_weekly_projections_2026.csv",
  "data/inputs/sleeper_projection_idmap.csv", "data/inputs/nfl_schedule_2015_2025.json"];
const git = (...args) => execFileSync("git", ["-C", ROOT, ...args], { encoding: "utf8" }).trim();
// The engine loads its value model from elsewhere in the repo, so the hash
// also takes every file node loads from it.
function codeHash() {
  const loaded = Object.keys(process.getBuiltinModule("node:module")._cache || {}).filter(f => f.startsWith(ROOT)).map(f => path.relative(ROOT, f));
  return sha256([...new Set([...CODE, ...loaded])].sort().map(f => f + sha256(fs.readFileSync(path.join(ROOT, f)))).join("\n"));
}

// ------------------------------------------------------------------- chunks
export function chunkList(perSeed = PLAN.perSeed, seeds = SEEDS) {
  const out = [], add = (world, seed, n, half) => {
    for (let from = 0; from < n; from += PLAN.chunk) out.push({ id: `${world}_${seed}_${from}`, world, seed, from, arms: from < half ? Object.keys(ARMS) : ["buy", KEY] });
  };
  seeds.forEach(s => add("wrong", s, perSeed, PLAN.perSeed / 2));
  seeds.forEach(s => add("right", s, PLAN.perSeed, PLAN.perSeed / 2));
  [...REAL, 2026].forEach(y => add(`real${y}`, seeds[0], PLAN.perReal, PLAN.perReal / 2));
  seeds.forEach(s => add("old", s, PLAN.oldPerSeed, 0));
  return out.sort((a, b) => early(b) - early(a)); // the spread check's drafts first
}
const early = c => Number(c.world === "wrong" && c.from < PLAN.spreadAfter);

const smokeList = () => [["wrong", 0], ["wrong", 20], ["right", 0], ["right", 20]].map(([world, from]) => ({ id: `${world}_1_${from}`, world, seed: 1, from, arms: ["buy"] }));
const chunksNow = () => (SMOKE ? smokeList() : chunkList(perSeed()));

// The seasons one draft is scored on: the same ones for every arm. They are
// drawn from the seed and draft alone, before any roster is known.
export function draftSeasons(world, seed, d) {
  if (world.startsWith("real")) {
    const s = realSeason(Number(world.slice(4)));
    s.prepared ||= prepareSeason(s);
    return [{ season: s.prepared, order: claimOrder(s.weeks, LEAGUE.teams, seed, d, 0) }];
  }
  const m = market(2026), w = world === "right" ? { ours: m.prices.ours, truth: m.prices.ours } : truthWorld(m.prices, seed, d);
  const points = worldPoints(m, w.ours, w.truth);
  return Array.from({ length: PLAN.seasons }, (_, s) => {
    const made = setting => prepareSeason(madeUpSeason(m, points, setting, seed, d, s)), season = made({});
    return { season, old: made({ breakouts: false }), flat: made({ played: false }), order: claimOrder(season.weeks, LEAGUE.teams, seed, d, s) };
  });
}
export function draftRoom(world, seed, d, arm) {
  const m = market(world.startsWith("real") ? Number(world.slice(4)) : 2026);
  return simulate({ prices: m.prices, league: LEAGUE, policy: ARMS[arm], draft: d, seed, truth: world === "wrong" || world === "old",
    rivalBids: RIVAL_BID_MODELS[world === "old" ? "old" : DEFAULT_RIVALS] });
}
export function scoreRoom(room, seasons) {
  const out = { filled: Number(room.filled), unspent: room.unspent, holes: 0, finish: 0, pickupStarts: 0, pickupPoints: 0 };
  PLAN.claims.forEach(claims => {
    let mine = 0;
    seasons.forEach(({ season, order }) => {
      const r = playSeason(season, room.rosters, order, { claims }), p = r.perWeek[room.me];
      mine += p / seasons.length;
      if (claims !== 1) return;
      out.finish += (1 + r.perWeek.filter(x => x > p).length) / seasons.length;
      out.holes += r.holes[room.me] / seasons.length;
      Object.values(r.pickups[room.me]).forEach(([n, x]) => { out.pickupStarts += n / season.weeks / seasons.length; out.pickupPoints += x / season.weeks / seasons.length; });
    });
    out[`claims${claims}`] = mine;
  });
  // Sensitivity only (amendments 1 and 2): the same rosters in other settings.
  const under = setting => seasons.reduce((t, s) => t + playSeason(s[setting] || s.season, room.rosters, s.order).perWeek[room.me], 0) / seasons.length;
  out.noBreakouts = under("old"); out.noPlayedLevel = under("flat");
  return out;
}
export function runChunk({ world, seed, from, arms }, drafts = PLAN.chunk) {
  return Array.from({ length: drafts }, (_, i) => {
    const seasons = draftSeasons(world, seed, from + i);
    return { draft: from + i, ...Object.fromEntries(arms.map(a => [a, scoreRoom(draftRoom(world, seed, from + i, a), seasons)])) };
  });
}
// Nothing about a player may leave the loader: saved rows are numbers only.
export function numbersOnly(x) {
  if (typeof x === "number") return Number.isFinite(x); // NaN would be saved as null and read back as 0
  return !!x && typeof x === "object" && Object.values(x).every(numbersOnly);
}
export function isIgnored(file) {
  if (path.relative(ROOT, file).startsWith("..")) { // outside this worktree: safe only if no repo holds it
    let at = path.dirname(file);
    while (!fs.existsSync(at)) at = path.dirname(at);
    try { execFileSync("git", ["-C", at, "rev-parse", "--git-dir"], { stdio: "ignore" }); return false; } catch { return true; }
  }
  try { execFileSync("git", ["-C", ROOT, "check-ignore", "-q", file]); return true; } catch { return false; }
}

// ----------------------------------------------------------------- the rules
export const stats = xs => {
  const n = xs.length, mean = xs.reduce((t, x) => t + x, 0) / n;
  const sd = n > 1 ? Math.sqrt(xs.reduce((t, x) => t + (x - mean) ** 2, 0) / (n - 1)) : NaN;
  return { n, mean, sd, se: sd / Math.sqrt(n) };
};
// Drafts per seed after the spread check: unchanged up to a spread of 7.5,
// then enough to keep the standard error where 7.5 would put it, at most 600.
export function sizeFor(sd) {
  if (!(sd > PLAN.spreadCap)) return PLAN.perSeed;
  return Math.min(PLAN.maxPerSeed, Math.ceil(PLAN.perSeed * (sd / PLAN.spreadCap) ** 2 / PLAN.chunk) * PLAN.chunk);
}
// d: set bench minus buy limit. wrong/right: {mean, se}; seeds: [mean];
// real: [season mean]; claims0, claims2, old: mean.
export function verdict(d) {
  const real = stats(d.real);
  const pass = {
    a: d.wrong.mean >= PLAN.gain && d.wrong.mean > 2 * d.wrong.se && d.seeds.every(x => x > 0),
    b: d.right.mean >= -2 * d.right.se,
    c: real.mean >= 0,
    d: d.claims0 > 0 && d.claims2 > 0,
    rivals: d.old > 0,
  };
  const fail = {
    small: d.wrong.mean + 2 * d.wrong.se < PLAN.gain,
    right: d.right.mean < -2 * d.right.se,
    real: real.mean < -2.8 * real.se,
  };
  const result = Object.values(fail).some(Boolean) ? "FAIL" : Object.values(pass).every(Boolean) ? "PASS" : "UNCLEAR";
  return { result, pass, fail, real };
}

// A saved chunk must hold every draft and a number for every score it was asked for.
const SCORES = ["filled", "unspent", "holes", "finish", "pickupStarts", "pickupPoints", "claims0", "claims1", "claims2", "noBreakouts", "noPlayedLevel"];
export function checkChunk(saved, { id, from, arms }) {
  const bad = why => { throw new Error(`chunk ${id}: ${why}`); };
  if (saved.id !== id || saved.rows?.length !== PLAN.chunk) bad("not the drafts it should hold");
  saved.rows.forEach((r, i) => {
    if (r.draft !== from + i) bad(`draft ${from + i} is missing`);
    arms.forEach(a => SCORES.forEach(k => { if (!Number.isFinite(r[a]?.[k])) bad(`draft ${r.draft}, ${a}: no number for ${k}`); }));
  });
  return saved;
}

// ------------------------------------------------------------------ commands
const fileOf = id => path.join(RUNS, `${id}.json`);
const load = c => checkChunk(JSON.parse(fs.readFileSync(fileOf(c.id), "utf8")), c);
const have = c => fs.existsSync(fileOf(c.id));
const sizeFile = path.join(RUNS, "size.json");
const perSeed = () => (fs.existsSync(sizeFile) ? JSON.parse(fs.readFileSync(sizeFile, "utf8")).perSeed : PLAN.perSeed);
function save(file, data) { fs.writeFileSync(`${file}.tmp`, JSON.stringify(data)); fs.renameSync(`${file}.tmp`, file); }

const dryRows = c => Array.from({ length: PLAN.chunk }, (_, i) => ({ draft: c.from + i, ...Object.fromEntries(c.arms.map((a, j) => {
  const x = 95 + 3 * j + (j ? DRY * Math.sqrt(12) * (uniform(c.id, i, a) - 0.5) : 0);
  return [a, { filled: 1, unspent: 0, holes: 0, finish: 3, pickupStarts: 2, pickupPoints: 16, claims0: x, claims1: x, claims2: x, noBreakouts: x, noPlayedLevel: x }];
})) }));
function chunk(id) {
  const c = (SMOKE ? smokeList() : chunkList(PLAN.maxPerSeed)).find(x => x.id === id);
  if (!c) throw new Error(`no chunk ${id}`);
  if (!isIgnored(fileOf(id))) throw new Error("the run folder is not git-ignored; refusing to write");
  const rows = SMOKE ? runChunk(c, 4).map(r => ({ draft: r.draft, filled: r.buy.filled })) : DRY ? dryRows(c) : runChunk(c);
  if (!numbersOnly(rows)) throw new Error("a row holds something other than numbers; refusing to write");
  save(fileOf(id), SMOKE ? { id, code: codeHash(), rows } : checkChunk({ id, code: codeHash(), rows }, c));
}
// Spread only. The mean is never printed or saved.
function spreadCheck() {
  if (SMOKE) return;
  const first = chunkList().filter(early);
  if (fs.existsSync(sizeFile) || !first.every(have)) return;
  const { sd } = stats(first.flatMap(c => load(c).rows.map(r => r[KEY].claims1 - r.buy.claims1)));
  save(sizeFile, { spread: sd, perSeed: sizeFor(sd) });
  console.log(`Spread after ${first.length * PLAN.chunk} drafts: ${sd.toFixed(1)} points a week. Values-wrong drafts per seed: ${sizeFor(sd)}.`);
}
function status() {
  const all = chunksNow(), done = all.filter(have);
  console.log(`${done.length} of ${all.length} chunks done. 1-minute load ${os.loadavg()[0].toFixed(0)}.`);
  return done.length === all.length && (SMOKE || fs.existsSync(sizeFile));
}
// Another test's chunks are all in, whatever size its spread check set.
function finished(t) {
  const dir = runsOf(t), size = path.join(dir, "size.json");
  if (!fs.existsSync(size)) return false;
  return chunkList(JSON.parse(fs.readFileSync(size, "utf8")).perSeed, t.seeds).every(c => fs.existsSync(path.join(dir, `${c.id}.json`)));
}
async function start() {
  const bad = inputProblems();
  if (bad.length) throw new Error(`private inputs: ${bad.join("; ")}`);
  if (!isIgnored(path.join(RUNS, "x.json"))) throw new Error("the run folder is not git-ignored");
  const dirty = git("status", "--porcelain", "--untracked-files=no") || CODE.filter(f => !git("ls-files", f)).join(" ");
  if (dirty && !DRY) throw new Error(`commit first, so the run can name its code:\n${dirty}`);
  fs.mkdirSync(RUNS, { recursive: true });
  const lock = path.join(RUNS, "lock");
  if (fs.existsSync(lock)) {
    const pid = Number(fs.readFileSync(lock, "utf8"));
    let alive = true;
    try { process.kill(pid, 0); } catch { alive = false; }
    if (alive) throw new Error(`already running as process ${pid}`);
  }
  fs.writeFileSync(lock, String(process.pid));
  const running = new Map(), failed = {};
  const stop = () => { running.forEach(p => p.kill()); fs.rmSync(lock, { force: true }); };
  ["SIGINT", "SIGTERM", "SIGHUP"].forEach(s => process.on(s, () => { stop(); process.exit(130); }));
  console.log(`Code ${git("rev-parse", "--short", "HEAD")}.`);
  status();
  try {
    for (;;) {
      if (!running.size) spreadCheck(); // once every early chunk has closed, so its status line comes first
      // Until the size is set, only the drafts the spread check needs.
      const left = chunksNow().filter(c => !have(c) && !running.has(c.id) && (failed[c.id] || 0) < 3 && (SMOKE || fs.existsSync(sizeFile) || early(c)));
      if (!left.length && !running.size) break;
      if (left.length && running.size < PLAN.processes && (DRY || os.loadavg()[0] < PLAN.maxLoad)) {
        const { id } = left[0];
        const p = spawn("nice", ["-n", "15", process.execPath, SELF, "chunk", id], { stdio: ["ignore", "ignore", "pipe"] });
        let err = "";
        p.stderr.on("data", x => { err += x; });
        p.on("close", codeOut => {
          running.delete(id);
          if (codeOut !== 0) { failed[id] = (failed[id] || 0) + 1; console.error(`${id} failed: ${err.slice(-400)}`); } else status();
        });
        running.set(id, p);
      }
      await new Promise(r => setTimeout(r, DRY ? 20 : SMOKE ? 1000 : 15000)); // lets the load average see the last start
    }
  } finally { stop(); }
  if (!status()) throw new Error("some chunks failed; fix the cause and start again");
  if (SMOKE) console.log("Smoke run done. No scores were saved."); else summary();
}

function summary() {
  if (SMOKE) throw new Error("a smoke run has no scores");
  if (!status()) { console.log("No summary until every chunk is in."); return; }
  if (TEST.with && !finished(TESTS[TEST.with])) { console.log(`No summary until ${TEST.with} is done too.`); return; }
  const chunks = chunkList(perSeed()).map(c => ({ ...c, ...load(c) })), codes = new Set(chunks.map(c => c.code));
  if (codes.size !== 1 || !codes.has(codeHash())) throw new Error("chunks come from different code; clear the run folder and start again");
  const rows = (world, seed) => chunks.filter(c => c.world === world && (seed == null || c.seed === seed)).flatMap(c => c.rows);
  const diff = (list, arm, claims = 1) => stats(list.filter(r => r[arm]).map(r => r[arm][`claims${claims}`] - r.buy[`claims${claims}`]));
  const f = x => (x >= 0 ? "+" : "") + x.toFixed(2), show = s => `${f(s.mean)} +/- ${s.se.toFixed(2)} (${s.n})`;
  const worlds = [["wrong", "Values wrong"], ["right", "Values right"], ...REAL.map(y => [`real${y}`, String(y)]), ["real2026", "2026 (reported only)"], ["old", "Values wrong, older rivals"]];
  if (DRY) console.log("DRY RUN: made-up scores, not a result.");
  console.log(`\n${SHAPE.name}. Points a week minus ${ARMS.buy.name}, +/- 1 SE (drafts). Only "${ARMS[KEY].name}" can pass.\n`);
  console.log(`| World | ${OTHERS.map(a => ARMS[a].name).join(" | ")} |\n| --- |${" --- |".repeat(OTHERS.length)}`);
  worlds.forEach(([w, name]) => console.log(`| ${name} | ${OTHERS.map(a => { const s = diff(rows(w), a); return s.n ? show(s) : "not run"; }).join(" | ")} |`));
  console.log("\n| World | Arm | Points a week | Average finish | Pickup starts a week, points each | Rosters not filled |\n| --- | --- | --- | --- | --- | --- |");
  worlds.forEach(([w, name]) => Object.keys(ARMS).forEach(a => {
    const r = rows(w).filter(x => x[a]).map(x => x[a]), mean = k => stats(r.map(x => x[k])).mean;
    if (r.length) console.log(`| ${name} | ${ARMS[a].name} | ${mean("claims1").toFixed(1)} | ${mean("finish").toFixed(1)} | ${mean("pickupStarts").toFixed(2)}, ${(mean("pickupPoints") / mean("pickupStarts")).toFixed(1)} | ${r.filter(x => !x.filled).length} |`);
  }));
  const d = { wrong: diff(rows("wrong"), KEY), seeds: SEEDS.map(s => diff(rows("wrong", s), KEY).mean), right: diff(rows("right"), KEY),
    real: REAL.map(y => diff(rows(`real${y}`), KEY).mean), claims0: diff(rows("wrong"), KEY, 0).mean, claims2: diff(rows("wrong"), KEY, 2).mean, old: diff(rows("old"), KEY).mean };
  const v = verdict(d), yes = x => (x ? "yes" : "no");
  console.log(`\n(a) values wrong at least +${PLAN.gain}, over 2 SE, above 0 on each seed (${d.seeds.map(f).join(", ")}): ${yes(v.pass.a)}`);
  console.log(`(b) values right not below 0 by over 2 SE: ${yes(v.pass.b)}`);
  console.log(`(c) real seasons average ${f(v.real.mean)} +/- ${v.real.se.toFixed(2)}, at or above 0: ${yes(v.pass.c)}`);
  console.log(`(d) gain with no claims ${f(d.claims0)}, with two ${f(d.claims2)}, both above 0: ${yes(v.pass.d)}`);
  console.log(`Older rivals keep the gain's sign (${f(d.old)}): ${yes(v.pass.rivals)}`);
  console.log(`Fail rules met: ${Object.entries(v.fail).filter(([, x]) => x).map(([k]) => ({ small: "gain too small to matter", right: "clearly worse when our values are right", real: "clearly worse in real seasons" }[k])).join("; ") || "none"}`);
  console.log(`\nVERDICT: ${v.result}`);
  const other = (w, key) => show(stats(rows(w).map(r => r[KEY][key] - r.buy[key])));
  console.log("\nSensitivity, not part of the verdict:");
  [["noBreakouts", "The setting before amendment 1, no breakouts"], ["noPlayedLevel", "Everything except step 4, the points-when-playing curve"]]
    .forEach(([key, name]) => console.log(`  ${name}: values wrong ${other("wrong", key)}, values right ${other("right", key)}`));
  const late = stats([2019, 2021].map(y => d.real[REAL.indexOf(y)])).mean, rest = stats([2022, 2023, 2025].map(y => d.real[REAL.indexOf(y)])).mean;
  console.log(`Seasons with some July projections (2019, 2021): ${f(late)}. The others: ${f(rest)}.`);
  console.log("How far prices were from what players were worth (root mean squared dollars), ours / market:");
  [...REAL, 2026].forEach(y => { const e = priceErrors(y); console.log(`  ${y}: ${e.ours.toFixed(1)} / ${e.market.toFixed(1)} (${e.players} players)`); });
}

function options(args) { const o = {}; for (let i = 0; i < args.length; i += 2) o[args[i].replace(/^--/, "")] = args[i + 1]; return o; }
function time(o) {
  if (!ARMS[o.arm]) throw new Error("--arm must name one arm");
  const t = performance.now(), n = Number(o.drafts || 3);
  let judging = 0, filled = 0;
  for (let d = 0; d < n; d += 1) {
    const room = draftRoom(o.world, 1, d, o.arm), t0 = performance.now(); // seed 1: never a test draft
    const s = scoreRoom(room, draftSeasons(o.world, 1, d));
    judging += performance.now() - t0; filled += s.filled;
  }
  console.log(`${o.world} ${o.arm}: ${((performance.now() - t) / n / 1000).toFixed(2)} s a draft, ${(judging / n / 1000).toFixed(2)} s of it judging; ${filled} of ${n} filled`);
}
// The buy limit must repeat round 1 to the last digit on its own seeds.
function repeat(o) {
  const seed = Number(o.seed), from = Number(o.from || 0), n = Number(o.drafts || 50), tmp = path.join(PRIVATE, `repeat_${seed}_${from}.json`);
  execFileSync(process.execPath, [path.join(ROOT, "tools", "draft_sim_room.mjs"), "--bundle", BUNDLE, "--drafts", String(n), "--from", String(from),
    "--seed", String(seed), "--variants", "B x1.0", "--rows", tmp], { stdio: ["ignore", "ignore", "inherit"], maxBuffer: 1 << 28 });
  const now = JSON.parse(fs.readFileSync(tmp, "utf8"))["B x1.0"];
  fs.rmSync(tmp);
  const old = JSON.parse(fs.readFileSync(path.join(PRIVATE, "round1", `B_x1.0_${seed}_${Math.floor(from / 50) * 50}.json`), "utf8"))["B x1.0"].filter(r => r.draft >= from && r.draft < from + n);
  const strip = r => JSON.stringify({ ...r, sample: undefined }), same = now.filter((r, i) => strip(r) === strip(old[i])).length;
  console.log(`seed ${seed}, drafts ${from}-${from + n - 1}: ${same} of ${n} identical to round 1`);
  if (same !== n || old.length !== n) process.exitCode = 1;
}

// The page's own numbers against the simulator's, at every bid of real
// simulated drafts. The simulator's are read as it hands them to the auction;
// the page's come from the same sales entered on a board of the same league.
function parity(o) {
  const require = createRequire(import.meta.url), at = f => require(path.join(ROOT, "app", "draft", `draft-${f}.js`));
  const M = at("mock"), C = at("core"), P = at("plan"), real = M.auction, n = Number(o.drafts || 6), { model } = market(2026);
  let differ = 0;
  for (const world of ["real2026", "wrong"]) for (const arm of ["buy", KEY]) {
    let bids = 0, same = 0, worst = 0;
    for (let d = 0; d < n; d += 1) {
      const asked = []; // before each sale: the player, and our bid when we can make one
      M.auction = (state, key, bid, live) => { asked.push({ key, bid }); return real(state, key, bid, live); };
      let room;
      try { room = draftRoom(world, 1, d, arm); } finally { M.auction = real; } // seed 1: never a test draft
      const owner = new Map(room.rosters.flatMap((r, t) => r.map(k => [k, t])));
      const mine = world === "wrong" ? { ...model, prices: { ...model.prices, ...pick(truthWorld(market(2026).prices, 1, d)) } } : model;
      const s = C.normalizeState({ ...C.newState({ ...C.defaultLeague(), slots: LEAGUE.slots, scoring: model.league.scoring }), me: room.me });
      asked.forEach(({ key, bid }, i) => {
        if (bid !== null) {
          const page = arm === "buy" ? C.board(s, mine).rows[key].buyLimit : P.forBoard(s, mine, C.derive(s, mine), key);
          bids += 1; if (page === bid) same += 1; else worst = Math.max(worst, page === null ? Infinity : Math.abs(page - bid));
        }
        s.picks.push(C.makePick(key, owner.get(key), room.saleLog[i].price));
      });
    }
    differ += bids - same;
    console.log(`${SHAPE.name}, ${world === "wrong" ? "values wrong" : "2026 prices"}, ${ARMS[arm].name}: ${same} of ${bids} bids equal the page's${same < bids ? `, largest gap $${worst}` : ""}`);
  }
  if (differ) process.exitCode = 1;
}
const pick = ({ ours, market: m, platform }) => ({ ours, market: m, platform });

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(SELF)) {
  const [cmd, ...rest] = process.argv.slice(2);
  const run = { start, status, summary, chunk: () => chunk(rest[0]), time: () => time(options(rest)), repeat: () => repeat(options(rest)), parity: () => parity(options(rest)) }[cmd];
  if (!run) { console.error("commands: start, status, summary, time, repeat, parity"); process.exit(2); }
  await run();
}
