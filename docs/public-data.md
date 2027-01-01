# Public build data (JEG-1905)

What the public build ships as data, and how it is made. The spec is `docs/public-build-spec.md` section 4 (approved
2026-12-10, Jeremy picked A on Q1-Q8). This page records how PR B implements it and the calls made where the spec left
room.

## Files

Written to `dist-public/data/` by `pipelines/build_public_data.py` (gitignored output). The private `dist/` is never
written.

| File | Keys, in order | Rows |
|---|---|---|
| `grid.json` | `v, build, as_of, week, prior_week, held, stamp, cells, mkt_basis, notice, ddf_basis, prior_note` | `cells` is the list of the 1,728 cell ids; `mkt_basis` and `notice` come from `config/public_build/market_basis.json`; `ddf_basis` is `"charts"` or `"projections"`, the family DDF Value averages at the default cell (JEG-2063); `prior_note` says why no change since last week is shown (the two weeks' projections end at different NFL weeks, JEG-2109), and then `prior_week` is null and the page ignores the rows' `prior`; otherwise null |
| `players.json` | `v, build, fields, rows` | `key, name, pos, team` (same as answers), `status` (JEG-1814: the roster status the Find a player card names, such as `Injured reserve`; null for an active or unknown one, and for one the bake inferred) |
| `<cell>.json` | `v, cell, build, as_of, week, fields, alloc, bench_share, rows` | `key, ddf, tier, prior, agr, mkt, vaw, sd, low, mkt_sd` |

- One row per priced player (DDF Value is a number), zero and negative values included, so the public player list
  equals the private engine's. About 680 rows, 30 KB (7 KB gzipped) per cell; 54 MB for the whole grid.
- `alloc` = `{QB|RB|WR|TE: {direct, flex, superflex, bench, lineup, rostered}}` from the pipeline's `allocation`
  (`dedicated` is `direct`, `starters` is `lineup`), at 1 dp.
- `bench_share` = `{QB, RB, WR, TE, overall}` as a **percent at 1 dp** (6.9 means 0.069). See "Calls" below.
- `held` = the week priced is older than the calendar's content week. `stamp` is null (v9: pages show the week and
  the as-of date, as live does).

## How it is made

`pipelines/answer_tables.cjs --profile public --prior 1` (Q4 A: the same script, grid and pipeline path as `/answers/`,
whose output is unchanged). Per cell it runs get-values' own path (`league.ts` mapLeague, `pipeline.ts` planWeek and
buildPipelineInput, `value-model.js` runValuePipeline), then `analysis.ts` priorBlock for the week before. The table itself
is made in `get-values/public-cell.ts`, which the public endpoint's `op=cell` uses too (JEG-2161).

| Field | Rule | Precision |
|---|---|---|
| `ddf` | blended DDF Value | full (Q8 A) |
| `tier` | the pipeline row's tier (`starter`, `bench`, `waiver`, null), the page's `ddfTier` | text |
| `prior` | priorBlock `series.ddf_value.values` (null when that player or week has none) | full (Q8 A) |
| `agr` | player Agreement, below | `h`, `m`, `l` |
| `mkt` | Market Consensus, below | 1 dp |
| `vaw` | mean of the 4 charts' VORP (as `ddf-engine.js` record()); on the projections basis, the projection inputs' VORP; null under 2 inputs (JEG-1992) | 1 dp |
| `sd` | DDF noise, \|charts version − projections version\| / 2 (as answers). JEG-2081's implied 0 is in the projections version every week, so it moves `sd` with 2+ current charts too, when `ddf` does not move | 1 dp |
| `low` | 1 when one source is counted | 0/1 |
| `mkt_sd` | market noise, below | 1 dp |

**Player Agreement.** The inputs are the blend's own sources (`ddfByVersion.blended.sources`; the week rule already
left out every source on an older week, as for DDF Value), listed only (not estimated), at their league-adjusted
values. CV = population SD / |mean|. Under 0.09 High, under 0.16 Medium, else Low (Jeremy, 2026-11-27). Fewer than 2
inputs is Medium. A zero mean is Low.

