# Math audit inventory (JEG-1997, part of JEG-1575)

Read-only map of every computation that turns sources into DDF Value and into
the numbers the pages show. For each step it lists where the code lives, the
`docs/methodology.md` section it implements, the tests that pin it, and the
independent comparison that would verify it. Gaps are flagged at the end, then
the checks to run first, in order.

- **Mapped at:** `origin/main` `cc3ff7f` (2026-12-17). Line numbers are for
  that commit.
- **Scope:** code and checks only. No number here comes from live data, and
  no code, config or fixture was changed.
- **Why:** Jeremy, 2026-11-08 (JEG-1575): "run checks on all the math and
  logic (bench %, allocation by position, etc.). Make sure there is a method
  for comparison."

## How to read this

**The three implementations.** The pipeline (VP-0 to VP-8) is written three
times on purpose (methodology "Two Implementations"):

| Short name | File | Role |
| --- | --- | --- |
| **JS** | `app/trade-value-chart/assets/value-model.js`: `runValuePipeline` (L1323), whose `// --- VP-x` comments mark each step; driven by `curve-widget.js` `runPipeline` (L773) / `computePipeline` (L913) | Live browser engine |
| **Py** | `pipelines/value_reference.py`: `run_pipeline` (L1261), `Setting.result` (L2215) | Python reference. `make validate` diffs it against JS with `value-check-compare --strict` (0.05 on values) |
| **Spec** | `pipelines/spec_reference/value_pipeline.py`: `run_week` (L1014), `run` (L1419); live driver `pipeline_live.py` | Clean-room reference written from the methodology text. **Non-blocking** |

Two notes on these:

- The CLAUDE.md pointer to `app/v2/value-model.js` and `curve-widget.js` is
  stale. Both files live in `app/trade-value-chart/assets/`.
- The page-level math (rows 24 to 36) lives only in JS: `app/v2/finder.js`,
  `app/v2/waivers.js`, `app/next/ddf-opportunity.js`,
  `app/next/find-engine.js` and `app/next/ddf-league.js`. It has no Python or
  spec twin.

**Comparison codes** (the "Independent check" column):

| Code | Meaning |
| --- | --- |
| **CF** | Closed-form identity: an equation that must hold exactly, e.g. each source's Adjusted values sum to the pie |
| **FS** | Fresh implementation from the written spec, by someone who has not read the code |
| **3W** | Three-way parity: JS = Py = Spec on the same snapshot |
| **PI** | Property or invariant test (monotonicity, order preservation, symmetry, no missing value read as 0) |
| **BS** | Boundary sweep: 3 scorings × 8/10/12/14 teams × superflex 0/1 × QB-flex, plus thresholds at ±epsilon |
| **CS** | Comparison to the charts' own shares: DDF position shares against each published chart's own position split |

**"Gated"** means the test is in `make validate` (test-core shards,
`tests/registry/`, data-gate, value-check-compare) or in `make test-unit`, both
of which the local PR gate runs from `.github/workflows/`. "**Not gated**"
means the test file exists but no Makefile target, registry file, workflow or
`ci/` script runs it.

## A. The value pipeline (sources to DDF Value)

