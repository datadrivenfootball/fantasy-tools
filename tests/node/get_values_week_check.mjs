// JEG-1179: the week get-values prices. Runs the deployed handler (supabase/functions/get-values/index.ts)
// in node with a stub Deno and a fetch that serves the built dist/, as get_values_handler_check.mjs does,
// on the day's own data (1, 2, 6) and on a dist whose seven sources all serve one week (tests/_current_sources.py,
// JEG-2272), where week transitions are made by moving sources back in the served history index. Values are
// compared with the parity runner given the same files; tests/test_endpoint_parity.py ties the runner to the page.
// Usage: node --experimental-strip-types tests/node/get_values_week_check.mjs <dist dir> <current-sources dist dir>
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

const BUNDLE = "/assets/comparison-sources-data.json";
const read = (root, path) => JSON.parse(readFileSync(join(root, path), "utf8"));
const dist = resolve(process.argv[2]);
const built = resolve(process.argv[3]);
const realIndex = read(dist, "assets/history/index.json");
const builtIndex = read(built, "assets/history/index.json");
const N = builtIndex.served.espn.week;
const work = mkdtempSync(join(tmpdir(), "gv-week-"));
const SOURCES = ["espn", "cbsros", "razzball", "fantasycalc", "usatoday", "fantasypros", "cbs"];
for (const k of SOURCES) assert.equal(builtIndex.served[k].week, N, `${k} serves week ${N} in the built data`);

// One handler instance per scenario (the bundle and its history are cached per instance).
let scenario = 0;
async function handlerFor({ root = dist, index = read(root, "assets/history/index.json"), today = undefined, drop = [], overrides = {} } = {}) {
  let handler = null;
  const env = { DDF_TODAY: today };
  globalThis.Deno = { env: { get: (k) => env[k] }, serve: (h) => { handler = h; } };
  globalThis.fetch = async (url) => {
    const path = new URL(String(url)).pathname.replace(/^\/fantasy-tools/, "");
    if (path === "/assets/history/index.json") {
      return index ? new Response(JSON.stringify(index), { status: 200 }) : new Response("gone", { status: 404 });
    }
    if (drop.some((d) => path.endsWith(d))) return new Response("not found", { status: 404 });
    if (overrides[path]) return new Response(JSON.stringify(overrides[path]), { status: 200 });
    const file = join(root, path === "/" || path === "" ? "index.html" : path);
    let body;
    try { body = readFileSync(file); } catch { return new Response("not found", { status: 404 }); }
    return new Response(body, { status: 200 });
  };
  scenario += 1;
  await import(`../../supabase/functions/get-values/index.ts?scenario=${scenario}`);
  assert.equal(typeof handler, "function", "index.ts registered a Deno.serve handler");
  let ip = 0;
  return (body) => handler(new Request("https://fn.test/functions/v1/get-values", {
    method: "POST", headers: { "content-type": "application/json", "x-forwarded-for": `10.0.${scenario}.${++ip}` },
    body: JSON.stringify(body) }));
}

function runner(extra, { root = dist, index, detail, today } = {}) {
  const args = ["--experimental-strip-types", "--no-warnings", "tests/_edge_pipeline_runner.cjs",
    "--dist", root, "--with-week", "1", ...extra];
  for (const [flag, doc] of [["--history-index", index], ["--comparison", detail]]) {
    if (!doc) continue;
    const path = join(work, `${flag}-${scenario}.json`);
    writeFileSync(path, JSON.stringify(doc));
    args.push(flag, path);
  }
  const env = { ...process.env };
  if (today) env.TRADE_VALUE_TODAY = today; else delete env.TRADE_VALUE_TODAY;
  return JSON.parse(execFileSync("node", args, { maxBuffer: 1 << 28, env }));
}

// The site's rule, restated from the week each source serves in the scenario, never from an answer under test: the
// newest week N only when more than half the sources DDF Value counts serve it. A held source is not counted; a
// source on ANY earlier week is counted and is not on N (JEG-2272: this once knew only the sources it had moved
// itself, so two charts already a week behind in the data were read as on N).
function ruleDefault({ weeks, held }) {
  const counted = SOURCES.filter((k) => !held.includes(k));
  return 2 * counted.filter((k) => weeks[k] === N).length > counted.length ? N : N - 1;
}
// The counted sources that have not published `week`.
const missingAt = ({ weeks, held }, week) => SOURCES.filter((k) => !held.includes(k) && weeks[k] < week).sort();

function sameValues(body, expected, label) {
  assert.ok(body.players.length > 50, `${label}: priced players`);
  const bad = body.players.filter((p) => Math.abs(p.value - (expected[p.player_key] ?? 0)) > 0.06);
  assert.equal(bad.length, 0, `${label}: ${bad.length} values differ from the runner: ${JSON.stringify(bad.slice(0, 3))}`);
}

