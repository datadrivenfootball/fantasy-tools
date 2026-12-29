// JEG-1906: the public profile of a get-values answer (docs/public-build-spec.md section 6, docs/public-endpoint.md).
// Pure functions, no Deno APIs: handler.ts (get-values-public) and the node checks import this file.
//
// The public answer is a field projection of the private one: the same pipeline run, the same DDF Value, tier,
// overrides and injury flag, plus the two public fields the public site's grid ships (Agreement and Market
// Consensus, public-cell.ts). Nothing here names an input: no source keys, counts,
// families, reasons or published numbers, in a field or in any message.

// deno-lint-ignore no-explicit-any
type Any = any;

/** The include values the public endpoint accepts (DDF only). charts and audit are private. */
export const PUBLIC_INCLUDES = ["series", "prior"];

// Player Agreement cutoffs on the coefficient of variation (Jeremy, 2026-11-27): under 0.09 High, under 0.16 Medium.
// pipelines/answer_tables.cjs prices the public grid with this function too (public-cell.ts).
const AGREEMENT_HIGH = 0.09;
const AGREEMENT_MEDIUM = 0.16;
const AGREEMENT_WORD: Record<string, string> = { h: "high", m: "medium", l: "low" };

const finite = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;
const round1 = (v: unknown): number | null => (finite(v) ? Math.round(v * 10) / 10 : null);

/**
 * Player Agreement letter (h, m, l): how closely the inputs DDF Value used agree. The blend's own inputs (the week
 * rule already left out every input on an older week), listed only, at their league-adjusted values. CV = population
 * SD / |mean|. Fewer than 2 inputs is m; a zero mean is l.
 */
export function agreementOf(r: Any): "h" | "m" | "l" {
  const blend = (r && r.ddfByVersion && r.ddfByVersion.blended) || {};
  const est = (r && r.estimated) || {}, adjusted = (r && r.adjusted) || {};
  const vals = ((blend.sources || []) as string[]).filter((k) => !est[k] && finite(adjusted[k])).map((k) => adjusted[k] as number);
  if (vals.length < 2) return "m";
  const m = mean(vals);
  if (m === 0) return "l";
  const cv = Math.sqrt(mean(vals.map((v) => (v - m) * (v - m)))) / Math.abs(m);
  return cv < AGREEMENT_HIGH ? "h" : cv < AGREEMENT_MEDIUM ? "m" : "l";
}

/**
 * The inputs Market Consensus averages: the projections version of DDF Value's own, only those in this week's run,
 * listed only (unlike DDF Value, JEG-2081, an unlisted one is skipped, not 0), at their league-adjusted values.
 */
export function projectionInputsOf(r: Any, included: string[]): number[] {
  const proj = (r && r.ddfByVersion && r.ddfByVersion.projections) || {};
  const est = (r && r.estimated) || {}, adjusted = (r && r.adjusted) || {};
  return ((proj.sources || []) as string[])
    .filter((k) => included.includes(k) && !est[k] && finite(adjusted[k])).map((k) => adjusted[k] as number);
}

/**
 * Market Consensus (Jeremy, 2026-12-11: "use the projection sources instead of the trade value chart avg"): the mean of
 * projectionInputsOf. null with fewer than 2, because one input's value would ship as it is. Unrounded; the answer
 * rounds it to 1 dp.
 */
export function marketConsensusOf(r: Any, included: string[]): number | null {
  const vals = projectionInputsOf(r, included);
  return vals.length < 2 ? null : mean(vals);
}

/** Bench share per position as a percent at 1 dp, as the public grid ships it (docs/public-data.md, call 3). */
export function benchSharePct(pipeline: Any): Record<string, number | null> {
  const b = (pipeline && pipeline.benchShare) || {};
  return Object.fromEntries(["QB", "RB", "WR", "TE", "overall"].map((k) => [k, finite(b[k]) ? round1(b[k] * 100) : null]));
}

/** "Data Driven Football values", with the public site's address once it is set (DDF_PUBLIC_SITE_URL). */
export function publicAttribution(siteUrl: string | null | undefined): string {
  const url = String(siteUrl ?? "").trim().replace(/\/+$/, "");
  return url ? `Data Driven Football values — ${url}/` : "Data Driven Football values";
}

/**
 * A request the public endpoint refuses before anything is loaded, or null. basis and split pick inputs, so they
 * are private, whether given at the top level or inside the league section (mapLeague reads league.split as
 * setting.ddf_split; league.basis is read by nothing today and is refused so it never can be); include takes
 * series and prior only. The other league fields (scoring, teams, roster, bso, shares, weeks, inj, conf) are the
 * caller's league, not a choice of inputs.
 */
export function publicRequestError(
  raw: { basis: unknown; split: unknown; include: unknown; league?: Record<string, unknown> | null },
): string | null {
  const given = (v: unknown) => v !== null && v !== undefined && v !== "";
  const league = raw.league && typeof raw.league === "object" ? raw.league : {};
  if (given(raw.basis) || given(league.basis)) {
    return "basis is not available on this endpoint. Data Driven Football values follow one method.";
  }
  if (given(raw.split) || given(league.split)) return "split is not available on this endpoint.";
  if (given(raw.include)) {
    const parts = String(raw.include).split(",").map((s) => s.trim()).filter(Boolean);
    if (parts.some((p) => !PUBLIC_INCLUDES.includes(p))) {
      return `invalid include. Use a comma list of: ${PUBLIC_INCLUDES.join(", ")}.`;
    }
  }
  return null;
}

