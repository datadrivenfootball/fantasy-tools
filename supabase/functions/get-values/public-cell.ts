// JEG-2161: one public table (docs/public-build-spec.md section 4, the data/<cell>.json shape), from get-values' own
// pipeline. Two callers, one path: pipelines/answer_tables.cjs writes the grid's files with it, and the public endpoint's
// op=cell (handler.ts) answers one league with it. The rules moved here from answer_tables.cjs unchanged (JEG-1905,
// JEG-1992, JEG-2063, JEG-2079); docs/public-data.md has them. Pure functions, no Deno APIs.
//
// Only the letter, the mean or the noise ships: no source name, count or per-source value is in a table.

import { priorBlock } from "./analysis.ts";
import { type LineupDefaults, mapLeague, ROSTER_BOUNDS, SCORINGS, TEAM_OPTIONS } from "./league.ts";
import { type Bundle, buildPipelineInput, planWeek } from "./pipeline.ts";
import { agreementOf, benchSharePct, marketConsensusOf, projectionInputsOf } from "./public-profile.ts";

// deno-lint-ignore no-explicit-any
type Any = any;

export const SCHEMA = 1;
// Exact keys in order. mkt_sd is Q7 A's market noise column (Jeremy, 2026-12-10), added after the section 4 fields.
export const PUBLIC_TABLE_KEYS = ["v", "cell", "build", "as_of", "week", "fields", "alloc", "bench_share", "rows"];
export const PUBLIC_ROW_FIELDS = ["key", "ddf", "tier", "prior", "agr", "mkt", "vaw", "sd", "low", "mkt_sd"];
export const ALLOC_FIELDS = ["direct", "flex", "superflex", "bench", "lineup", "rostered"];
export const BENCH_SHARE_KEYS = ["QB", "RB", "WR", "TE", "overall"];
const TIERS = new Set(["starter", "bench", "waiver", null]);
// The trade charts value above waivers averages (ddf-engine.js CHARTS; get-values CHART_KEYS).
const CHART_KEYS = ["usatoday", "fantasycalc", "fantasypros", "cbs"];

/** A league as a cell. The grid's cells leave rb and te out: they are always 2 and 1 there. */
export interface Cell {
  scoring: string;
  teams: number;
  sf: number;
  qb: number;
  wr: number;
  flex: number;
  bench: number;
  rb?: number;
  te?: number;
}
/** The site files a table is priced from, and the build tag and date it carries. */
export interface Loaded {
  bundle: Bundle;
  build: string | null;
  asOf: string | null;
}
export interface PublicTable {
  v: number;
  cell: string;
  build: string | null;
  as_of: string | null;
  week: number | null;
  fields: string[];
  alloc: Record<string, Record<string, number | null>>;
  bench_share: Record<string, number | null>;
  rows: Any[][];
}

export const finite = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
export const round1 = (v: unknown): number | null => (finite(v) ? Math.round(v * 10) / 10 : null);
const mean = (vals: number[]) => vals.reduce((a, b) => a + b, 0) / vals.length;

/** The grid's id, and for a lineup with other RB or TE spots the same id with those spots in it (never a grid id). */
export function cellId(c: Cell): string {
  const rb = c.rb ?? 2, te = c.te ?? 1;
  const slots = rb === 2 && te === 1 ? `q${c.qb}w${c.wr}f${c.flex}` : `q${c.qb}r${rb}w${c.wr}t${te}f${c.flex}`;
  return `${c.scoring}-${c.teams}-sf${c.sf}-${slots}-b${c.bench}`;
}

export function league(c: Cell) {
  return { scoring: c.scoring, teams: c.teams,
    roster: { QB: c.qb, RB: c.rb ?? 2, WR: c.wr, TE: c.te ?? 1, FLEX: c.flex, SUPERFLEX: c.sf, BENCH: c.bench } };
}

/** The build tag in a built page, and a bundle's date without fractional seconds (every table carries both). */
export function buildTagOf(html: string): string | null {
  const m = html.match(/<meta name="trade-chart-build" content="([^"]*)">/);
  return m ? m[1] : null;
}
export function asOfOf(detail: Any): string | null {
  return typeof detail?.built_at === "string" ? detail.built_at.replace(/\.\d+/, "") : null;
}

