// Node driver for the engine's source-neutral value pipeline (JEG-508).
//
// Usage:
//   node tests/value_pipeline_driver.js <value-model.js> <input.json> [--bench-share X] [--pie X]
//
// <input.json> is the worked-example shape (tests/fixtures/
// value_pipeline_worked_example.json): {setting, players, inputs: {src:
// {family, status, values}}}. Prints the pipeline result in the fixture's
// vocabulary (expected.* names) so a test or the lead's value_check can diff
// it field by field. Works for any setting and any sources, not only the
// fixture.
"use strict";
const fs = require("fs");
const path = require("path");

const args = process.argv.slice(2);
const ValueModel = require(path.resolve(args[0]));
const doc = JSON.parse(fs.readFileSync(args[1], "utf8"));
const setting = Object.assign({}, doc.setting);
const bsFlag = args.indexOf("--bench-share");
if (bsFlag !== -1) setting.bench_share = Number(args[bsFlag + 1]);
// JEG-969: promotion model flag. The engine's PROMOTION_MODEL_ENABLED master
// switch is off since JEG-1142, so these flags change nothing while it is off.
// --promotion-model forces on, --no-promotion-model forces off.
if (args.indexOf("--promotion-model") !== -1) setting.promotion_model = true;
if (args.indexOf("--no-promotion-model") !== -1) setting.promotion_model = false;
// MR-28 / JEG-969: flex bench seats flag (off by default).
// --flex-bench-seats forces on, --no-flex-bench-seats forces off.
if (args.indexOf("--flex-bench-seats") !== -1) setting.flex_bench_seats = true;
if (args.indexOf("--no-flex-bench-seats") !== -1) setting.flex_bench_seats = false;
// JEG-1044: --basis '<json>' is the reader's value basis ({mode, source?,
// sources?, weights?}); --overrides '<json>' is {playerKey: value}, applied
// to the blended and projections DDF entries after the pipeline with the same
// ValueModel.applyDdfOverride the widget uses.
// JEG-1188: --setting '<json>' merges into the setting (league_rostered,
// bench_level, ...), applied after any --variant setting_change.
const settingFlag = args.indexOf("--setting");
const settingExtra = settingFlag !== -1 ? JSON.parse(args[settingFlag + 1]) : null;
const basisFlag = args.indexOf("--basis");
const basisConfig = basisFlag !== -1 ? JSON.parse(args[basisFlag + 1]) : (doc.basisConfig || null);
const ovFlag = args.indexOf("--overrides");
const valueOverrides = ovFlag !== -1 ? JSON.parse(args[ovFlag + 1]) : {};
// --variant <name>: a fixture variant with lineup parameters (JEG-536,
// expected starts): its `lineup` and `setting_change` apply.
const varFlag = args.indexOf("--variant");
let lineup = null;
if (varFlag !== -1) {
  const variant = doc[args[varFlag + 1]];
  if (!variant) throw new Error(`no variant ${args[varFlag + 1]}`);
  lineup = variant.lineup || null;
  Object.assign(setting, variant.setting_change || {});
}
if (settingExtra) Object.assign(setting, settingExtra);

const sources = {};
Object.entries(doc.inputs || doc.sources).forEach(([key, s]) => {
  sources[key] = {family: s.family, status: s.status, values: s.values, label: s.label || key};
});
// JEG-1745: --pie X passes an explicit league total (input.pie); absent = the
// engine's pie for setting.pie_basis (default 200 x teams; "per_slot_28" =
// 28 x teams x starting slots). --setting '{"pie_basis": null}' takes the default.
const pieFlag = args.indexOf("--pie");
const pie = pieFlag !== -1 ? Number(args[pieFlag + 1]) : undefined;
const result = ValueModel.runValuePipeline({
  setting, players: doc.players, sources,
  included: doc.included, compositeInputs: doc.compositeInputs, basisConfig, lineup,
  ...(pie !== undefined ? {pie} : {}),
});