| # | Computation | JS (`value-model.js` unless noted) | Py (`value_reference.py`) | Spec (`spec_reference/`) | Methodology | Tests that pin it | Independent check |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Inputs, included set `I`, held sources (hidden from DDF but kept in the pool) | `runValuePipeline` "VP-1 included set" (L1337); v2 held predicate `heldReason` (`app/v2/v2.js` L117) | `Setting.state`, `section_hold`, `section_hold_level`, `freshness` | `value_pipeline.included_set`; `pipeline_live.eligibility`, `source_hidden` | VP-0, VP-1 (L91–196) | `test_spec_reference_value_pipeline` (amber/red hold, every projection held), `test_value_check`; held-chip renders | 3W on a fixture where each source is in turn held, missing and with no prior week; PI: a held source changes the pie and weights but never DDF Value |
| 2 | **Position split of starting seats**: dedicated, then superflex (whole seats), then flex by mean projected PPG with fractional seats (σ 0.75) | `vpAllocate` (L694), `vpSeatMix` (L546), `vpSeatSigma` (L599), `vpAllocationMix` (L610), `vpSoftSelect` (L436), `vpDecompose` (L484) | `allocate` (L314), `allocation_mix` (L410), `SEAT_SIGMA` | `value_pipeline.allocate` (L195), `allocation_mix` (L281) | VP-2.2, VP-2.2g (L207–339) | `test_fractional_seats`, `_engine`, `_pie`, `_stability`, `_worked_example`; `test_jeg1632_kdef_slots`; `test_superflex`; worked example `flex_contrast` | CF: seat counts sum to `T × (D + F + SF)` per allocation, and mix weights sum to 1; PI: fractional seats → whole seats as σ → 0; BS across superflex and QB-flex |
| 3 | **Bench seats and budgets in seat terms**: no league uses discounted-points selection (VP-2.2d); a loaded league uses its own rosters (VP-2.2d2); D'Hondt only with `flex_bench_seats=false` | `vpBenchSeats` (L247), `vpHardBench` (L526), `vpVorpBenchDiscount` (L403), `vpLeagueBench` (L333), `vpLeagueDepth` (L278), `vpLeagueCompleteness` (L353); `curve-widget.js` `leagueLevel` (L801) | `bench_seats` (L298), `allocate`; `pipelines/lib/roster_convention.py` | `value_pipeline.dhondt_bench` (L176); `value_model.dhondt`, `bench_alloc` | VP-2.2d, VP-2.2d2; `roster-convention-001` (`docs/decisions.md`) | `test_roster_convention`, `test_roster_convention_parity`, `test_two_qb_direction`, `test_league_levels_real`, `test_value_pipeline_engine` | CF: bench seats sum to `T × bench`; PI: a deeper bench never lowers a position's seat count; BS on 2-QB, where flex-filled weights are skipped |
| 4 | **Replacement level / waiver line `w_p`**: chart = first player past the rostered count; projection = mean of the 7 around that seat (JEG-1047); short list = last listed value | `vpWaiverBand` (L388), `vpReplacementWaiverIndex` (L323), in "VP-2 / VP-3 per source" (L1562) | `_waiver_value` (L951), `_source_lines` (L961) | `value_pipeline.price_source` (L628) | VP-2.3 (L340–354) | `test_waiver_band_line`, `test_value_reference_worked_example`, `test_spec_reference_value_pipeline`, `test_calibrate_feasible_floor` | 3W; FS of the 7-player band; BS at list length = rostered count ± 1 |
| 5 | **Fill-in estimates** for rosterable players a chart does not list (peer-ratio median, own-curve fallback, capped at the lowest listed) | `estimateFor` (L1487) | `_estimate` (L616) | `value_pipeline.estimate_player` (L359) | VP-2.4, OC-5 (L355–411) | `test_jeg1336_fill_in`, worked example (Quebec/Papa/Victor/Golf/Juliet cases), `test_spec_reference_value_pipeline` (`test_uncapped_estimate_is_caught`, `test_median_read_as_mean_is_caught`), `test_team_partners_estimates` | PI: an estimate never exceeds the chart's lowest listed value at the position; 3W; FS on a two-chart toy case |
| 6 | **Starter line `l_p`**: midpoint of the last starter and the first non-starter, floored at `w_p` | in VP-2 per source (L1562) | `_source_lines` | `price_source` | VP-2.5 (L412–420) | `test_roster_convention_parity`, `test_waiver_band_line`, `test_stash_signals` | CF: `w_p ≤ l_p`; 3W |
| 7 | **Value above waivers (VORP)** per player, and its display view | VP-2.6 per player; "VP-5 ... VORP display" (L1858) | `_source_lines`, `_price` (`vorp_display`) | `price_source`, `adjust_source` (L843) | VP-2.6 (L421–434), VP-5.6 (L588), ES-15.4 | `test_jeg38_raw_vorp_sources`, `test_view_invariants` (data-gate), `test_value_check` | PI: VORP is 0 at and below the waiver line, and order-preserving within a source and position; 3W |
| 8 | **Expected starts**: the lineup share of each level; chart sigma (`esChartSigma`); erf/normal and binomial kernels | `esPositionParts` (L1090), `esChartSigma` (L1008), `resolveLineupParameters` (L889), `esProbBand`, `esBandSurplus`, `esBinomialAtLeast` (L942–985) | `_expected_start_parts` (L793), `chart_sigma` (L743), `resolve_lineup` (L692); also `pipelines/expected_starts_model.py` | `value_pipeline.es_parts` (L534), `es_chart_sigma` (L482), `resolve_lineup` (L452) | ES-0 to ES-15 (L1044–1540) | `test_expected_starts_model`, `test_spec_reference_value_pipeline` (variant_expected_starts, `test_point_mass_level_is_caught`), `tests/_es_worked_example.py` | CF: `esErf` against `math.erf` to 1e-7 over a grid; PI: lineup share in [0,1] and non-increasing with depth; BS over the `config/lineup_parameters.json` options |
| 9 | **Bench share readout**: the bench tier's share of starts (a readout, not an input; one override) | `curve-widget.js` `benchShareReadout` (L2457), `setBenchShareOverride` (L2360) | `bench_share_readout` (L1438) | (via `pipeline_live`) | ES-14 (L1411) | `test_bench_share_readout_matches_reference` (engine vs `expected_starts_model`, 0.05 pp, 12 settings + 3 reader settings), `test_jeg103_bench_share_readout`, `rendered_gate/bench_share_readout_harness.mjs` | 3W including Spec (today it is JS vs Py only); CF: write down the readout's identity (ES-14 states it in words only) and test it on the worked example |
| 10 | Promotion/demotion model (**dormant**, `PROMOTION_MODEL_ENABLED = false` in all three) | `esApplyPromotionModel` (L1156) | `_apply_promotion_model` (L862) | `apply_promotion_model` (L590) | Methodology step table row "Expected starts" | None that runs it switched on | PI: with the flag off the output is byte-identical whatever is in `config/promotion_rates.json` |
| 11 | **Per-source mixes**: 8 group totals (position × starter/bench) → unit-free mix | "VP-2 / VP-3 per source" (L1562) | `_mixes` (L1056) | inside `ddf_weights` | VP-3 (L435–461) | `test_value_reference_worked_example` (`starter_mix_mean`, `bench_mix_mean`), `test_spec_reference_value_pipeline` (`test_scaling_a_chart_changes_nothing`) | CF: each mix sums to 1; PI: scaling a source by k leaves its mix unchanged |
| 12 | **Position split of DDF weights `W`**: charts-only split (JEG-1569), 2-QB native share, reader position shares | "VP-4 DDF weights" (L1735), `vpWeightsOver` (L1745), `vpDdfSplit` (L72), `usesTwoQbNativeShare` (L86) | `ddf_weights` (L1135), `two_qb_native_weights` (L1102), `resolve_ddf_split` (L1084) | `value_pipeline.ddf_weights` (L766), `two_qb_native_share` (L759) | VP-4 (L462–546), VP-4.4, VP-4.6 | `test_jeg1569_charts_only_split` (registry), `test_jeg1366_two_qb_native_share`, `test_two_qb_direction`, `test_projection_influence` (**not gated**) | CF: `W` sums to 1; **CS: DDF position shares against each published chart's own position split** (the core JEG-1575 ask); BS across superflex and QB-flex |
| 13 | **Fixed pie and budgets**: `Pie = 28 × T × (ΣD + F + SF)`, `b[g] = Pie × W[g]`, unfunded groups | "VP-5 budgets, rates, Adjusted" (L1858) | `League.pie` (L278), `_price` (L1200), `PIE_PER_STARTING_SLOT` | `Setting.pie` (L111), `adjust_source` | VP-5.1–5.3 (L549–567) | `test_fractional_seats_pie`, `test_spec_reference_value_pipeline` (`test_every_included_source_totals_the_pie`), `test_value_reference_worked_example` (`group_budgets`) | CF: pie by formula; Σ budgets = pie |
| 14 | **Rates and Adjusted values** `r_s[g] = b'_s[g]/G_s[g]` | L1858 block | `_price` | `adjust_source` | VP-5.4–5.5 (L568–587) | worked example (`sources.*.adjusted`), `test_spec_reference_value_pipeline` | **CF: each included source's Adjusted sums to the pie** (VP-5.6); PI: order-preserving within a source × position × role group |
| 15 | Rows and the row value of each source per view | "VP-6 rows" (L1921), `rowCell` (L1936) | `_rows` (L1543), `row_value` (L1466) | `row_value` (L877) | VP-6.1–6.2 (L605–616) | `test_main_table_engine_parity`, `test_values_page_engine_parity`, `test_row_missing_reasons` | PI: a player a source does not list is null, never 0 |
| 16 | **DDF Value averaging**: three versions; blended = equal-weight mean of the trade charts' Adjusted (JEG-1073); charts-only ignores the blend selection (JEG-930); weighted basis | VP-6 rows; `vpWeightedMean` (L1242), `vpNormalizeBasis` (L1215); `compositeValue` (L169) | `_ddf` (L1530), `_ddf_weighted` (L1512), `normalize_basis` (L1479), `DDF_FAMILY` | `ddf_version` (L923), `normalize_basis` (L889) | VP-6.3 (L617–701); "DDF Composite Value" (L1934) | `test_spec_reference_value_pipeline` (`test_charts_are_the_blend`, `test_projections_only_gives_null_blended`, `test_guard_catches_fallback_restored`), `test_basis_overrides` (registry), `test_value_check`, `test_ddf_composite_value` (render) | CF: `ddf_value` = mean of the included charts' Adjusted; PI: no chart in `I` → null, never projections |
| 17 | Reader per-player override (replaces `ddf_value` only, clamped 0–100) | `normalizeOverride` (L1277), `applyDdfOverride` (L1304) | `apply_value_overrides` (L1588) | `apply_value_overrides` (L986) | VP-6.3 (override paragraph) | `test_basis_overrides`, `tests/value_pipeline_driver.js` | 3W on clamp edges (-1, 0, 100, 101, NaN) |
| 18 | **Indexing**: one order-preserving factor per chart and setting; basis = displayed DDF Value | "VP-6.4 Indexed" (L2048) | `_indexed` (L1671) | `reindex_blended` (L1295); `value_model.one_factor` (L180) | VP-6.4 (L702–723); Three Views #3 | `test_rank_guard` + `pipelines/check_rank_guard.py` (data-gate), `test_per_source_rescale`, `test_spec_reference_value_pipeline` (`test_null_indexed_factor_nulls_whole_chart`) | **PI: zero rank inversions per chart × combo** (exists); CF: Indexed ÷ native is one constant per chart; 12-combo sweep (`fixedPieIndexed`) |
| 19 | Fractional-seat run blend: weight-average the runs of the allocation mix, then re-index | `vpBlend` (L652), `vpBlendRuns` (L2335), `vpBlendSourcePlayers` (L2263), `vpReindexBlended` (L2253) | `blend_values` (L452), `_blend_runs` (L574), `_blend_source_players` (L493), `_reindex_blended` (L555) | `blend` (L326), `_blend_weeks` (L1376), `blend_source_players` (L1314) | VP-2.2g | `test_fractional_seats_stability`, `test_fractional_seats_worked_example` (unit) | CF: with one allocation of weight 1 the blend is identical to the single run; PI: blended value lies between the runs' min and max |
| 20 | **Opportunity tiers per player** (Starter/Bench/Waiver; VP-7.3), slot fill, tier-zero noise | "VP-7 slot fill, tiers, ranking" (L2108), `vpAssignTiers` (L2197); `v2.js` `ddfTierFor` (L667) | `_tiers` (L1622), `TIER_ZERO` | `assign_tiers` (L1264) | VP-7.1–7.3 (L726–791) | `test_tier_zero_noise` (registry), `test_player_tags`, `test_ppg_tie_parity` (data-gate), worked example `ddf_tier` | PI: tier counts per position = slot-fill seats; BS on ties and values within 1e-9 of 0 |
| 21 | Default ranking (blended DDF desc, then tie rules) | `vpDefaultRanking` (L2222) | `run_pipeline` (`out["default_ranking"]`, L607) | `default_ranking` (L1285) | VP-7.4 | worked example `default_ranking`, `test_ppg_tie_parity` | 3W on a tie-heavy fixture |
| 22 | Player tags Start/Hold/Stash/Drop (`STASH_START_PROBABILITY` 0.25) | `app/trade-value-chart/assets/player-tags.js` `playerTag` (L30) | `player_tag` (L1652), `_player_tags` (L1665) | none | No VP section (the rule is in the `player-tags.js` header) | `test_player_tags` (JS = Py) | FS from a written rule; BS at P(start) = 0.25 ± ε |
| 23 | Weeks and the change since last week (each week with its own inputs and weights) | `valuePipelineDiagnostics` (L2385), `weekState` (L2449); `curve-widget.js` `weekPipeline` (L1015) | `History`, `history_entry` (L1919), `Setting.prior_result` (L2225) | `run` (prior arg), `pipeline_live.prior_natives` | VP-8 (L799–813); no blending weekly with ROS (AGENTS.md) | `test_week_history`, `test_value_check` (prior pair) | PI: the change = current − prior for each DDF version; never mixes the weeks' weights |

