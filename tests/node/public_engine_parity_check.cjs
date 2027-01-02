#!/usr/bin/env node
// JEG-1905 (spec docs/public-build-spec.md section 8, test_public_engine_parity): the public engine adapter
// (app/next/ddf-engine-public.js), reading the public grid data (pipelines/answer_tables.cjs --profile public --prior 1),
// gives every priced player the same DDF Value, tier and prior-week DDF Value as the private engine rows, at the default
// cell and 2 others, and its API surface equals the contract list.
//
// The private engine rows come from get-values' own pipeline (tests/_edge_pipeline_runner.cjs --include prior
// --with-tiers 1): the module chain tests/test_endpoint_parity.py holds equal to the page engine (TradeValueCurveControls).
// DDF Value and prior are compared exactly (full precision, Q8 A).
//
// Also: settings outside the grid go to the server hook (Q2 A) and show the working state; trade Agreement comes from the
// hook only. Market Consensus follows Jeremy's 2026-12-11 basis (projection inputs, null under 2), including a real cell
// with only 1 current projection source. Discrimination: a mis-mapped cell id and a 1-dp DDF Value in the adapter must
// each fail the parity check.
//
// Usage: node --experimental-strip-types --no-warnings tests/node/public_engine_parity_check.cjs --dist dist
// Prints a JSON report; exits 1 on any failure.
"use strict";

const fs = require("fs");
const os = require("os");
const path = require("path");
const vm = require("vm");
const { execFileSync } = require("child_process");

const ROOT = path.resolve(__dirname, "..", "..");
const ADAPTER = path.join(ROOT, "app", "next", "ddf-engine-public.js");
const TABLES = path.join(ROOT, "pipelines", "answer_tables.cjs");
const RUNNER = path.join(ROOT, "tests", "_edge_pipeline_runner.cjs");
const NODE = [process.execPath, "--experimental-strip-types", "--no-warnings"];
const CELLS = ["ppr-12-sf0-q1w2f1-b7", "half_ppr-10-sf2-q2w3f2-b5", "standard-14-sf1-q1w3f1-b10"];
// The contract: v9's window.DDF.engine (app/public-preview/engine/ddf-engine-public.js) without position emphasis
// (emphasis, defaultEmphasis, emphasisBounds, setEmphasis), with the spec's tradeAgreement for v9's tradeConsensus, and
// status() for the Q2 A working state.
const CONTRACT = ["ready", "reload", "arrived", "controls", "players", "player", "unpriced", "settings", "defaultRoster", "defaultTeams", "rosterText",
  "isStandardRoster", "apply", "applyVisit", "endVisit", "leagueReady", "meta", "status", "league", "on", "overrides", "basis", "basisInfo",
  "setBasis", "priorWeek", "tradeAgreement", "buildHref", "PERCEIVED", "SOURCES"];
const OVERRIDES = ["all", "get", "set", "remove", "clear", "replaceAll", "count", "session"];

const args = {};
for (let i = 2; i < process.argv.length; i += 2) args[process.argv[i].replace(/^--/, "")] = process.argv[i + 1];
const dist = path.resolve(args.dist || path.join(ROOT, "dist"));

function cellLeague(id) {
  const m = /^(standard|half_ppr|ppr)-(\d+)-sf(\d)-q(\d)w(\d)f(\d)-b(\d+)$/.exec(id);
  return { scoring: m[1], teams: +m[2], roster: { QB: +m[4], RB: 2, WR: +m[5], TE: 1, FLEX: +m[6], SUPERFLEX: +m[3], BENCH: +m[7] } };
}

function writeData() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "public-data-"));
  execFileSync(NODE[0], [...NODE.slice(1), TABLES, "--profile", "public", "--prior", "1", "--dist", dist, "--out", dir,
    "--cells", CELLS.join(",")], { stdio: ["ignore", "ignore", "pipe"] });
  return dir;
}

function privateRows(cell) {
  const out = execFileSync(NODE[0], [...NODE.slice(1), RUNNER, "--dist", dist, "--league", JSON.stringify(cellLeague(cell)),
    "--include", "prior", "--with-tiers", "1"], { maxBuffer: 1 << 26 }).toString();
  const doc = JSON.parse(out);
  const series = doc.prior && doc.prior.series && doc.prior.series.ddf_value;
  const prior = doc.prior && doc.prior.available && series && series.available ? series.values : {};
  return { values: doc.values, tiers: doc.tiers, prior, reason: doc.prior && !doc.prior.available ? doc.prior.reason : null };
}