/** The league mapping and week plan for a cell: the site's default week. */
export function planCell(bundle: Bundle, c: Cell, today: string) {
  const mapped = mapLeague(league(c), bundle.lineupConfig as { defaults?: LineupDefaults; content_week?: number | null } | null);
  return { mapped, plan: planWeek(bundle, mapped, null, today) };
}

/** One cell through get-values' own path (league mapping, week plan, pipeline input, pipeline). */
export function runCell(loaded: Loaded, c: Cell, today: string) {
  const { bundle } = loaded;
  const { mapped, plan } = planCell(bundle, c, today);
  if (!plan.ok) throw new Error(`${cellId(c)}: ${plan.error}`);
  const input = buildPipelineInput(bundle, mapped, plan);
  const pipeline = (bundle.ValueModel as Any).runValuePipeline({ ...input, basisConfig: null });
  return { mapped, plan, input, pipeline };
}
export const weekOf = (plan: Any): number | null => (Number.isInteger(plan.week) ? plan.week : null);

/**
 * Market noise (Q7 A): the standard error of the mean over Market Consensus's own inputs (the finder's valueNoise rule).
 * null where Market Consensus is null.
 */
export function marketNoise(r: Any, included: string[]): number | null {
  const vals = projectionInputsOf(r, included);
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
export function valueAboveWaivers(r: Any, ddfBasis = "charts"): number | null {
  const vorp = r.vorp || {};
  if (ddfBasis !== "projections") {
    // JEG-2079 (Jeremy, 2026-12-22, "Leave them out"): only the charts DDF Value's charts version averages (in the week
    // view, not on a red hold, a validation hold or a divergence exclusion), in CHART_KEYS order, so the sum is the
    // same as before when nothing is held.
    const charts = (r.ddfByVersion && r.ddfByVersion.charts && r.ddfByVersion.charts.sources) || [];
    const vals = CHART_KEYS.filter((k) => charts.includes(k)).map((k) => vorp[k]).filter(finite);
    return vals.length < 2 ? null : mean(vals);
  }
  const keys: string[] = (r.ddfByVersion && r.ddfByVersion.projections && r.ddfByVersion.projections.sources) || [];
  return keys.length < 2 ? null : mean(keys.map((k) => (finite(vorp[k]) ? vorp[k] : 0)));
}

function allocOf(pipeline: Any): Record<string, Record<string, number | null>> {
  const out: Record<string, Record<string, number | null>> = {};
  for (const pos of ["QB", "RB", "WR", "TE"]) {
    const a = (pipeline.allocation || {})[pos] || {};
    const src: Record<string, unknown> = { direct: a.dedicated, flex: a.flex, superflex: a.superflex, bench: a.bench,
      lineup: a.starters, rostered: a.rostered };
    out[pos] = Object.fromEntries(ALLOC_FIELDS.map((f) => [f, round1(src[f])]));
  }
  return out;
}

/** A cell's public table and the family its DDF Value averages ("charts" or "projections", JEG-2063). */
export function publicCell(loaded: Loaded, c: Cell, today: string, withPrior: boolean): { table: PublicTable; ddfBasis: string } {
  const { mapped, plan, input, pipeline } = runCell(loaded, c, today);
  let prior: Record<string, number> = {};
  if (withPrior) {
    const block = priorBlock(loaded.bundle, input, pipeline, plan.week, plan.served || {}, mapped.scoring) as Any;
    const series = block.series && block.series.ddf_value;
    if (block.available && series && series.available) prior = series.values || {};
  }
  const included: string[] = pipeline.included || [];
  const rows: Any[][] = [];
  for (const [pk, r] of Object.entries(pipeline.rows || {}) as [string, Any][]) {
    const v = r.ddfByVersion, blend = v && v.blended;
    if (!blend || !finite(blend.value)) continue;
    const chartsV = round1(v.charts && v.charts.value), projs = round1(v.projections && v.projections.value);
    const sd = chartsV !== null && projs !== null ? round1(Math.abs(chartsV - projs) / 2) : null;
    rows.push([Number(pk), blend.value, r.tier === undefined ? null : r.tier, finite(prior[pk]) ? prior[pk] : null,
      agreementOf(r), round1(marketConsensusOf(r, included)), round1(valueAboveWaivers(r, pipeline.ddfBasis)), sd,
      blend.count === 1 ? 1 : 0, round1(marketNoise(r, included))]);
  }
  rows.sort((a, b) => b[1] - a[1] || a[0] - b[0]);
  const table = { v: SCHEMA, cell: cellId(c), build: loaded.build, as_of: loaded.asOf, week: weekOf(plan),
    fields: PUBLIC_ROW_FIELDS, alloc: allocOf(pipeline), bench_share: benchSharePct(pipeline), rows };
  return { table, ddfBasis: pipeline.ddfBasis || "charts" };
}

const oneDp = (v: unknown) => v === null || (finite(v) && Math.abs(v * 10 - Math.round(v * 10)) < 1e-6);
/** Exact keys, exact row shapes, numbers only where numbers belong. Throws. */
export function checkPublicTable(t: PublicTable): void {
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

// ---- op=cell: the request ----

export const CELL_REQUEST_HELP = "op=cell takes scoring, teams, qb, rb, wr, te, flex, superflex and bench, and optionally " +
  "week and ddf_basis, each once.";
const SLOT_PARAMS: [string, string][] = [["qb", "QB"], ["rb", "RB"], ["wr", "WR"], ["te", "TE"], ["flex", "FLEX"],
  ["superflex", "SUPERFLEX"], ["bench", "BENCH"]];
const DDF_BASES = ["charts", "projections"];

export interface CellRequest {
  cell: Cell;
  /** What the page's own files say; the answer is refused when the endpoint is on another week or basis. */
  week: number | null;
  ddfBasis: string | null;
}

/**
 * Read an op=cell query. Every lineup spot must be given, once, as a whole number inside the range the pricing pipeline
 * itself takes (league.ts): mapLeague moves anything else to the nearest league it knows, which would be another
 * league's values under this league's name.
 */
export function readCellRequest(params: URLSearchParams): { ok: true; request: CellRequest } | { ok: false; error: string } {
  const bad = (error: string) => ({ ok: false as const, error });
  const known = new Set(["op", "scoring", "teams", "week", "ddf_basis", ...SLOT_PARAMS.map(([p]) => p)]);
  const seen = new Set<string>();
  for (const [k] of params) {
    if (!known.has(k) || seen.has(k)) return bad(CELL_REQUEST_HELP);
    seen.add(k);
  }
  const whole = (k: string) => (/^\d{1,2}$/.test(params.get(k) ?? "") ? Number(params.get(k)) : null);
  const scoring = params.get("scoring") ?? "";
  if (!SCORINGS.includes(scoring)) return bad(`scoring must be one of: ${SCORINGS.join(", ")}.`);
  const teams = whole("teams");
  if (teams === null || !TEAM_OPTIONS.includes(teams)) return bad(`teams must be one of: ${TEAM_OPTIONS.join(", ")}.`);
  const slots: Record<string, number> = {};
  for (const [param, key] of SLOT_PARAMS) {
    const [lo, hi] = ROSTER_BOUNDS[key], n = whole(param);
    if (n === null || n < lo || n > hi) return bad(`${param} must be a whole number from ${lo} to ${hi}.`);
    slots[key] = n;
  }
  let week: number | null = null;
  if (seen.has("week")) {
    week = whole("week");
    if (week === null || week < 1 || week > 22) return bad("week must be a whole number from 1 to 22.");
  }
  const ddfBasis = params.get("ddf_basis");
  if (ddfBasis !== null && !DDF_BASES.includes(ddfBasis)) return bad(`ddf_basis must be one of: ${DDF_BASES.join(", ")}.`);
  return { ok: true, request: { week, ddfBasis, cell: { scoring, teams, sf: slots.SUPERFLEX, qb: slots.QB, rb: slots.RB,
    wr: slots.WR, te: slots.TE, flex: slots.FLEX, bench: slots.BENCH } } };
}