## B. Page numbers built on the rows (JS only)

All of these read the engine's rows. None has a Python or spec twin. Where a
test says "independent", it re-runs the **same JS modules** (`finder.js`,
`waivers.js`) in the same browser, so it proves wiring, not math.

| # | Computation | Where (file, function) | Rule source (no methodology section) | Tests that pin it | Independent check |
| --- | --- | --- | --- | --- | --- |
| 24 | **Best lineup and lineup value**: greedy fill QB/RB/WR/TE, then FLEX, then SUPERFLEX by value; starters, bench and total | `app/v2/finder.js` `pickStarters` (L413), `lineupValue` (L438), `rosterImpact` (L456) | JEG-890, JEG-1246 comments | `test_v2_finder_fit` (unit), `test_team_engine_parity`, `test_find_engine_parity` | **FS: an exact optimal-assignment solver** (brute force over small rosters) against the greedy fill. Greedy is not always optimal when a flex-eligible player is better used at a dedicated slot; PI: starters + bench + unplaced = total |
| 25 | **Market value** (third-party average): "Trade chart average" = mean of the compared charts, null if any is missing | `finder.js` `withChartAverage` (L447); private/public variants | JEG-1081; CLAUDE.md "Market = third-party average" | `test_find_engine_parity`, `test_team_engine_parity`, `node/connector_*_check.mjs` | CF: mean of the listed charts; PI: one missing chart → null, never a partial mean |
| 26 | **Bench weights and roster worth** = starters in full + Σ bench × bench weight (from the bench-share readout, row 9) | `finder.js` `benchWeights` (L1987), `rosterWorth` (L856), `netOf` (L724); `waivers.js` `worthChange` (L162), `marginalValue` (L93) | JEG-988, JEG-1558 header in `ddf-opportunity.js` | `test_ddf_opportunity` (worth = `waivers.js netOf`), `test_waivers_math`, `test_find_engine_parity`; `test_waiver_gain_basis` (**not gated**) | CF: with bench weight 0 worth = starter value, with 1 worth = total; FS in Python on synthetic rosters |
| 27 | **Value noise and the noise floor `tau`**: DDF uses \|charts − projections\|/2; Market uses the SE of the mean; `tau = max(0.05, z × √Σnoise²)` | `finder.js` `valueNoise` (L714), `teamFit` (L756) | JEG-1081 comments | `test_v2_finder_projection_noise`, `test_waivers_math`, `test_find_held_chart` | CF on hand rows; PI: tau ≥ 0.05; BS for one-source views (noise 0) |
| 28 | **Roster-improvement %** = 100 × Δworth ÷ worth before; null below 20 points; shown truncated toward zero; bands +1/−1/−3 | `finder.js` `rosterChangePct` (L865), `shownPct` (L843), `pctBand` (L848); wrapper `app/next/ddf-opportunity.js` `rosterImprovementPct` (L99) | Jeremy 2026-11-07 (JEG-1558), JEG-1639 | `test_ddf_opportunity` (bands, sign, MIN_BASE, mutation copies), `test_ddf_why`, `test_v2_finder_fit`; `test_natural_pct_agree` (**not gated**) | CF; BS at each band edge ±0.001 and at a base of 20 ± ε; PI: swapping sides flips the sign for one shared valuation |
| 29 | **Opportunity tiers per team**: best counted gain (trade or waiver, above tau) as a % of worth; none <3, marginal 3–6, medium 6–10, big ≥10 | `ddf-opportunity.js` `assess` (L125), `tierOf` (L72), `counted` (L124), `computeTeam` (L199) | Jeremy 2026-11-07; thresholds from one week of 3 half-PPR 12-team leagues (JEG-1562) | `test_ddf_opportunity` (2.9/3.0/5.99/6.0/9.99/10.0), `test_team_opportunity_render` | BS across scoring, teams and superflex (the open JEG-1562 calibration); PI: the tier is monotone in gain |
| 30 | **"Where to look"**: the starting slot furthest below the league median, on the Analyst charts | `ddf-opportunity.js` `whereToLook` (L140) | JEG-1558 header | **None** (no test names it) | CF on a 3-team hand fixture; PI: a slot the charts do not price is skipped, never 0 |
| 31 | **Natural fit** (both sides): lineup not weaker, total up past 0.05, real gain, construction OK, theirs not worse on their valuation, projections not declining | `finder.js` `teamFit` (L756), `viewNet` (L828), `naturalFit` (L934), `tradeFit` (L963), `rosterConstructionOk` (L729); `NATURAL_RULES` (L914) | Jeremy 2026-10-29 (JEG-1324), 2026-11-19/21 (Natural fit 2); `docs/decisions.md` | `test_v2_finder_fit`, `test_v2_finder_trifit`, `test_find_natural_fit2_render`, `test_jeg1213_logic`, `node/connector_fit_check.mjs`; `test_natural_pct_agree` (**not gated**) | FS of the rule list in Python over every pair in the league fixtures; PI: Natural(A→B) requires both sides' tests, with no one-sided pass |
| 32 | **Waiver-alternative rule**: re-run `tradeFit` with the best free pickups added; demote when `covered = (gain − gainAfter)/gain ≥ 0.5` | `app/next/find-engine.js` `waiverAlternative` (L143), `WAIVER_SHARE` | JEG-1572 (comment at L144) | `test_find_waiver_alternative` (table-driven; independent recomputation of the formula; threshold drift) | BS at covered = 0.5 ± ε and gain = 0.05 ± ε; PI: adding a worse pickup never raises `covered` |
| 33 | **Waiver pickup gain and drop ranking** | `app/v2/waivers.js` `worthChange` (L162), `dropRanking` (L108), `marginalValue` (L93) | Waivers tab rules (JEG-1081 and others) | `test_waivers_math`, `test_waivers_views`, `test_find_engine_parity`; `test_waiver_gain_basis` (**not gated**) | CF: gain = worth(after) − worth(before) on hand rows; PI: dropping the lowest-marginal player is never worse than any other drop |
| 34 | **Position tiers per team** Strong ≥1.10 / Average / Weak <0.90 of the league per-slot median, capped at 125% | `app/next/ddf-league.js` `positionTiers` (L300) | JEG-1560 claude-log; JEG-1539 | `test_team_engine_parity` (tier rules recomputed in the test) | CF on a hand league; BS at ratio 0.90 and 1.10 ± ε and at the cap |
| 35 | League table ranks and rank tiers (thirds) | `ddf-league.js` `leagueTable` (L334), `rankTier` (L332) | JEG-1539 | `test_team_engine_parity` | PI: ties share the better rank; BS on team counts not divisible by 3 |
| 36 | **Partner ranking**: Σ over QB/RB/WR/TE of min(surplus, need) where one side is Strong and the other Weak, both ways; ties by DDF ÷ Analyst starter ratio | `ddf-league.js` `partnerRank` (L374), `partnerTags` (L349) | `docs/claude-log/2026-11-07-jeg1560-partners-ranking.md` | `test_partners_rank_parity` (12 settings; metric recomputed in the test), `test_public_build` | FS in Python from the claude-log formula; PI: the score is symmetric in get and give; my team and waivers are never a partner |