// A browser-like context with the adapter loaded over the data directory.
function loadAdapter(source, dataDir, server) {
  const store = () => { const m = new Map(); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) }; };
  const ctx = {
    console, Promise, Map, Set, JSON, Math, Object, Number, String, Array, Error, Date, isFinite, URLSearchParams, setTimeout, clearTimeout, AbortController,
    localStorage: store(), sessionStorage: store(),
    location: { hash: "", pathname: "/values.html", search: "" },
    history: { state: null, replaceState() {} },
    document: { addEventListener() {}, documentElement: { setAttribute(k, v) { ctx.valuesState = v; } } },
    CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init && init.detail; } },
    dispatchEvent() { return true; }, addEventListener() {},
    fetch: (url) => Promise.resolve().then(() => {
      const file = path.join(dataDir, String(url).slice(dataDir.length + 1));
      if (!String(url).startsWith(dataDir + "/") || !fs.existsSync(file)) return { ok: false, status: 404, json: async () => null };
      return { ok: true, status: 200, json: async () => JSON.parse(fs.readFileSync(file, "utf8")) };
    }),
  };
  ctx.window = ctx;
  ctx.DDF_PUBLIC_DATA = dataDir + "/";
  if (server) ctx.DDF = { publicServer: server };
  vm.createContext(ctx);
  vm.runInContext(source, ctx, { filename: "ddf-engine-public.js" });
  return ctx;
}

const settle = async (E) => {
  for (let i = 0; i < 200 && E.status().state === "working"; i++) await new Promise((r) => setTimeout(r, 5));
  return E.status();
};

const noteOf = (dataDir) => JSON.parse(fs.readFileSync(path.join(dataDir, "grid.json"), "utf8")).prior_note;

async function parityMismatches(source, dataDir, expected) {
  const ctx = loadAdapter(source, dataDir);
  const E = ctx.window.DDF.engine;
  await E.ready;
  const bad = [];
  const note = noteOf(dataDir);
  for (const cell of CELLS) {
    E.apply(cellLeague(cell));
    const st = await settle(E);
    const want = expected[cell];
    if (st.state !== "ready" || st.cell !== cell) { bad.push(`${cell}: status ${JSON.stringify(st)}`); continue; }
    const got = new Map(E.players().map((p) => [p.key, p]));
    const keys = Object.keys(want.values);
    // JEG-2109: a prior week blank for a recorded window change says so on both sides, in the same words.
    if (note) {
      const shown = await E.priorWeek();
      if (shown.available || shown.reason !== note || want.reason !== note) {
        bad.push(`${cell}: prior note ${note} but the page says ${shown.reason} and the private engine ${want.reason}`);
      }
    }
    if (got.size !== keys.length) bad.push(`${cell}: ${got.size} public players vs ${keys.length} priced privately`);
    for (const k of keys) {
      const p = got.get(k);
      const prior = Object.prototype.hasOwnProperty.call(want.prior, k) ? want.prior[k] : null;
      if (!p) { bad.push(`${cell} ${k}: missing`); continue; }
      if (p.ddf !== want.values[k]) bad.push(`${cell} ${k}: ddf ${p.ddf} != ${want.values[k]}`);
      if (p.tier !== want.tiers[k]) bad.push(`${cell} ${k}: tier ${p.tier} != ${want.tiers[k]}`);
      if (p.prior !== prior) bad.push(`${cell} ${k}: prior ${p.prior} != ${prior}`);
      if (bad.length > 20) return bad;
    }
  }
  return bad;
}