**Market Consensus (Jeremy, 2026-12-11).** "We should use the projection sources instead of the trade value chart avg
and make it clear we switched on site". The mean of the projection sources' league-adjusted values at the cell: the
inputs of the projections version of DDF Value (`ddfByVersion.projections.sources`, `adjusted`). Only sources in this
week's run count (DDF's week rule leaves out a source on an older week), listed only. Fewer than 2 inputs: null,
because one source's value would ship as it is (about 150 of 680 players per cell on 2026-12-10). No trade chart
feeds it. `grid.json` says so: `mkt_basis: "projections"` and `notice`, a source-free sentence from
`config/public_build/market_basis.json` that the pages show (JEG-1908); the adapter serves both in `meta()`.

**Market noise (`mkt_sd`).** The standard error of the mean over the same projection inputs, the live finder's
`valueNoise` rule. Null where Market Consensus is null.

## Calls made in PR B (recorded on JEG-1905)

1. **Q7 A vs section 4.** Section 4's row list has no market-noise field; Q7 A ships one. The column is added as
   `mkt_sd`, after the section 4 fields, so section 4's list stays an exact prefix.
2. **Market Consensus basis (decided).** Live's "Trade chart average · indexed" (`values-chart.js` meanOf) averages
   only the charts with a value. Matching it failed the fingerprint check in a thin week (on 2026-12-10 only one chart
   was current, so the mean equalled its published reindexed column on 138 of 192 rows), and the v9 rule (always over
   4) read at a quarter of that chart. Jeremy moved it to the projection sources on 2026-12-11 (above). Under 2 inputs
   is null (judgment call, same leak reason). The notice says "trade value lists", not "trade charts", because the
   section 7 denylist bans "trade chart(s)" in public output.
3. **Bench share as a percent at 1 dp.** Q8 A puts every number but `ddf` and `prior` at 1 dp; a share at 1 dp is 0.1
   or 0.0. A percent at 1 dp keeps 3 decimals of the share (error at most 0.0005) and passes the 3-dp rule. The adapter
   divides by 100.
4. **Agreement CV uses the population SD**, and a zero mean is Low.
5. **`stamp` is null and `held` compares the week priced with the calendar's content week.**
6. **The adapter's trade method is `tradeAgreement`** (spec section 4) where v9 had `tradeConsensus`. Records keep v9's
   `consensus` and `perceived` field names, which the v9 page code reads.

## Public engine adapter

`app/next/ddf-engine-public.js`. Same `window.DDF.engine` API as v9's stand-in, without position emphasis, with
`tradeAgreement` and `status()`. `apply()` loads `data/<cell>.json` for the settings (cell id rule
`<scoring>-<teams>-sf<n>-q<n>w<n>f<n>-b<n>`, RB 2 and TE 1). Off-grid settings call the hook
`window.DDF.publicServer.cell({settings, week, ddfBasis})` (`op=cell`, `docs/public-endpoint.md`; null while no address is set) with status
`working` ("Working out the numbers", also `data-ddf-values` on `<html>` and a `ddf-values-state` event) and no values
meanwhile; a null answer leaves status `unavailable`. Trade Agreement comes only from `publicServer.agreement`.

It is not in `build_root_pages.ROOT_FILES` and `build_next_preview.PUBLIC_ONLY` keeps it out of `dist/next/`.

## Checks

- `pipelines/public_data_schema.py` `check_data_dir`: file allowlist, exact keys and rows, 1-dp rule outside `ddf` and
  `prior`, source and platform names, fingerprints (every table when built, none on a cache hit). JEG-1907's
  `public_privacy.py` wraps it.