// A week transition on the built data: `behind` sources serve week N-1, `late` ones week N-3 (older than every week
// view), `held` ones carry a red review hold; the rest serve N.
function transition({ behind = [], late = [], held = [] }) {
  const index = structuredClone(builtIndex);
  const detail = read(built, BUNDLE);
  for (const k of behind) index.served[k].week = N - 1;
  for (const k of late) index.served[k].week = N - 3;
  for (const k of held) detail.sources[k].validationHold = { reason: "test hold", root: k, hold_level: "red" };
  return { root: built, index, detail, overrides: { [BUNDLE]: detail }, held, lagging: behind,
    weeks: Object.fromEntries(SOURCES.map((k) => [k, index.served[k].week])) };
}

// 1. The day's own data: the default week, its sources, no missing source, the runner's values.
let ask = await handlerFor();
let res = await ask({ scoring: "ppr", teams: 12 });
assert.equal(res.status, 200);
let body = await res.json();
let expected = runner(["--scoring", "ppr", "--teams", "12"]);
assert.equal(body.week, expected.week.week);
assert.equal(body.default_week, body.week, "no week asked: the default week");
assert.ok(Number.isInteger(body.week) && body.weeks.includes(body.week));
assert.deepEqual(body.missing_sources, expected.week.missing_sources);
sameValues(body, expected.values, "default week");
// The default week asked for by number is the same answer.
res = await ask({ scoring: "ppr", teams: 12, week: body.week });
const byNumber = await res.json();
assert.equal(byNumber.week, body.week);
assert.deepEqual(byNumber.players.slice(0, 20), body.players.slice(0, 20));

// 2. A week with no published sources is a clear error that names the weeks there are, not an empty list.
res = await ask({ scoring: "ppr", teams: 12, week: Math.max(...body.weeks) + 1 });
assert.equal(res.status, 400);
let err = await res.json();
assert.equal(err.code, "week_unavailable");
assert.match(err.error, /has no published sources/);
assert.deepEqual(err.weeks, body.weeks);
assert.equal(err.default_week, body.default_week);
res = await ask({ scoring: "ppr", teams: 12, week: "eight" });
assert.equal(res.status, 400);
assert.match((await res.json()).error, /invalid week/);

// 3. JEG-1157: on the Tuesday flip, before any chart has published the new week, the calendar says
// week N+1 while every chart serves week N. The site's default stays on week N, so values are priced.
const calendarAhead = (() => {
  const d = new Date(Date.UTC(2026, 8, 8) + ((N + 1) - 1) * 7 * 86400000);
  return d.toISOString().slice(0, 10); // the Tuesday the week after the newest served week starts
})();
ask = await handlerFor({ root: built, today: calendarAhead });
res = await ask({ scoring: "half_ppr", teams: 10 });
body = await res.json();
assert.equal(res.status, 200);
assert.equal(body.week, N, "the gap prices the newest served week");
sameValues(body, runner(["--scoring", "half_ppr", "--teams", "10"], { root: built, today: calendarAhead }).values, "gap");

// 4. A transition with fewer than half the sources lagging (N+1 = newest, default newest): the lagging
// sources are missing from the newest week, never carried forward; the week before prices all of them.
{
  const t = transition({ behind: ["razzball", "usatoday", "cbs"] });
  ask = await handlerFor(t);
  res = await ask({ scoring: "ppr", teams: 12 });
  body = await res.json();
  assert.equal(res.status, 200);
  expected = runner(["--scoring", "ppr", "--teams", "12"], t);
  assert.deepEqual(body.weeks, [N, N - 1]);
  assert.equal(body.week, expected.week.default_week);
  assert.equal(body.default_week, expected.week.default_week);
  assert.deepEqual(body.missing_sources, expected.week.missing_sources);
  assert.equal(body.week, ruleDefault(t));
  assert.equal(body.week, N, "four of seven serve the newest week: open on it");
  assert.deepEqual(body.missing_sources, missingAt(t, N));
  res = await ask({ scoring: "ppr", teams: 12, week: N });
  const newest = await res.json();
  assert.equal(newest.week, N);
  for (const k of t.lagging) {
    assert.ok(newest.missing_sources.includes(k), `${k} lags: missing from week ${N}`);
    assert.ok(!newest.sources_included.includes(k), `${k} lags: not carried forward into week ${N}`);
  }
  sameValues(body, expected.values, "transition, default week");

  res = await ask({ scoring: "ppr", teams: 12, week: N - 1 });
  const prev = await res.json();
  assert.equal(res.status, 200);
  const prevExpected = runner(["--scoring", "ppr", "--teams", "12", "--week", String(N - 1)], t);
  assert.equal(prev.week, N - 1);
  assert.equal(prev.default_week, body.default_week);
  assert.deepEqual(prev.missing_sources, prevExpected.week.missing_sources);
  for (const k of t.lagging) assert.ok(prev.sources_included.includes(k), `${k} priced on week ${N - 1}`);
  sameValues(prev, prevExpected.values, "transition, week N");
  assert.ok(prev.players.some((p) => Math.abs(p.value - (newest.players.find((q) => q.player_key === p.player_key)?.value ?? 0)) > 0.1),
    "the two weeks price differently");

  res = await ask({ scoring: "ppr", teams: 12, week: N - 2 });
  assert.equal(res.status, 400);
  err = await res.json();
  assert.equal(err.code, "week_unavailable");
  assert.deepEqual(err.weeks, [N, N - 1]);
  assert.match(err.error, new RegExp(`Weeks available: ${N}, ${N - 1} \\(default ${body.default_week}\\)`));
}