/** What to say while DDF Value is on projections (JEG-2063), null otherwise. For the site's default week it is the public
 * site's own sentence (ddf-engine-public.js basisText page). A week asked for can be on projections while the default
 * week is not, so there it speaks of that week only. It names no input and no count. */
export function publicBasisNote(basis: unknown, week: number | null, defaultWeek: number | null): string | null {
  if (basis !== "projections") return null;
  return week === null || defaultWeek === null || week === defaultWeek
    ? "DDF Value is based on projections right now. Too few weekly trade value lists are still publishing."
    : `DDF Value for Week ${week} is based on projections. Too few weekly trade value lists cover that week.`;
}

/** A week with no values: the weeks there are, never what is missing. */
export function publicWeekError(week: number | null, weeks: number[], defaultWeek: number | null): string {
  const list = weeks.length ? weeks.join(", ") : "none";
  return `Week ${week ?? "asked for"} has no values at this setting. Weeks available: ${list}` +
    (defaultWeek === null || defaultWeek === undefined ? "." : ` (default ${defaultWeek}).`);
}

/** An ov the link reader could not read: what ov takes, never the reader's own wording (it lists inputs for basis). */
export function publicOvError(): string {
  return "could not read ov. ov is <player_key>:<value> or <player_key>:+<delta>, comma separated, as a share link writes it.";
}

/** A failure inside the function: no message (it can carry an address or a file name). */
export function publicInternalError(): Record<string, unknown> {
  return { error: "internal error" };
}

/** The prior week block the public answer reads (analysis.ts priorBlock's shape, DDF Value only). */
interface PriorLike {
  available: boolean;
  prior_week: number | null;
  series?: Record<string, { available: boolean; values?: Record<string, number> }>;
}

export interface PublicExtras {
  attribution: string;
  /** include=series: overrideSeries(seriesBlock(...)), {player_key: {series: value}}; only ddf_value is read. */
  series?: Record<string, Record<string, number>> | null;
  /** include=prior: priorBlock(...); only series.ddf_value is read. */
  prior?: PriorLike | null;
}

/**
 * The public answer from the private one (formatResponse without charts) and the run that priced it. Every key is
 * listed here; anything the private answer adds later stays out until it is added on purpose (the allowlist test,
 * tests/test_public_endpoint_privacy.py, fails on any key that is not on its list).
 */
export function publicBody(base: Any, pipeline: Any, extras: PublicExtras): Record<string, unknown> {
  const rows = (pipeline && pipeline.rows) || {};
  const included: string[] = (pipeline && pipeline.included) || [];
  const priorSeries = extras.prior && extras.prior.available ? extras.prior.series?.ddf_value : null;
  const priorValues = priorSeries && priorSeries.available ? priorSeries.values ?? {} : {};
  const players = ((base.players || []) as Any[]).map((p) => {
    const r = rows[String(p.player_key)];
    const out: Record<string, unknown> = {
      player_key: p.player_key, name: p.name, pos: p.pos, value: p.value, tier: p.tier,
    };
    if (p.override !== undefined) {
      out.override = p.override;
      out.pipeline_value = p.pipeline_value;
    }
    if (p.injury) {
      const f = p.injury;
      out.injury = { status: f.status, label: f.label, level: f.level, ...(f.body ? { body: f.body } : {}) };
    }
    out.agreement = AGREEMENT_WORD[agreementOf(r)];
    out.market_consensus = round1(marketConsensusOf(r, included));
    if (extras.prior) out.prior = round1(priorValues[String(p.player_key)]);
    return out;
  });
  const vc = base.value_context || {};
  const body: Record<string, unknown> = {
    attribution: extras.attribution,
    as_of: base.as_of ?? null,
    setting: base.setting,
    league_custom: base.league_custom ?? [],
    week: base.week ?? null,
    default_week: base.default_week ?? null,
    weeks: base.weeks ?? [],
    value_context: {
      overrides: vc.overrides ?? {},
      overrides_applied: vc.overrides_applied ?? 0,
      overrides_not_priced: vc.overrides_not_priced ?? [],
    },
    // The same field the public grid ships (grid.json ddf_basis), and the sentence that goes with it. Never which inputs.
    ddf_basis: base.ddf_basis ?? null,
    ddf_basis_note: publicBasisNote(base.ddf_basis, base.week ?? null, base.default_week ?? null),
    players,
    bench_share: benchSharePct(pipeline),
  };
  if (extras.prior) body.prior_week = extras.prior.available ? extras.prior.prior_week : null;
  if (extras.series) {
    const ddf: Record<string, number> = {};
    for (const [pk, s] of Object.entries(extras.series)) {
      const v = round1(s && s.ddf_value);
      if (v !== null) ddf[pk] = v;
    }
    body.series = { ddf_value: ddf };
  }
  return body;
}
