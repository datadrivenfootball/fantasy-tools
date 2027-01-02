// The Game plan test (JEG-2399): does following the plan beat sticking with the
// first one, and does buying from it cost anything against Bid to? The rules,
// marks and seeds are frozen in
// docs/draft-tool/learnings/2027-01-01-jeg-2303-game-plan-test-plan.md
//   node tools/draft_gameplan_run.mjs start     run or resume everything, then print the result
//   node tools/draft_gameplan_run.mjs status    chunks done; never shows a score
//   node tools/draft_gameplan_run.mjs summary   the result; refuses until every chunk is in
//   node tools/draft_gameplan_run.mjs check     the harness on private prices, seed 1, no scores
//   node tools/draft_gameplan_run.mjs time --world wrong --arm follow --drafts 3    speed of ONE arm, seed 1
// Ctrl-C stops it and start resumes. A chunk that fails stops the run and saves why. Each process runs 25 drafts at nice 19, and
// one starts only when the 1-minute load is under 30. GAMEPLAN_PROCESSES sets
// how many at once (default 2). Output: data/private/jeg2399/runs (git-ignored).
// Needs the JEG-2288 bundle in data/private/jeg2288/ and the fantasy-career-arc repo.
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import { simulate, truthWorld, uniform } from "./draft_sim.mjs";
import { claimOrder, inputProblems, LEAGUE, madeUpSeason, market, REAL, realSeason, ROOT, sha256, SLOTS, worldPoints } from "./draft_season_data.mjs";
import { playSeason, prepareSeason } from "./draft_season_judge.mjs";
import { draftSeasons, isIgnored, stats } from "./draft_season_run.mjs";
import { ARMS, BLOCKS, draftArm, SAME } from "./draft_gameplan_room.mjs";

const C = createRequire(import.meta.url)(path.join(ROOT, "app", "draft", "draft-core.js"));
export const SEEDS = [230301, 230302];
export const PLAN = { gain: 0.5, harm: -1, seasons: 10, chunk: 25, perSeed: 300, maxPerSeed: 600, perReal: 150, spreadAfter: 50, spreadCap: 7.5, maxLoad: 30 };
const PROCESSES = Number(process.env.GAMEPLAN_PROCESSES || 2);
// GAMEPLAN_DRY=<spread> tests start, resume and the tables: made-up scores, no
// drafts, its own folder, no private inputs, no waiting on load.
const DRY = Number(process.env.GAMEPLAN_DRY || 0);
const RUNS = path.join(ROOT, "data", "private", "jeg2399", DRY ? "dry" : "runs"), SELF = new URL(import.meta.url).pathname;
const DATA = ["weekly_projections_sleeper.csv.gz", "weekly_actuals_nflverse_2015_2025.csv.gz", "weekly_actuals_2024_2026.csv", "espn_weekly_projections_2026.csv",
  "sleeper_projection_idmap.csv", "nfl_schedule_2015_2025.json"].map(f => `data/inputs/${f}`);
const TOOLS = ["gameplan_run", "gameplan_room", "sim", "planner", "season_run", "season_data", "season_judge", "backtest", "outcome"].map(f => `tools/draft_${f}.mjs`);
const CODE = [...TOOLS, "app/draft/draft-gameplan.js", "app/draft/draft-plan.js", "config/lineup_parameters.json", ...DATA];
const NAMED = ["app/draft/draft-plan.js", "app/draft/draft-gameplan.js"]; // what the plan is made with
const NOT_REAL = "DRY RUN: made-up scores, not a result.";
const git = (...args) => execFileSync("git", ["-C", ROOT, ...args], { encoding: "utf8" }).trim();
// Every file the run reads in this repo: the lists above and all node has loaded.
function codeHash() {
  const loaded = Object.keys(process.getBuiltinModule("node:module")._cache || {}).filter(f => f.startsWith(ROOT)).map(f => path.relative(ROOT, f));
  return sha256([...new Set([...CODE, ...loaded])].sort().map(f => f + sha256(fs.readFileSync(path.join(ROOT, f)))).join("\n"));
}
const versions = () => NAMED.map(f => `${f} ${git("log", "-1", "--format=%h", "--", f)} (sha256 ${sha256(fs.readFileSync(path.join(ROOT, f))).slice(0, 12)})`);