const intKeys = (keys) => keys.map(Number);
const out = {
  version: result.version,
  included: result.included,
  pie: result.pie,
  bench_share_applied: result.benchShareApplied,
  method: result.method,
  chart_sigma: result.chartSigma
    ? Object.fromEntries(Object.entries(result.chartSigma).map(([p, c]) => [p, c.sigma_rel])) : null,
  bench_share_readout: result.benchShare ? {QB: result.benchShare.QB, RB: result.benchShare.RB,
    WR: result.benchShare.WR, TE: result.benchShare.TE, overall: result.benchShare.overall,
    override: result.benchShare.override, fill_in_share: result.benchShare.fillInShare} : null,
  mean_ppg: result.meanPpg,
  allocation: result.allocation,
  // JEG-1335: the seat mix, when the run blended more than one allocation.
  ...(result.allocationMix ? {allocation_mix: result.allocationMix,
    allocation_expected: result.allocationExpected} : {}),
  slot_fill_mean_ppg: result.slotFill,
  fill_sets: Object.fromEntries(Object.entries(result.fillSets).map(([p, ks]) => [p, intKeys(ks)])),
  starter_mix_mean: result.starterMixMean,
  bench_mix_mean: result.benchMixMean,
  ddf_weights: result.ddfWeights,
  // JEG-1569: the charts-only split prices the projections on their own weights (absent on "all").
  ...(result.ddfSplit !== undefined ? {ddf_split: result.ddfSplit, ddf_weights_projections: result.ddfWeightsProjections} : {}),
  group_budgets: result.budgets,
  default_ranking: intKeys(result.defaultRanking),
  sources: {},
  indexed: {},
  rows: {},
};
Object.entries(result.sources).forEach(([src, o]) => {
  const positions = {};
  Object.entries(o.positions).forEach(([pos, p]) => {
    const ratios = {};
    Object.entries(p.estimates).forEach(([k, e]) => {
      const peers = {};
      Object.entries(e.peers).forEach(([peer, r]) => {
        peers[peer] = {usable: r.usable, fit_players: intKeys(r.fitPlayers), num: r.num, den: r.den,
          ratio: r.ratio, peer_native: r.peerNative, estimate: r.estimate};
      });
      const rec = {peers, cap: e.cap, path: e.path, raw: e.raw, value: e.value, capped: e.capped,
        reason: e.reason};
      if (e.curve) {
        rec.curve = {points: intKeys(e.curve.points), mean_ppg: e.curve.meanPpg, kind: e.curve.kind};
        if (e.curve.kind === "ols") { rec.curve.slope = e.curve.slope; rec.curve.intercept = e.curve.intercept; }
      }
      ratios[k] = rec;
    });
    positions[pos] = {dedicated: p.dedicated, superflex: p.superflex, flex: p.flex, bench: p.bench,
      starters: p.starters, rostered: p.rostered, listed: p.listed, extended: p.nEstimated > 0,
      imputation_ratios: p.nEstimated > 0 ? ratios : null, waiver_value: p.waiver,
      starter_line: p.starterLine, method: p.method, avail: p.avail, bands: p.bands,
      lineup: p.lineup ? {n_per_team: p.lineup.nPerTeam, sigma_rel: p.lineup.sigmaRel,
        sigma_floor: p.lineup.sigmaFloor, m: p.lineup.m} : null};
    // JEG-1188: a loaded league's counts and replacement line.
    if (p.replacement !== undefined) {
      ["replacement", "replacement_key", "held", "reserve", "bench_basis", "modeled_starters"]
        .forEach(f => { positions[pos][f] = p[f]; });
    }
  });
  const playersOut = {};
  Object.entries(o.players).forEach(([k, r]) => {
    playersOut[k] = {pos: r.pos, native: r.native, imputed: r.estimated, rank: r.rank, role: r.role,
      vorp: r.vorp, bench_slice: r.benchSlice, starter_slice: r.starterSlice, adjusted: r.adjusted,
      vorp_display: r.vorpDisplay, lineup_share: r.lineupShare, start_worthy: r.startWorthy};
  });
  out.sources[src] = {family: o.family, status: o.status, positions, groups: o.groups,
    total_vorp: o.totalVorp, surplus_total: o.surplusTotal, players: playersOut, weights: o.weights, starter_mix: o.starterMix,
    bench_mix: o.benchMix, rates: o.rates, unfunded_moved: o.unfundedMoved,
    unfunded_groups: o.unfundedGroups, vorp_display_factor: o.vorpFactor};
});
Object.entries(result.indexed).forEach(([src, ix]) => {
  const values = {};
  Object.entries(result.rows).forEach(([k, row]) => { values[k] = row.indexed[src]; });
  out.indexed[src] = {factor: ix.factor, shared_players: ix.sharedPlayers, ddf_total: ix.ddfTotal,
    native_total: ix.nativeTotal, values};
});
Object.entries(result.rows).forEach(([k, row]) => {
  const has = Object.prototype.hasOwnProperty.call(valueOverrides, k);
  // (A pre-JEG-1044 engine, used to pin the default path, has no overlay.)
  if (typeof ValueModel.applyDdfOverride !== "function") return;
  // JEG-1073: an override replaces the blended DDF Value only; the projections
  // version is a separate alternate and is not overridden.
  // JEG-1058: the override is passed as the reader set it: a number is an
  // absolute value, {type: "adjustment", delta} an adjustment.
  ["blended"].forEach((v) => {
    ValueModel.applyDdfOverride(row.ddfByVersion[v], has ? valueOverrides[k] : null);
  });
});
out.basis = result.basis;
const ddf = (e) => ({value: e.value, count: e.count, low_confidence: e.lowConfidence, sources: e.sources,
  reason: e.reason, overridden: !!e.overridden, pipeline_value: e.pipelineValue === undefined ? e.value : e.pipelineValue});
Object.entries(result.rows).forEach(([k, row]) => {
  out.rows[k] = {name: row.name, pos: row.pos, adjusted: row.adjusted, vorp_vs_waivers: row.vorp,
    estimated: row.estimatedPath, estimated_reason: row.estimated, reasons: row.reasons,
    ddf_blended: ddf(row.ddfByVersion.blended), ddf_charts: ddf(row.ddfByVersion.charts),
    ddf_projections: ddf(row.ddfByVersion.projections), indexed: Object.fromEntries(
      Object.entries(row.indexed).filter(([src]) => result.sources[src].family === "chart")),
    ddf_tier: row.tier, mean_ppg: row.meanPpg, lineup_share: row.lineupShare, start_worthy: row.startWorthy};
});
process.stdout.write(JSON.stringify(out));