**Other copies.** `app/public-preview/` has its own `ddf-opportunity.js` and
`find-engine.js` that differ from `app/next/` (Analyst becomes "perceived";
about 81 lines differ in `ddf-opportunity.js` after renaming). `finder.js`
also has `/*<public>*/` variants of `valueNoise`, `withChartAverage` and
`partnerTags`. `pipelines/build_public_site.py` says public-preview is only a
look-and-copy reference.

## C. Gaps by severity

Count: **High 3 · Medium 6 · Low 4** (13 in all).

| ID | Severity | Gap | Rows |
| --- | --- | --- | --- |
| G1 | **High** | The page-level math has **no reference twin**. Its parity tests (`test_team_engine_parity`, `test_find_engine_parity`, `test_partners_rank_parity`) re-run the same `finder.js` / `waivers.js` functions in the browser as their "independent read". A bug in `lineupValue`, `rosterWorth` or `withChartAverage` would sit on both sides and pass. This covers the roster-improvement %, opportunity tiers, Natural fit and the waiver pickups, which are the numbers users act on. | 24–36 |
| G2 | **High** | `whereToLook` (the "where to look" slot gap on the team opportunity card, via `computeTeam` → `hole`) has **no test at all**. | 30 |
| G3 | **High** | The position split has **no comparison to the charts' own shares**. JEG-1575 names "allocation by position" first. Rows 2, 3 and 12 are pinned by parity and the worked example, which prove the implementations agree, not that the split is sensible against what the published charts imply. Nothing checks DDF's position shares against each chart's own split per setting. | 2, 3, 12 |
| G4 | Medium | The rules for rows 24–36 are **not in `docs/methodology.md`**. They live in code comments, `docs/decisions.md` and claude-logs, so a fresh implementation from the spec (FS) has no single text to start from. | 24–36 |
| G5 | Medium | **Three-way parity on live data is manual.** `tools/value_three_way.py` (JS vs Py vs `spec_reference/pipeline_live.py`) is in no gate step. `value_check.spec_reference_section` is non-blocking and runs `compare.py` (the two-tier and value-model series), not `pipeline_live`. In the gate the Spec reference is held only to the worked example. | 1–23 |
| G6 | Medium | **The worked example is no longer independently derived.** Its 2026-10-09 values were checked by two scripts, one in exact rational arithmetic. The JEG-804, JEG-1073 and JEG-1569 regenerations were "refilled from the spec reference" or "taken from `value_reference.py`" (fixture `note`). It now pins agreement with an implementation, so a shared misreading of the spec would pass. | 2–21 |
| G7 | Medium | **Opportunity-tier and partner-band thresholds are uncalibrated outside the sample** (one week, three half-PPR 12-team leagues; JEG-1562). No boundary sweep over superflex or full PPR exists. | 28, 29 |
| G8 | Medium | **Tests on disk but outside the gate:** `test_natural_pct_agree` (label and percent agree), `test_waiver_gain_basis`, `test_projection_influence`, `test_value_three_way_helpers`, `test_audit_pie`, `test_jeg1393_values_explainer_logic`. | 12, 26, 28, 31, 33 |
| G9 | Medium | **Greedy lineup fill is not checked against an optimal assignment.** `pickStarters` fills dedicated slots first, then FLEX, then SUPERFLEX. Every lineup, worth, percent and tier number rests on it. | 24 |
| G10 | Low | Bench-share readout parity is JS vs Py only. Spec is not in `test_bench_share_readout_matches_reference`. | 9 |
| G11 | Low | Player tags (Start/Hold/Stash/Drop) have no Spec twin and no VP section. | 22 |
| G12 | Low | Public variants (`/*<public>*/` blocks, `app/public-preview/` copies) carry different noise and partner math, with no parity test against the private build's formulas. Not served publicly today, per `build_public_site.py`. | 25, 27, 36 |
| G13 | Low | The dormant promotion model exists in three copies with no test that runs it switched on. Harmless while `PROMOTION_MODEL_ENABLED = false`. | 10 |

