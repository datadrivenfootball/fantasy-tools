// JEG-1906: the public endpoint (get-values-public) and the public AI tool (mcp-public), run in node on a built dist/.
//
// 1. Grid parity: at three public grid cells the public answer equals the public site's own table
//    (pipelines/answer_tables.cjs publicTable, the grid.json basis): DDF Value, tier, Agreement, Market Consensus and
//    the prior week, player for player.
// 2. Records the replies to a fixed set of requests (each get-values-public request and each mcp-public tool) into
//    <out>, one JSON file per reply, for tests/test_public_endpoint_privacy.py to scan (pipelines/public_privacy.py)
//    and check against its field allowlist. --trim N keeps the first N players of a get-values reply (the committed
//    fixtures under tests/fixtures/public_endpoint/ are trimmed; the gate's fresh run is not).
//    An op=cell reply (JEG-2161) is saved as cell_*.json, its rows trimmed the same way.
// 3. The public address: with DDF_PUBLIC_SITE_URL set, the attribution and the result links use it; unset, links
//    carry the "[public site address]" placeholder.
//
// Usage: node --experimental-strip-types --no-warnings tests/node/public_endpoint_check.mjs <dist> [--out <dir>] [--trim N]
import assert from "node:assert/strict";
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join, resolve } from "node:path";

const args = process.argv.slice(2);
const opt = (name) => (args.includes(name) ? args[args.indexOf(name) + 1] : null);
const dist = resolve(args.find((a, i) => !a.startsWith("--") && !["--out", "--trim"].includes(args[i - 1])) || "dist");
const out = opt("--out") ? resolve(opt("--out")) : null;
const trim = opt("--trim") ? Number(opt("--trim")) : null;
const ROOT = resolve(new URL("../..", import.meta.url).pathname);
const require = createRequire(import.meta.url);
const tables = require(join(ROOT, "pipelines/answer_tables.cjs"));
const { todayIso } = await import("../../supabase/functions/get-values/pipeline.ts");
const TODAY = todayIso();

const SITE = "https://site.test";
const FN = "https://fn.test/functions/v1";
let env = {};
let failFetch = false;
const fileResponse = (path) => {
  const file = join(dist, path === "/" || path === "" ? "index.html" : path);
  try { return new Response(readFileSync(file), { status: 200 }); } catch { return new Response("not found", { status: 404 }); }
};
let valuesHandler = null;
globalThis.fetch = async (input) => {
  const url = new URL(String(input instanceof Request ? input.url : input));
  if (failFetch) return new Response("down", { status: 503 });
  if (url.origin === new URL(FN).origin) return await valuesHandler(new Request(url, { headers: { "x-forwarded-for": nextIp() } }));
  return fileResponse(url.pathname);
};
let ipN = 0;
const nextIp = () => { ipN += 1; return `10.6.${ipN >> 8}.${ipN & 255}`; };

/** A fresh handler from an entry file (one per import, as one deployed instance). */
let copy = 0;
async function serve(entry) {
  let handler = null;
  globalThis.Deno = { env: { get: (k) => env[k] }, serve: (h) => { handler = h; } };
  await import(`../../supabase/functions/${entry}?copy=${copy++}`);
  assert.equal(typeof handler, "function", `${entry} registered a Deno.serve handler`);
  return handler;
}

env = { DDF_SITE_ORIGIN: SITE, DDF_TODAY: TODAY, DDF_PUBLIC_API_URL: `${FN}/get-values-public` };
valuesHandler = await serve("get-values-public/index.ts");
const askValues = async (body) => {
  const res = await valuesHandler(new Request(`${FN}/get-values-public`, { method: "POST",
    headers: { "content-type": "application/json", "x-forwarded-for": nextIp() }, body: JSON.stringify(body) }));
  return { status: res.status, headers: res.headers, body: await res.json() };
};