// ------------------------------------------------------------------ one draft
// One waiver claim a week. The same seasons for every arm, drawn from the seed
// and draft alone: draftSeasons() without its two sensitivity settings.
export function seasonsFor(world, seed, d) {
  if (world.startsWith("real")) return draftSeasons(world, seed, d);
  const m = market(2026), w = world === "right" ? { ours: m.prices.ours, truth: m.prices.ours } : truthWorld(m.prices, seed, d);
  const points = worldPoints(m, w.ours, w.truth);
  return Array.from({ length: PLAN.seasons }, (_, s) => {
    const season = prepareSeason(madeUpSeason(m, points, {}, seed, d, s));
    return { season, order: claimOrder(season.weeks, LEAGUE.teams, seed, d, s) };
  });
}
function oneDraft(world, seed, d, arm, replan) {
  const m = market(world.startsWith("real") ? Number(world.slice(4)) : 2026);
  const league = { ...C.defaultLeague(), slots: SLOTS, scoring: m.model.league.scoring };
  return draftArm(arm, { model: m.model, league, replan, prices: m.prices, simLeague: LEAGUE, draft: d, seed, truth: world === "wrong" });
}
function score({ room, agent }, seasons) {
  const points = seasons.reduce((t, { season, order }) => t + playSeason(season, room.rosters, order, { claims: 1 }).perWeek[room.me], 0) / seasons.length;
  return { points, filled: Number(room.filled), unspent: room.unspent, ...agent.report() };
}
function runChunk({ world, seed, from }) {
  return Array.from({ length: PLAN.chunk }, (_, i) => {
    const seasons = seasonsFor(world, seed, from + i);
    return { draft: from + i, ...Object.fromEntries(Object.keys(ARMS).map(a => [a, score(oneDraft(world, seed, from + i, a), seasons)])) };
  });
}

// ------------------------------------------------------------------ the rules
// The plan gives no seed for the real seasons and 2026; as in JEG-2288, the first.
export function chunkList(perSeed = PLAN.perSeed) {
  const out = [], add = (world, seed, n) => { for (let from = 0; from < n; from += PLAN.chunk) out.push({ id: `${world}_${seed}_${from}`, world, seed, from }); };
  SEEDS.forEach(s => add("wrong", s, perSeed));
  SEEDS.forEach(s => add("right", s, PLAN.perSeed));
  [...REAL, 2026].forEach(y => add(`real${y}`, SEEDS[0], PLAN.perReal));
  return out.sort((a, b) => early(b) - early(a)); // the spread check's drafts first
}
const early = c => Number(c.world === "wrong" && c.from < PLAN.spreadAfter);
// Values-wrong drafts a seed after the spread check: unchanged up to 7.5, then
// enough to hold the standard error where 7.5 puts it, at most 600.
export function sizeFor(sd) {
  if (!(sd > PLAN.spreadCap)) return PLAN.perSeed;
  return Math.min(PLAN.maxPerSeed, Math.ceil(PLAN.perSeed * (sd / PLAN.spreadCap) ** 2 / PLAN.chunk) * PLAN.chunk);
}
// follow: Follow minus Stick {wrong, right: {mean, se}, seeds: [mean], real:
// [season mean]}. harm: Follow minus Bid to, values wrong {mean, se}.
export function verdict({ follow: f, harm: h }) {
  const real = stats(f.real).mean;
  const pass = { wrong: f.wrong.mean >= PLAN.gain && f.wrong.mean > 2 * f.wrong.se && f.seeds.every(x => x > 0), right: f.right.mean >= -2 * f.right.se, real: real >= 0 };
  const fail = { wrong: f.wrong.mean + 2 * f.wrong.se < PLAN.gain, right: f.right.mean < -2 * f.right.se };
  const word = (yes, no) => (no ? "FAIL" : yes ? "PASS" : "UNCLEAR");
  const follow = word(Object.values(pass).every(Boolean), fail.wrong || fail.right);
  const harm = word(h.mean - 2 * h.se > PLAN.harm, h.mean + 2 * h.se < PLAN.harm);
  const screen = follow !== "PASS" ? "the shift table stays as facts; the headline stops telling him to lean or ease off"
    : harm === "PASS" ? "the headline and the lists can say what to do: lean into, ease off"
      : "same facts, and the screen says Bid to is the limit for players outside the plan too";
  return { follow, harm, pass, fail, real, screen };
}

