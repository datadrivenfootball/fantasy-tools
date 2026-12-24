#!/usr/bin/env node
// JEG-1543: the answers version's pre-built DDF Value tables (decisions D1/D2, Jeremy 2026-11-08).
//
// For every setting in the grid it runs get-values' own pipeline (supabase/functions/get-values/league.ts and
// pipeline.ts over dist/assets/value-model.js, the modules tests/_edge_pipeline_runner.cjs uses), loaded once, and
// writes only DDF outputs: per player the DDF Value, its noise (sd = |charts version - projections version| / 2, the
// finder's DDF-side noise) and the low-confidence flag (one source counted). No source name, per-source value, fit factor or
// anchor reaches the output: every record is built from an allowlist (TABLE_KEYS / PLAYER_KEYS) and checked again
// before it is written (pipelines/build_answers_pages.py checks the files once more).
//
// JEG-1905 (spec docs/public-build-spec.md section 4, Q4 A): the same grid and the same pipeline path also write the
// public build's data (--profile public): per cell the DDF Value and tier at full precision, last week's DDF Value
// (--prior 1, through analysis.ts priorBlock, the include=prior path), the Agreement letter, Market Consensus, value
// above waivers, the DDF and market noise and the low-confidence flag; plus the cell's allocation and bench share. The
// labels are computed here and only the letter or the mean ships (PUBLIC_ROW_FIELDS). docs/public-data.md has the rules.
//
// Usage: node --experimental-strip-types --no-warnings pipelines/answer_tables.cjs --dist dist --out dist/answers/data
//        [--profile answers|public]           (default answers; public writes the section 4 files)
//        [--prior 1]                          (public: also price the week before; without it prior is null)
//        [--cells ppr-12-sf0-q1w2f1-b7,...]   (only those cells; tests)
//        [--print-cell ppr-12-sf0-q1w2f1-b7]  (print one cell's table to stdout, write nothing)
"use strict";

const { readFileSync, writeFileSync, mkdirSync } = require("fs");
const { resolve, join } = require("path");
const os = require("os");
const { Worker, isMainThread, parentPort, workerData } = require("worker_threads");

const ROOT = resolve(__dirname, "..");
const { mapLeague } = require(join(ROOT, "supabase/functions/get-values/league.ts"));
const { buildPipelineInput, contentWeekForDay, planWeek, todayIso } = require(join(ROOT, "supabase/functions/get-values/pipeline.ts"));
const { priorBlock } = require(join(ROOT, "supabase/functions/get-values/analysis.ts"));

// The grid (design section 2): RB 2 and TE 1 fixed; everything else is computed by the server (phase 2).
const GRID = {
  scoring: ["standard", "half_ppr", "ppr"],
  teams: [8, 10, 12, 14],
  sf: [0, 1, 2],
  qb: [1, 2],
  wr: [2, 3],
  flex: [1, 2],
  bench: [5, 6, 7, 8, 9, 10],
};
const SCHEMA = 1;
// Allowlists: the only keys an answers table or the players file may carry.
const TABLE_KEYS = ["v", "cell", "build", "as_of", "week", "fields", "rows"];
const ROW_FIELDS = ["key", "ddf", "sd", "low"];
const PLAYER_KEYS = ["v", "build", "fields", "rows"];
const PLAYER_FIELDS = ["key", "name", "pos", "team"];
const POSITIONS = new Set(["QB", "RB", "WR", "TE"]);
// Public profile (spec section 4, exact keys in order). mkt_sd is Q7 A's market noise column (Jeremy, 2026-12-10), added
// after the section 4 fields; the reconciliation is in docs/public-data.md.
const PUBLIC_TABLE_KEYS = ["v", "cell", "build", "as_of", "week", "fields", "alloc", "bench_share", "rows"];
const PUBLIC_ROW_FIELDS = ["key", "ddf", "tier", "prior", "agr", "mkt", "vaw", "sd", "low", "mkt_sd"];
// mkt_basis and notice: Jeremy 2026-12-11 (Market Consensus from projections, the switch said on the site), after the
// section 4 keys.
// ddf_basis: JEG-2063 (Jeremy 2026-12-22, "Under 2 charts"), the family DDF Value averages at the default cell ("charts" or
// "projections"); the public engine shows its own notice while it is "projections".
const PUBLIC_GRID_KEYS = ["v", "build", "as_of", "week", "prior_week", "held", "stamp", "cells", "mkt_basis", "notice",
  "ddf_basis"];