- `tests/test_public_data_schema.py` (seeded bad variants), `tests/test_public_engine_parity.py` (runs
  `tests/node/public_engine_parity_check.cjs`: exact `ddf`, `tier`, `prior` against `tests/_edge_pipeline_runner.cjs
  --include prior --with-tiers 1` at 3 cells, API contract, off-grid hook, two mutants). Registry:
  `tests/registry/public_data.txt`.
- Cache: `build/public-cache/<key>/`, key = `build_answers_pages.cache_key(..., profile="public", extra_code=...)`.
  Uncached run about 90 s on the Mac (71 s node with prior, the rest the check); cached about 12 s.

## DDF Value basis (JEG-2063, Jeremy 2026-12-22)

Under 2 current trade charts DDF Value (`ddf`) is the projections version ("Under 2 charts"; the rule is in
`docs/methodology.md`). The tables need no new column: `ddf` already follows the engine. `grid.json` `ddf_basis` is the
default cell's family; while it is `"projections"` the public engine's `meta().ddfNotice` is a fixed, source-free
sentence ("trade value lists", not "trade charts", for the same scan reason as the Market Consensus notice) and site.js
shows it in every `[data-ddf-basis-notice]` element (Values under the intro, Learn's DDF Value term). Judgment call: the
basis is read at the default cell only; a cell whose current chart count differs from it would carry the other notice.
`vaw` still averages the charts' value above waivers (JEG-1992 is not changed by this).

## Value above waivers follows the DDF basis (JEG-1992, Jeremy 2026-12-22)

Jeremy, 2026-12-22, "Yes, use projections too": `vaw` uses the same family as `ddf`. On the charts basis it is
unchanged (the mean VORP of the four charts that have one), except that since JEG-2079 (Jeremy, 2026-12-22, "Leave them
out") a held chart is left out, as `ddf` does. On the projections basis it is the mean
VORP of the projections version's own inputs (`ddfByVersion.projections.sources`), the sources `ddf` averages then:
every current, not hidden projection that prices the position, one whose list does not reach him counting 0
(projections are never missing; lead 2026-12-22; in `ddf` too since JEG-2081, Jeremy 2026-12-22, "Count it as 0"; a player
Razzball drops keeps his last number for 3 days first, JEG-2174). A projection held for
him (Razzball's `rz_held`, JEG-555, JEG-611; nobody since JEG-2190) is skipped, not 0, and so is one whose holds are unknown
(docs/methodology.md, JEG-1992).
Under 2 inputs it is null (the Market Consensus rule; lead's pick 2026-12-22), which on the projections basis means
fewer than 2 current projections list him or count 0 for him. On the 2026-12-16 build over 41 cells: 0 of 28,208 rows null
(6,765 under the per-row count this replaced). `answer_tables.cjs` `valueAboveWaivers(r, pipeline.ddfBasis)`,
`ddf-engine.js` `record()` and `value_reference.value_above_waivers` are the twins. Before it, a 1-chart week shipped
that chart's VORP (FantasyCalc on week 15) and a 0-chart week shipped `vaw` null for everyone.

The data check also fits lines (option A of the 2026-12-17 analysis): `public_data_schema.linear_fit_findings` fails a
cell when `mkt`, `vaw`, `sd` or `mkt_sd` is, at one position, a near-exact linear transform of one source column
(R^2 >= 0.9999 over 10 or more players both price, zeros left out). The exact-match test misses that case: a factor and
an offset per position is all `vaw` was. `build_public_data` passes the bundle's columns at full precision
(`source_columns(bundle, digits=None)`): rounded to 1 dp, a points-per-game list hides a transform (R^2 about 0.9996).
`ddf` and `prior` are not fitted: DDF Value is piecewise in a source, and its thin-week risk is the accepted one (spec
decision 1). Measured on the 2026-12-16 build (week 15, 1 current chart) over 41 cells: the old `vaw` fails it in
every cell (R^2 0.999998 against FantasyCalc at every position); the new one passes with a highest R^2 of 0.983
(`mkt` 0.974, `sd` 0.971). It adds about 0.02 s per cell, about 30 s over the full grid.