// 5. More than half lagging: the default stays on week N; week N+1 can be asked for and names what it lacks.
// Without the saved week N the sources that moved on have no copy of it and are named missing.
{
  const t = transition({ behind: ["espn", "razzball", "usatoday", "cbs"] });
  ask = await handlerFor(t);
  res = await ask({ scoring: "standard", teams: 14, superflex: 1 });
  body = await res.json();
  expected = runner(["--scoring", "standard", "--teams", "14", "--superflex", "1"], t);
  assert.equal(body.week, ruleDefault(t));
  assert.equal(body.week, N - 1, "most sources lag: stay on the week before");
  assert.equal(body.default_week, N - 1);
  assert.deepEqual(body.missing_sources, expected.week.missing_sources);
  sameValues(body, expected.values, "transition, majority lagging");

  res = await ask({ scoring: "standard", teams: 14, superflex: 1, week: N });
  const ahead = await res.json();
  assert.equal(ahead.week, N);
  assert.deepEqual([...ahead.missing_sources].sort(), [...t.lagging].sort());

  const missingDoc = builtIndex.weeks[String(N - 1)].file;
  ask = await handlerFor({ ...t, drop: [missingDoc] });
  res = await ask({ scoring: "standard", teams: 14, superflex: 1 });
  body = await res.json();
  assert.equal(body.week, N - 1);
  const movedOn = expected.week.sources.filter((k) => !t.lagging.includes(k));
  assert.ok(movedOn.length > 0);
  for (const k of movedOn) assert.ok(body.missing_sources.includes(k), `${k} has no saved week ${N - 1}: missing`);
  for (const k of movedOn) assert.ok(!body.sources_included.includes(k), `${k} is not priced on another week's data`);
}

// 5b. The states that tell the rule from its near misses. `opens` is written out, so a mistake in ruleDefault shows too.
for (const { name, opens, ...state } of [
  { name: "exactly half (three of six; a held source on N is not counted)", opens: N - 1,
    held: ["fantasycalc"], behind: ["razzball", "usatoday", "cbs"] },
  { name: "charts weeks late count as not on N (three of seven)", opens: N - 1,
    late: ["usatoday", "fantasypros"], behind: ["cbsros", "cbs"] },
  { name: "held sources behind are not counted (three of five)", opens: N,
    held: ["usatoday", "fantasypros"], behind: ["cbsros", "cbs", "usatoday", "fantasypros"] },
]) {
  const t = transition(state);
  assert.equal(ruleDefault(t), opens, name);
  ask = await handlerFor(t);
  res = await ask({ scoring: "ppr", teams: 12 });
  body = await res.json();
  assert.equal(res.status, 200, name);
  assert.equal(body.week, opens, name);
  assert.equal(body.default_week, opens, name);
  assert.deepEqual(body.missing_sources, missingAt(t, opens), name);
  for (const k of body.missing_sources) assert.ok(!body.sources_included.includes(k), `${name}: ${k} is not priced`);
  sameValues(body, runner(["--scoring", "ppr", "--teams", "12"], t).values, name);
}

// 6. A history index from another build (or none) falls back to the calendar's week, as the page does.
ask = await handlerFor({ index: { ...realIndex, fixture_built_at: "1999-01-01T00:00:00+00:00" } });
res = await ask({ scoring: "ppr", teams: 12 });
body = await res.json();
assert.equal(res.status, 200);
assert.equal(body.weeks.length, 1);

// 7. A divergence exclusion is read where the page reads it (the bundle's top level, written by
// sync_dashboard_artifacts.py): the excluded source leaves DDF Value and the week's source count.
{
  const detail = read(built, BUNDLE);
  const base = await (await (await handlerFor({ root: built }))({ scoring: "ppr", teams: 12 })).json();
  const chart = "usatoday";
  assert.ok(base.sources_included.includes(chart), `${chart} feeds DDF Value`);
  ask = await handlerFor({ root: built, overrides: { [BUNDLE]: { ...detail, divergence_exclusions: [chart] } } });
  body = await (await ask({ scoring: "ppr", teams: 12 })).json();
  const moved = body.players.filter((p) => Math.abs(p.value - (base.players.find((q) => q.player_key === p.player_key)?.value ?? 0)) > 0.1);
  assert.ok(moved.length > 10, `excluding ${chart} by divergence changes DDF Value (${moved.length} players moved)`);
}

rmSync(work, { recursive: true, force: true });
console.log("ok");