// ---- 1. grid parity ----
const loaded = tables.loadBundle(dist);
// JEG-2063: the endpoint says what DDF Value is based on, as the public grid does, in the public site's own sentence.
const GRID_BASIS = tables.runCell(loaded, tables.parseCell(tables.DEFAULT_CELL), TODAY).pipeline.ddfBasis || "charts";   // grid.json ddf_basis
const SITE_NOTE = JSON.parse(/^\s+page: ("DDF Value is based on projections.*"),$/m
  .exec(readFileSync(join(ROOT, "app/next/ddf-engine-public.js"), "utf8"))[1]);
const leagueOf = (c) => ({ scoring: c.scoring, teams: c.teams,
  roster: { QB: c.qb, RB: 2, WR: c.wr, TE: 1, FLEX: c.flex, SUPERFLEX: c.sf, BENCH: c.bench } });
const WORD = { h: "high", m: "medium", l: "low" };
const round1 = (v) => (typeof v === "number" && Number.isFinite(v) ? Math.round(v * 10) / 10 : null);
for (const id of [tables.DEFAULT_CELL, "half_ppr-10-sf1-q1w3f1-b6", "standard-14-sf0-q1w2f2-b5"]) {
  const c = tables.parseCell(id);
  const table = tables.publicTable(loaded, c, TODAY, true);
  const rows = new Map(table.rows.map((r) => [r[0], Object.fromEntries(table.fields.map((f, i) => [f, r[i]]))]));
  const { status, body } = await askValues({ scoring: c.scoring, teams: c.teams, league: leagueOf(c), include: "prior" });
  assert.equal(status, 200, `${id}: ${JSON.stringify(body).slice(0, 200)}`);
  assert.equal(body.week, table.week, `${id}: week`);
  assert.equal(body.ddf_basis, GRID_BASIS, `${id}: DDF Value basis`);
  assert.equal(body.ddf_basis_note, GRID_BASIS === "projections" ? SITE_NOTE : null, `${id}: the site's own sentence`);
  assert.ok(body.players.length > 100, `${id}: priced players`);
  let mkt = 0;
  for (const p of body.players) {
    const r = rows.get(p.player_key);
    assert.ok(r, `${id}: ${p.name} is in the public grid table`);
    assert.equal(p.value, round1(r.ddf), `${id} ${p.name}: DDF Value`);
    assert.equal(p.tier, r.tier ?? 0, `${id} ${p.name}: tier`);
    assert.equal(p.agreement, WORD[r.agr], `${id} ${p.name}: Agreement`);
    assert.equal(p.market_consensus, r.mkt, `${id} ${p.name}: Market Consensus`);
    assert.equal(p.prior, round1(r.prior), `${id} ${p.name}: prior week`);
    if (p.market_consensus !== null) mkt += 1;
  }
  // Every grid row the island names is in the answer (the answer lists the island's players only).
  assert.ok(body.players.length >= rows.size - 5, `${id}: ${body.players.length} players for ${rows.size} grid rows`);
  // Null for everyone is the designed answer with fewer than 2 current projections, so ask for it only when the grid has it.
  if (table.rows.some((r) => r[table.fields.indexOf("mkt")] !== null)) assert.ok(mkt > 0, `${id}: some players carry Market Consensus`);
  assert.deepEqual(body.bench_share, table.bench_share, `${id}: bench share`);
  console.log(`grid parity ${id}: ${body.players.length} players, ${mkt} with Market Consensus`);
}

// JEG-2161, op=cell: inside the grid, the reply is the public site's own file for that cell, byte for byte.
const askCell = async (query, { ip = nextIp(), handler = valuesHandler, method = "GET" } = {}) => {
  const res = await handler(new Request(`${FN}/get-values-public?op=cell&${query}`, { method, headers: { "x-forwarded-for": ip } }));
  const text = await res.text();
  return { status: res.status, headers: res.headers, text, body: JSON.parse(text) };
};
const cellQuery = (c, more = "") => `scoring=${c.scoring}&teams=${c.teams}&qb=${c.qb}&rb=${c.rb ?? 2}&wr=${c.wr}&te=${c.te ?? 1}` +
  `&flex=${c.flex}&superflex=${c.sf}&bench=${c.bench}${more}`;