// ------------------------------------------------------------------- commands
const fileOf = id => path.join(RUNS, `${id}.json`), sizeFile = path.join(RUNS, "size.json"), FAILED = ".failed.txt";
// Saved rows hold numbers only, so nothing about a player leaves the run. Finite
// ones only: NaN is saved as null and would read back as 0 points.
export const finiteOnly = x => (typeof x === "number" ? Number.isFinite(x) : !!x && typeof x === "object" && Object.values(x).every(finiteOnly));
const have = c => fs.existsSync(fileOf(c.id)), load = c => JSON.parse(fs.readFileSync(fileOf(c.id), "utf8"));
const chunksNow = () => chunkList(fs.existsSync(sizeFile) ? JSON.parse(fs.readFileSync(sizeFile, "utf8")).perSeed : PLAN.perSeed);
const save = (file, data) => { fs.writeFileSync(`${file}.tmp`, JSON.stringify(data)); fs.renameSync(`${file}.tmp`, file); };
const dryRows = c => Array.from({ length: PLAN.chunk }, (_, i) => ({ draft: c.from + i, ...Object.fromEntries(Object.keys(ARMS).map((a, j) => [a, {
  points: 95 - 3 * j + (j ? DRY * Math.sqrt(12) * (uniform(c.id, i, a) - 0.5) : 0), filled: 1, unspent: 1, rule1: 8, rule2: 2, rule3: 2, unbid: 1, fell: 3, misfits: 0, unbidGot: 2, unbidPlanned: 1.5, unbidPlannedN: 1, targetSales: 20, targetOver: 10, plans: 155,
  landed: 6, landedOf: 13, miss: 4, bias: -1, planValue: 240, rosterValue: 230, blocks: Array.from({ length: BLOCKS }, (_, b) => ({ n: b < 5 ? 30 : 6, off: 90, over: -30 })) }])) }));