// JEG-1814: the public players file also says who is off an active roster, for the Find a player card. The label only, from
// this list (pipelines/lib/nfl_universe.py STATUS_LABELS without the active roster); no source is named.
const PUBLIC_PLAYER_FIELDS = [...PLAYER_FIELDS, "status"];
const OFF_ROSTER = new Set(["Practice squad", "Injured reserve", "Physically unable to perform list", "Reserve list", "Free agent"]);
const ALLOC_FIELDS = ["direct", "flex", "superflex", "bench", "lineup", "rostered"];
const BENCH_SHARE_KEYS = ["QB", "RB", "WR", "TE", "overall"];
const TIERS = new Set(["starter", "bench", "waiver", null]);
// The trade charts value above waivers averages (ddf-engine.js CHARTS; get-values CHART_KEYS).
const CHART_KEYS = ["usatoday", "fantasycalc", "fantasypros", "cbs"];
// Market Consensus basis and the site notice (config/public_build/market_basis.json; Jeremy, 2026-12-11).
const MARKET_BASIS = JSON.parse(readFileSync(join(ROOT, "config/public_build/market_basis.json"), "utf8"));
if (MARKET_BASIS.basis !== "projections") throw new Error(`unknown Market Consensus basis ${MARKET_BASIS.basis}`);
// Player Agreement cutoffs on the coefficient of variation (Jeremy, 2026-11-27): under 0.09 High, under 0.16 Medium.
const AGREEMENT_HIGH = 0.09, AGREEMENT_MEDIUM = 0.16;

function cellId(c) {
  return `${c.scoring}-${c.teams}-sf${c.sf}-q${c.qb}w${c.wr}f${c.flex}-b${c.bench}`;
}
function parseCell(id) {
  const m = /^(standard|half_ppr|ppr)-(\d+)-sf(\d)-q(\d)w(\d)f(\d)-b(\d+)$/.exec(id);
  if (!m) throw new Error(`bad cell id ${id}`);
  return { scoring: m[1], teams: +m[2], sf: +m[3], qb: +m[4], wr: +m[5], flex: +m[6], bench: +m[7] };
}
function allCells() {
  const out = [];
  for (const scoring of GRID.scoring) for (const teams of GRID.teams) for (const sf of GRID.sf)
    for (const qb of GRID.qb) for (const wr of GRID.wr) for (const flex of GRID.flex) for (const bench of GRID.bench)
      out.push({ scoring, teams, sf, qb, wr, flex, bench });
  return out;
}

const finite = (v) => typeof v === "number" && Number.isFinite(v);
const round1 = (v) => (finite(v) ? Math.round(v * 10) / 10 : null);
const mean = (vals) => vals.reduce((a, b) => a + b, 0) / vals.length;

function loadBundle(distDir) {
  const ValueModel = require(join(distDir, "assets/value-model.js"));
  const detail = JSON.parse(readFileSync(join(distDir, "assets/comparison-sources-data.json"), "utf8"));
  const html = readFileSync(join(distDir, "index.html"), "utf8");
  const match = html.match(/id="players-data"[^>]*>([\s\S]*?)<\/script>/);
  if (!match) throw new Error("players-data island not found in dist/index.html");
  const players = JSON.parse(match[1]).players;
  let history = null;
  try {
    const index = JSON.parse(readFileSync(join(distDir, "assets/history/index.json"), "utf8"));
    const docs = {};
    for (const [week, meta] of Object.entries(index.weeks || {})) {
      try {
        const doc = JSON.parse(readFileSync(join(distDir, meta.file), "utf8"));
        if (doc.week === Number(week)) docs[week] = doc;
      } catch (e) { /* an unpublished week stays unloaded, as in the function */ }
    }
    history = { index, docs };
  } catch (e) { /* no week history: the calendar rule applies */ }
  let lineupConfig = null;
  try { lineupConfig = JSON.parse(readFileSync(join(distDir, "assets/lineup-parameters.json"), "utf8")); } catch (e) { /* slices mode */ }
  const tagMatch = html.match(/<meta name="trade-chart-build" content="([^"]*)">/);
  return { bundle: { detail, players, ValueModel, lineupConfig, history }, build: tagMatch ? tagMatch[1] : null,
    asOf: typeof detail.built_at === "string" ? detail.built_at.replace(/\.\d+/, "") : null };
}