Already well covered, and no gap: rows 5, 13, 14, 16 and 18. They have a
3-way or worked-example pin plus a closed-form or invariant check (pie totals,
rank guard, null-not-zero).

## D. Checks to run first (ranked)

Each one is a separate ticket under JEG-1575, read-only unless stated.

1. **Position shares against the charts' own shares (G3, rows 2, 3, 12).**
   For each of the 12 combos plus superflex, tabulate DDF's `W` (QB/RB/WR/TE ×
   starter/bench) next to each published chart's implied position split (its
   VP-3 mix). Flag any position where DDF sits outside the charts' range. This
   is the "allocation by position" check Jeremy named, and nothing does it
   today.
2. **A Python twin of the roster-worth core (G1, G9, rows 24, 26, 28).** Write
   `lineup_value`, `roster_worth` and `roster_change_pct` fresh in Python from
   the rules in section B, and run them on the seeded league fixtures of
   `test_team_engine_parity` against `finder.js`. Include a brute-force
   optimal-assignment check of `pickStarters` on rosters of up to 20 players.
   Every page percent, tier and Natural fit inherits this one function.
3. **Gate the three-way live diff (G5).** Run `tools/value_three_way.py` once
   on the pinned data copy and record the disagreements. Then propose adding it
   as a non-blocking gate step or registry entry, which is a CI change, so it
   gets the high-risk review.