function chunk(id) {
  const c = chunkList(PLAN.maxPerSeed).find(x => x.id === id);
  if (!c) throw new Error(`no chunk ${id}`);
  const rows = DRY ? dryRows(c) : runChunk(c);
  if (!finiteOnly(rows)) throw new Error("a row holds something other than finite numbers; refusing to write");
  save(fileOf(id), { id, code: codeHash(), rows });
}
// The spread of Follow minus Stick. Its mean is never printed or saved.
function spreadCheck() {
  const first = chunkList().filter(early);
  if (fs.existsSync(sizeFile) || !first.every(have)) return;
  const { sd } = stats(first.flatMap(c => load(c).rows.map(r => r.follow.points - r.stick.points)));
  save(sizeFile, { spread: sd, perSeed: sizeFor(sd), code: codeHash() });
  console.log(`Spread after ${first.length * PLAN.chunk} drafts: ${sd.toFixed(1)} points a week. Values-wrong drafts per seed: ${sizeFor(sd)}.`);
}
// Saved chunks and the saved size must come from the code that is here now.
function refuseOldFiles() {
  const code = codeHash(), old = fs.readdirSync(RUNS).filter(f => f.endsWith(".json") && JSON.parse(fs.readFileSync(path.join(RUNS, f), "utf8")).code !== code);
  if (old.length) throw new Error(`${old.length} saved files came from different code (${old.slice(0, 3).join(", ")}): empty ${RUNS} and start again`);
}
function status() {
  const all = chunksNow(), done = all.filter(have);
  console.log(`${done.length} of ${all.length} chunks done. 1-minute load ${os.loadavg()[0].toFixed(0)}.`);
  return done.length === all.length && fs.existsSync(sizeFile);
}
async function start() {
  if (!Number.isInteger(PROCESSES) || PROCESSES < 1) throw new Error("GAMEPLAN_PROCESSES must be a whole number, 1 or more");
  const bad = DRY ? [] : inputProblems();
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
  refuseOldFiles();
  // A failed chunk is never run again by itself: read why, then delete its file.
  const old = fs.readdirSync(RUNS).filter(f => f.endsWith(FAILED));
  if (old.length) throw new Error(`${old.length} failed last time (${old.slice(0, 3).join(", ")}): read them in ${RUNS}, then delete them to resume`);
  fs.writeFileSync(lock, String(process.pid));
  const running = new Map();
  let failures = 0;
  const stop = () => { running.forEach(p => p.kill()); fs.rmSync(lock, { force: true }); };
  ["SIGINT", "SIGTERM", "SIGHUP"].forEach(s => process.on(s, () => { stop(); process.exit(130); }));
  if (DRY) console.log(NOT_REAL);
  console.log(`Code ${git("rev-parse", "--short", "HEAD")}.\n${versions().join("\n")}`);
  status();
  try {
    for (;;) {
      spreadCheck();
      // Until the size is set, only the drafts the spread check needs.
      const left = failures ? [] : chunksNow().filter(c => !have(c) && !running.has(c.id) && (fs.existsSync(sizeFile) || early(c)));
      if (!left.length && !running.size) break;
      if (left.length && running.size < PROCESSES && (DRY || os.loadavg()[0] < PLAN.maxLoad)) {
        const { id } = left[0], p = spawn("nice", ["-n", "19", process.execPath, SELF, "chunk", id], { stdio: ["ignore", "ignore", "pipe"] });
        let err = "";
        p.stderr.on("data", x => { err += x; });
        p.on("close", (code, signal) => {
          running.delete(id);
          if (code === 0) return void status();
          failures++;
          fs.writeFileSync(path.join(RUNS, id + FAILED), `exit ${code}, signal ${signal}, ${new Date().toISOString()}\n${err}`);
          console.error(`${id} failed, so no more start: ${err.slice(-400)}`);
        });
        running.set(id, p);
      }
      await new Promise(r => setTimeout(r, DRY ? 20 : 15000)); // lets the load average see the last start
    }
  } finally { stop(); }
  if (failures) { process.exitCode = 1; console.log(`Stopped: ${failures} failed. Why is in ${RUNS}/*${FAILED}`); return; }
  summary();
}