function league(c) {
  return { scoring: c.scoring, teams: c.teams,
    roster: { QB: c.qb, RB: 2, WR: c.wr, TE: 1, FLEX: c.flex, SUPERFLEX: c.sf, BENCH: c.bench } };
}

// One cell through get-values' own path (league mapping, week plan, pipeline input, pipeline): both profiles share it.
function runCell(loaded, c, today) {
  const { bundle } = loaded;
  const mapped = mapLeague(league(c), bundle.lineupConfig);
  const plan = planWeek(bundle, mapped, null, today);
  if (!plan.ok) throw new Error(`${cellId(c)}: ${plan.error}`);
  const input = buildPipelineInput(bundle, mapped, plan);
  const pipeline = bundle.ValueModel.runValuePipeline({ ...input, basisConfig: null });
  return { mapped, plan, input, pipeline };
}

function table(loaded, c, today) {
  const { pipeline, plan } = runCell(loaded, c, today);
  const rows = [];
  for (const [pk, r] of Object.entries(pipeline.rows || {})) {
    const v = r.ddfByVersion || {};
    const ddf = round1(v.blended && v.blended.value);
    // Only priced players above 0 are listed: a player in players.json who is not in a table is priced at 0 there
    // (below the waiver line; "no price is an implied 0"), which keeps a table near 1-2 KB gzipped.
    if (ddf === null || ddf <= 0) continue;
    const charts = round1(v.charts && v.charts.value), projs = round1(v.projections && v.projections.value);
    const sd = charts !== null && projs !== null ? round1(Math.abs(charts - projs) / 2) : null;
    rows.push([Number(pk), ddf, sd, v.blended.count === 1 ? 1 : 0]);
  }
  rows.sort((a, b) => b[1] - a[1] || a[0] - b[0]);
  return { v: SCHEMA, cell: cellId(c), build: loaded.build, as_of: loaded.asOf, week: weekOf(plan), fields: ROW_FIELDS, rows };
}
const weekOf = (plan) => (Number.isInteger(plan.week) ? plan.week : null);

// ---- public profile (JEG-1905) ----

// Player Agreement: how closely the inputs DDF Value used agree. The inputs are the blend's own sources (the week rule
// already left out every source on an older week, as for DDF Value), listed only (an estimated input is not that
// source's number), at their league-adjusted values. Coefficient of variation = population SD / |mean|. Fewer than 2
// inputs is Medium; a zero mean (no spread to scale) is Low.
function agreement(r) {
  const blend = (r.ddfByVersion && r.ddfByVersion.blended) || {};
  const est = r.estimated || {}, adjusted = r.adjusted || {};
  const vals = (blend.sources || []).filter((k) => !est[k] && finite(adjusted[k])).map((k) => adjusted[k]);
  if (vals.length < 2) return "m";
  const m = mean(vals);
  if (m === 0) return "l";
  const cv = Math.sqrt(mean(vals.map((v) => (v - m) * (v - m)))) / Math.abs(m);
  return cv < AGREEMENT_HIGH ? "h" : cv < AGREEMENT_MEDIUM ? "m" : "l";
}