4. **Closed-form identities as a cheap invariant suite (rows 2, 3, 11, 13,
   14, 16, 18, 19).** Seats sum to `T × slots`, mixes and `W` sum to 1, each
   source's Adjusted sums to the pie, DDF = mean of the chart Adjusted values,
   Indexed ÷ native is constant, and one-allocation blend = single run. Run it
   across all 24 settings on JS and Py.
5. **Boundary sweep of the page thresholds (G7, rows 28, 29, 32, 34).** Band
   edges ±1/−3, tiers 3/6/10, MIN_BASE 20, WAIVER_SHARE 0.5, Strong/Weak
   1.10/0.90, each at ±ε, across scoring, teams and superflex.
6. **Re-derive the worked example independently (G6).** Recompute `expected`
   in exact rational arithmetic from the current VP text, as on 2026-10-09,
   and diff it against the fixture.
7. **Small follow-ups:** add a test for `whereToLook` (G2), gate
   `test_natural_pct_agree` and `test_waiver_gain_basis` (G8), and move the
   section B rules into a methodology section (G4).

## What this does not cover

- Source ingest, identity matching, the fidelity pulse and source tolerances
  (methodology "Source Families And Adjustments"; `docs/pipeline-rules.md`).
  Those are input checks, not value math.
- Retired paths: the two-tier legs (`spec_reference/twotier.py`,
  `pipelines/twotier_reference.py`) price no series since JEG-508 (VP-10).
  They are still exercised by `value_check`'s spec section and
  `test_spec_reference`.
- Draft-board and waiver-board builders (`test_build_waiver_board`,
  `test_draft_engine`) reuse the rows above but were not traced
  function by function.