const f2 = x => `${x >= 0 ? "+" : ""}${x.toFixed(2)}`, mean = xs => stats(xs).mean, total = xs => xs.reduce((t, x) => t + x, 0);
function summary() {
  if (!status()) { console.log("Not finished: no result yet."); process.exitCode = 1; return; }
  refuseOldFiles();
  if (DRY) console.log(NOT_REAL);
  const all = chunksNow().map(c => ({ ...c, ...load(c) }));
  const rows = (w, seed) => all.filter(c => c.world === w && (!seed || c.seed === seed)).flatMap(c => c.rows);
  const diff = (r, a, b) => stats(r.map(x => x[a].points - x[b].points));
  const { spread, perSeed } = JSON.parse(fs.readFileSync(sizeFile, "utf8"));
  console.log(`\n${versions().join("\n")}\nSpread check: ${spread.toFixed(1)} points, so ${perSeed} values-wrong drafts a seed.`);
  const worlds = [["wrong", "Our values wrong"], ["right", "Our values right"], ...[...REAL, 2026].map(y => [`real${y}`, `${y}${y === 2026 ? " (reported only)" : ""}`])];
  const show = s => `${f2(s.mean)} +/- ${s.se.toFixed(2)} (spread ${s.sd.toFixed(1)})`;
  console.log("\nPoints a week, difference +/- SE\n| World | Drafts | Follow - Stick | Follow - Bid to | Stick - Bid to | Follow | Stick | Bid to |\n| --- | --- | --- | --- | --- | --- | --- | --- |");
  worlds.forEach(([w, name]) => { const r = rows(w);
    console.log(`| ${name} | ${r.length} | ${show(diff(r, "follow", "stick"))} | ${show(diff(r, "follow", "bidto"))} | ${show(diff(r, "stick", "bidto"))} | ${Object.keys(ARMS).map(a => mean(r.map(x => x[a].points)).toFixed(1)).join(" | ")} |`); });
  console.log("The +/- on a real season covers repeat drafts of that one season only, not how seasons differ, so it looks surer than it is. No pass mark uses it.");
  const d = { follow: { wrong: diff(rows("wrong"), "follow", "stick"), right: diff(rows("right"), "follow", "stick"), seeds: SEEDS.map(s => diff(rows("wrong", s), "follow", "stick").mean),
    real: REAL.map(y => diff(rows(`real${y}`), "follow", "stick").mean) }, harm: diff(rows("wrong"), "follow", "bidto") };
  const v = verdict(d), yes = x => (x ? "yes" : "no");
  console.log(`\nFollowing beats sticking: ${v.follow}`);
  console.log(`  values wrong at least +${PLAN.gain}, over 2 SE, above 0 on each seed (${d.follow.seeds.map(f2).join(", ")}): ${yes(v.pass.wrong)}; the gain plus 2 SE is under +${PLAN.gain}: ${yes(v.fail.wrong)}`);
  console.log(`  values right not below 0 by over 2 SE: ${yes(v.pass.right)}`);
  console.log(`  five real seasons average ${f2(v.real)}, at or above 0: ${yes(v.pass.real)}`);
  console.log(`Buying from the plan does no harm: ${v.harm} (${f2(d.harm.mean)} +/- ${d.harm.se.toFixed(2)}, minus 2 SE must be above ${PLAN.harm}.0)`);
  console.log(`On the screen: ${v.screen}.`);
  const avg = (r, a, k) => mean(r.map(x => x[a][k])).toFixed(2), share = (r, a, n, of) => `${Math.round(100 * total(r.map(x => x[a][n])) / Math.max(1, total(r.map(x => x[a][of]))))}%`;
  console.log("\nA draft's averages. Rule 1, 2, 3 and unbid: how each player was bought. Fell: spots whose target and backups were all gone.\n"
    + "| World | Arm | Rule 1 | Rule 2 | Rule 3 | Unbid | Fell | Misfits | Targets sold over Should sell | Money left | Landed | Roster value - plan | Not filled |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |");
  worlds.forEach(([w, name]) => Object.entries(ARMS).forEach(([a, arm]) => { const r = rows(w), plan = a !== "bidto", p = k => (plan ? avg(r, a, k) : "-");
    console.log(`| ${name} | ${arm} | ${p("rule1")} | ${p("rule2")} | ${p("rule3")} | ${avg(r, a, "unbid")} | ${a === "stick" ? p("fell") : "-"} | ${a === "stick" ? p("misfits") : "-"} | ${plan ? share(r, a, "targetOver", "targetSales") : "-"} | $${avg(r, a, "unspent")} | ${avg(r, a, "landed")} of ${avg(r, a, "landedOf")} | ${f2(mean(r.map(x => x[a].rosterValue - x[a].planValue)))} | ${r.filter(x => !x[a].filled).length} |`); }));
  const each = (r, n, of) => { const k = total(r.map(x => x.stick[of])); return k ? `$${(total(r.map(x => x.stick[n])) / k).toFixed(2)}` : "-"; };
  console.log("\nStick's players got without a bid, in our dollars a player. Not a pass mark.\n| World | Got | Planned at the spots they closed |\n| --- | --- | --- |");
  worlds.forEach(([w, name]) => console.log(`| ${name} | ${each(rows(w), "unbidGot", "unbid")} | ${each(rows(w), "unbidPlanned", "unbidPlannedN")} |`));
  console.log(`\nAverage miss on the first plan's expected price, by 30-sale block (bias above 0: the room paid more)\n| World | Arm | Whole draft | ${Array.from({ length: BLOCKS }, (_, b) => `${b * 30 + 1}-${b * 30 + 30}`).join(" | ")} |\n| --- | --- | ---${" | ---".repeat(BLOCKS)} |`);
  worlds.forEach(([w, name]) => Object.entries(ARMS).forEach(([a, arm]) => { const r = rows(w);
    const at = b => { const n = total(r.map(x => x[a].blocks[b].n)); return n ? `$${(total(r.map(x => x[a].blocks[b].off)) / n).toFixed(2)} (${f2(total(r.map(x => x[a].blocks[b].over)) / n)})` : "-"; };
    console.log(`| ${name} | ${arm} | $${avg(r, a, "miss")} (${f2(mean(r.map(x => x[a].bias)))}) | ${Array.from({ length: BLOCKS }, (_, b) => at(b)).join(" | ")} |`); }));
  if (DRY) console.log(`\n${NOT_REAL}`);
}