// Market Consensus (Jeremy, 2026-12-11: "use the projection sources instead of the trade value chart avg"): the mean of
// the projection sources' league-adjusted values at the cell, over the projections version of DDF Value's sources
// (ddfByVersion.projections.sources) that list him: unlike DDF Value (JEG-2081) an unlisted one is skipped, not 0.
// Only sources in this week's run count (the week rule DDF uses leaves out a source on an older week). Fewer than 2 inputs: null, because one source's value would ship as it is.
function projectionInputs(r, included) {
  const proj = (r.ddfByVersion && r.ddfByVersion.projections) || {};
  const est = r.estimated || {}, adjusted = r.adjusted || {};
  return (proj.sources || []).filter((k) => included.includes(k) && !est[k] && finite(adjusted[k])).map((k) => adjusted[k]);
}
function marketConsensus(r, included) {
  const vals = projectionInputs(r, included);
  return vals.length < 2 ? null : mean(vals);
}

// Market noise (Q7 A): the standard error of the mean over the same projection inputs (the finder's valueNoise rule).
// null where Market Consensus is null.
function marketNoise(r, included) {
  const vals = projectionInputs(r, included);
  if (vals.length < 2) return null;
  const m = mean(vals);
  return Math.sqrt(vals.reduce((a, v) => a + (v - m) * (v - m), 0) / (vals.length - 1) / vals.length);
}

// Value above waivers: the mean of the charts' VORP values (ddf-engine.js record(), from the inspection's vorp).
// JEG-1992 (Jeremy, 2026-12-22, "Yes, use projections too"): it follows DDF Value's basis (the pipeline's ddfBasis,
// JEG-2063). On "charts" it is unchanged: the four charts' VORP, any that has one. On "projections" it is the mean of
// the VORP of the projections version's own inputs (current, not hidden, pricing him), the sources DDF Value averages.
// Fewer than 2 inputs: null, so no cell ships one source's column (the Market Consensus rule, Jeremy 2026-12-11; lead's
// pick for JEG-1992, 2026-12-22).
// Projections are never missing (Jeremy's standing rule; lead, 2026-12-22): a current, not hidden projection that
// prices the player's position but does not list him counts 0. Since JEG-2081 (Jeremy, 2026-12-22, "Count it as 0")
// DDF Value's projections version counts that 0 too, so its own per-row sources are exactly these inputs.
// One whose number for him we hold back (Razzball's rz_held, JEG-555, JEG-611: "never filled, never zero") is skipped:
// out of the sum and the count. So is one whose holds are unknown (value-model.js projectionHolds).
function valueAboveWaivers(r, ddfBasis = "charts") {
  const vorp = r.vorp || {};
  if (ddfBasis !== "projections") {
    // JEG-2079 (Jeremy, 2026-12-22, "Leave them out"): only the charts DDF Value's charts version averages (in the week
    // view, not on a red hold, a validation hold or a divergence exclusion), in CHART_KEYS order, so the sum is the
    // same as before when nothing is held.
    const charts = (r.ddfByVersion && r.ddfByVersion.charts && r.ddfByVersion.charts.sources) || [];
    const vals = CHART_KEYS.filter((k) => charts.includes(k)).map((k) => vorp[k]).filter(finite);
    return vals.length < 2 ? null : mean(vals);
  }
  const keys = (r.ddfByVersion && r.ddfByVersion.projections && r.ddfByVersion.projections.sources) || [];
  return keys.length < 2 ? null : mean(keys.map((k) => (finite(vorp[k]) ? vorp[k] : 0)));
}

function allocOf(pipeline) {
  const out = {};
  for (const pos of ["QB", "RB", "WR", "TE"]) {
    const a = (pipeline.allocation || {})[pos] || {};
    const src = { direct: a.dedicated, flex: a.flex, superflex: a.superflex, bench: a.bench, lineup: a.starters, rostered: a.rostered };
    out[pos] = Object.fromEntries(ALLOC_FIELDS.map((f) => [f, round1(src[f])]));
  }
  return out;
}

// Bench share as a percent at 1 dp (a share at 1 dp would be 0.1 or 0.0 for every position; docs/public-data.md).
function benchShareOf(pipeline) {
  const b = pipeline.benchShare || {};
  return Object.fromEntries(BENCH_SHARE_KEYS.map((k) => [k, finite(b[k]) ? round1(b[k] * 100) : null]));
}