async function main() {
  const report = { failures: [] };
  const fail = (msg) => report.failures.push(msg);
  const source = fs.readFileSync(ADAPTER, "utf8");
  const dataDir = writeData();
  try {
    const expected = Object.fromEntries(CELLS.map((c) => [c, privateRows(c)]));
    report.priced = Object.fromEntries(CELLS.map((c) => [c, Object.keys(expected[c].values).length]));
    report.with_prior = Object.fromEntries(CELLS.map((c) => [c, Object.keys(expected[c].prior).length]));
    // JEG-2109: only the change the history index records for this week may leave the prior week empty.
    const index = JSON.parse(fs.readFileSync(path.join(dist, "assets", "history", "index.json"), "utf8"));
    const grid = JSON.parse(fs.readFileSync(path.join(dataDir, "grid.json"), "utf8"));
    const blank = Boolean(grid.prior_note && (index.window_changes || {})[String(grid.week)]);
    if (Boolean(grid.prior_note) !== blank) fail(`prior_note without a recorded window change: ${grid.prior_note}`);
    for (const c of CELLS) if (!report.priced[c] || Boolean(report.with_prior[c]) === blank) fail(`${c}: nothing to compare (priced or prior empty), or a change shown across two windows`);

    // 1. Parity.
    const bad = await parityMismatches(source, dataDir, expected);
    bad.slice(0, 10).forEach(fail);

    // 2. Discrimination: each broken adapter must fail the same check.
    const MUTANTS = {
      "cell id swaps WR and FLEX": ['"w" + r.WR + "f" + r.FLEX', '"w" + r.FLEX + "f" + r.WR'],
      "DDF Value at 1 dp": ["ddf: finite(r[at.ddf]) ? r[at.ddf] : null", "ddf: finite(r[at.ddf]) ? Math.round(r[at.ddf] * 10) / 10 : null"],
    };
    report.mutants = {};
    for (const [name, [from, to]] of Object.entries(MUTANTS)) {
      if (!source.includes(from)) { fail(`mutant ${name}: pattern not found`); continue; }
      const n = (await parityMismatches(source.replace(from, to), dataDir, expected)).length;
      report.mutants[name] = n;
      if (!n) fail(`mutant ${name} passed the parity check`);
    }

    // 3. API surface.
    const ctx = loadAdapter(source, dataDir);
    const E = ctx.window.DDF.engine;
    await E.ready;
    const keys = Object.keys(E).sort();
    if (JSON.stringify(keys) !== JSON.stringify([...CONTRACT].sort())) fail(`API ${keys} != contract ${[...CONTRACT].sort()}`);
    if (JSON.stringify(Object.keys(E.overrides).sort()) !== JSON.stringify([...OVERRIDES].sort())) fail("overrides API differs");
    const C = E.controls();
    if (C.getPositionWeights || C.setPositionWeights || E.emphasis || E.setEmphasis) fail("position emphasis is served");
    if (E.SOURCES.length || E.PERCEIVED.length) fail("SOURCES / PERCEIVED name something");
    const info = C.getValueInfo();
    if (info.length !== 1 || info[0].key !== "perceived") fail(`getValueInfo ${JSON.stringify(info)}`);
    const rec = E.players()[0];
    for (const k of ["cbs", "usat", "fp", "fc", "espn", "cbsros", "razzball", "count", "vawN"]) if (k in rec) fail(`record carries ${k}`);
    // JEG-1505: the players no source prices are a separate list, at 0.0, with no reason text (it could name a source).
    const held = E.unpriced(), priced = new Set(E.players().map(p => p.key));
    if (!held.length) fail("unpriced() is empty");
    if (held.some(p => priced.has(p.key) || E.player(p.key) || p.ddf !== 0 || p.perceived !== null || p.why !== "")) fail("unpriced() overlaps players(), or carries a value or a reason");
    const m = E.meta();
    if (JSON.stringify(Object.keys(m)) !== JSON.stringify(["buildTag", "builtAt", "asOf", "week", "priorWeek", "stamp", "held", "mktBasis", "notice",
      "ddfBasis", "ddfNotice", "ddfLabel", "ddfText"])) fail(`meta keys ${Object.keys(m)}`);   // builtAt: JEG-1809; the last two: JEG-2102
    if (typeof m.builtAt !== "string" || !/T.*(Z|[+-]\d\d:\d\d)$/.test(m.builtAt) || m.builtAt.slice(0, 10) !== m.asOf) fail(`meta builtAt ${m.builtAt} asOf ${m.asOf}`);
    const basis = JSON.parse(fs.readFileSync(path.join(ROOT, "config", "public_build", "market_basis.json"), "utf8"));
    if (m.mktBasis !== "projections" || m.notice !== basis.notice) fail(`meta basis/notice ${m.mktBasis} ${m.notice}`);
    // JEG-2063: DDF Value's basis follows the grid, and its notice shows only on "projections".
    const gridDoc = JSON.parse(fs.readFileSync(path.join(dataDir, "grid.json"), "utf8"));
    if (m.ddfBasis !== gridDoc.ddf_basis || (m.ddfNotice !== null) !== (gridDoc.ddf_basis === "projections")) {
      fail(`meta ddfBasis/ddfNotice ${m.ddfBasis} ${m.ddfNotice}`);
    }

    // 3b. Market Consensus (Jeremy, 2026-12-11): projection inputs in this week's run only; fewer than 2 is null.
    const T = require(TABLES);
    const row = { ddfByVersion: { projections: { sources: ["espn", "cbsros", "razzball"] } }, estimated: {},
      adjusted: { espn: 40, cbsros: 44, razzball: 39, fantasycalc: 90 }, indexed: { fantasycalc: 88 } };
    const all3 = ["espn", "cbsros", "razzball", "fantasycalc"];
    if (T.marketConsensus(row, all3) !== 41) fail(`mkt over 3 projections ${T.marketConsensus(row, all3)}`);
    if (T.marketConsensus(row, ["espn", "fantasycalc"]) !== null) fail("mkt with 1 current projection source is not null");
    if (T.marketNoise(row, ["espn", "fantasycalc"]) !== null) fail("mkt_sd with 1 current projection source is not null");
    if (T.marketConsensus(row, ["espn", "razzball"]) !== 39.5) fail("a stale projection source still counts");
    if (T.marketConsensus({ ...row, estimated: { cbsros: "x", razzball: "y" } }, all3) !== null) fail("estimated inputs count");

    // 3c. A real cell where only 1 projection source is current ships mkt (and mkt_sd) null for every player: the other
    // two have no served week, so the week rule leaves them out of the run. No other source is on a later week than
    // ESPN: with FantasyCalc on Week 18 the default view would leave out ESPN, still on 16 (JEG-2116).
    const { todayIso } = require(path.join(ROOT, "supabase", "functions", "get-values", "pipeline.ts"));
    const today = process.env.TRADE_VALUE_TODAY || todayIso();
    const loaded = T.loadBundle(dist);
    const served = loaded.bundle.history.index.served;
    for (const k of Object.keys(served)) {
      if (k === "cbsros" || k === "razzball") served[k] = { ...served[k], week: null };
      else if (served[k].week > served.espn.week) served[k] = { ...served[k], week: served.espn.week };
    }
    const thin = T.parseCell(CELLS[0]);
    const included = T.runCell(loaded, thin, today).pipeline.included;
    const projIn = ["espn", "cbsros", "razzball"].filter((k) => included.includes(k));
    const thinTable = T.publicTable(loaded, thin, today, false);
    report.one_projection_source = { included: projIn, rows: thinTable.rows.length,
      mkt_non_null: thinTable.rows.filter((r) => r[5] !== null || r[9] !== null).length };
    if (projIn.length !== 1 || !thinTable.rows.length || report.one_projection_source.mkt_non_null) {
      fail(`one current projection source: ${JSON.stringify(report.one_projection_source)}`);
    }

    // 4. Off the grid (Q2 A): working, then the stub's answer (none) leaves no values; a hook's table is served.
    E.apply({ teams: 11 });
    if (E.status().state !== "working" || E.players().length) fail(`off-grid not working at once: ${JSON.stringify(E.status())}`);
    if (ctx.valuesState !== "working") fail("working state not on the document");
    if ((await settle(E)).state !== "unavailable" || E.players().length) fail("stub server should leave the league unavailable");
    const tableDoc = JSON.parse(fs.readFileSync(path.join(dataDir, `${CELLS[0]}.json`), "utf8"));
    let asked = null;
    const hooked = loadAdapter(source, dataDir, {
      cell: (req) => { asked = req; return Promise.resolve(tableDoc); },
      agreement: (req) => Promise.resolve(req.trades.map(() => "h")),
    });
    const H = hooked.window.DDF.engine;
    await H.ready;
    H.apply({ teams: 11 });
    const st = await settle(H);
    if (st.state !== "ready" || !asked || asked.settings.teams !== 11 || !H.players().length) fail(`server hook not used: ${JSON.stringify(st)}`);

    // 5. Trade Agreement: from the hook only; null until it answers; null with the stub.
    H.apply(cellLeague(CELLS[0]));
    await settle(H);
    const [a, b] = H.players().slice(0, 2).map((p) => p.key);
    if (H.tradeAgreement([a], [b]) !== null) fail("trade Agreement before the server answered");
    await new Promise((r) => setTimeout(r, 20));
    if (H.tradeAgreement([a], [b]) !== "high") fail("trade Agreement not taken from the server");
    E.apply(cellLeague(CELLS[0]));
    await settle(E);
    E.tradeAgreement([a], [b]);
    await new Promise((r) => setTimeout(r, 20));
    if (E.tradeAgreement([a], [b]) !== null) fail("stub server produced a trade Agreement");
  } finally {
    fs.rmSync(dataDir, { recursive: true, force: true });
  }
  process.stdout.write(JSON.stringify(report) + "\n");
  process.exit(report.failures.length ? 1 : 0);
}

main().catch((e) => { process.stdout.write(JSON.stringify({ failures: [String(e && e.stack || e)] }) + "\n"); process.exit(1); });