const options = args => { const o = {}; for (let i = 0; i < args.length; i += 2) o[args[i].replace(/^--/, "")] = args[i + 1]; return o; };
function time(o) {
  if (!ARMS[o.arm]) throw new Error("--arm must name one arm");
  const n = Number(o.drafts || 3), t = performance.now(), cpu = process.cpuUsage();
  market(2026); seasonsFor(o.world, 1, 0); // loading the files is paid once a chunk
  const loaded = performance.now() - t, c0 = process.cpuUsage(cpu), times = { draft: 0, judge: 0 };
  let filled = 0;
  for (let d = 0; d < n; d += 1) { // seed 1: never a test draft
    const t0 = performance.now(), one = oneDraft(o.world, 1, d, o.arm), t1 = performance.now();
    filled += score(one, seasonsFor(o.world, 1, d)).filled;
    times.draft += t1 - t0; times.judge += performance.now() - t1;
  }
  const c1 = process.cpuUsage(cpu), sec = x => (x / n / 1000).toFixed(2);
  console.log(`${o.world} ${o.arm}: ${sec(times.draft)} s to draft, ${sec(times.judge)} s to judge, a draft; CPU ${((c1.user + c1.system - c0.user - c0.system) / n / 1e6).toFixed(2)} s; loading ${(loaded / 1000).toFixed(1)} s. ${filled} of ${n} filled. Load ${os.loadavg()[0].toFixed(0)}.`);
}
// The harness on the real prices, seed 1. Prints no score and compares no arms:
// Bid to must be JEG-2288's own buy limit, and Follow with the same plan must be Stick.
function check() {
  const bad = inputProblems();
  if (bad.length) throw new Error(`private inputs: ${bad.join("; ")}`);
  for (const world of ["wrong", "right", "real2019", "real2025"]) {
    const m = market(world.startsWith("real") ? Number(world.slice(4)) : 2026);
    for (let d = 0; d < 3; d += 1) {
      const old = simulate({ prices: m.prices, league: LEAGUE, policy: { rule: "B", factor: "personal" }, draft: d, seed: 1, truth: world === "wrong" });
      assert.deepEqual(oneDraft(world, 1, d, "bidto").room.rosters, old.rosters, `${world} ${d}: Bid to is not JEG-2288's buy limit`);
      const stick = oneDraft(world, 1, d, "stick").room, same = oneDraft(world, 1, d, "follow", SAME).room;
      assert.deepEqual(same.rosters, stick.rosters, `${world} ${d}: the same plan drafted another roster`);
    }
    if (!world.startsWith("real")) seasonsFor(world, 1, 0).forEach((s, i) => { const t = draftSeasons(world, 1, 0)[i]; assert.deepEqual([s.season.act, s.season.proj, s.order], [t.season.act, t.season.proj, t.order]); });
  }
  console.log(`All checks pass.\n${versions().join("\n")}`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(SELF)) {
  const [cmd, ...rest] = process.argv.slice(2);
  const run = { start, status, summary, check, chunk: () => chunk(rest[0]), time: () => time(options(rest)) }[cmd];
  if (!run) { console.error("commands: start, status, summary, check, time"); process.exit(2); }
  await run();
}