function publicTable(loaded, c, today, withPrior, expectDdfBasis = null) {
  const { bundle } = loaded;
  const { mapped, plan, input, pipeline } = runCell(loaded, c, today);
  // JEG-2063: grid.json carries one ddf_basis (the default cell's) and the public notice reads it, so every cell
  // must be on that same basis or the notice would be wrong for it.
  if (expectDdfBasis !== null && (pipeline.ddfBasis || "charts") !== expectDdfBasis) {
    throw new Error(`${c.id || JSON.stringify(c)}: ddf_basis ${pipeline.ddfBasis} != grid ${expectDdfBasis}`);
  }
  let prior = {};
  if (withPrior) {
    const block = priorBlock(bundle, input, pipeline, plan.week, plan.served || {}, mapped.scoring);
    const series = block.series && block.series.ddf_value;
    if (block.available && series && series.available) prior = series.values || {};
  }
  const included = pipeline.included || [];
  const rows = [];
  for (const [pk, r] of Object.entries(pipeline.rows || {})) {
    const blend = r.ddfByVersion && r.ddfByVersion.blended;
    if (!blend || !finite(blend.value)) continue;
    const v = r.ddfByVersion;
    const chartsV = round1(v.charts && v.charts.value), projs = round1(v.projections && v.projections.value);
    const sd = chartsV !== null && projs !== null ? round1(Math.abs(chartsV - projs) / 2) : null;
    rows.push([Number(pk), blend.value, r.tier === undefined ? null : r.tier, finite(prior[pk]) ? prior[pk] : null,
      agreement(r), round1(marketConsensus(r, included)), round1(valueAboveWaivers(r, pipeline.ddfBasis)), sd,
      blend.count === 1 ? 1 : 0, round1(marketNoise(r, included))]);
  }
  rows.sort((a, b) => b[1] - a[1] || a[0] - b[0]);
  return { v: SCHEMA, cell: cellId(c), build: loaded.build, as_of: loaded.asOf, week: weekOf(plan), fields: PUBLIC_ROW_FIELDS,
    alloc: allocOf(pipeline), bench_share: benchShareOf(pipeline), rows };
}

const oneDp = (v) => v === null || (finite(v) && Math.abs(v * 10 - Math.round(v * 10)) < 1e-6);
function checkPublicTable(t) {
  const keys = Object.keys(t);
  if (keys.join() !== PUBLIC_TABLE_KEYS.join()) throw new Error(`public table keys ${keys} != ${PUBLIC_TABLE_KEYS}`);
  if (t.fields.join() !== PUBLIC_ROW_FIELDS.join()) throw new Error("public table fields changed");
  if (Object.keys(t.alloc).join() !== "QB,RB,WR,TE") throw new Error(`${t.cell}: alloc positions`);
  for (const a of Object.values(t.alloc)) {
    if (Object.keys(a).join() !== ALLOC_FIELDS.join() || !Object.values(a).every(oneDp)) throw new Error(`${t.cell}: bad alloc`);
  }
  if (Object.keys(t.bench_share).join() !== BENCH_SHARE_KEYS.join() || !Object.values(t.bench_share).every(oneDp)) {
    throw new Error(`${t.cell}: bad bench_share`);
  }
  for (const r of t.rows) {
    const ok = r.length === PUBLIC_ROW_FIELDS.length && Number.isInteger(r[0]) && finite(r[1]) && TIERS.has(r[2])
      && (r[3] === null || finite(r[3])) && ["h", "m", "l"].includes(r[4]) && [r[5], r[6], r[7], r[9]].every(oneDp)
      && (r[8] === 0 || r[8] === 1);
    if (!ok) throw new Error(`${t.cell}: bad public row ${JSON.stringify(r)}`);
  }
}