for (const id of [tables.DEFAULT_CELL, "half_ppr-10-sf1-q1w3f1-b6", "standard-14-sf0-q1w2f2-b5", "ppr-8-sf2-q2w3f2-b10"]) {
  const c = tables.parseCell(id), shipped = JSON.stringify(tables.publicTable(loaded, c, TODAY, true));
  const got = await askCell(cellQuery(c));
  assert.equal(got.status, 200, `op=cell ${id}: ${got.text.slice(0, 200)}`);
  assert.ok(got.text === shipped, `op=cell ${id}: not the shipped file (${shipped.length} -> ${got.text.length} bytes)`);
  console.log(`op=cell ${id}: the shipped file, ${got.text.length} bytes`);
}

// Both bases, whichever one this week's data is on: the note is there on projections only, and the AI tool prints it.
{
  const { publicBody } = await import("../../supabase/functions/get-values/public-profile.ts");
  const { basisLine } = await import("../../supabase/functions/mcp/tools.ts");
  for (const [basis, note] of [["projections", SITE_NOTE], ["charts", null], [null, null]]) {
    const body = publicBody({ ddf_basis: basis, ddf_sources: ["espn"], players: [] }, {}, { attribution: "x" });
    assert.deepEqual([body.ddf_basis, body.ddf_basis_note, "ddf_sources" in body], [basis, note, false], `public basis ${basis}`);
    assert.equal(basisLine(body), note, `public line on ${basis}`);
  }
  // A week asked for: its own sentence, since the default week may be on charts.
  const note = (week, dflt) => publicBody({ ddf_basis: "projections", week, default_week: dflt, players: [] }, {}, { attribution: "x" }).ddf_basis_note;
  assert.equal(note(11, 11), SITE_NOTE);
  assert.match(note(11, 10), /^DDF Value for Week 11 is based on projections\./);
  // Values that came without the note (a wrong or older endpoint): the public tools still never print the private line.
  const { runTool } = await import("../../supabase/functions/mcp/tools.ts");
  const bare = async () => ({ attribution: "x", as_of: "2026-12-23", ddf_basis: "projections", ddf_sources: ["espn", "razzball"], sources_included: ["espn", "razzball"],
    players: [{ player_key: 1, name: "Al Pha", pos: "RB", value: 20, tier: "starter" }] });
  const say = async (profile) => (await runTool("get_values", { scoring: "ppr", superflex: false, teams: 12 }, bare, undefined, undefined, profile)).content[0].text;
  assert.match(await say("private"), /DDF Value basis: projections \(ESPN/);
  assert.ok(!/basis:|ESPN|Razzball/.test(await say("public")), "the public tools fall back to saying nothing");
  console.log(`DDF Value basis ${GRID_BASIS}, as the public grid says`);
}

// ---- 2. replies ----
const record = (name, body) => {
  if (!out) return;
  let saved = body;
  if (trim && Array.isArray(body?.players)) {
    const keep = body.players.slice(0, trim);
    const keys = new Set(keep.map((p) => String(p.player_key)));
    saved = { ...body, players: keep };
    if (body.series?.ddf_value) {
      saved.series = { ddf_value: Object.fromEntries(Object.entries(body.series.ddf_value).filter(([k]) => keys.has(k))) };
    }
  }
  writeFileSync(join(out, `${name}.json`), `${JSON.stringify(saved, null, 1)}\n`);
};
if (out) { rmSync(out, { recursive: true, force: true }); mkdirSync(out, { recursive: true }); }

// ---- 2a. op=cell outside the grid ----
const cellFiles = new Set();
const recordCell = (name, body) => {
  if (!out) return;
  cellFiles.add(name);
  writeFileSync(join(out, `${name}.json`), `${JSON.stringify(trim && body.rows ? { ...body, rows: body.rows.slice(0, trim) } : body, null, 1)}\n`);
};
const TWELVE = { scoring: "ppr", teams: 12, sf: 0, qb: 1, wr: 2, flex: 1, bench: 7 };
const THREE_QB = { ...TWELVE, qb: 3 };
// Extreme lineups the pipeline still prices: more starters than priced players at a position (as grid cells with 14 teams,
// 2 QB and 2 superflex already have), no bench at all, and every spot at its limit.
const OFF_GRID = [
  ["cell_three_qb", THREE_QB, "ppr-12-sf0-q3w2f1-b7"],
  ["cell_other_rb_te", { ...TWELVE, rb: 3, te: 2 }, "ppr-12-sf0-q1r3w2t2f1-b7"],
  ["cell_smallest", { scoring: "standard", teams: 8, sf: 0, qb: 1, rb: 1, wr: 1, te: 1, flex: 1, bench: 0 }, "standard-8-sf0-q1r1w1t1f1-b0"],
  ["cell_largest", { scoring: "half_ppr", teams: 14, sf: 2, qb: 5, rb: 5, wr: 5, te: 5, flex: 5, bench: 14 }, "half_ppr-14-sf2-q5r5w5t5f5-b14"],
];
for (const [name, c, id] of OFF_GRID) {
  const got = await askCell(cellQuery(c));
  assert.equal(got.status, 200, `${name}: ${got.text.slice(0, 200)}`);
  assert.equal(got.body.cell, id, `${name}: its own cell id`);
  assert.ok(!tables.allCells().map(tables.cellId).includes(id), `${name}: not a grid id`);
  const starters = c.teams * (c.qb + (c.rb ?? 2) + c.wr + (c.te ?? 1) + c.flex + c.sf);
  const lineup = Object.values(got.body.alloc).reduce((a, x) => a + x.lineup, 0);
  assert.ok(Math.abs(lineup - starters) < 1, `${name}: priced for ${lineup} starters, not the ${starters} asked for`);
  assert.ok(got.body.rows.filter((r) => r[1] > 0).length >= 40, `${name}: priced players`);
  assert.equal(got.headers.get("access-control-allow-origin"), "*");
  assert.equal(got.headers.get("cache-control"), "public, max-age=300");
  recordCell(name, got.body);
}
const threeQb = await askCell(cellQuery(THREE_QB));
const qbValue = (doc) => doc.rows.find((r) => r[0] === topQb)[1];
const topQb = loaded.bundle.players.filter((p) => p.pos === "QB").map((p) => Number(p.player_key))
  .sort((a, b) => (threeQb.body.rows.find((r) => r[0] === b)?.[1] ?? 0) - (threeQb.body.rows.find((r) => r[0] === a)?.[1] ?? 0))[0];
assert.ok(qbValue(threeQb.body) > qbValue((await askCell(cellQuery(TWELVE))).body) * 1.2, "a third QB spot raises QB values");
// The page's own week and basis: the same answer when they agree, a refusal when they do not.
const same = await askCell(cellQuery(THREE_QB, `&week=${threeQb.body.week}&ddf_basis=${GRID_BASIS}`));
assert.equal(same.text, threeQb.text);
const cellErrors = [
  ["cell_err_week_differs", cellQuery(THREE_QB, `&week=${threeQb.body.week - 1}`), 409, "week_differs"],
  ["cell_err_basis_differs", cellQuery(THREE_QB, `&ddf_basis=${GRID_BASIS === "charts" ? "projections" : "charts"}`), 409, "basis_differs"],
  // mapLeague would price these as another league: 16 teams as 12, no FLEX as 1, 6 QB as 5.
  ["cell_err_teams", cellQuery({ ...TWELVE, teams: 16 }), 400, "invalid_request"],
  ["cell_err_no_flex", cellQuery({ ...TWELVE, flex: 0 }), 400, "invalid_request"],
  ["cell_err_six_qb", cellQuery({ ...TWELVE, qb: 6 }), 400, "invalid_request"],
  ["cell_err_scoring", cellQuery({ ...TWELVE, scoring: "bogus" }), 400, "invalid_request"],
  ["cell_err_fraction", cellQuery({ ...TWELVE, wr: "2.5" }), 400, "invalid_request"],
  ["cell_err_negative", cellQuery({ ...TWELVE, bench: -1 }), 400, "invalid_request"],
  ["cell_err_superflex", cellQuery({ ...TWELVE, sf: 3 }), 400, "invalid_request"],
  ["cell_err_missing", "scoring=ppr&teams=12", 400, "invalid_request"],
  ["cell_err_twice", cellQuery(TWELVE, "&qb=3"), 400, "invalid_request"],
  ["cell_err_unknown", cellQuery(TWELVE, "&split=charts"), 400, "invalid_request"],
  ["cell_err_long", cellQuery(TWELVE, `&x=${"9".repeat(20000)}`), 400, "invalid_request"],
];
for (const [name, query, status, code] of cellErrors) {
  const got = await askCell(query);
  assert.deepEqual([got.status, got.body.code], [status, code], `${name}: ${got.text.slice(0, 200)}`);
  assert.ok(got.text.length < 300, `${name}: a short refusal`);
  recordCell(name, got.body);
}
assert.equal((await askCell(cellQuery(TWELVE), { method: "POST" })).status, 405);
assert.equal((await askValues({ op: "cell", scoring: "ppr", teams: 12 })).status, 400, "op in a POST body is refused, not ignored");
{
  const res = await valuesHandler(new Request(`${FN}/get-values-public?op=agreement`, { headers: { "x-forwarded-for": nextIp() } }));
  assert.deepEqual([res.status, (await res.json()).code], [400, "unknown_op"]);
}
// Every spot at its limits comes through mapLeague as asked: a request inside the ranges is never moved to another league.
{
  const { readCellRequest, planCell } = await import("../../supabase/functions/get-values/public-cell.ts");
  const { ROSTER_BOUNDS, SCORINGS, TEAM_OPTIONS } = await import("../../supabase/functions/get-values/league.ts");
  const names = { QB: "qb", RB: "rb", WR: "wr", TE: "te", FLEX: "flex", SUPERFLEX: "sf", BENCH: "bench" };
  for (const scoring of SCORINGS) for (const teams of TEAM_OPTIONS) for (const [key, [lo, hi]] of Object.entries(ROSTER_BOUNDS)) for (const n of [lo, hi]) {
    const c = { ...TWELVE, rb: 2, te: 1, scoring, teams, [names[key]]: n };
    const read = readCellRequest(new URLSearchParams(`op=cell&${cellQuery(c)}`));
    assert.deepEqual(read.request?.cell, c, `${key} ${n}`);
    const { mapped } = planCell(loaded.bundle, read.request.cell, TODAY), m = mapped.setting;
    assert.deepEqual([mapped.scoring, m.teams, m.slots, m.flex, m.superflex, m.bench_per_team],
      [scoring, teams, { QB: c.qb, RB: c.rb, WR: c.wr, TE: c.te }, c.flex, c.sf, c.bench], `${key} ${n}: priced as asked`);
  }
}
// Rate limit: 10 leagues a minute are priced for one address, the 11th waits; one already priced costs nothing.
{
  const limited = await serve("get-values-public/index.ts"), ip = nextIp(), seen = [];
  for (let bench = 0; bench <= 10; bench += 1) seen.push((await askCell(cellQuery({ ...THREE_QB, bench }), { handler: limited, ip })).status);
  assert.deepEqual(seen, [...Array(10).fill(200), 429]);
  assert.equal((await askCell(cellQuery({ ...THREE_QB, bench: 9 }), { handler: limited, ip })).status, 200, "a league already priced is answered");
  assert.equal((await askCell(cellQuery({ ...THREE_QB, bench: 10 }), { handler: limited })).status, 200, "another address is not held back");
}
// A file the values depend on that did not load, or a run with no usable table: a refusal, never other values.
{
  const real = globalThis.fetch;
  const without = async (path) => {
    globalThis.fetch = async (input) => (new URL(String(input instanceof Request ? input.url : input)).pathname.includes(path)
      ? new Response("down", { status: 503 }) : real(input));
    try { return await askCell(cellQuery(THREE_QB), { handler: await serve("get-values-public/index.ts") }); } finally { globalThis.fetch = real; }
  };
  for (const path of ["/assets/lineup-parameters.json", "/assets/history/index.json", `/assets/history/week-${threeQb.body.week - 1}.json`]) {
    const got = await without(path);
    assert.deepEqual([got.status, got.body.code], [503, "not_ready"], `without ${path}: ${got.text.slice(0, 200)}`);
    recordCell("cell_err_not_ready", got.body);
  }
  const broken = await serve("get-values-public/index.ts");
  assert.equal((await askCell(cellQuery(TWELVE), { handler: broken })).status, 200);
  const model = globalThis.ValueModel, run = model.runValuePipeline;
  let runs = 0;
  model.runValuePipeline = () => { runs += 1; throw new Error("espn: no waiver line"); };
  const errors = console.error;
  console.error = () => {};
  try {
    for (let i = 0; i < 2; i += 1) {
      const got = await askCell(cellQuery(THREE_QB), { handler: broken });
      assert.deepEqual([got.status, got.body.code], [422, "league_not_priced"], got.text.slice(0, 200));
      recordCell("cell_err_not_priced", got.body);
    }
  } finally { model.runValuePipeline = run; console.error = errors; }
  assert.equal(runs, 1, "a league that cannot be priced is worked out once, not on every request");
}
console.log(`op=cell: ${OFF_GRID.length} leagues outside the grid, ${cellErrors.length} refusals, limits and failures`);

const base = await askValues({ scoring: "ppr", teams: 12 });
assert.equal(base.status, 200);
assert.equal(base.headers.get("access-control-allow-origin"), "*");
assert.equal(base.body.attribution, "Data Driven Football values");
const key = base.body.players[0].player_key;
// A week the site has no values for (which weeks are saved changes through the season).
const NO_WEEK = [3, 4, 5, 6, 7, 8].find((w) => !base.body.weeks.includes(w) && w !== base.body.week);
const custom = { roster: { WR: 3, BENCH: 6 }, shares: { QB: 0.2, RB: 0.4, WR: 0.3, TE: 0.1 }, bso: 0.2,
  inj: "all", conf: 1.5, weeks: { regend: 13, playoffs: [14, 16], optimize: "playoffs" } };
const valueCases = [
  ["values_default", { scoring: "ppr", teams: 12 }, 200],
  ["values_half_ppr_10_superflex", { scoring: "half_ppr", teams: 10, superflex: 1 }, 200],
  ["values_custom_league", { scoring: "half_ppr", teams: 10, superflex: 1, league: custom }, 200],
  ["values_series_prior", { scoring: "ppr", teams: 12, include: "series,prior" }, 200],
  ["values_overrides", { scoring: "ppr", teams: 12, ov: `${key}:50` }, 200],
  ["values_week_asked", { scoring: "ppr", teams: 12, week: base.body.week }, 200],
  ["values_err_basis", { scoring: "ppr", teams: 12, basis: "fantasycalc" }, 400],
  ["values_err_split", { scoring: "ppr", teams: 12, split: "charts" }, 400],
  // The league section cannot pick inputs either: mapLeague reads league.split as setting.ddf_split.
  ["values_err_league_split", { scoring: "ppr", teams: 12, league: { split: "all" } }, 400],
  ["values_err_league_split_charts", { scoring: "ppr", teams: 12, league: { ...custom, split: "charts" } }, 400],
  ["values_err_league_basis", { scoring: "ppr", teams: 12, league: { basis: "fantasycalc" } }, 400],
  ["values_err_include_charts", { scoring: "ppr", teams: 12, include: "charts" }, 400],
  ["values_err_include_audit", { scoring: "ppr", teams: 12, include: "series,audit" }, 400],
  ["values_err_week_unavailable", { scoring: "ppr", teams: 12, week: NO_WEEK }, 400],
  ["values_err_week_invalid", { scoring: "ppr", teams: 12, week: 99 }, 400],
  ["values_err_scoring", { scoring: "bogus" }, 400],
  ["values_err_teams", { teams: 7 }, 400],
  ["values_err_ov_unreadable", { scoring: "ppr", teams: 12, ov: "nope" }, 400],
];
for (const [name, req, status] of valueCases) {
  const res = await askValues(req);
  assert.equal(res.status, status, `${name}: ${JSON.stringify(res.body).slice(0, 300)}`);
  record(name, res.body);
}
// league.split and league.basis get the same neutral 400 as the top-level fields, by POST body and by GET query.
const splitError = (await askValues({ scoring: "ppr", teams: 12, split: "all" })).body;
assert.deepEqual((await askValues({ scoring: "ppr", teams: 12, league: { split: "all" } })).body, splitError);
assert.deepEqual((await askValues({ scoring: "ppr", teams: 12, basis: "fantasycalc" })).body,
  (await askValues({ scoring: "ppr", teams: 12, league: { basis: "fantasycalc" } })).body);
const viaQuery = await valuesHandler(new Request(
  `${FN}/get-values-public?scoring=ppr&teams=12&league=${encodeURIComponent(JSON.stringify({ split: "all" }))}`,
  { headers: { "x-forwarded-for": nextIp() } }));
assert.equal(viaQuery.status, 400);
const viaQueryBody = await viaQuery.json();
assert.deepEqual(viaQueryBody, splitError);
record("values_err_league_split_query", viaQueryBody);
// The overrides case prices the override and says so.
const ov = await askValues({ scoring: "ppr", teams: 12, ov: `${key}:50` });
assert.equal(ov.body.value_context.overrides_applied, 1);
assert.equal(ov.body.players.find((p) => p.player_key === key).override, 50);
// The prior week rides on each player, the series is DDF Value only.
const sp = await askValues({ scoring: "ppr", teams: 12, include: "series,prior" });
assert.ok(Number.isInteger(sp.body.prior_week) || sp.body.prior_week === null);
assert.deepEqual(Object.keys(sp.body.series), ["ddf_value"]);
// A failure inside the function says "internal error" and nothing else.
const failing = await serve("get-values-public/index.ts");
failFetch = true;
const broken = await failing(new Request(`${FN}/get-values-public?scoring=ppr&teams=12`, { headers: { "x-forwarded-for": nextIp() } }));
failFetch = false;
assert.equal(broken.status, 500);
const brokenBody = await broken.json();
assert.deepEqual(brokenBody, { error: "internal error" });
record("values_err_internal", brokenBody);

// The MCP server, end to end: mcp-public/index.ts prices through get-values-public (above) and loads the state
// codec and paste reader from the site.
const mcp = await serve("mcp-public/index.ts");
let rpcId = 0;
const rpc = async (method, params) => {
  const res = await mcp(new Request(`${FN}/mcp-public`, { method: "POST",
    headers: { "content-type": "application/json", "x-forwarded-for": nextIp() },
    body: JSON.stringify({ jsonrpc: "2.0", id: ++rpcId, method, params }) }));
  assert.equal(res.status, 200, `${method}`);
  return await res.json();
};
const top = base.body.players.filter((p) => p.value > 5 && ["QB", "RB", "WR", "TE"].includes(p.pos));
const names = (from, n) => top.slice(from, from + n).map((p) => p.name);
// The paste reader reads a position before each name, as a league's roster page copies.
const roster = (from, n) => top.slice(from, from + n).map((p) => `${p.pos} ${p.name}`);
const paste = ["Team Alpha", ...roster(0, 9), "", "Team Bravo", ...roster(9, 9), "", "Team Charlie", ...roster(18, 9)].join("\n");
const settings = { scoring: "ppr", superflex: false, teams: 12 };
const init = await rpc("initialize", { protocolVersion: "2025-06-18" });
assert.match(init.result.instructions, /Data Driven Football values/);
record("mcp_initialize", init);
const list = await rpc("tools/list", {});
assert.deepEqual(list.result.tools.map((t) => t.name),
  ["get_values", "get_player_value", "trade_targets", "compare_trade", "read_state", "make_state", "explain"]);
assert.match(list.result.tools.find((t) => t.name === "get_values").description, /Data Driven Football values/);
record("mcp_tools_list", list);
const made = await rpc("tools/call", { name: "make_state", arguments: { ...settings, league_paste: paste, my_team: 0,
  give: names(1, 1)[0], get: names(10, 1)[0] } });
assert.ok(!made.result.isError, JSON.stringify(made).slice(0, 400));
assert.ok(made.result.structuredContent.site_url.startsWith("[public site address]/"), made.result.structuredContent.site_url);
record("mcp_make_state", made);
const toolCases = [
  ["mcp_get_values", "get_values", { ...settings, limit: 25 }],
  ["mcp_get_values_wr_week", "get_values", { ...settings, position: "WR", limit: 10, week: base.body.week }],
  ["mcp_get_values_week_unavailable", "get_values", { ...settings, week: NO_WEEK }],
  ["mcp_get_player_value", "get_player_value", { ...settings, names: `${names(0, 1)[0]}, ${names(5, 1)[0]}, Nobody Atall` }],
  ["mcp_trade_targets", "trade_targets", { ...settings, player_name: names(4, 1)[0] }],
  ["mcp_trade_targets_league", "trade_targets", { ...settings, league_paste: paste, my_team: 0 }],
  ["mcp_compare_trade", "compare_trade", { ...settings, give: names(2, 1)[0], get: names(3, 2).join(", ") }],
  ["mcp_compare_trade_lineup", "compare_trade", { ...settings, give: names(2, 1)[0], get: names(3, 1)[0], league_paste: paste, my_team: 0 }],
  ["mcp_compare_trade_by_source", "compare_trade", { ...settings, give: names(2, 1)[0], get: names(3, 1)[0], by_source: true }],
  ["mcp_read_state", "read_state", { state: JSON.stringify(made.result.structuredContent.state) }],
  ["mcp_find_trades_not_public", "find_trades", { ...settings, mine: names(0, 5).join(", "), theirs: names(5, 5).join(", ") }],
  ["mcp_audit_values_not_public", "audit_values", { ...settings }],
  ["mcp_risers_fallers_not_public", "risers_fallers", { ...settings }],
  ["mcp_explain_private_topic", "explain", { topic: "sources" }],
  ...["methodology", "value_scale", "scoring_formats", "superflex", "tiers", "agreement", "market_consensus", "how_to_trade"]
    .map((topic) => [`mcp_explain_${topic}`, "explain", { topic }]),
];
for (const [file, name, a] of toolCases) {
  const reply = await rpc("tools/call", { name, arguments: a });
  const expectError = /not_public|by_source|private_topic|unavailable/.test(file);
  assert.equal(Boolean(reply.result?.isError), expectError, `${file}: ${JSON.stringify(reply).slice(0, 400)}`);
  if (["mcp_get_values", "mcp_get_player_value", "mcp_trade_targets", "mcp_compare_trade"].includes(file)) {
    const text = reply.result.content[0].text;
    assert.equal(text.includes(SITE_NOTE), GRID_BASIS === "projections", `${file}: says it is based on projections`);
    assert.ok(!text.includes("DDF Value basis:"), `${file}: the private line stays out`);
  }
  record(file, reply);
}

// ---- 3. the public address, once set ----
env = { ...env, DDF_PUBLIC_SITE_URL: "https://public.test/" };
valuesHandler = await serve("get-values-public/index.ts");
const named = await askValues({ scoring: "ppr", teams: 12 });
assert.equal(named.body.attribution, "Data Driven Football values — https://public.test/");
const mcpNamed = await serve("mcp-public/index.ts");
const linked = await (await mcpNamed(new Request(`${FN}/mcp-public`, { method: "POST",
  headers: { "content-type": "application/json", "x-forwarded-for": nextIp() },
  body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: "get_values", arguments: settings } }) }))).json();
assert.ok(linked.result.structuredContent.site_url.startsWith("https://public.test/#"), linked.result.structuredContent.site_url);

console.log(`recorded ${out ? valueCases.length + 1 + toolCases.length + 3 + cellFiles.size : 0} replies${out ? ` to ${out}` : ""}`);
console.log("ok");
