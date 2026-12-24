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
const FUNCTION = join(ROOT, "supabase/functions/get-values");
const { contentWeekForDay, todayIso } = require(join(FUNCTION, "pipeline.ts"));
const { windowChangeReason } = require(join(FUNCTION, "analysis.ts"));
const { agreementOf: agreement, marketConsensusOf: marketConsensus } = require(join(FUNCTION, "public-profile.ts"));
const { ALLOC_FIELDS, BENCH_SHARE_KEYS, PUBLIC_ROW_FIELDS, PUBLIC_TABLE_KEYS, SCHEMA, asOfOf, buildTagOf, cellId,
  checkPublicTable, marketNoise, publicCell, round1, runCell, valueAboveWaivers, weekOf } = require(join(FUNCTION, "public-cell.ts"));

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
// Allowlists: the only keys an answers table or the players file may carry.
const TABLE_KEYS = ["v", "cell", "build", "as_of", "week", "fields", "rows"];
const ROW_FIELDS = ["key", "ddf", "sd", "low"];
const PLAYER_KEYS = ["v", "build", "fields", "rows"];
const PLAYER_FIELDS = ["key", "name", "pos", "team"];
const POSITIONS = new Set(["QB", "RB", "WR", "TE"]);
// The public profile's grid.json, exact keys in order (a table's keys are in public-cell.ts).
// mkt_basis and notice: Jeremy 2026-12-11 (Market Consensus from projections, the switch said on the site), after the
// section 4 keys.
// ddf_basis: JEG-2063 (Jeremy 2026-12-22, "Under 2 charts"), the family DDF Value averages at the default cell ("charts" or
// "projections"); the public engine shows its own notice while it is "projections".
// prior_note: JEG-2109, why no change since last week is shown (the two weeks count games through different NFL weeks),
// else null; prior_week is null with it.
const PUBLIC_GRID_KEYS = ["v", "build", "as_of", "week", "prior_week", "held", "stamp", "cells", "mkt_basis", "notice",
  "ddf_basis", "prior_note"];
// JEG-1814: the public players file also says who is off an active roster, for the Find a player card. The label only, from
// this list (pipelines/lib/nfl_universe.py STATUS_LABELS without the active roster); no source is named.
const PUBLIC_PLAYER_FIELDS = [...PLAYER_FIELDS, "status"];
const OFF_ROSTER = new Set(["Practice squad", "Injured reserve", "Physically unable to perform list", "Reserve list", "Free agent"]);
// Market Consensus basis and the site notice (config/public_build/market_basis.json; Jeremy, 2026-12-11).
const MARKET_BASIS = JSON.parse(readFileSync(join(ROOT, "config/public_build/market_basis.json"), "utf8"));
if (MARKET_BASIS.basis !== "projections") throw new Error(`unknown Market Consensus basis ${MARKET_BASIS.basis}`);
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
  return { bundle: { detail, players, ValueModel, lineupConfig, history }, build: buildTagOf(html), asOf: asOfOf(detail) };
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

// ---- public profile (JEG-1905): the table itself is public-cell.ts, shared with the public endpoint's op=cell (JEG-2161) ----

function publicTable(loaded, c, today, withPrior, expectDdfBasis = null) {
  const { table: t, ddfBasis } = publicCell(loaded, c, today, withPrior);
  // JEG-2063: grid.json carries one ddf_basis (the default cell's) and the public notice reads it, so every cell
  // must be on that same basis or the notice would be wrong for it.
  if (expectDdfBasis !== null && ddfBasis !== expectDdfBasis) {
    throw new Error(`${c.id || JSON.stringify(c)}: ddf_basis ${ddfBasis} != grid ${expectDdfBasis}`);
  }
  return t;
}

function publicGrid(loaded, cells, today) {
  const def = publicTable(loaded, parseCell(DEFAULT_CELL), today, false);
  const calendar = contentWeekForDay(today.slice(0, 10));
  const week = def.week;
  const { pipeline } = runCell(loaded, parseCell(DEFAULT_CELL), today);
  const ddfBasis = pipeline.ddfBasis || "charts";
  const priorNote = Number.isInteger(week) ? windowChangeReason(loaded.bundle, week, pipeline.included || []) : null;
  return { v: SCHEMA, build: loaded.build, as_of: loaded.asOf, week,
    prior_week: Number.isInteger(week) && !priorNote ? week - 1 : null,
    held: Number.isInteger(week) && Number.isInteger(calendar) && week < calendar, stamp: null, cells,
    mkt_basis: MARKET_BASIS.basis, notice: MARKET_BASIS.notice, ddf_basis: ddfBasis, prior_note: priorNote };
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