function publicGrid(loaded, cells, today) {
  const def = publicTable(loaded, parseCell(DEFAULT_CELL), today, false);
  const calendar = contentWeekForDay(today.slice(0, 10));
  const week = def.week;
  const ddfBasis = runCell(loaded, parseCell(DEFAULT_CELL), today).pipeline.ddfBasis || "charts";
  return { v: SCHEMA, build: loaded.build, as_of: loaded.asOf, week, prior_week: Number.isInteger(week) ? week - 1 : null,
    held: Number.isInteger(week) && Number.isInteger(calendar) && week < calendar, stamp: null, cells,
    mkt_basis: MARKET_BASIS.basis, notice: MARKET_BASIS.notice, ddf_basis: ddfBasis };
}
const DEFAULT_CELL = "ppr-12-sf0-q1w2f1-b7";

// Every QB/RB/WR/TE player the site knows (name, position, team only), not just the ones a table lists: an override on
// a player priced at 0 everywhere still applies, as on the full site (review of #1396).
// The roster status a card may name, or null: values-chart.js rosterNote()'s rule. A status the bake inferred is a guess, so
// it is never shipped.
function offRosterStatus(p) {
  if (!p.roster_status || p.roster_status === "active_roster" || p.roster_status_inferred) return null;
  return p.roster_status_label ? String(p.roster_status_label) : null;
}
function playersFile(loaded, profile = "answers") {
  const rows = [], open = profile === "public";
  for (const p of loaded.bundle.players) {
    const key = Number(p.player_key);
    if (!Number.isInteger(key) || !POSITIONS.has(p.pos)) continue;
    const row = [key, String(p.name || ""), p.pos, String(p.team || "")];
    rows.push(open ? [...row, offRosterStatus(p)] : row);
  }
  rows.sort((a, b) => a[0] - b[0]);
  return { v: SCHEMA, build: loaded.build, fields: open ? PUBLIC_PLAYER_FIELDS : PLAYER_FIELDS, rows };
}

// The write-time schema check: exact keys, exact row shapes, numbers only where numbers belong.
function checkTable(t) {
  const keys = Object.keys(t);
  if (keys.join() !== TABLE_KEYS.join()) throw new Error(`table keys ${keys} != ${TABLE_KEYS}`);
  if (t.fields.join() !== ROW_FIELDS.join()) throw new Error("table fields changed");
  for (const r of t.rows) {
    if (r.length !== ROW_FIELDS.length || !Number.isInteger(r[0]) || typeof r[1] !== "number"
        || !(r[2] === null || typeof r[2] === "number") || !(r[3] === 0 || r[3] === 1)) {
      throw new Error(`${t.cell}: bad row ${JSON.stringify(r)}`);
    }
  }
}
function checkPlayers(p) {
  if (Object.keys(p).join() !== PLAYER_KEYS.join()) throw new Error("players keys changed");
  const open = p.fields === PUBLIC_PLAYER_FIELDS;
  for (const r of p.rows) {
    if (open && !(r[4] === null || OFF_ROSTER.has(r[4]))) throw new Error(`bad player status ${JSON.stringify(r)}`);
    if (r.length !== p.fields.length || !Number.isInteger(r[0]) || !POSITIONS.has(r[2])
        || typeof r[1] !== "string" || typeof r[3] !== "string") throw new Error(`bad player row ${JSON.stringify(r)}`);
  }
}

function parseArgs(argv) {
  const args = {};
  for (let i = 2; i < argv.length; i += 2) args[argv[i].replace(/^--/, "")] = argv[i + 1];
  return args;
}

// One worker's share: load the bundle once, write its tables, return the player keys they list.
function runCells(distDir, outDir, cellIds, today, profile = "answers", withPrior = false) {
  const loaded = loadBundle(distDir);
  const keys = [];
  const gridBasis = profile === "public" ? runCell(loaded, parseCell(DEFAULT_CELL), today).pipeline.ddfBasis || "charts" : null;
  for (const id of cellIds) {
    const t = profile === "public" ? publicTable(loaded, parseCell(id), today, withPrior, gridBasis) : table(loaded, parseCell(id), today);
    (profile === "public" ? checkPublicTable : checkTable)(t);
    t.rows.forEach((r) => keys.push(r[0]));
    writeFileSync(join(outDir, `${t.cell}.json`), JSON.stringify(t));
  }
  return keys;
}

async function main() {
  const args = parseArgs(process.argv);
  const distDir = resolve(args.dist || join(ROOT, "dist"));
  const today = process.env.TRADE_VALUE_TODAY || todayIso();
  const profile = args.profile || "answers";
  if (!["answers", "public"].includes(profile)) throw new Error(`unknown profile ${profile}`);
  const withPrior = profile === "public" && args.prior === "1";
  if (args["print-cell"]) {
    const loaded = loadBundle(distDir), c = parseCell(args["print-cell"]);
    const t = profile === "public" ? publicTable(loaded, c, today, withPrior) : table(loaded, c, today);
    (profile === "public" ? checkPublicTable : checkTable)(t);
    process.stdout.write(JSON.stringify(t));
    return;
  }
  const outDir = resolve(args.out || join(distDir, "answers/data"));
  mkdirSync(outDir, { recursive: true });
  const cells = (args.cells ? args.cells.split(",").map(parseCell) : allCells()).map(cellId);
  const started = Date.now();
  // Cells are independent; workers each load the bundle once (about 0.1 s of pipeline per cell).
  const n = Math.max(1, Math.min(Number(args.workers) || os.cpus().length, 8, cells.length));
  const chunks = Array.from({ length: n }, (_, i) => cells.filter((_, j) => j % n === i));
  const parts = await Promise.all(chunks.map((chunk) => new Promise((ok, fail) => {
    const w = new Worker(__filename, { workerData: { distDir, outDir, cells: chunk, today, profile, withPrior },
      execArgv: process.execArgv });
    w.once("message", ok);
    w.once("error", fail);
    w.once("exit", (code) => { if (code !== 0) fail(new Error(`answer_tables worker exited ${code}`)); });
  })));
  const listed = new Set(parts.flat());
  const loaded = loadBundle(distDir);
  const p = playersFile(loaded, profile);
  const known = new Set(p.rows.map((r) => r[0]));
  const missing = [...listed].filter((k) => !known.has(k));
  if (missing.length) throw new Error(`tables list players with no name: ${missing.slice(0, 5)}`);
  checkPlayers(p);
  writeFileSync(join(outDir, "players.json"), JSON.stringify(p));
  const grid = profile === "public" ? publicGrid(loaded, cells, today)
    // JEG-2102: the family DDF Value averages at the default cell, for the notice on /answers/ and the freshness page.
    : { v: SCHEMA, build: loaded.build, grid: GRID, cells: cells.length,
        ddf_basis: runCell(loaded, parseCell(DEFAULT_CELL), today).pipeline.ddfBasis || null };
  if (profile === "public" && Object.keys(grid).join() !== PUBLIC_GRID_KEYS.join()) throw new Error("public grid keys changed");
  writeFileSync(join(outDir, "grid.json"), JSON.stringify(grid));
  process.stderr.write(`answer_tables${profile === "public" ? " (public" + (withPrior ? ", prior" : "") + ")" : ""}: ` +
    `${cells.length} tables, ${p.rows.length} players, ${n} workers, ` +
    `${((Date.now() - started) / 1000).toFixed(1)} s\n`);
}

module.exports = { GRID, ROW_FIELDS, TABLE_KEYS, PLAYER_FIELDS, PUBLIC_PLAYER_FIELDS, offRosterStatus, PUBLIC_TABLE_KEYS, PUBLIC_ROW_FIELDS, PUBLIC_GRID_KEYS,
  ALLOC_FIELDS, BENCH_SHARE_KEYS, DEFAULT_CELL, cellId, parseCell, allCells, agreement, marketConsensus, marketNoise, MARKET_BASIS,
  loadBundle, publicTable, runCell, valueAboveWaivers };
if (!isMainThread) {
  parentPort.postMessage(runCells(workerData.distDir, workerData.outDir, workerData.cells, workerData.today,
    workerData.profile, workerData.withPrior));
} else if (require.main === module) {
  main().catch((e) => { process.stderr.write(`answer_tables: ${e.stack || e}\n`); process.exit(1); });
}
