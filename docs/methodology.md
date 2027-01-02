# Methodology

This file is the required methodology entrypoint. It summarizes the stable
contract and points to the detailed rules that own each section.

## Why

`docs/manifesto.md` states the project's reasoning: player value splits into
market, fundamental (value above waivers, usable production) and portfolio
value, and decisions come from the gaps between them. Judge features against it.

## The steps, and the code that does each (JEG-597, checked 2026-10-12)

Last checked against code at `origin/main` a66f3f40 (after PR 499 JEG-536, PR 532 JEG-539, PR 557 JEG-560 and PR 558 JEG-561); the "Value above waivers, per source" row was rechecked at d788d34a8 (2026-11-07, JEG-1393). "Today" in a row means live behavior; notes about older code sit under that row's **History**. Each row names the spec section, the function that does it in the browser engine (`app/trade-value-chart/assets/value-model.js`, the monolith `runValuePipeline`, whose `// --- VP-x` comments mark each step) and in the Python reference (`pipelines/value_reference.py`), and the roster convention it uses **today**. The convention that is meant to replace the differences is `roster-convention-001` in `docs/decisions.md` (JEG-556); it lands path by path in JEG-560, 561 and 563.

| Step | Spec | Engine | Python reference | Roster convention used today |
| --- | --- | --- | --- | --- |
| Inputs and included set | VP-0, VP-1 | `runValuePipeline`, "VP-1 included set" | `Inputs`, `Setting`, `run_pipeline` | Reader's selection of sources; no roster. |
| Value above waivers, per source | VP-2 | `runValuePipeline`, "VP-2 / VP-3 per source"; fill-in `estimateFor` | `_source_lines`, `_estimate` | **Today:** the user's roster. Starters by dedicated slot, then superflex (whole seats), then flex by mean projected points with fractional seats: players near the cutoff share seats (VP-2.2g, JEG-1335, σ 0.75 PPG; `vpSeatMix`, `fractional_seats.allocation_mix`). With no league loaded, bench seats are shared the same way on mean projected points times the position-and-depth usage discount of VP-2.2d (JEG-1121; the spread is discounted too); a loaded league takes its bench from its rosters (VP-2.2d2). The pipeline runs once per allocation of the mix and the results are weight-averaged. Starter line = the midpoint of the last starter and the first non-starter, floored at the waiver line (VP-2.5). Waiver line (both) = for a chart, the value of the first player past the rostered count; for a projection, the mean of the 7 players around that seat (JEG-1047); on a short list after fill-in, the last listed value. Jeremy's 2026-10-12 decision for short lists is "estimate from other charts"; both implementations now do this: a short chart is filled to the rosterable set from the other charts, or else from its own curve against projected points, before its lines are read (VP-2.4, OC-5; `estimateFor`, `_estimate`). **History** (superseded; kept for the record, not live): **Browser engine, as of a66f3f40:** bench seats by D'Hondt over `BENCH_MIX_12` with the user's teams times bench (`vpBenchSeats`); starter line = the value of the first non-starter, floored at the waiver line. **Python reference, since PR 557 (JEG-560):** bench seats and the starter line come from the roster convention module (`pipelines/lib/roster_convention.py`: market-bench ratios, D'Hondt; starter line = midpoint of the last starter and first non-starter). **Flex-filled bench seats (MR-28 / JEG-969, on by default since 2026-10-23):** bench-seat D'Hondt weights count superflex+flex starters alongside dedicated starters (matching `allocate_league` in the ES model); set `flex_bench_seats=false` / `setting.flex_bench_seats = false` to disable. In canonical ppr/12/1QB this changes QB bench seats from ~15 to ~4, shifting weight to RB/WR. **Skipped in 2-QB / superflex rosters (Jeremy, 2026-10-23, option A):** the market_bench 2-QB data (bps 0.28) already reflects supply-capped QB benches from FFC draft data; applying flex-filled weights on top double-counts the effect and inverts the 2-QB direction gate (JEG-702). In 2-QB/superflex, bench allocation uses dedicated starters only. **The two disagree**, so `value_check compare` reports disagree on every source until the engine is migrated (risk register `GAP-VALUECHECK-REFERENCE-AHEAD`). D'Hondt no longer picks the bench seats by default (the discounted-points selector of VP-2.2d does, JEG-1121; D'Hondt picks them only with `flex_bench_seats = false`), but the D'Hondt counts with flex-filled weights still set each chart's depth band for the expected-start spread (`esChartSigma`). The engine was later migrated to the reference rules (see the checks below). |
| Expected starts (what share of value reaches a lineup) | ES-0 to ES-14 | `esPositionParts`, `resolveLineupParameters`, `esChartSigma`, `esApplyPromotionModel` | `_expected_start_parts`, `resolve_lineup`, `chart_sigma`, `_apply_promotion_model` | Same allocation as above; parameters (missed-game rates, byes, sigma) from `config/lineup_parameters.json`. Replaces the 15% slices of VP-2.6 (decision `es-value-001`, live since PR 499). The bench share is a readout (`bench_share_readout`), not an input; one override, off by default. **Promotion/demotion model (JEG-969): switched off since JEG-1142 (Jeremy, 2026-10-27).** No role-change adjustment applies to any player: no promotion bonus for bench players, no demotion penalty for marginal starters. The starter/bench weighting (expected starts, bench share) is unchanged. A master switch, `PROMOTION_MODEL_ENABLED = false` in `value-model.js`, `value_reference.py` and `spec_reference/value_pipeline.py`, overrides every `promotion_model` flag. The model code and `config/promotion_rates.json` are kept, dormant, for the JEG-1144 research; when on, it adjusted the lineup share for persistent role-change probability (bench promotion bonus by depth and weeks remaining; starter demotion penalty). |
| Source weights and DDF weights | VP-3, VP-4 | "VP-4 DDF weights" | `_mixes`, `ddf_weights` | Each source's eight group totals (position x starter or bench) give its mix (VP-3); the DDF weights are the average of the included sources' mixes (VP-4). |
| Fixed pie, rates, Adjusted | VP-5 | "VP-5 budgets, rates, Adjusted" | `_price` | One pie per league setting; each source's Adjusted sums to it (VP-5.6). |
| Rows, DDF Value, Indexed | VP-6 | "VP-6 rows", "VP-6.4 Indexed" | `_rows`, `_ddf`, `_indexed` | DDF Value is the equal-weight mean of the **trade charts'** Adjusted values (JEG-1073, reversing JEG-804); the projections version is the alternate; Indexed is display only and never feeds DDF. |
| Tiers and ranking | VP-7 | "VP-7 slot fill, tiers, ranking" | `_tiers` | Tier basis is the blended DDF value, with seat counts from the allocation above (`slot_fill`). |
| Weeks and change since last week | VP-8 | `valuePipelineDiagnostics`, prior-week run | `History`, `history_entry` | Each week's own inputs and weights. |

Checks that the table is true: at b3fc2612 `pipelines/value_check.py compare --strict` agreed to 0.05 on every value (915,234 values, zero mismatches) and `tools/engine_dump.py` passed all 13 settings; at a66f3f40 the compare disagreed on every source (GAP-VALUECHECK-REFERENCE-AHEAD, JEG-560); that is cleared: the engine was migrated to the convention, `runbooks/sweep-and-rank-guard.md` section 3 records `agree` with 0 mismatches at e71e8262 (2026-10-15), `make validate` has run `value-check-compare` (`--strict`) since JEG-668, and the JEG-804 log (`docs/claude-log/2026-10-22-jeg-804-ddf-projections-only.md`) records `agree` on 1,224,171 values. The 12-combo sweep in `runbooks/sweep-and-rank-guard.md`. Retired in this pipeline: the fit and `*_adjusted` sections (PR 532), the fixed-pie and `roleMap` family, `derivePublishedSetup` and `derivePublishedViews` (PR 514). VP-10 lists what replaced each.

**Live and pending (checked against `origin/main` 35205b89, 2026-10-23, JEG-874).** Decisions Jeremy has made, split by whether the change is merged. Anything under "Pending" is not live.

Live:

- **ESPN's rest-of-season average ends at Week 17 (JEG-2109, 2026-12-24).** Jeremy, 2026-12-24, on stopping the count of NFL Week 18: "A" = end ESPN's average at Week 17; CBS rest of season and Razzball stay as they are (their published averages still include Week 18). `pull_espn_projections.py` averages the unplayed weeks through `games_remaining.LAST_COUNTED_WEEK` (= the season window's last week in `config/lineup_parameters.json`) and labels them so (`weeks_covered` "16-17"); games remaining, the bake, the ESPN leg and the fidelity pulse all follow that label. Stored weekly rows still run through Week 18. Razzball's hold compared with ESPN per game played through Week 18 until 2026-12-29; it now compares with this published rate (JEG-2098, next entry). The CSV still carries the `hold_*` columns; nothing reads them. **Change since last week:** two weeks whose averages end at different NFL weeks are not compared (`window_changes` in the history index, from the saved labels; no label = Week 18). Every engine gives the reason instead, DDF Value and `I` do not change, and it clears once both weeks end alike. `grid.json` `prior_note` carries the reason to the public site.
- **A low Razzball number always counts; the 60% hold is off (JEG-2190, 2026-12-30).** Jeremy, 2026-12-30: "B" to changing the cutoff before Thursday's final values; then, 2026-12-31: "A", keep the 60% cutoff for the Week 17 final values and always count Razzball from next season. So the final 2026 values keep the players held when they were locked (`rz_held` in `players.json`, which is not baked again this season). **Before:** a Razzball number under 60% of the mean of ESPN's and CBS's was left out of a player's average (JEG-555), so a player at 59% kept his full value and one at 61% took the whole cut. **Now:** it counts like any other number, however low. **Why this rule:** five fixed rules were scored on the points players scored in 2026 Weeks 5 to 16. On the 381 player-weeks where the rules differ (115 players), counting the number had the smallest squared error of the five, 61.45 against 64.27 for the hold (difference -2.82, 95% interval -4.61 to -1.22), and a 1% change in Razzball's number moves an average by at most 0.6% instead of 13.7%. Partly counting it, flooring it at 60% and scaling it by projected snaps all did worse than counting it; for snaps the gap is within noise. Code: `tools/research/razzball_cutoff_backtest.py`. **How:** `bake_players.RZ_OUTLIER_RATIO` is 0. The Razzball leg and the fidelity pulse read the bake's answer (`bake_players.razzball_hold`), so a `players.json` baked before the change keeps its holds everywhere until the next bake. Set 0.60 and bake to turn the hold back on. **Nobody held is known, not unknown:** the bake writes `rz_held: null` on every row whose Razzball number it judged, and the engines read a list with no reason on it as "nobody held", so a player Razzball does not list still counts 0 (JEG-2081). A bake from before the field, and a saved week without a `held` list, stay unknown and skip him, as before; saved weeks keep the holds they were saved with. **Effect on the 2026-12-30 build** (12 teams): full PPR, CeeDee Lamb 44.7 to 33.1, Carnell Tate 28.2 to 19.3, Mike Evans 15.1 to 9.3, Deebo Samuel 14.1 to 8.7. Those four now stand above the Razzball list's waiver line for receivers and raise it from 5.6 to 6.2 points a game, so 33 other receivers fall 1.0 to 1.5 and 28 backs rise 1.0 to 1.4. Half PPR: 6 players move 1 or more, all of them held before. **The pulse's star check follows the same rule since JEG-2381 (2027-01-01):** one sentinel star under 55% of the others (`SENTINEL_LOW_RATIO`) labels Razzball and it still counts; two or more still turn it red for everyone (the Razzball sentinel entry below). Tests: `tests/test_jeg2190_razzball_always_counts.py`; the hold's own tests still run at its old ratio (`tests/_razzball_hold.py`).
- **Razzball's hold compares with ESPN's published rate (JEG-2098, 2026-12-29; the hold is off since JEG-2190, entry above).** Jeremy, 2026-12-29, asked which ESPN number decides when a low Razzball projection is hidden: "A: ESPN's published rate". It replaces his 2026-10-16 choice (JEG-702, "hold keeps comparing per game played"). **Rule:** a Razzball number under 60% of the mean of ESPN's `espn_ppg` and CBS's `cbsros_ppg` in any scoring is held (`rz_held`); the 60% and the 3-point floor are unchanged. **Nothing to compare with:** a source with no published rate above 0 for the player is left out of the mean, and with neither source his Razzball number counts. **One reader:** `bake_players.hold_espn_ppg` gives the rate to the bake, the Razzball leg and the fidelity pulse, so all three hold the same players (JEG-611); a `players.json` baked between 2026-12-24 and this change still carries the rate its own bake used (`espn_hold_ppg`), a chart built from it prints that rate (`hold_native`), and that one is read for both until the next bake. **Late in the season** ESPN's rate covers fewer weeks than Razzball's: in Week 17 it is that one game, while Razzball's and CBS's rates still include Week 18. A player ESPN projects only for Week 18 then has no ESPN rate here. Recount for any build: `tools/research/razzball_hold_compare.py`. Tests: `tests/test_jeg2098_hold_published.py`.
- **The season's final values stop at the first Week 17 kickoff (JEG-2109).** Jeremy, 2026-12-26, "B": "Thursday's kickoff, for everyone. It's one moment for all players, but it ignores any news from Friday on." (Stopping each team at its own kickoff, and following every save until Monday night, were considered.) **The cutoff** is Thursday 2026-12-31 19:15 Central for every source, team and player. The code is `pipelines/lib/final_week.py`. Until then a build uses the newest save, as in any week. From then on ESPN, CBS rest of season and Razzball stay on their last save from before it. "Before" is judged by our save time, never by the date a source prints: CBS overwrites one date all day, and Razzball saves an old date again days later. **Where the kickoff comes from.** The NFL schedule (`nflverse_schedule_snapshots`), read at every import. If the game moves, the cutoff follows the schedule until the old kickoff has passed, then it stays. If the schedule cannot be read or is not whole (16 games, each with a date), the last kickoff read stands; if none was ever read, Thursday 20:15 New York. The schedule is read once a day, about 07:30 Central, so a game postponed later that same day still stops the values at its old kickoff. **What is kept, and where.** The tables overwrite rows in place and cannot give an earlier number back. So from Tuesday 12-29 each build commits the CBS and Razzball snapshots it used in `data/history/final-week/kept.json` (not copied to the site), and the ESPN CSV as always. A build that fails commits nothing. The first build after the cutoff still takes a save from before it that no build had used yet; then the source is `sealed` and nothing more is read or chosen. If that save was written over in the meantime, the last build's copy stays. With no copy from before the cutoff the import stops, and the site keeps the section it has. **players.json is not baked again** after the cutoff unless one of the three inputs differs from it (`projection_identity.py decide`), because a roster, injury or position change reaches a value only through a bake. So its team and roster labels and its player list stop too. The injury labels on the site have their own daily file and go on; they say themselves that they change no value. **What can still move a value after the cutoff:** a hold on a projection that starts or ends, a correction by hand, a merged `bake/**` branch (`bake-players.yml`), and a merged change to the value model or its settings. The Market column follows FantasyCalc, which goes on publishing. A chart that had stopped for the season and comes back stays on the week the site has (`stopped_chart_cap`), or two current charts would move every value from the projections to the charts. FantasyCalc's Week 18 chart moves no DDF Value: the site's week stays 17 (1 source of 4), and the lineup weights' content week stops at 16 (`advance_content_week`). **A source on a red hold at the cutoff** stays out of DDF Value, which averages the others. The calendar never clears a hold. From the cutoff on the publisher is no longer compared, the pulse keeps its last verdict from before, and ages stop at the cutoff (`judged_at`), so a source that was current stays current and one that had gone quiet stays flagged. Only a pull request that adds `verified_copy` {`id`, `by`, `date`, `evidence`} to the source's entry in `config/source_season_end.json` releases it; `python3 pipelines/lib/final_week.py` prints the `id` of the kept numbers. One hold still clears itself: our chart not matching our own rows (`stored_vs_chart`), once the chart equals the kept copy. **Correcting a bad last save by hand:** by pull request, in `kept.json` (the row in the source's `snapshot`: the per-game rates, for CBS also `ros_*` and `gp`, which must agree) or in `data/inputs/espn_projections.csv`. The next build bakes from it. **The label** follows the data: `DDF.weekLabel` says "Final: Week 17" when the data was built after the cutoff. The hourly check starts one build for it. The publish step writes the cutoff in force into `site.js` (`page_text`), so a moved game moves the label too. **For 2027:** set `SEASON` and `CONTENT_WEEK_1_START` in `nfl_week.py` as every season; that ends the freeze, and a kept file of another season is ignored. A test then fails until `FINAL_AT` in `site.js` is moved, and `source_season_end.json` applies only to its own `season`.
- **DDF Value falls back to the projections under 2 current trade charts (JEG-2063, 2026-12-22).** Jeremy, 2026-12-22: "At the end of the season when trade value charts have stopped publishing from third parties, move to the projection source average based DDF value and note it on the site." On the follow-up multiple-choice question he picked "Under 2 charts". In any setting and week where fewer than `MIN_CURRENT_CHARTS = 2` trade charts are current, the blended `ddf_value` is the projections version (`ddf_value_projections`: ESPN, CBS rest of season and Razzball, the current ones only, priced as that version always is: on the projections' own position split under the live charts split (JEG-1569), or, with no chart in `I`, on the every-source split with the 2-QB rule (JEG-1366), so the fallback's split differs between 0 and 1 current charts); with 2 or more it is the charts version, unchanged. "Current" is the existing rule, nothing new: the chart is in `I` for the displayed week view (a chart on an older week is left out of the view, JEG-1177; JEG-1795) and is not hidden (a red hold, a validation hold or a divergence exclusion; JEG-569 part 2; JEG-1794). With no current projection the charts stay, so the switch never blanks every value. It switches back on its own when 2 charts are current again. This **narrows JEG-1073**: "with no chart in `I` DDF Value is unavailable, never a fallback to projections" now holds only when no projection is current either; with fewer than 2 current charts DDF Value is the projections version. The reader basis (JEG-1044) still wins over it, and the notice is shown on the default basis only, and `ddf_value_charts` / `ddf_value_projections` are unchanged; Indexed rescales to the displayed DDF Value, so on the fallback it follows the projections average. The active family is `ddfBasis` / `ddf_basis` ("charts" | "projections") on the engine result and diagnostics, `getWeekState().ddf_basis`, the engine adapters' `meta().ddfBasis` / `meta().ddfNotice`, and the public `grid.json` `ddf_basis` (default cell). The site says so only while it is on: Values (under the intro and in the Sources & methodology basis captions), Learn's DDF Value glossary term and Full value logic's DDF Value step. The public notice names no source. Code: `value-model.js` `MIN_CURRENT_CHARTS` / `vpDdfBasis`, `value_reference.py` `MIN_CURRENT_CHARTS` / `ddf_basis` / `ddf_family`, `spec_reference/value_pipeline.py` `MIN_CURRENT_CHARTS`; tests `tests/test_jeg2063_ddf_projection_fallback.py`.
- **Value above waivers follows DDF Value's basis (JEG-1992, 2026-12-22).** Jeremy, 2026-12-22, asked "Should that column [Value above waivers] also switch to the projections?": "Yes, use projections too (Recommended)". The site's Value above waivers column (Values, Learn, the public `vaw`) averages the same family DDF Value does, read from the pipeline's `ddfBasis` (JEG-2063, not re-derived). While 2 or more trade charts are current it is unchanged: the mean of the four charts' value above waivers on the pie (`vorpDisplay`, one factor per source), over the charts that have one. While fewer are current its inputs are every current projection (in the week view, not hidden, in the blend selection) that prices the player's position, and one whose list does not reach him counts 0, the implied 0 a chart already gets (projections are never missing, Jeremy's standing rule; lead, 2026-12-22). **Held is not unlisted.** A projection that has a number for him which we hold back (Razzball's `rz_held`: a rate under 60% of the ESPN/CBS mean, JEG-555, JEG-611, "never filled, never zero") is skipped for that player: out of the sum and the count. The engine is told which: each projection's input carries `held` (`value-model.js` `projectionHolds`, `value_reference.projection_holds`), read from `rz_held` on the same players rows its values come from; ESPN and CBS rest of season have no per-player hold, so theirs is empty. Where the Razzball holds are unknown (a bake with no `rz_held` row; for a saved week see JEG-2100) everyone missing from it is skipped, never 0. A row's implied zeros are listed in `impliedZero`. Since JEG-2081 DDF Value's projections version counts that 0 too, so Value above waivers reads its sources (`ddfByVersion.projections.sources`) directly. The per-source pie factor is unchanged. Under 2 inputs it is null on either basis (on the projections basis: fewer than 2 current projections list him or count 0 for him), so no surface shows one source's column (lead's pick, 2026-12-22, the Market Consensus rule Jeremy set on 2026-12-11; with 2+ current charts no fixture row has fewer than 2, so the charts basis stays byte-unchanged). The private table's tip for a missing value reads "No source prices this player" on the projections basis; the charts-basis wording is unchanged. On the charts basis a chart on a red hold first still counted in Value above waivers; JEG-2079 (next entry) leaves it out. A reader basis (JEG-1044) still does not move it. Why: on week 15 (1 current chart) the column was FantasyCalc's own VORP, a per-position linear transform of its published list (R^2 0.999998), and on a 0-chart week it was null for everyone. The public data check now fails any such column (`public_data_schema.linear_fit_findings`, docs/public-data.md). Code: `answer_tables.cjs` `valueAboveWaivers`, `ddf-engine.js` `record()`, `learn/numbers/numbers.js` (Learn's glossary example), `value_reference.value_above_waivers` (reference); tests `tests/test_jeg1992_vaw_basis.py`.
- **CBS's rest-of-season total is spread over the team's games (JEG-2192, 2026-12-24).** Jeremy, 2026-12-24: "Spread CBS's total over all the remaining weeks, as we do for ESPN. Adams would drop from 14.4 to about 0.5." Before, the total was divided by the number of games CBS projects for the player (`gp`), so a player CBS expects for 1 of 3 games was priced as if they played every week. Now `cbsros_ppg` = CBS total / the games the team has left. Rules, all in `pipelines/lib/cbsros_games.py`: (1) The count comes from the same CBS capture: the `gp` most of the team's players carry. CBS drops a game team by team within hours of its end, ESPN's window (`games_remaining`) moves on another clock, and dividing by ours would have moved healthy players on most days. On all 78 captures from 2026-09-30 to 2026-12-24 the count equals the schedule for 2,488 of 2,496 team-days; the other 8 were games being played or just over. The team's highest `gp` is not usable: a traded player can keep one game too many (40 team-days). (2) The schedule must allow the count for the capture's week; if not, or with no team, CBS's own number stays and the run warns. (3) A `gp` at or above the count keeps CBS's number digit for digit; a rate is never raised. A bye is not a game; Week 18 is counted. (4) The bake decides and writes `cbsros_games` {projected, team} on the row; the CBS leg reads it, the chart section carries `team_games`, and the fidelity pulse, the source-fidelity page and the saved weeks use the same rule. Stored tables and snapshots keep CBS's raw numbers. (5) Razzball's hold (JEG-555) compares with this rate: on CBS's own per-game number Adams' Razzball stays held and the value is 0.1, not the 0.6 that matches what Jeremy approved. (6) Nothing else discounts a named player's absence: `m_p` in `_expected_start_parts` is one rate per position, for every source alike. Tests: `tests/test_jeg2192_cbs_spread.py`.
- **Value above waivers leaves out held charts (JEG-2079, 2026-12-22).** Jeremy, 2026-12-22, asked "Should held charts be left out of Value above waivers too?": "Leave them out (Recommended)". In a week with 2 or more current charts, Value above waivers averages only the charts DDF Value's charts version averages (`ddfByVersion.charts.sources`: in the week view, not on a red hold, a validation hold or a divergence exclusion), so the two use the same non-hidden set. The order is the twins' existing chart order, so with nothing held the figure is byte for byte what it was; a held chart's VORP no longer moves it, and a row left with 1 chart is null (the under-2 rule, JEG-1992). The projections basis is unchanged. Code: `answer_tables.cjs` `valueAboveWaivers`, `ddf-engine.js` `record()`, `learn/numbers/numbers.js`, `value_reference.value_above_waivers`; tests `tests/test_jeg1992_vaw_basis.py` (`test_held_chart_left_out`, `test_charts_basis_byte_equal`).
- **DDF Value's projection average counts an unlisted projection as 0 (JEG-2081, 2026-12-22).** Jeremy, 2026-12-22, asked "Should DDF Value's projection average also count an unlisted projection as 0?": "Count it as 0 (Recommended)". In `ddf_value_projections` (and so in `ddf_value` during a JEG-2063 projections week), a current, not hidden projection that prices the player's position but does not list him counts 0, as a chart does (VP-6.2). "Prices the position" is the charts' test: the source lists at least one player there (`method` is not `no_players`). The row's own value for that source stays null ("doesn't project this player"), Mean points per game is unchanged, the Indexed basis (VP-6.4) and the bench-share readout count the same 0 (they rescale to and split DDF Value), and the charts family and a reader's weighted basis are byte-unchanged. **Held is not unlisted** (JEG-1992's rule, same signal): a projection that has a number for him which we hold back (Razzball's `rz_held`, JEG-555, JEG-611) is skipped, out of the sum and the count. So is one whose holds are unknown (an older bake; for a saved week see JEG-2100, next entry). The version's zeros are the row's `impliedZero`. Value above waivers on the projections basis (JEG-1992) now reads DDF Value's own projections set, which is the same set. Engine, `value_reference.py` and `spec_reference` agree (`tests/test_jeg2081_proj_implied_zero.py`).
- **The week-over-week change treats an unlisted projection the same way in both weeks (JEG-2100, 2026-12-23).** The prior week's run needs the holds too, or a player Razzball lists in neither week is skipped then and counts 0 now, a fall that is only the rule (Tyler Shough was the #3 faller that way). `build_week_history.py` now saves Razzball's held players on the week's entry (`held`, outside the fingerprint; an open week takes the latest, a frozen week is never edited). A week saved without them cannot say held from unlisted, so a player missing then counts 0 then only if he is unlisted **now** too; missing then and listed or held now, he stays skipped. If this week's own holds are unknown, both weeks skip. This week's DDF Value is unchanged. Known limit: a player held then and unlisted now shows no move while that week's holds are unknown. Code: `value-model.js` `savedProjectionHolds`, `value_reference.saved_projection_holds`, `spec_reference/pipeline_live.py` `saved_holds`; tests `tests/test_jeg2100_prior_week_holds.py`.
- **A week shown from its saved copy uses that week's own holds (JEG-2105, 2026-12-23).** When a source already serves the next week, the week before is priced on its saved copy: when the reader picks that week, and by default while most sources are still on it. That copy's saved `held` list now goes with it, so an unlisted player counts 0 and a held one is skipped, as when the week was live. Before, the list was dropped and Razzball's unlisted players were skipped (Daniel Jones 43.2 instead of 28.8). A week saved without the list (Week 15 and earlier) still skips everyone missing from it: "Numbers we withheld or failed to read never count as 0" (Jeremy, 2026-12-23). The stand-in in the entry above is only for the week-over-week change. A week every source serves is unchanged. A player held then reads "projects this player, but we hold its number back". Code: `value-model.js` `savedWeekHolds` (used by `curve-widget.js` `resolveWeekView` and `get-values` `pipeline.ts`), `value_reference.saved_week_holds`; `spec_reference` prices no saved view. Tests: `tests/test_jeg2105_picked_week_holds.py`.
- **A player Razzball drops counts 0 only after 3 days (JEG-2174, 2026-12-24).** Asked how long a missing Razzball number should wait before it counts 0, with "After 3 days: short gaps don't move his value, but a player who is really gone keeps his old number for up to 3 days", Jeremy answered "A- Razzball only". **Rule:** a player missing from Razzball's newest save keeps his last number while that save's date is 0 to 3 days after the last date Razzball listed him (0 = dropped between two saves of one date). From 4 days he is unlisted and counts 0 (JEG-2081, next entry). The days run to Razzball's newest date, not to today, so a late Razzball does not use them up. A listed player always has his current number. ESPN and CBS have no wait, and a whole late source is still dropped, never kept. The JEG-555 hold judges a kept number like any other. **Where:** `import_supabase_references.py` adds the kept rows (`lib/latest_save.py`, `CARRY_DAYS`), each with `carried_from`; `players.json` has `rz_carried_from`, the chart's section `carried`. Kept rows do not count as listed (`row_count`), date the snapshot or go back to `razzball_projections`; they do change its id. The fidelity pulse compares them with the stored row they came from. Saved weeks read from the table use the rule from 2026-12-24 on (`RZ_CARRY_SINCE`); weeks saved before are not changed. **Effect on the day** (committed data, 22 kept players, full PPR, 12 teams): with 1 QB, Saquon Barkley 0 to 1.1, no other player over 0.13; in superflex, Joe Milton III 0 to 8.7, Mason Rudolph 0 to 4.1, Barkley 0 to 0.8, and other QBs down by up to 1.4 (Andy Dalton 7.9 to 6.5).
- **Who counts 0 in the projection average: everyone unlisted (JEG-2081, 2026-12-23).** Jeremy answered "Count it as 0 (Recommended)" on 2026-12-22 and "Everyone unlisted" on 2026-12-23: a projection that prices the position but does not itself list the player counts 0, healthy or injured. His answer earlier on 2026-12-23, "count a source that dropped him as 0 while he's injured or out", is covered by this one; no engine reads injury status for it. A number we hold, failed to fetch or failed to match must never count 0. How each stands: **held** is skipped (the 2026-12-22 JEG-2081 entry above), and the page now says "projects this player, but we hold its number back" with why, not "doesn't project this player" (JEG-2098; `value-model.js` `projectionMissReason`, `curve-widget.js` `pipelineReason`). **Failed match is a known gap**: a row a saver refuses is not a hold, so it counts 0. On 2026-12-23 that was two priced players, Connor Heyward (CBS lists him as TE, ours is RB) and Max Hurleman (ESPN lists him as WR, ours is RB); fixing it moves Hurleman under 0.1 and Heyward not at all, so the lead left it out of this release (2026-12-23). To find them read the savers' logs, not the alias table: `identity_queue.plan` leaves a `verified` row alone, so a position conflict refused every day keeps an old `last_seen_at`. **Failed fetch**: a fetch that fails keeps the last list, but CBS's puller only refuses a position with no players, so a short page would count its missing players 0; none was seen (no CBS list fell under 0.956 of the median of the 5 before it, 77 lists). **CBS's page stops at 100 players a position**: its last WR projects 2.7 to 4.3 half PPR points a game, so an unlisted WR (A.J. Brown) may only be below the cut; he counts 0 under the answer as given.
- **DDF Value from the Adjusted trade charts (JEG-1073, 2026-10-25; reverses JEG-804, merged #814).** Jeremy, 2026-10-25: "Keep adj trade chart avg as the main ddf and projections as an alt. The weight adjustments can be the product and that covers more considerations." The blended `ddf_value` is now the equal-weight mean of the four charts' Adjusted values (FantasyCalc, USA Today, FantasyPros, CBS), not their Indexed values; `ddf_value_projections` (ESPN, CBS rest of season, Razzball) is the alternate; with no chart in `I` DDF Value is unavailable, never a fallback to projections (Jeremy, 2026-10-25); a reader's per-player override replaces `ddf_value` only; Indexed stays display-only scaling and its basis follows the displayed DDF Value (Jeremy, 2026-10-25: "Index is just the scaling"). `DDF_FAMILY = {"blended": "chart", "charts": "chart", "projections": "projection"}`. **The paragraph that follows is the superseded JEG-804 record.** **DDF Value from projections only (JEG-804, merged #814).** Jeremy, 2026-10-22, on JEG-613 Q4: "Out of DDF Value": the blended `ddf_value` is the equal-weight mean of the projection sources' Adjusted values (ESPN, CBS rest of season, Razzball); trade charts stay on the Indexed and value-above-waivers comparison views and in `ddf_value_charts`. Verified in code: `pipelines/value_reference.py` `DDF_FAMILY = {"blended": "projection", "charts": "chart", "projections": "projection"}`. The explainer-text follow-up is JEG-863 (#845 open).
- **Held-source wording (JEG-787, merged #815).** A red or `promotionHold` source is hidden from DDF Value and the Indexed basis but stays in the pipeline for allocation, weights and the pie (VP-1 "Held sources"); #815 reconciled the "Two Implementations" sentence with that. In v2 one predicate decides held: `heldReason` in `app/v2/v2.js` (engine `excludedReason` starting "held"); a held source is hidden but still counted in the pipeline pool, and the user-facing counts read the blend (JEG-807, JEG-906).
- **Naming (JEG-861, merged #842).** User-facing copy says "Value above waivers"; "VORP" remains in this document's prose, code identifiers (`vorp`, `PURE_VORP_KEYS`), tests and code comments. Where this document says "VORP vs waivers" it means the view the site labels "Value above waivers". The browser's short method names are `{dda: "Our value", indexed: "Rescaled", vorp: "Value above waivers"}` (`SHORT_METHOD`, `app/v2/v2.js`).
- **Razzball sentinel (JEG-807, merged #816, fidelity not methodology).** The pulse's star-player bands are derived from the other projection sources' half-PPR per-game values (floor `SENTINEL_LOW_RATIO` 0.55 x their mean; ceiling `SENTINEL_HIGH_RATIO` 1.50 x the highest of them, JEG-2274; fixed fallback bands when no other source prices the player). Values are unchanged; only what holds a projection source. **One low Razzball star is a label, not a hold (JEG-2381).** Asked whether one very low Razzball number for a star should still drop Razzball for everyone, Jeremy chose "A" on 2027-01-01: "No, just show a warning label. Razzball would still be dropped for two or more low stars, a zero, or a number that's far too high." So exactly one star below his band and above 0, with no other red in the stage, gives an amber hold that names him (`low_star`), and the Source freshness page says his number is far below the other projections. It adds that Razzball still counts only while DDF Value runs on projections and no other rule leaves Razzball out. Stars listed out (JEG-1630) are excused first and do not count toward two. ESPN and CBS keep the red. **Risk accepted:** one bad Razzball row for a single star (a misread cell, not Razzball's own cut) now counts in his values, with the label as the only warning. The label arrives with the chain run after the pulse that found him. A new Razzball save is published without it until the pulse has read that build and the chain has run again (an amber never asks for a run of its own on a later save, JEG-2184). Tests: `tests/test_jeg2381_low_star.py`, `tests/test_jeg2381_low_star_render.py`.

- **Charts-only DDF Value (JEG-930, merged #848, 2026-10-23).** Jeremy, 2026-10-23: the "DDF Value: charts only" variant ignores the Customize DDF blend selection and always uses the open trade charts, so it is never blank after a blend edit. The JS engine and both Python references skip the reader's selection for the charts family (`value-model.js`, `value_reference.py`, `spec_reference/value_pipeline.py`). Paragraphs below that describe charts-only as following the blend selection are history.

Pending: nothing merged-but-unreleased is listed here. The one open item is the explainer-text follow-up (JEG-863, #845, draft), which changes no number.

**Reading order.** The sections below keep their history. Where a paragraph says "Superseded (JEG-508)", "proposed", "pending" or "not live", the status line in this block governs and the paragraph is kept for the before/after. A paragraph in "Source Families And Adjustments", "Published-Chart Configuration Coverage" or "Publisher Flex Allocation" that describes the fit, the two-tier legs as a value source, or the ESPN anchor describes retired behavior.

## Value Pipeline (source-neutral, 2026-10-09)

**Status (2026-10-12).** Live. The spec was written for JEG-508 from Jeremy's decisions of 2026-10-09
(JEG-508, JEG-479 comment "value pipeline order (confirmed)", JEG-497,
JEG-499) and revised the same day for Jeremy's binding answers to the open
choices OC-1 to OC-8 (quoted on JEG-508; listed as decided at the end of
this section). It governs every value the site shows. The engine, the Python
reference and the clean-room spec reference
(`pipelines/spec_reference/`) implement it and agree to 0.05 on every
value (`value_check`). The expected-starts follow-up (OC-9, `es-value-001`)
replaced the fixed 15% bench share and the VP-2.6 slices; PR 499 (JEG-536)
merged that on 2026-10-12. The fit and `*_adjusted` sections were removed
in PR 532 (JEG-539). Paragraphs marked **Superseded (JEG-508)** are kept, not
deleted, so the before/after is reviewable. Where Jeremy's words left a
detail open, the text says **Lead's reading** and gives the rule used; an
implementation follows the rule as written.

**Jeremy's rules this implements.**

- Pipeline order. Each source goes from its native values to implied value
  above waivers (VORP). Every source then uses the same logic (flex, bench
  share, league settings) to get from VORP to Adjusted values. DDF Value is
  the equal-weight mean of the **trade charts'** Adjusted values (JEG-1073,
  Jeremy, 2026-10-25, reversing JEG-804 of 2026-10-22). Indexed exists only
  for display and never feeds DDF. Under 2 current trade charts DDF Value is
  the projections' instead (JEG-2063, Jeremy, 2026-12-22, "Under 2 charts").
- "Build the weights at the source level based on VORP and league settings
  and size logic. Then use the average weights at the DDF level; generally
  speaking do as much work as possible at the source level before
  aggregation/averages."
- A fixed league pie for each league setting. It is split by the DDF weights,
  and every source's Adjusted values sum to it. "You will need to fill in for
  trade value charts where they have not scored enough players to fill out
  the pie."
- "ESPN has no favored position in any part of the logic or dashboard."
- Bench share: "15% is right. There is no way 35% is rational math." (OC-2)
  *Superseded (not live):* expected starts (`es-value-001`, OC-9, live since
  PR 499, 2026-10-12) make the bench share an output of the data, the bench
  groups' total of `W`, not a setting. Today's figure is printed on Full value
  logic ("DDF weights = the average").
- Flex: best remaining by assumed (projected) points, not VORP. (OC-4)
  *Partly superseded:* flex still goes by projected points, but the
  all-or-none pick is replaced by fractional flex seats (JEG-1335, VP-2.2g):
  players near the cutoff share seats on a normal curve, σ 0.75 PPG.
- "We need to fill in more players to get to vorp for all rosterable players.
  We need to pull vorp by using other sources." The fill-in rule (OC-5) was
  approved as proposed.

### VP-0 Definitions and conventions

- **Positions** are QB, RB, WR, TE. Where a tie is broken by "position
  order", it is this order.
- **Totals add left to right**, one rounding per step, as `value-model.js`
  does. Python 3.12's built-in `sum()` does not (it carries the rounding
  error along), so its last bit can break an exact tie the other way:
  `value_reference.py` (JEG-2109) and `lib/fractional_seats.py` (JEG-2255)
  have their own `sum`. Means and spreads are built from those totals, never from
  `statistics`, which rounds once at the end (JEG-2255).
- **League setting L.** scoring; teams `T`; dedicated slots per team `D_p`;
  flex slots per team `F` (RB/WR/TE eligible); superflex slots per team `SF`
  (QB/RB/WR/TE eligible); bench slots per team `B` (default 7); bench share
  `bs` (default **0.15**, OC-2; the reader's bench-share slider replaces it,
  VP-3.4; this fixed share applies in fixed-share mode only: under expected
  starts, the live method, the bench share is an output, the bench groups'
  total, ES-15.1); reader position shares (default: none).
- **Sources and natives.**
  - *Projections* (`espn`, `cbsros`, `razzball`). Native = the source's own
    projection as points per game at the scoring, at full stored precision.
    Per game means, by source (JEG-1830, pinned by
    `tests/test_jeg1830_source_basis.py`): ESPN = its total through Week 17 /
    the team's games in those weeks (JEG-702, JEG-2109); CBS = its total / all
    the games the team has left, Week 18 counted (JEG-2192); Razzball = its
    own per-game number, unchanged, however low (the 60% hold, JEG-555,
    JEG-2098, is off since JEG-2190). A bye is never a game. The values are the
    per-player bake `players.json` fields `espn_ppg`, `cbsros_ppg`, `rz_ppg`
    at the scoring. The projection sections' `combos[...].native` values in
    `comparison-sources-data.json` are display-rounded copies (2-3 dp) and
    are not inputs: rounding there flips near-ties in the projected-points
    order (lead ruling 2026-10-09, see "Spec rulings" below). A player ESPN
    marks ineligible (`espn_status` ineligible, no `espn_ppg`) is listed by
    ESPN at native 0: he has an ESPN value and counts as 0 in `m` (JEG-496,
    every ESPN-listed player gets a row). Only ESPN has this status; a null
    per-game value from another projection means it does not list him.
  - *Trade charts* (`cbs`, `fantasycalc`, `fantasypros`, `usatoday`). Native
    = the publisher's trade value from the saved 12-team list at the scoring:
    the section's `combos["<scoring>_12"]` (`fantasycalc`: `_12_qb1`)
    `.native`. **Superflex overlay.** With `SF >= 1`, or with 2 or more
    dedicated QB slots and no SF (JEG-1365, Jeremy 2026-10-29, audit
    decision 9 A; the league's own seats are unchanged), the saved
    `native_superflex` sets the native of every player it lists, including
    players only the superflex list has (CBS's 1-QB list carries 13 QBs, its
    superflex list 35); players it does not list keep their 1-QB native.
  - **Prior week** (VP-8): the history snapshot
    `data/history/week-<content_week - 1>.json`, charts from `natives`,
    projections from `ppg`, as saved. The snapshot keeps no superflex
    overlay, so at `SF >= 1` the prior week uses the charts' 1-QB natives.
  - **Default roster** (the live default, `config/roster.json`, and the
    settings the chain compares, `pipelines/spec_reference/pipeline_live.py`):
    QB1 RB2 WR2 TE1 FLEX1, bench 7, so 7 starting slots and a 2,400-point pie
    at 12 teams (VP-5.1); the superflex combo is PPR, 12 teams, plus SF1. The older
    QB1 RB2 WR3 TE1 FLEX1 bench 6 default (8 starting slots, 2,688 at 12
    teams) was replaced on 2026-10-16 (JEG-563, ES-2).
  - A source *lists* player `i` when it has a finite native for him. His
    position comes from the naming table (`player_key`).
  - A chart's *estimated* players are the players VP-2.4 fills in for it.
    "Listed" never includes them.
- **Sort order** (a source's own order within a position): native
  descending, then listed before estimated, then `player_key` ascending
  (numeric). "Rank" is the 1-based position in that order.
- **Mean points per game** `m_i` = the arithmetic mean of the natives of the
  projections in `I` (VP-1) that list `i`. A projection that does not list
  `i` is left out, never counted as 0. A player no projection in `I` lists
  has no `m`. **Projected-points order** within a position: `m` descending,
  then `player_key` ascending; players without `m` are not in it.
- **Arithmetic.** IEEE doubles. No intermediate rounding anywhere, including
  the bench share, ratios, fits and estimates. Display rounds to one decimal.
  Ties mean exact equality of doubles. Sums run in sort order. A median of
  an even count is the mean of the two middle values.
- **Constants.** `BENCH_MIX_12 = {QB 10, RB 27, WR 33, TE 10}`.
  `IMPUTE_MIN_FIT = 3`. `ESTIMATE_FIT_N = 10`. `DEFAULT_BENCH_SHARE = 0.15`
  (OC-2). `BUDGET_PER_TEAM = 200` (OC-1, the default pie basis since
  2026-12-09); `PIE_PER_STARTING_SLOT = 28` (the old basis, kept as an option).
- **Week.** Everything below runs once per content week. The prior week runs
  the same steps on the prior inputs (VP-8).

### VP-1 The included set

1. A source is **eligible** this week when all three hold:
   - it is not unpublished: it does not serve a week before the setting's
     **view week**;
   - it has values at `L` (the section exists and the scoring is saved);
   - it is not missing from the build.

   **View week** (JEG-1177 week view; JEG-1782, Jeremy 2026-12-01: "Port
   week-view rule"). Each source serves a week (history index
   `served[s].week`). Over the setting's DDF Value sources (values at `L`,
   not hidden), newest = the highest served week; the view week is newest
   when more than half of them serve it, else newest - 1 (exactly half stays
   on newest - 1; a source with no served week counts and is not on newest).
   A source serving a later week than the view is priced on its saved copy of
   the view week (1-QB natives, VP-0), or is out ("no Week N saved") when it
   has none. A source serving an earlier week is out of the view entirely,
   not shown (no carry-forward). The prior week (VP-1.2) is the week before
   the view week. A reader-picked week replaces the default view week on the page.
   Without served weeks (no history, or a history from another build) the
   content week stands in for the view week and only weekly charts can be
   unpublished.

   **Held sources** (`validationHold` or `promotionHold` on its section, JEG-569
   part 2) and **divergence-excluded source-weeks** (a JEG-610 `exclude`
   resolution, PR 662) are eligible under this rule when they meet the other
   conditions: a held source with a section and values at `L` is in the pipeline
   like any other.  A **red** hold (`hold_level` absent or `"red"`) or a
   `promotionHold` marks the source **hidden**; an **amber** hold
   (`hold_level: "amber"`, JEG-726) labels the source but does not hide it,
   and does not bring back one a divergence review excluded (JEG-2381).
   A held source with no section or no values at `L` is out entirely.
2. **Included set `I`** = the eligible sources that also have a prior-week
   snapshot. If no eligible source has one (a first week, or no history), `I`
   = the eligible sources and there is no prior week.
3. `I` alone drives the mean points per game and with them the league
   allocation and the rosterable set (VP-2.2, VP-2.4), the DDF weights
   (VP-4), the fill-in peers (VP-2.4) and the DDF versions (VP-6.3). The
   same `I` is used for both weeks.
   **Hidden sources are in `I`** and so count in the allocation, the rosterable
   set, the DDF weights, the fill-in peers and the pie (VP-5). They are left
   out of the DDF Value blend they would feed (VP-6.3), the Indexed basis
   (VP-6.4) and the bench-weight readout (ES-14). They are still shown,
   labelled held, on Full value logic (JEG-1393 R5-OP-06).
4. A source outside `I` (unpublished with no week view, no prior week) is
   still shown from its kept section; one behind the view week is not (1). It goes through VP-2, VP-3, VP-5 and VP-6.4 against the
   same allocation, rosterable set, pie and DDF weights, with the charts in
   `I` as its fill-in peers, so its numbers stay on the page's scale. It
   contributes nothing to weights, peers, `m` or DDF.
5. The reader's value basis (`setBasis`, the Overrides tab; JEG-1044, which
   replaced the Customize "DDF blend" selection `setCompositeInputs`) changes
   only which Adjusted values the blended DDF Value averages and with what
   weights (VP-6.3), and so the Indexed basis (VP-6.4), tiers and ranking that
   read it. It never changes `I`, `m`, the weights, the pie, or any source's
   values.
6. ESPN has no special role anywhere. A missing ESPN is dropped like any other
   source, and the page renders with any non-empty `I`.

### VP-2 Native to value above waivers (per source, per position)

Every source runs this step in its own units: points per game for
projections, trade value for charts. Charts and projections use the same
rules, except that only charts are filled in (VP-2.4). Because the
allocation and the fill-in run on projected points, projection inputs reach
the chart DDF Value through this step (VP-6.3, "How projections price the
chart DDF Value").

1. **Lists.** Build each position's listed players in sort order.
2. **League allocation `alloc`** (the "size logic", OC-4). It runs **once per
   setting and week, on the projected-points order**, and every source uses
   the same counts. A source's own values never move a slot.
   - a. Dedicated: `d_p = T x D_p`.
   - b. Superflex: candidates are the players at 0-based index `>= d_p` of
     their position's projected-points order, at any position. Take the
     `T x SF` best by `m` descending, then position order, then `player_key`
     ascending. `sf_p` = the number taken at `p`. **Lead's reading:** Jeremy's
     "by assumed points, not VORP" covers the superflex slot as well, since it
     is a flex slot that also admits QBs.
   - c. Flex: candidates are the players at index `>= d_p + sf_p` of the
     projected-points order at RB/WR/TE. Take the `T x F` best, in the same
     order (`m` descending, position order, `player_key` ascending). `fx_p` =
     the number taken at `p`.
   - d. Bench (JEG-1121, `vorp_bench_allocate` in
     `pipelines/lib/roster_convention.py`, the engine's `vpAllocate`): the
     `T x B` seats are filled one at a time in one pass across positions. At
     each seat the candidate at `p` is the next non-starter in the
     projected-points order (`k` = the bench seats `p` already holds), scored
     `max(0, m) x c_p^(1 + floor(k / t1_p))`, where `c_p = (S_p / T) x (bye +
     miss_p)`, `bye = 1/17`, `miss_p` = QB 0.12, RB 0.14, WR 0.11, TE 0.15,
     and `t1_p = max(1, round(2 x c_p x T))`. The highest score takes the
     seat, ties to position order. A seat stays empty only when no candidate
     with positive points is left. Seat counts never depend on DDF Value.
     (Before JEG-1121 the seats were a D'Hondt apportionment, first over
     `BENCH_MIX_12`, then over the market bench ratios of JEG-560/561; that
     path stays behind `flex_bench_seats = false` for older fixtures, and the
     D'Hondt seats still set the chart-sigma band `N'` of ES-15.3.)
   - d2. **A loaded league (JEG-1188, Jeremy 2026-10-29: "we focus on vorp,
     let other managers make stupid decisions and capitalize").** When the
     setting carries the league's rostered players (`league_rostered`, and
     `league_reserve` for the ones in IR or taxi slots), its rosters set the
     bench and the waiver line instead of d, at one of two levels
     (`bench_level`). Three counts are kept apart and labelled apart:
     - *bench seats*: `T x B` from the settings (never derived from rosters);
     - *rostered depth* (`bench_basis: rostered_depth`, the **market** level,
       the other side's acceptance): `held_p` = active rostered players at
       `p` (reserve left out). JEG-1249: the market level's starters come
       from held players only (dedicated seats `min(T x slots_p, held_p)`,
       then superflex, then FLEX from the held remainder, in the projected-
       points order), so `b_p = held_p - S_p`, replacement index `R_p =
       held_p`, and no position holds more players than the league does.
       The modeled starters stay in `modeled_starters`; seats the league
       can't fill are the difference, never players;
     - *above replacement* (`bench_basis: above_replacement`, the **ddf**
       level, his value): `R_p` = the index in the projected-points order of
       the first player who is neither rostered nor in reserve (the best
       available free agent), `b_p = max(0, R_p - S_p)`.
     The waiver line at the ddf level is a player, not an index (JEG-1249):
     `replacement_key` names the best free agent, and each source prices
     its waiver at that player's own value in that source (listed or
     estimated). A source with no row for him uses its own best free player
     (the first row in its order no team holds, reserve counting as held);
     a source with no free row takes the insufficient_coverage path. The
     line can sit inside the starters when a free agent out-projects a
     starter; `S_p` itself never moves at this level. At the market level
     the waiver stays positional, at `R_p` in each source's own order (a
     depth count, not a named player). Each position's allocation carries
     `replacement`, `replacement_key`, `held`, `reserve`, `bench_basis` and
     `modeled_starters`. With no league none of this applies and the output
     is unchanged.
     The league page uses the levels only when the league is complete
     (`league_completeness`, fails closed to d): the team count equals the
     settings', no team is empty or below its starting spots, no player is
     on two teams, no pasted player is unmatched (unknown counts as
     unmatched), and every roster has a load time no older than 7 days.
     JEG-1249: on top of that, `DDFRosterProvenance.inferenceBlockers`
     (JEG-1241) must return nothing: every team's roster was read from a
     source (a local edit, a share link or an append is not a read), its
     unmatched count is known, and no page left its bench out
     (`bench_omitted`). A paste is read as the team's whole roster (Jeremy,
     2026-10-29: "This hasn't been an issue on prior pastes. The rosters have
     all filled up and the page is set up for manual checks and errors."), so
     `coverage_unproven` doesn't block and the note says the pastes are read
     as whole rosters. The load time is the source read (`observedAt`),
     never the last edit. A "Use league rosters" switch shows this (Jeremy,
     2026-10-29: "default to not using league specifics unless the rosters
     are filled in, and give the user visibility to that a toggle with a
     grayed out use of league specifics until criteria are met"): grayed
     out, with what is missing, until the league qualifies; on once it
     does; switching it off (saved with the league) prices the page with d.
     While the levels are on, the league page does not open its trades in
     Compare a trade (which prices with d) and says why.
     Contract: DDF Value and the bench-share weights come from the ddf level;
     the four trade charts and the expected depth that judges acceptance
     come from the market level. Compare a trade and the pair finder keep d.
     `roster_convention.league_depth` and the engine's `vpLeagueDepth` (and
     `league_completeness` / `vpLeagueCompleteness`) are the one rule.
   - e. Starters `S_p = d_p + sf_p + fx_p`. Rostered `N_p = S_p + b_p`. If the
     candidates run out, the untaken slots stay empty.
   - f. **No projection in `I`** (degenerate week). **Lead's reading:** there
     is no projected-points order, so each source runs a–e on its own sort
     order (superflex and flex by its own natives, the superseded OC-4 rule),
     there is no rosterable set and nothing is estimated (VP-2.4 is skipped),
     and VP-7.2 runs a–e on blended DDF Value.
   - g. **Fractional seats (JEG-1335; Jeremy, 2026-10-29 "Go with B" on
     JEG-1286, 2026-10-30 "Letter A" on JEG-1333).** Flex seats (c) are
     shared by the players near the cutoff: each candidate holds
     `Φ((m − τ) / σ)` of a seat, with `τ` set so the shares fill the `T x F`
     seats and `σ` = 0.75 PPG (`seat_sigma`; 0 is the hard rule above). With
     no league loaded and the VORP bench rule, bench seats are shared the
     same way on the bench rule's discounted points (σ scaled by the
     discount). A loaded league (d2) keeps its bench from the rosters, and
     the D'Hondt bench (d) is unchanged. Superflex (b) keeps
     the hard rule. The fractional counts become a weighted mix of whole
     allocations (systematic rounding; entries under 0.001 dropped and the
     rest renormalized). The pipeline runs once per allocation and every
     number is weight-averaged; counts and labels come from the heaviest
     allocation, and tiers and the default ranking are recomputed on the
     blended values. A row is marked as an estimate on a chart when any
     allocation estimated him there, with the heaviest such allocation's
     label; its other reason labels are the heaviest allocation's. Each
     source's per-player records keep its pie: a player
     off the source's work list in one allocation counts 0 there, each
     slice is restated at the blended rate (Σ w·rate·slice / blended rate,
     so rate × slice is the player's value; value above waivers likewise
     at the blended display factor), a budget moved to the other
     role or unpaid in some allocations is the weight-average with 0 where it
     was not, and the work order is the heaviest allocation's with the
     players listed only in others after it (`tests/test_fractional_seats_pie.py`).
     Indexed (VP-6.4) stays one factor per chart: the factor is the
     weight-average of the allocations' factors, and every player the
     blended chart prices is his native times it, so Indexed keeps the
     chart's own order (an average of the rows would give a player priced in
     only some allocations a part value, below players the chart ranks
     lower; `tests/test_rank_guard.py`).
     The output carries `allocation_mix` (weight, allocation)
     and `allocation_expected` (the weighted counts); `allocation`,
     `slot_fill` and the fill sets are the heaviest allocation's. The
     degenerate week (f) keeps the hard rule. Effect: a 1 PPG change in one
     source for one fringe player moves no other player by more than 1.0
     DDF Value on the 12-setting grid and the USO and Charlotte shapes
     (`tests/test_fractional_seats_stability.py`; worst 0.59, against 3.76
     under the hard rule). The worked example below keeps `seat_sigma` 0;
     its `variant_fractional_seats` block pins the same league at 0.75.
3. **Waiver line `w_p`**, read from the work list (the listed players plus,
   for a chart, its estimated players at `p`, in sort order):
   - If the work list is longer than `N_p`: for a chart, `w_p` = the value at
     0-based index `N_p`. For a projection, `w_p` = the mean of the values at
     indexes `N_p - 3` through `N_p + 3`, clipped to the work list (the 7
     players around the first non-rostered seat; JEG-1047, Jeremy 2026-10-29,
     option A, so one fringe player's projection does not reprice the whole
     position). A zero seat (`N_p = 0`, no team starts or benches `p`) is the
     same band clipped at the top: the mean of indexes 0 through 3 (JEG-1244;
     engine, Python reference and spec reference alike). The method is
     `roster_determined` when the player at `N_p` is listed and `estimated`
     when he is an estimated player.
   - Else, if the work list is non-empty: `w_p` = its last value. The method
     is `insufficient_coverage`.
   - Else: `no_players`. The source does not price `p`.
4. **Fill-in of rosterable players a chart does not list (OC-5, approved
   2026-10-09).** Projections are not filled in (**Lead's reading:** Jeremy's
   rule is written for charts, and a projection that does not project a
   player is already covered by the other projections in `m`).
   - a. **Rosterable set.** `R_p` = the first `N_p` players of position `p`'s
     projected-points order (the league's starters plus bench spots, ranked
     by projected points). **Fill set** `Fill_p` = the first `N_p + 1` (fewer
     if the order is shorter). **Lead's reading:** the one extra player is the
     first player past rosterable depth; he sets the waiver line, so a chart
     that lists exactly the rosterable players still has a waiver line. He is
     estimated and shown like the others.
   - b. A chart `c` gets an estimate for every player in `Fill_p` it does not
     list, **only at positions where it lists at least one player**. A chart
     that lists nobody at `p` does not price `p` (`no_players`).
   - c. **Peers** = the charts in `I` other than `c`, in source-key order,
     using their listed natives (with the superflex overlay at `SF >= 1`),
     never their own estimates.
   - d. **Ratio path** (from the other charts that list him). For each peer
     `k` that lists `i`:
     - `shared` = the players at `p` that both `c` and `k` list, in `c`'s sort
       order. The **fit set** is the last `min(ESTIMATE_FIT_N, |shared|)` of
       them (the 10 lowest on `c`; all of them when fewer than 10 are shared).
     - If the fit set has fewer than `IMPUTE_MIN_FIT` (3) players, or `k`'s sum
       over it is `<= 0`, the peer is not usable.
     - Otherwise `ratio_k = sum(c's natives over the fit set) / sum(k's natives
       over the fit set)` (a ratio of sums, not a median of per-player
       ratios), and `est_k = ratio_k x native_k(i)`.
     - If at least one peer is usable, `raw` = the median of the `est_k`.
   - e. **Curve path** (no chart lists him, or none of those that do is
     usable; **Lead's reading** for the second case). Points = `c`'s listed
     players at `p` that have `m`, in `c`'s sort order; take the last
     `min(ESTIMATE_FIT_N, count)`. If there are at least `IMPUTE_MIN_FIT` of
     them and their `m` values are not all equal, fit an ordinary
     least-squares line `native = a + b x m` (unweighted, `b = sum((m - mean
     m)(x - mean x)) / sum((m - mean m)^2)`, `a = mean x - b x mean m`) and
     `raw = a + b x m_i`. Otherwise (**Lead's reading**), if `c` lists a
     player at `p` with `m > 0`, take the lowest such player in `c`'s order,
     `low`, and `raw = native_c(low) x m_i / m_low`; else `raw = 0`.
   - f. **Order stays the chart's own.** The estimate is
     `min(max(raw, 0), lowest listed native of c at p)`. An estimated player
     never goes above the chart's lowest listed player at that position; at a
     tie the listed player sorts first (VP-0). `capped` = `raw` was above the
     cap.
   - g. Estimates use only listed natives and `m`, never other estimates, so
     there is no loop and the result does not depend on processing order.
   - h. **Display and counting.** An estimated player is a full member of the
     chart's work list: he counts in its waiver and starter lines, its groups
     (VP-3), its VORP vs waivers and Adjusted values (VP-5), its Indexed
     values (VP-6.4) and the DDF Value (VP-6.3). His row value on `c` is
     shown marked **estimated**, with a reason: "Estimated: <label> doesn't
     list him; scaled from <peer labels>" (ratio path) or "Estimated: no
     chart lists him; from <label>'s values against projected points" (curve
     path). This replaces CTL-006's "never displayed" for these players.
   - i. **Below rosterable depth.** A player a chart does not list and does not
     estimate, at a position the chart prices, is 0 on that chart in every
     view (VP-6.2). Players below rosterable depth therefore stay at or near 0
     for every source.
5. **Starter line `l_p`** (roster convention rule 3, JEG-560 in the
   references, JEG-630 in the engine) = the midpoint of the last starter and
   the first non-starter on the work list, `(x[S_p - 1] + x[S_p]) / 2` at
   0-based indexes. With exactly `S_p` players on the work list it is the
   last starter's value; with `S_p = 0` or fewer than `S_p` players it is
   `w_p`. Then `l_p = max(l_p, w_p)` (`starter_line` in
   `pipelines/lib/roster_convention.py`; the engine's per-source step in
   `runValuePipeline`). Before JEG-560 it was the value of the first
   non-starter.
6. **Per player** on the work list, listed or estimated:
   - value above waivers `v_i = max(0, x_i - w_p)`;
   - bench slice `bsl_i = max(0, min(x_i, l_p) - w_p)`, the part of his
     surplus that any rostered player at `p` provides;
   - starter slice `ssl_i = max(0, x_i - l_p)`, the premium over the
     starter line;
   - `v_i = bsl_i + ssl_i` exactly.
   - Display role: starter if rank `<= S_p`, bench if `<= N_p`, else waiver.
     The role is shown but does not price (OC-3: the slice only decides which
     group a player's value counts in).
   - These slices apply only without lineup parameters (the worked example's
     legacy mode). With them, the expected-starts parts of ES-5 replace the
     slices; that is how the page prices players.

### VP-3 Per-source implied weights (8 groups)

1. **Group totals** over the work list, estimated players included:
   `G_s[p, starter] = sum(ssl_i)` and `G_s[p, bench] = sum(bsl_i)`. That makes
   8 groups, position x starter/bench.
2. `G_s` = the sum of the 8 (the denominator of the weights; the display
   factor of VP-5.6 uses the raw surplus instead). If `G_s = 0`, the source has no implied weights.
   It is left out of VP-4, and its VORP vs waivers and Adjusted values are 0
   for every player on its work list.
3. **Mixes** (unit-free, so a chart and a projection are comparable):
   - starter mix `sig_s[p] = G_s[p, starter] / sum over q of G_s[q, starter]`,
     defined when that sum is `> 0`;
   - bench mix `beta_s[p] = G_s[p, bench] / sum over q of G_s[q, bench]`,
     defined when that sum is `> 0`.
4. **Bench share (OC-2; fixed-share mode only, under expected starts the
   bench share is an output, ES-15.1).** `bs` = 0.15 unless the reader has set the
   bench-share override (once a slider; no current page has one), which
   replaces it (**Lead's reading:** the slider stays
   as a reader override; 15% is its default, and source-implied shares are
   never used). Each source is normalized to it at the source level: its
   weights are `w_s[p, starter] = (1 - bs) x sig_s[p]` and
   `w_s[p, bench] = bs x beta_s[p]`. A source whose bench mix is undefined
   (no bench surplus) shows `w_s[p, starter] = sig_s[p]` and bench 0; one whose
   starter mix is undefined shows `w_s[p, bench] = beta_s[p]` and starter 0.
   These per-source weights are reported; VP-4 averages the mixes, which
   equals averaging the normalized weights and renormalizing each half.

### VP-4 DDF weights

**VP-4.1 to 4.3: fixed-share mode only (not live).** Live is expected-starts
mode (ES-15.1): `W` is the per-group mean of the sources' own weights `w_s`
over the sources VP-4.1 counts at that position (hidden ones included),
renormalized to 1, and the bench share is an output (`benchShareApplied`, the
bench groups' total: 6.5% at the default setting on 2026-11-07), not `bs`.
Do not confuse it with the ES-14 bench-share readout (the bench tier's share
of each position's DDF Value, which Team calls the bench weight; overall 8.3%
that day). JEG-1393 R4 (OP-01, OP-11).

1. `Sraw[p]` = the mean of `sig_s[p]`, and `Braw[p]` = the mean of
   `beta_s[p]`, each over the sources in `I` that have weights (VP-3.2), have
   that mix defined and do not have `no_players` at `p`. Empty means 0.
2. `bs* = bs` when `sum(Sraw) > 0` and `sum(Braw) > 0`; `bs* = 0` when
   `sum(Braw) = 0` (no bench surplus anywhere, e.g. `B = 0`); `bs* = 1` when
   only `sum(Sraw) = 0`.
3. `W[p, starter] = (1 - bs*) x Sraw[p] / sum(Sraw)` and
   `W[p, bench] = bs* x Braw[p] / sum(Braw)` (0 where the denominator is 0).
   The bench groups of `W` therefore sum to exactly `bs` (15% by default in fixed-share mode) and
   the starter groups to `1 - bs`.
3a. **2-QB league, no superflex slot** (JEG-1366, Jeremy 2026-10-30, pick A
   on the before/after on the ticket). When the roster has 2 or more
   dedicated QB slots and `SF = 0`, at each whole-seat allocation before
   fractional-seat blending (VP-2.2g), the QB groups of `W` are the mean of
   `W_s[QB, r]` (expected starts, ES-15.1) or of `sig_s[QB]` / `beta_s[QB]`
   scaled by `1 - bs*` / `bs*` (fixed bench share) over the projections in
   `I` only: the league's own points above its 2-QB waiver line, at its own
   starter line. RB/WR/TE keep their relative weights and are rescaled so `W`
   still sums to 1 (with a fixed `bs`, starters and bench separately, so the
   bench total stays `bs*`). The charts' superflex / 2-QB lists still set
   each chart's spread within QB. A superflex league is unchanged (its extra
   seat has an RB/WR/TE fallback), and with no projection in `I` this step
   does nothing. Historical pre-fractional-seat 12-team fixture of 2026-10-30
   (`seat_sigma = 0`): the QB share goes from 30.5
   to 32.3% to 36.0 to 38.4%, the top 24 QBs +17 to +22% (every QB valued
   above 1 point +17 to +28%), every RB/WR/TE -8 to -10% (`ValueModel.usesTwoQbNativeShare`,
   `value_reference.uses_two_qb_native_share`,
   `spec_reference.value_pipeline.two_qb_native_share`;
   `tests/test_jeg1366_two_qb_native_share.py`).
4. **Reader position shares** (BE-2 / MR-16), when set:
   `W[p, r] = W[p, r] x share_p / (W[p, starter] + W[p, bench])`, skipped
   where that sum is 0. Applied after 3, so with position shares set the
   bench total follows the shares. The projections' own split is scaled by
   the reader's change instead (6, JEG-1616).
5. On the old `"all"` split (see 6 for the live rule): every source in `I`
   counts once (four charts and three projections, so 7 at full strength). There is one weight set per league setting and week,
   shared by all three DDF versions (OC-6). The projections' mixes are in it,
   held ones too, so this is the main route by which projection inputs move
   the chart DDF Value (VP-6.3, "How projections price the chart DDF
   Value").
6. **Charts-only split (JEG-1569; live from 2026-11-11, Jeremy's go "Flip now", 2026-11-11, after "Flip all now.", 2026-11-09).** Jeremy, 2026-11-07
   (multiple choice on the JEG-1569 report): option A, "charts-only becomes the
   new default for DDF Value's position split", shipped with the trade value
   audit article and flipped only on his explicit go; DDF Projections gets its
   own projections-only split; the 2-QB rule (3a) uses the charts only.
   `DDF_VALUE_SPLIT_DEFAULT = "charts"` in `value-model.js` and the
   `"charts"` default of `League.ddf_split` in `value_reference.py` make this
   the live rule; `"all"` (1-5 as written, 3a included) is the old split. A run
   picks `"charts"` with `setting.ddf_split` (engine), the engine-local global
   `DDF_VALUE_SPLIT`, the `DDF_VALUE_SPLIT` environment variable (Python
   reference, and the engine under Node), or get-values' `split` parameter; the spec reference takes `Setting.ddf_split`.
   With `"charts"`:
   - `W` = 1-3 over the charts in `I` only, with no 3a projection rule (the
     charts' superflex / 2-QB lists set the QB share). It prices the charts,
     and so `ddf_value` and `ddf_value_charts`.
   - `W_proj` = 1-3 over the projections in `I` only. It prices the
     projection sources, and so `ddf_value_projections` (the "DDF
     (Projections)" alternate). A reader basis that mixes the two families
     averages each source's Adjusted value on its own family's split.
   - Reader position shares (4) are `W`'s shares as set. `W_proj` keeps its own
     split, scaled by the change the reader made (JEG-1616, Jeremy 2026-12-24,
     option B there): each position's two weights are multiplied by
     `share_p / (W[p, starter] + W[p, bench])` with `W` before shares, skipped
     where that sum is 0, and `W_proj` is then renormalized to 1. So a small
     edit is a small change on every source, also while DDF Value runs on the
     projections (JEG-2063). Allocation, waiver lines, the
     pie, VORP display and Indexed scaling are unchanged; the mean-points route
     of VP-6.3 stays (the charts have no points).
   - No chart with weights: `W` as 1-5 (all sources, 3a included). No
     projection with weights: the projections are priced on `W`.
   - The result carries `ddfSplit`, `ddfWeightsProjections` and
     `budgetsProjections` (engine; Python `ddf_split`,
     `ddf_weights_projections`, `group_budgets_projections`, diagnostics
     `ddfWeightsProjections`), and each source its own `budgets` (engine).
     On `"all"` none of these keys exist, so the live output is unchanged.
   Week 9 impact (report `06-audit/ddf-value-charts-only-split-2026-11-07.md`
   in the handoff folder): the superflex QB share goes from 31.2-36.5% to
   25.8-29.2%; standard 1QB RB from 51-59% to 46-54%; full-PPR 1QB moves less
   than 0.6 points; order within a position and DDF tiers are unchanged.
   Tests: `tests/test_jeg1569_charts_only_split.py`.

### VP-5 Fixed league pie and Adjusted values

1. **Pie** (OC-1, JEG-1745): `Pie(L) = 200 x T`, $200 per team (Jeremy,
   2026-12-09: "in a 12 team league, the whole pie is 12 x 200. In a 14 team
   league 14 * 200. 8 team, 8 x 200."). It depends on neither scoring, bench
   nor roster shape: 1,600 / 2,000 / 2,400 / 2,800 at 8 / 10 / 12 / 14 teams,
   default or superflex roster. K and DEF are not in the pie. Every engine
   takes it as `pie_basis` (default `"per_team"`) and `budget_per_team`
   (200): `value-model.js` `setting.pie_basis`, `League.pie_basis` in
   `value_reference.py`, `Setting.pie_basis` in the spec reference, `_pie()`
   in `expected_starts_model.py`.
   The old basis, `pie_basis = "per_slot_28"`, is `28 x T x (sum of D_p + F +
   SF)`, 28 per starting slot (2,352 at 12 teams on the 7-slot roster, 2,688
   with superflex); it stays as an option to reproduce earlier results and the
   hand-checked worked example declares it. The pipeline is linear in the
   pie, so the two bases differ by one factor per setting, `200 / (28 x
   starters)` (1.0204 on the 7-slot roster, 0.8929 with superflex): order,
   weights, allocation, waiver lines and tiers do not move ("we just want to
   adjust scales", Jeremy, 2026-12-09).
2. **Budgets**: `b[g] = Pie x W[g]`. In fixed-share mode the bench budgets
   total `Pie x bs` (15% of the pie by default) for every source. Under
   expected starts (the live method) they total the bench groups' share of
   `W`, an output, the same for every source. It moves with the data, so this
   file does not carry a live figure: Full value logic prints today's
   ("DDF weights = the average"). For reference, on 2026-11-07 at Full PPR,
   12 teams, the default roster it was 6.5% (152.4 of the 2,352 pie;
   `benchShareApplied` 0.0648, Full value logic built at d788d34a8).
3. **Unfunded groups.** When a source has `G_s[g] = 0` while `b[g] > 0`, and
   the other group at the same position has `G_s > 0`, the budget moves to
   that other group. If both are 0 (the source has no surplus at `p`), the
   budget stays unpaid and is reported in `unfundedGroups`. **Lead's
   reading:** Jeremy's OC-5 answer replaced the question with the fill-in
   (VP-2.4), which removes nearly every unfunded group; this move is kept
   only as the residual rule (the earlier recommendation A).
4. **Rates**: `r_s[g] = b'_s[g] / G_s[g]`, or 0 where `G_s[g] = 0`.
5. **Adjusted value**:
   `A_i = r_s[p, bench] x bsl_i + r_s[p, starter] x ssl_i`.
   - Each source's group totals equal the budgets, and its total equals the
     pie, both counted over the work list (estimated players included, and
     shown).
   - Order (JEG-1393). **Indexed** keeps each chart's published order
     (VP-6.4: one factor per chart, also under the allocation mix).
     **Adjusted does not guarantee it.** Within a position the start-worthy
     and fill-in parts are paid at different rates, and the fill-in part
     falls as a player rises above the bench bands; under fractional seats (VP-2.2g) each
     allocation has its own work list, estimates and lines, averaged
     afterwards. So two players at the same position can swap, in practice
     near the waiver line where an estimate differs by allocation. Full value
     logic counts the swaps at the current setting ("Fixed league pie, paid
     on the DDF weights"). *Historical:* in fixed-share mode with one
     allocation, `A` is continuous and non-decreasing in the native (both
     slices are, at non-negative rates), so the order held; that was the
     earlier wording of this bullet.
   - Multiplying a source's natives by a constant changes nothing.
6. **VORP vs waivers (display)** (current rule, ES-15.4):
   `V_i = v_i x Pie / sum_j v_j`, where the sum is the source's **raw**
   value above waivers over its work list, before any expected-start
   weighting (the engine's `surplusTotal`, `surplus_total` in
   `value_reference.py`). It is not `G_s`: under expected starts the parts
   sum to less than `v`, so `Pie / G_s` would overprice every reading. With
   the allocation mix (VP-2.2g) the factor is set in each allocation and the
   displayed `V_i` and the factor are weight-averaged over the mix (not
   `Pie /` the averaged surplus); a player off the work list in one
   allocation counts 0 there. That is one factor per source, so every
   source's total over its work list equals the pie: the same exact scale,
   with each source keeping its own weighting. *Historical (fixed-share
   mode):* there `v_i = bsl_i + ssl_i`, so `sum v = G_s` and the factor was
   written `Pie / G_s`.

### VP-6 Rows, DDF Value and Indexed

1. **Rows.** Every player any source lists, held sources included, gets a
   row. This includes every player on ESPN's list (JEG-496).
2. **Row value of source `s` for player `i`**, in any view:
   - `s` lists `i`: the view's value (`A_i`, `V_i`, or Indexed from 4).
   - A chart that estimated `i` (VP-2.4): the view's value from his estimate,
     marked estimated with its reason.
   - A chart that neither lists nor estimated `i`, at a position it prices:
     **0** in every view ("Below rosterable depth; <label> doesn't list
     him").
   - A projection that does not list `i`: null, "<label> doesn't project this
     player". Razzball: from the 4th day after it last listed him; until then
     his last number (JEG-2174).
   - `no_players` at `p`: null, "<label> doesn't price <pos>".
3. **DDF Value, three versions** (JEG-497, JEG-1073). Each is one number
   across every view and tab.
   - `ddf_value` (blended): the **charts** in `I`, Adjusted values, equal
     weight (JEG-1073, Jeremy 2026-10-25: "Keep adj trade chart avg as the
     main ddf and projections as an alt"; this reverses the JEG-804 answer
     to JEG-613 Q4 of 2026-10-22). No chart in `I`: null, never a fallback
     to projections. **JEG-2063 (Jeremy, 2026-12-22, "Under 2 charts")**
     narrows that to weeks with `MIN_CURRENT_CHARTS = 2` current charts (in
     `I`, not hidden): under it `ddf_value` is `ddf_value_projections`
     (unless no projection is current, when the charts stay), and the site
     says so. `ddf_basis` names the family in use.
   - `ddf_value_charts`: the charts in `I` (equal to `ddf_value` unless a
     reader basis or override is set).
   - `ddf_value_projections`: the projections in `I`. **JEG-2081 (Jeremy,
     2026-12-22, "Count it as 0")**: in this average a current, not hidden
     projection that prices `p` (not `no_players` there, the charts' test)
     but does not list `i` counts **0**, the implied 0 a chart gets in 2.
     One held for `i` (`rz_held`; nobody since JEG-2190), or whose holds are
     unknown, is skipped. "Nobody held" is known, not unknown.
     The row value in 2 stays null; a reader's weighted basis is unchanged.

   **Reader basis (JEG-1044, Jeremy 2026-10-24).** The default is the
   above: our methodology. A reader may instead choose one source (any of the
   seven: ESPN, CBS rest of season, Razzball, FantasyCalc, USA Today,
   FantasyPros, CBS trade chart) or a blend of any subset with whole-percent
   weights `w_s` (1 to 100; 0 leaves a source out). Only `ddf_value` (blended)
   follows it, as `sum(w_s x A_s,i) / sum(w_s)` over the chosen sources in `I`
   that are not hidden and price `i`, re-normalised per player (the weights are
   proportions: 60/40 is 3/2). A one-source basis is that source's Adjusted
   value and is not flagged "Only one source" (the reader chose it); a
   multi-source basis that only one source prices for a player is. A basis none
   of whose sources is usable (not in `I`, or hidden) falls back to our
   methodology and says so (`basis.fellBackToDefault`). `ddf_value_charts` and
   `ddf_value_projections` ignore the basis (the projections version stays the
   equal-weight reference). A reader's per-player override is a row-level
   overlay after the pipeline: it replaces the blended value on that row only
   (JEG-1073: the projections version is a separate alternate and is not
   overridden) and is never an input to any Adjusted value, Indexed factor,
   pie total or the charts-only and projections versions. It comes in two kinds
   (JEG-1058): an absolute value ("worth 58.0") or an adjustment ("+5", "-3")
   added to the pipeline's own value for that player, clamped to the 0-100
   value scale; a player no source prices has no pipeline value, so an
   adjustment is his value. An override that arrives from outside the editor
   (a share link, an import, a saved record) is put on the same scale: an
   absolute value above 100 is capped, and an adjustment is capped to the span
   of the scale, so the value the reader sees is the value that is applied.
   Everywhere the overridden value shows it carries a
   badge (JEG-1059) that says what the reader set and what it was before, and
   the player detail panel shows "Your override: 58.0" above the unchanged
   source breakdown. The basis is the reader's, so the
   prior week is run on it too.

   **How projections price the chart DDF Value** (JEG-1280 ledger,
   JEG-1283). `ddf_value` averages only the charts' Adjusted values, but
   every chart is priced on the shared league model, so projection inputs
   still move it. Jeremy, 2026-10-29, on the JEG-1280 ledger: "A." That is,
   keep the measured coupling and document it; no number, default, weight
   or hold changes. The routes:
   - **Mean points.** The mean projected points over the projections in
     `I` set the starters and bench seats (`allocate`, VP-2.2), and with
     them each chart's starter and waiver lines. They also set the fill-in
     set and the curve estimates (VP-2.4).
   - **DDF weights** (old `"all"` split only; since JEG-1569 the charts'
     split averages the charts alone, so this route is closed). The weights average every included source's own mix
     (VP-3, VP-4), held sources included. A projection change shifts that
     source's mix, and every chart is then repriced on the new weights
     (VP-5).
   - **Held and excluded.** A hidden held projection (VP-1.1) is left out of the DDF blends
     (this section) but still steers the stages above, exactly as when it
     is visible. An excluded one (outside `I`) does not: it moves nothing.
   - **Zero and absent.** A 0.0 listing counts in mean points as 0.0; an
     absent player is left out of the mean.
   - **Sizes** at main `430791c4` (fixture built 2026-10-29, default
     league, one-player projection waiver line). A ±1 PPG edit to one
     projection source's waiver-line player moves the worst-hit other
     player's DDF Value by a median 0.11 and up to 1.8, often at another
     position. Removing a 0.0 listing that decides a flex seat moves it by
     up to 2.1. About 86% of the move goes through the DDF weights; fill-in,
     bench and lineup carry the rest. These are synthetic edits, not a
     forecast, and they predate the seven-player waiver line (#1077, JEG-1244):
     rerun the ledger (`ledger.py freeze`, then `run`) once that lands.
   - **Not chosen** (2026-10-29): option C (held sources out of these
     pricing stages) and option D (zero listings out of mean points). Both
     are recommended for `docs/math-review-agenda.md`; neither is decided.

   Ledger: `docs/research/projection-influence-ledger/README.md` (PR #1146).

   (Before JEG-1044, "narrowed by the reader's selection": the Customize DDF
   blend tab's choice of projection sources, equal weight. That control is
   retired; its saved choice migrates to the basis.) Value = the
   equal-weight mean of the numeric Adjusted row values of those sources,
   estimated values included. Zeros count; nulls are left out. Exactly one
   value gives that value with `lowConfidence` ("Only one source prices this
   player"). None gives null ("No source prices this player"). A hidden
   (held or divergence-excluded) or unpublished source is never an input.
4. **Indexed** (JEG-499, display only). For each chart `c`, `shared` = the
   players `c` **lists** (estimated players excluded) who have a numeric
   blended DDF Value, genuine zeros included (OC-8). Then
   `f_c = sum(ddf_value over shared) / sum(native_c over shared)` and
   `Indexed_i = native_i x f_c` for listed and estimated players (estimated
   ones marked). Under a reader basis (JEG-1044) "blended DDF Value" is the
   reader's basis, so every chart is rescaled to it and the page says so
   ("Rescaled (to FantasyCalc)"); `f_c` is a uniform scale, so a chart used as
   the whole basis has Indexed total = its Adjusted total over the shared
   players, not a factor of 1. The identity `Indexed total = basis total over
   shared` holds for every basis, so `fixedPieIndexed` stays gated.
   - It is one positive factor, so the chart's own order survives exactly
     (rank guard; estimated players sit at or below the lowest listed one).
   - If the native sum is `<= 0`, the `ddf_value` sum is `<= 0` (the factor
     must be positive), or `shared` is empty, Indexed is null
     for the whole chart, players below rosterable depth included: "Not
     enough shared players to index".
   - Otherwise players below rosterable depth follow rule 2 (0).
   - Projections have no published scale. In the Indexed tab ("Trade charts
     (as published)") they are available as their Adjusted values but
     **off by default** (OC-7): not drawn until the reader turns them on.

### VP-7 Slot filling, zones, tiers, ranking

1. **Mean points per game** `m_i` as in VP-0.
2. **Slot fill** = the league allocation of VP-2.2 (`S*_p = S_p`,
   `N*_p = N_p`); with fractional seats (VP-2.2 g), the heaviest
   allocation's. The zones on the curve sit at these counts. With no
   projection in `I`, slot fill runs VP-2.2 a–e on blended DDF Value.
3. **Tier** (`ddfTier`). Within a position, rank by blended DDF Value
   descending, then `m` descending (missing last), then key ascending.
   - DDF Value 0: waiver.
   - Rank `<= S*_p`: starter.
   - Rank `<= N*_p`: bench.
   - Otherwise waiver.
   - No DDF Value: no tier.

   **Tiers follow seats, not the sign of the value** (JEG-1128, Jeremy's
   logged pick A, 2026-10-28). The tier says where a player ranks against the
   league's starter and roster seats; it does not say whether his DDF Value
   is above 0. Two cases follow, both expected:
   - *Positive-valued waiver.* A player whose rank is past `N*_p` can keep a
     small positive DDF Value and is still waiver. DDF Value averages each
     source's Adjusted value, which is scaled from that source's value above
     its own waiver line (VP-2.3, VP-5), and each source draws that line in
     its own order. With no league loaded, a chart's line is its first player
     past the rostered count and a projection's is the mean of the 7 players
     around that seat (JEG-1047), so the players just past the seat who
     project above that mean stay positive in the projections too. A player
     one source rosters can therefore rank past the blended roster seats.
     Fractional seats (VP-2.2 g) add a third reason: a player inside the
     seats in a lighter allocation of the mix keeps part of that value in
     the blend. The player tag is Drop, or Stash when his start probability
     is at least 0.25 (`STASH_START_PROBABILITY`), never Hold.
   - *Zero inside the seats.* A player ranked within `N*_p` whose DDF Value
     is exactly 0 is waiver, not bench, so no starter or bench player is
     ever at 0. "0" means within 1e-9 of 0, so float noise in one
     implementation (1.2e-18 against 0.0) cannot split a tier (JEG-1853). This only happens when a position has fewer positive values
     than roster seats.

   The seats are the allocation the page prices with (VP-7.2): with
   fractional seats, the heaviest allocation's whole counts, applied to the
   blended values. With league rosters loaded (VP-2.2 d2), the league's
   rosters set the rostered counts, so the same two cases apply to them.

   Making the tier follow positive value instead (option B) would move every
   positive-valued waiver to bench, turning its Drop tag into Hold, so the
   bench tier would hold more players than the roster seats (16 to 30 more
   per league on the data below). Curve zones, the tier counts on the curve
   and the tier groups in trade targets would move with it. It is a method
   change only Jeremy can authorize. `tests/test_tiers_follow_seats.py` pins
   both cases in the engine and both references.

   *Current example* (data of 2026-10-31, values for week 8, 12 teams, Full
   PPR, no superflex, default roster, fractional seats on; engine and Python
   reference agree on every tier):

   | Position | Seats, heaviest allocation (starters / rostered) | Last bench player | First waivers, still positive | First 0 |
   | --- | --- | --- | --- | --- |
   | WR | 33 / 68 | #68 Kalif Raymond 0.0327 | #69 De'Zhaun Stribling 0.0327, #70 Dontayvion Wicks 0.027 | #80 |
   | TE | 12 / 20 | #20 Mark Andrews 0.432 | #21 Dalton Schultz 0.098, #22 Tyler Higbee 0.027 | #29 |
   | RB | 27 / 60 | #60 Jeremy McNichols 0.017 | #61 MarShawn Lloyd 0.014, #62 Ty Johnson 0.013 | #69 |
   | QB | 12 / 20 | #20 Aaron Rodgers 0.042 | #21 Deshaun Watson 0.018 | #24 |

   The WR line falls between two players a hair apart: the seat, not the
   value, decides. Across the 12 combos (3 scorings x 8/10/12/14 teams) on
   that data, every league had positive-valued waivers (largest 0.847, TE
   Hunter Henry in Half PPR 10 teams), and no position had a zero inside
   its seats, so every 0 was waiver by rank as well. Full table:
   `docs/claude-log/2026-10-29-jeg-1128-seat-tiers.md`.
4. **Default ranking, lock and curve**: blended `ddf_value`, descending, then
   key ascending; nulls last. The other two versions can be chosen like any
   series.
5. No source is required to render. With an empty `I`, every DDF Value is null
   ("No source available this week") and Indexed is null. The page still
   renders.

### VP-8 Weeks and the change since last week

1. The prior week runs VP-2 to VP-7 on the prior inputs:
   - each source in `I` uses its prior-week snapshot ("Week-Over-Week
     Snapshots");
   - the same `L`, the same `I` and the same pie;
   - prior-week `m` (so a prior allocation and rosterable set) and
     prior-week peers.

   That gives prior weights, prior Adjusted values, prior DDF versions and a
   prior Indexed factor. Nothing from the current week enters the prior week.
2. The change is the current value minus the prior value, for each DDF
   version, when both exist. It moves when either the source or the average
   weights moved. That settles MR-07 as option (b).

### VP-9 How each league setting enters

| Setting | Where it enters |
| --- | --- |
| Scoring | Which natives: each chart's list at that scoring; points per game at that scoring, and so `m`. |
| Teams `T` | The league allocation (VP-2.2), and with it the rosterable set, the waiver and starter lines; the pie. |
| Dedicated slots, flex | The league allocation (flex by projected points); the pie. |
| Superflex `SF` | The league allocation (by projected points); the chart natives' superflex overlay; the pie. |
| QB slots `>= 2` | The league allocation; the chart natives' superflex overlay, as with `SF >= 1` (JEG-1365). |
| Bench per team `B` | Bench seats, so `N_p`, the rosterable set and the waiver line. Not the pie (OC-1). |
| Bench share | Computed from the expected-starts parts by default (ES-15.1), not a fixed percentage. An explicit bench-share override replaces it (`benchShareOverride`, kept with the reader's saved league settings or carried in a shared Build a Trade link's `bso`; no current page has a bench-share slider). 15% (`bs`, OC-2) applies only to fixed-share mode (VP-3.4). JEG-1393 R5-CX-01. |
| Reader position shares | Only when the reader sets them (VP-4.4; VP-4.6 for the projections' own split). |

The charts' saved lists are 12-team lists. At every `T` and roster the same
natives are deconstructed at the reader's setting. That is the publisher's
valuation applied to the reader's league, and it is labelled derived, as
today.

### Spec rulings (lead, 2026-10-09)

The first three-way comparison on live data found the places where the text
above left a choice. Each was settled here, and the text above now states it:

- **Projection precision.** Full-precision per-game points, not the
  display-rounded section copies (VP-0).
- **ESPN ineligible players.** Listed at 0 and counted as 0 in `m` (VP-0).
- **Superflex overlay.** It sets every player it lists, adding players only
  it lists (VP-0).
- **Prior week at superflex.** 1-QB natives, since no overlay is saved (VP-0).
- **Default roster.** Stated in VP-0.
- **Null Indexed factor.** The whole chart is null (VP-6.4).
- **Zero DDF sum.** A chart whose shared players all have DDF Value 0 gets a
  null factor, not 0 (VP-6.4; SA-17).
- **Prior-week ESPN ineligible players.** The prior week uses the history
  snapshot as saved. Week 4's ESPN snapshot did not save ESPN's ineligible
  players, so in the prior week they are not listed by ESPN rather than
  listed at 0 (SA-18). Whether to rebuild them at 0 is on the math review
  agenda.
- The remaining readings the clean-room reference recorded (SA-7, SA-8,
  SA-10 to SA-16 in `pipelines/spec_reference/SPEC_AMBIGUITIES.md`) stand
  as written there unless the three-way comparison shows a disagreement
  they cause. At the 1-QB settings, every disagreement between the Python
  reference and the clean-room reference on 2026-10-09 traced to the
  projection precision above.

### VP-10 Retired, and what replaces each

| Retired | Replaced by |
| --- | --- |
| Per-player `*_adjusted` fit: `build_adjustment_inputs.py` position/tier affine cells | Each chart's own Adjusted values (VP-2 to VP-5) |
| `adjustment-inputs.json` and its identity-fallback cells ("Not enough players to fit an adjustment", "Adjustment fit refused") | Nothing. There is no fit, so there are no fallback cells and no blank-cell rule |
| `refitLiveCells` / `buildLiveAdjustedMap` (live refit against the ESPN two-tier leg; GAP-ADJ-CLIP-ZERO's clip) | VP-5. No clip: values are non-negative by construction |
| `shapeToAnchorPeaksThenSharedTotal` (per-position peak pin, then shared total) | VP-5. Group totals equal pie x DDF weights by construction |
| CBS ROS / Razzball level-matched to ESPN (option C, total only) | Each projection's own VP-2 to VP-5 |
| The ESPN top = 70 unit: two-tier `70 / max`, `OUR_MAX`, `positionalMaxForSetup`, the Adjusted view's 70 factor | The fixed league pie (VP-5.1) |
| ESPN group totals as DDF weights ("the anchor's total for that group") | The average of the source mixes with bench fixed at 15% (VP-3, VP-4); since expected starts (OC-9), the mean of the sources' own weights with the bench share computed (ES-15.1) |
| ESPN-measured positional pies (`espn_pies.json`) and the two-tier glide as the projections' value | VP-2.6 slices and VP-5 rates. The bench share keeps its meaning as the share of the pie paid on bench slices (15% by default in fixed-share mode; computed under expected starts, ES-15.1), without the softplus glide |
| Source-implied bench share (the first draft's OC-2 A) | 15% fixed default, every source normalized to it (VP-3.4); fixed-share mode only since expected starts (OC-9), where the bench share is computed from the parts (ES-15.1) |
| Indexed factor against the ESPN leg (`order_preserving_rescale`, `derivePublishedSetup`'s live-anchor factor, the 40-player fallback) | VP-6.4 against blended DDF Value |
| Default lock and curve on ESPN; ESPN tier (V2-TIER-VS-ESPN-LEG) | VP-7.3 / VP-7.4 on DDF Value |
| Slot filling and zones by ESPN points per game | VP-7.1 / VP-7.2, the mean of the included projections |
| ESPN as the only source whose absence refuses to render | VP-1.6 / VP-7.5 |
| Saved `vorp_views` (`build_imputed_vorps.py`) at the 12-team setup | VP-2 to VP-5 at every setting |
| One DDF Value per view (`ddfByView`), and the charts dropping out of two views' DDF (MR-17) | VP-6.3, one number per version in every tab |
| D'Hondt surplus-weighted flex with a preliminary waiver line ("Publisher Flex Allocation"), and the first draft's per-source greedy flex by own values | VP-2.2: one league allocation, flex and superflex by projected points (OC-4). The bench D'Hondt stays |
| Hidden imputed extension of short charts (tail-median ratio, mean over peers, `imputed_from_other_charts`, never displayed) | VP-2.4 fill-in of the rosterable set: last-10 ratio of sums, median over peers, curve fallback, shown as estimated |
| A chart that does not list a player gives 0 when "fully loaded", null otherwise | VP-6.2: estimated if rosterable, 0 below rosterable depth |
| Copy that calls ESPN the anchor or the core weight | DDF Value is the core value (JEG-499) |

### VP-11 Front-end contract (keeps existing names where the meaning is unchanged)

- **Series in `row.values`**, in the active tab:

  | Key | Indexed tab ("Trade charts (as published)") | VORP vs waivers tab | Adjusted values tab |
  | --- | --- | --- | --- |
  | `cbs`, `fantasycalc`, `fantasypros`, `usatoday` | Indexed (VP-6.4) | `V` (VP-5.6) | `A` (VP-5.5) |
  | `espn`, `cbsros`, `razzball` | `A`, available, off by default (OC-7) | not drawn | `A` |
  | `espn_vorp`, `cbsros_vorp`, `razzball_vorp` | not drawn | `V` | not drawn |
  | `ddf_value`, `ddf_value_charts`, `ddf_value_projections` | the same in every tab | | |

  `fantasycalc_adjusted`, `usatoday_adjusted`, `fantasypros_adjusted` and
  `cbs_adjusted` are retired. The front-end change that stops reading them
  ships in the same release.
- **Estimated values.** New row field `estimated: {sourceKey: reason}` for
  every chart value that comes from VP-2.4. The value cell, tooltip and
  inspector mark it "estimated" and show the reason. Estimated values are
  drawn like listed ones.
- **DDF row fields.** These keep their names and now describe blended
  `ddf_value`: `ddfReason`, `ddfCount`, `ddfSources` (source keys, such as
  `fantasycalc`), `ddfLowConfidence`, `ddfConfidenceNote`, `ddfPrior`,
  `ddfPriorCount`, `ddfPriorLowConfidence` and `ddfTier`.
  - New: `ddfByVersion: {blended, charts, projections}`. Each entry is
    `{value, count, sources, reason, lowConfidence, prior, priorCount,
    priorLowConfidence}`.
  - `ddfByView` is retired.
  - `missingReasons` keeps its texts, minus the two identity-fallback
    reasons, "Adjustment data failed to load" and "Chart doesn't list players
    this deep at <pos>". It gains "<label> doesn't price <pos>", "Not enough
    shared players to index", "No source available this week" and "Below
    rosterable depth; <label> doesn't list him".
- **Composite API.** `getCompositeInputs([version])` and
  `getCompositeValues([version])`, where `version` is `"blended"` (default),
  `"charts"` or `"projections"`.
  - JEG-1044: `setBasis(config, publish = true)` / `getBasis()` / `resetBasis()`
    set and read the reader's value basis (`null`/`"default"`, `{mode: "single",
    source}` or `{mode: "blend", sources?, weights: {key: percent}}`; returns
    `{ok, mode, isDefault, source, sources, weights, percents, label,
    shortLabel, rescaledLabel, applied, members, fellBackToDefault,
    sourceStates}`). `setCompositeInputs(keys)` is a thin alias (an
    equal-weight blend of the named projections; all three = default).
  - The former `view` argument is accepted and ignored.
  - `inputs` and `series` are source keys.
  - `getSourceInfo({includeComposite: true})` lists all three DDF keys.
  - `setLockOrder` accepts each of them.
  - `getPriorWeek` / `getWeekValues` accept each of them.
- **Diagnostics.** New `TradeValueCurveDiagnostics.valuePipeline` =
  `{version: "value-pipeline/2", setting, pie, benchShare, included,
  excluded: [{key, reason}], ddfWeights: {"POS|starter"...}, allocation:
  {pos: {dedicated, superflex, flex, bench, starters, rostered}}, fillSets:
  {pos: [player keys]}, sources: {key: {family, totalVorp, groups, weights,
  starterMix, benchMix, rates, unfundedGroups, vorpFactor, indexedFactor,
  positions: {pos: {method, waiver, starterLine, starters, rostered, listed,
  nEstimated, estimates: {playerKey: {path, peers: {key: {fitPlayers, ratio,
  estimate}}, curve, raw, cap, capped, value}}}}}}}`. The math inspector
  reads it.
- **Copy.** "DDF Value", "DDF Value · trade charts", "DDF Value ·
  projections", "estimated". No copy calls ESPN the anchor.

### VP-12 Validation

- `value_check` compares, per setting:
  - the 7 sources in each view they appear in (VP-11), estimated values
    included;
  - the three DDF versions, current and prior;
  - `ddfWeights`, the allocation and the pie.

  Tolerance is 0.05 on values and 1e-4 on weights.
- **Worked example.** `tests/fixtures/value_pipeline_worked_example.json`
  holds the inputs, every intermediate value and the expected outputs for a
  2-team league (hand-checkable; summary below). Each implementation must
  reproduce it to 1e-6 before it runs on live data.
- **Before publishing**, run the 12-combo sweep (CLAUDE.md), check where each
  position's curve starts, and show Jeremy the before/after on live data
  (JEG-508 plan step 3), including the share of players at DDF 0 at Full PPR
  12 (it was about 383 of 648 before the fill-in).

### Worked example (tests/fixtures/value_pipeline_worked_example.json)

Every number below is generated: `python3 tools/methodology_worked_example.py`
runs the fixture through the spec reference (`pipelines/spec_reference`) and
writes this block; `tests/test_methodology_worked_example.py` fails when the
block and the generator differ (JEG-1397; before it the text still showed the
old D'Hondt bench, the first-non-starter starter line and the old fill sets).
The engine and the Python reference reproduce the same fixture to 1e-6 (VP-12),
so the numbers hold for all three. The players and sources are synthetic: a
hand-sized 2-team league, not published, previous-season or modeled player
data. Two modes are shown: the **legacy slices mode** (no lineup parameters,
the VP-2.6 slices) and the **current expected-starts mode** (ES-5 parts,
live since PR 499; the page loads `config/lineup_parameters.json`).

<!-- BEGIN generated worked example: python3 tools/methodology_worked_example.py (JEG-1397). Do not edit by hand. -->

**Legacy slices mode** (no lineup parameters: the fixture's `expected` block). This is the VP-2.6 rule that ES-5 replaced on the live site; the fixture keeps it as the clean-room check of VP-2 to VP-7.

**Setting.** 2 teams, QB1 RB1 WR1 TE1 FLEX1 (RB/WR/TE), no superflex, bench 2 per team, bench share 0.15. Pie = 28 x 2 x 5 = **280**.

**Sources.** Projections `p1`, `p2` and charts `c1`, `c2`, `c4`, `c5` are included. `c3` is held; its natives are exactly 10 x `c1`. RB Juliet (rookie) is listed by no chart and projected only by `p1` (8.5).

**League allocation (by projected points, VP-2.2).**

| Position | Dedicated | Superflex | Flex | Bench | Starters `S_p` | Rostered `N_p` |
| --- | --- | --- | --- | --- | --- | --- |
| QB | 2 | 0 | 0 | 1 | 2 | 3 |
| RB | 2 | 0 | 0 | 1 | 2 | 3 |
| WR | 2 | 0 | 1 | 1 | 3 | 4 |
| TE | 2 | 0 | 1 | 1 | 3 | 4 |

- Bench (VP-2.2d): 4 seats, one at a time, each to the highest `max(0, m) x c_p^(1 + floor(k / t1_p))`, with `c_p` QB 0.178824, RB 0.198824, WR 0.253235, TE 0.313235 and `t1_p` QB 1, RB 1, WR 1, TE 1. In order: WR Oscar (m 9, score 2.279118), QB Charlie (m 12.5, score 2.235294), RB Foxtrot (m 9.8, score 1.948471), TE Victor (m 3, score 0.939706).
- Flex candidates by `m`: WR November 11, TE Uniform 10.2, RB Foxtrot 9.8. The 2 flex slots go to **WR** and **TE**. By `c1`'s own values (the superseded rule, `expected.flex_contrast`) they would go to 1 RB and 1 WR.
- Fill sets (first `N_p + 1` by `m`): QB Alpha, QB Bravo, QB Charlie, QB Delta; RB Delta, RB Echo, RB Foxtrot, RB Juliet (rookie); WR Lima, WR Mike, WR November, WR Oscar, WR Papa; TE Sierra, TE Tango, TE Uniform, TE Victor, TE Whiskey.

**Fill-in estimates (VP-2.4).**

| Chart | Player | Path | Detail | Raw | Shown |
| --- | --- | --- | --- | --- | --- |
| c1 | RB Juliet (rookie) | curve on 10 listed RBs | `native = -2.118176 + 3.338767 x m`, m = 8.5 | 26.261345 | 1 (capped at c1's lowest listed RB) |
| c2 | RB Juliet (rookie) | curve on 6 listed RBs | `native = -15.210476 + 5.589292 x m`, m = 8.5 | 32.298509 | 3 (capped at c2's lowest listed RB) |
| c2 | TE Whiskey | peers c1, c4 (median of 2) | c1 81 / 73 on 4 shared x 2 = 2.219178; c4 81 / 79 on 4 shared x 1 = 1.025316 | 1.622247 | 1.622247 (sets c2's TE waiver line) |
| c3 | RB Juliet (rookie) | curve on 10 listed RBs | `native = -21.181762 + 33.387672 x m`, m = 8.5 | 262.613448 | 10 (capped at c3's lowest listed RB) |
| c4 | RB Juliet (rookie) | curve on 10 listed RBs | `native = -3.495564 + 4.461202 x m`, m = 8.5 | 34.424657 | 2 (capped at c4's lowest listed RB) |
| c5 | QB Delta | peers c1, c2, c4 (median of 3) | c1 76 / 80 on 3 shared x 8 = 7.6; c2 76 / 62 on 3 shared x 6 = 7.354839; c4 76 / 75 on 3 shared x 7 = 7.093333 | 7.354839 | 7.354839 (sets c5's QB waiver line) |
| c5 | RB Juliet (rookie) | curve on 3 listed RBs | `native = -46.824297 + 7.810356 x m`, m = 8.5 | 19.563731 | 19.563731 (sets c5's RB waiver line) |
| c5 | WR Papa | peers c1, c2, c4 (median of 3) | c1 193 / 192 on 4 shared x 14 = 14.072917; c2 193 / 185 on 4 shared x 12 = 12.518919; c4 193 / 193 on 4 shared x 15 = 15 | 14.072917 | 14.072917 (sets c5's WR waiver line) |
| c5 | TE Victor | peers c1, c2, c4 (median of 3) | c1 77 / 69 on 3 shared x 4 = 4.463768; c2 77 / 78 on 3 shared x 3 = 2.961538; c4 77 / 74 on 3 shared x 5 = 5.202703 | 4.463768 | 4.463768 |
| c5 | TE Whiskey | peers c1, c4 (median of 2) | c1 77 / 69 on 3 shared x 2 = 2.231884; c4 77 / 74 on 3 shared x 1 = 1.040541 | 1.636212 | 1.636212 (sets c5's TE waiver line) |

Below rosterable depth (a priced position, neither listed nor estimated, so 0 on that chart in every view): `c2` RB: RB Hotel, RB Alder, RB Birch, RB Cedar, RB Dogwood, RB Elm; `c2` WR: WR Quebec, WR Romeo, WR Sycamore; `c4` RB: RB Golf; `c4` WR: WR Sycamore; `c5` RB: RB Golf, RB Hotel, RB India, RB Kilo, RB Alder, RB Birch, RB Cedar, RB Dogwood, RB Elm; `c5` WR: WR Quebec, WR Romeo, WR Sycamore.

**DDF weights (bench share 0.15, VP-4).** Starter mix mean QB 0.107421, RB 0.267205, WR 0.360611, TE 0.264763; bench mix mean QB 0.160672, RB 0.433352, WR 0.323295, TE 0.082681. So `W` = QB starter 0.091307, QB bench 0.024101, RB starter 0.227124, RB bench 0.065003, WR starter 0.30652, WR bench 0.048494, TE starter 0.225049, TE bench 0.012402 (the bench groups sum to 0.15; bench share applied 0.15). These are the included charts' means (the charts-only split, VP-4.6). The projections are priced on their own split, `W_proj` = QB starter 0.166269, QB bench 0, RB starter 0.170443, RB bench 0.056737, WR starter 0.220393, WR bench 0.0881, TE starter 0.292894, TE bench 0.005163.

**Hand-check one value (legacy slices).** `p1`, RB Delta: native 18. `S_RB` = 2, `N_RB` = 3. Starter line 12 = the midpoint of RB Echo (14, index 1, the last starter) and RB Foxtrot (10, index 2, the first non-starter) (VP-2.5). Waiver line 9.357143 = the mean of the 7 values at indexes 0 to 6 (18, 14, 10, 8.5, 7, 5, 3), the projection band of VP-2.3. Bench slice `min(18, 12) - 9.357143` = 2.642857, starter slice `18 - 12` = 6 (VP-2.6). `p1`'s RB groups are 5.928571 bench and 8 starter, so the rates are `280 x 0.056737 / 5.928571 = 2.679632` and `280 x 0.170443 / 8 = 5.965518`, and `A = 2.642857 x 2.679632 + 6 x 5.965518` = **42.874996** (VP-5). Its **DDF Value** is **56.584455**: the equal-weight mean of the Adjusted values of the 4 included charts (c1 56.291703, c2 59.38885, c4 52.655916, c5 58.001353; VP-6.3). Its DDF Value (projections) is 40.074907, the mean over the 2 included projections (p1 42.874996, p2 37.274818). `c3` is held: shown (56.291703 Adjusted), never counted.

**What else it pins.**

| Case | Player | Result |
| --- | --- | --- |
| Estimated value counts in DDF | RB Juliet (rookie) | estimated on c1, c2, c3, c4, c5; DDF Value 0 over 4 charts: every estimate is at or below its chart's RB waiver line (c1 1 against 20, c2 3 against 15, c3 10 against 200, c4 2 against 10, c5 19.563731 against 19.563731), so each of the 4 Adjusted values is 0; DDF Value (projections) 0 from p1, low confidence (`p2` is null) |
| Indexed basis excludes estimates | c5 | `f = 279.429969 / 532 = 0.525244` over its 13 listed players; RB Juliet (rookie)'s estimate shows 10.275738 Indexed |
| Held source shown, never counts | c3 | Adjusted and Indexed identical to c1's on every row (to 1e-9); in no DDF Value |
| Tiers | slot fill = the allocation | TE Uniform (DDF Value 2.828151) is in the starter tier by the flex; RB Juliet (rookie) (rank 7 of RB) is in the waiver tier |
| Bench share slider 0.1 | `variant_bench_share_0_10` | bench groups sum to 0.1; RB Delta's DDF Value 57.142843 |

**Current rule: expected starts (ES-0 to ES-15; the fixture's `variant_expected_starts`).** Same players and sources; bench 5 per team, so that WR gets a second depth band. Lineup parameters are round illustrative numbers for a hand-sized league, not the measured `config/lineup_parameters.json`: bye 0.08, projection confidence 1.5, and QB `m` 0.11, `sigma` 0.18, floor 0.7; RB `m` 0.15, `sigma` 0.28, floor 0.85; WR `m` 0.12, `sigma` 0.3, floor 1; TE `m` 0.15, `sigma` 0.35, floor 0.65. The bench share is computed (no override).

| Position | Dedicated | Superflex | Flex | Bench | Starters `S_p` | Rostered `N_p` |
| --- | --- | --- | --- | --- | --- | --- |
| QB | 2 | 0 | 0 | 2 | 2 | 4 |
| RB | 2 | 0 | 0 | 3 | 2 | 5 |
| WR | 2 | 0 | 1 | 3 | 3 | 6 |
| TE | 2 | 0 | 1 | 2 | 3 | 5 |

- Bench (VP-2.2d): 10 seats, one at a time, each to the highest `max(0, m) x c_p^(1 + floor(k / t1_p))`, with `c_p` QB 0.178824, RB 0.198824, WR 0.253235, TE 0.313235 and `t1_p` QB 1, RB 1, WR 1, TE 1. In order: WR Oscar (m 9, score 2.279118), QB Charlie (m 12.5, score 2.235294), RB Foxtrot (m 9.8, score 1.948471), TE Victor (m 3, score 0.939706), WR Papa (m 6.5, score 0.416833), RB Juliet (rookie) (m 8.5, score 0.336012), QB Delta (m 9, score 0.287801), TE Whiskey (m 1.5, score 0.147175), WR Quebec (m 4.5, score 0.073078), RB Golf (m 7.5, score 0.058947).
- Chart `sigma` (ES-6, before the projection-confidence scale): QB 0.129523, RB 0.137303, WR 0.086132, TE 0.230478.

**Hand-check one value (expected starts).** `p1`, RB Delta: native 18. `S_RB` = 2, `N_RB` = 5. Starter line 12 = the midpoint of RB Echo (14, index 1, the last starter) and RB Foxtrot (10, index 2, the first non-starter) (VP-2.5). Waiver line 5.328571 = the mean of the 7 values at indexes 2 to 8 (10, 8.5, 7, 5, 3, 2, 1.8), the projection band of VP-2.3. Value above waivers `v` = 12.671429. `avail = (1 - 0.08) x (1 - 0.15)` = 0.782; `n_RB` = 1 starter per team (`S_RB / T` = 2 / 2), out-probability `q` = 0.218; bands: depth 1 `(7, 12]` fill 0.218; depth 2 `(5.328571, 7]` fill 0 (ES-3, ES-4). `s(x) = max(0.28 x 18, 0.85)` = 5.04, so `P(X > 12)` = 0.88307. Start-worthy part `0.782 x 12.671429 x 0.88307` = 8.750395; fill-in part `0.782 x 12.671429 x 0.022322` = 0.221191 (ES-5; the last factor is `sum_k fill_k x P(band k)`). Lineup share 0.708017. The rates are `280 x 0.025425 / 1.611818 = 4.416711` and `280 x 0.206691 / 14.513596 = 3.987536`, so `A = 0.221191 x 4.416711 + 8.750395 x 3.987536` = **35.869447**. Its **DDF Value** is **56.056818**: the equal-weight mean of the Adjusted values of the 4 included charts (c1 55.315368, c2 58.693196, c4 52.172339, c5 58.046368; VP-6.3). Its DDF Value (projections) is 34.330628, the mean over the 2 included projections (p1 35.869447, p2 32.791808). `c3` is held: shown (55.315368 Adjusted), never counted.

**Bench share, computed.** The bench groups' DDF weights sum to 0.055202 (the pie paid on fill-in parts, ES-5); the readout by position is QB 0.024508, RB 0.063416, WR 0.058503, TE 0.016885, overall 0.049494. With the reader's override at 0.1 (`variant_expected_starts_override`) the bench groups sum to 0.1 and RB Delta's DDF Value is 53.520251.

<!-- END generated worked example -->

### Expected-starts value (JEG-521, 2026-10-09): the proposed answer to OC-2 and OC-3

**Status.** Approved by Jeremy 2026-10-09 20:51 (JEG-533, `es-value-001`,
option A with the bench share as a computed readout, ES-14). Implemented in
the engine and both references on JEG-536 (rulings ES-15). **Live since PR 499
merged on 2026-10-12** (the 12-combo sweep passed in all 12 combos). The
bench-share readout moves again with JEG-562 and JEG-563, and two logged
figures for it disagree (the PR 499 log gives 4.5% to 6.7%; the JEG-544 re-run
gives 7.8% to 10.0% overall), so do not quote a bench-share figure from this page.
JEG-508 shipped first with the bench share fixed at 15% and slices
(OC-2, OC-3 decided 2026-10-09); this section answered the follow-up question of
whether the 15% becomes an output of the data (yes, OC-9). It replaced VP-2.6 and landed through JEG-508's pipeline with the
Python reference and the spec reference on the same branch (`value_check` at
0 disagreements), never as a parallel edit. The paragraphs below still read in the future tense ("proposed", "when approved"); they are the design record. The measured before/after is
`output/expected-starts-before-after.md`, produced by
`pipelines/expected_starts_model.py` on the Week 5 build; the parameters are
`output/lineup-parameters.json` and `config/lineup_parameters.json`, produced
by `pipelines/derive_lineup_parameters.py`. The Week 5 reports are kept in
`docs/claude-log/2026-10-09-jeg521-*.md` (`output/` is not committed).

**ES-0 The lens, and what it is not.**

1. Manifesto section 4: bench points do not count. Section 7: a roster spot is
   compared with the best freely available alternative. Section 8: the unit is
   the weeks a player materially improves the lineup. Put together, a rostered
   player's fundamental value is his value above waivers times the share of
   the remaining weeks in which that surplus enters a starting lineup. This
   section defines that share.
   "Enters a lineup" is decided on projections before the week, so the share
   is about where his projection will sit, not how his games turn out.
2. It is an additive approximation of "contribution to expected lineup
   points over an all-waiver roster". The exact quantity depends on the
   other players on the roster (section 6, portfolio value). That needs a
   roster import (JEG-481) and is out of scope; the share here is for an
   average team in the league setting.
3. Two things the manifesto names are deliberately left out of the pie and
   recorded in ES-8: the convex option value of a level change (section 5)
   and the discounting of later weeks (section 9).

**ES-1 Parameters.** All measured, none assumed. The script re-derives them
each week from the repo's data; the engine reads them from
`config/lineup_parameters.json` (generated, committed, pinned by tests). A
change to them is a value change and is reviewed as one.

| Position | m, missed-game hazard | 95% interval | team games | m, 2024-2025 only | sigma now (source spread) | sigma drift (to mid-window) | sigma used | sigma floor (points per game) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| QB | 11.0% | 9.8% to 12.3% | 2,319 | 9.9% | 14.0% | 11.6% | 18.2% | 0.69 |
| RB | 15.3% | 14.4% to 16.2% | 5,816 | 10.0% | 11.1% | 27.9% | 30.0% | 0.89 |
| WR | 11.7% | 11.0% to 12.4% | 8,128 | 13.0% | 12.3% | 28.2% | 30.8% | 1.01 |
| TE | 14.4% | 13.0% to 15.8% | 2,331 | 15.9% | 8.1% | 35.3% | 36.2% | 0.64 |

- `m_p`: the share of team games a healthy starter at `p` misses. From
  `data/inputs/weekly_actuals_nflverse_2015_2025.csv.gz` (ES-A; MR-24):
  players in the 12-team starter pool by points per game over weeks 1-5 or
  1-9 who played their team's last game of that window; measured on weeks
  k+1 to the season's last week minus one, pooled over 2015 to 2025 (2,319
  to 8,128 team games per position). The 2024-2025 Supabase export gives the
  "2024-2025 only" column as a cross-check; it agrees within 2 points
  except RB, where those two seasons were unusually healthy (10.0% against
  15.3% over eleven).
- `b`: the bye share of the remaining team-weeks, from
  `data/inputs/nfl_byes_2026.json` and the content week: 30 of 32 teams have a
  bye in weeks 6-18, so `b = 30 / (32 x 13) = 7.2%` at Week 5. It falls as
  byes pass and is 0 from Week 15.
- `sigma_p` (relative) and `sigma_floor,p` (points per game): the uncertainty
  of a player's rest-of-season per-game level. Now = the sample standard
  deviation over the mean of the ESPN, CBS rest of season and Razzball
  per-game projections, median over healthy players ranked between half the
  starters and the roster line. Drift = the demeaned robust weekly movement of
  the same projections in `data/history`, scaled by the square root of half
  the remaining weeks. Used = the root sum of squares. The floor is the median
  absolute spread below the starter count. Stand-in until G4 can measure
  realized projection error (then `sigma` becomes the measured error).
- Chart family: the same construction on the four charts after putting each
  on a common scale (one factor per chart over the players all four list):
  no floor (ES-6). At adoption (JEG-536, 2026-10-12) the rates were QB 58%,
  RB 50%, WR 52%, TE 84%; they move with the charts each week, and Full value
  logic prints the live rates.
- The result is insensitive to all of these (ES-7 sensitivity): the decision
  is about the form, not the numbers.
- The 95% intervals in the table are binomial over team games and are too
  narrow, because missed games come in runs (one season-ending injury is many
  missed games). A player-cluster bootstrap gives QB 8.3% to 13.9%, RB 13.5%
  to 17.1%, WR 10.3% to 13.0%, TE 11.8% to 17.1% (`tools/rb_hazard_trend.py`,
  JEG-525 item d). Whether `m_RB` should weight recent seasons more is MR-25;
  the bench tier moves by at most 0.15 points across the candidates.

**ES-2 Roster.** VP-2.2 unchanged: dedicated, then fractional flex seats
(VP-2.2g, JEG-1335; it replaced the greedy flex of OC-4 A), the bench of
VP-2.2d (JEG-1121; shared fractionally with no league loaded, VP-2.2g),
`S_p` and `N_p` per source, set in each allocation of the VP-2.2g mix. `n_p = max(1, round(S_p / T))` is the
starters per team at `p`, flex winners included.

- **Roster decision (JEG-563, 2026-10-16; supersedes the JEG-521 constraint).**
  The default roster is QB 1 / RB 2 / WR 2 / TE 1 / FLEX 1 / BENCH 7, as in
  `DEFAULT_ROSTER`, `REF_SLOTS` and the spec reference. Bench seats are the
  roster convention (JEG-561): D'Hondt over teams x 7 on dedicated slots x
  market backups-per-starter (`config/market_bench.json`), not the old
  `BENCH_MIX_12` mix. JEG-1121 has since replaced that D'Hondt with the greedy
  fill of VP-2.2d; the roster shape is unchanged. The older WR 3 / BENCH 6 default no longer applies.
  `reindex_comparison_section.py` loads a roster shape and never uses it.

**ES-3 Lines and depth edges** (per source and position, own units, on the
work list of VP-2.4).

1. `w_p` and `l_p` as VP-2.3 and VP-2.5: the waiver line is the value at
   0-based index `N_p` (for a projection, the 7-player band of VP-2.3), the starter line the midpoint of the last
   starter and the first non-starter (VP-2.5), floored at `w_p`.
2. Depth edges: `e_0 = l_p`; for `k >= 1`, `e_k` = the value at index
   `S_p + k x T` (the first player at depth `k + 1`) while that index exists and
   its value is above `w_p`. The last band runs down to `w_p`. Depth `k` is the
   band `(e_k, e_(k-1)]`: open below, closed above, so the first non-starter
   (whose value is at or below `l_p`) is at depth 1, not start-worthy.

**ES-4 Lineup share of a level** at position `p`, league setting `L`.

1. Availability `avail_p = (1 - b)(1 - m_p)`: the share of remaining weeks a
   healthy player at `p` plays.
2. A starter at `p` is unavailable in a week with probability
   `q_p = b + (1 - b) m_p`. The depth-`k` bench player on an average team
   plays when at least `k` of his team's `n_p` starters are out:
   `fill_k = P(Binomial(n_p, q_p) >= k)`. At 12 teams at adoption (JEG-536,
   2026-10-12): RB depth 1 about 0.34, depth 2 about 0.04; WR depth 1 about
   0.48. They move with the bye share and the starter counts; Full value logic
   prints the live probabilities.
3. The level of a player projected at `x` is `X ~ Normal(x, s(x))` with
   `s(x) = max(sigma_p x, sigma_floor,p)` (for a chart, `sigma_chart,p x`).
   `X` is where his projection will sit when a manager sets a lineup, not
   his realized points: lineups are set on projections before the games, so
   `sigma` is the spread of projections (source disagreement and weekly
   drift, ES-1), and Sunday's outcome noise is excluded on purpose (ES-8.2;
   Jeremy, JEG-525 artifact comment, 2026-10-09).
4. `share_p(x) = avail_p x [ P(X > l_p) + sum over k of fill_k x
   P(e_k < X <= e_(k-1)) ]`. Mass below `w_p` counts nothing. `share` is
   between 0 and `avail_p`, and non-decreasing in `x`.
5. The probabilities in 4 come from `Phi`, the standard normal cumulative
   distribution (`Phi(z)` = the chance a standard normal variable is at or
   below `z`; `Phi(0) = 0.5`): `P(X > l) = 1 - Phi((l - x) / s(x))` and
   `P(lo < X <= hi) = Phi((hi - x) / s(x)) - Phi((lo - x) / s(x))`
   (value-model.js `esPhi`, `esProbBand`). The flex share of VP-2.2g uses the
   same `Phi`, so a candidate exactly at the cutoff holds half a seat
   (JEG-1393 R4, CX-01).

**ES-5 The two parts replace the slices of VP-2.6.** For every player on the
work list, with `v_i = max(0, x_i - w_p)` unchanged:

- start-worthy part `sw_i = avail_p x v_i x P(X_i > l_p)`;
- fill-in part `fi_i = avail_p x v_i x sum_k fill_k P(e_k < X_i <= e_(k-1))`;
- `sw_i + fi_i = v_i x share_p(x_i) <= v_i`.

VP-3 to VP-7 then run unchanged with `ssl := sw` and `bsl := fi`: group
totals, per-source weights, the DDF average of weights, the pie, the rates,
`A_i = r[p, bench] x fi_i + r[p, starter] x sw_i`, VORP vs waivers display,
rows, DDF Value, Indexed, tiers. The bench share becomes an output: the sum
of the bench-group weights (the pie paid on fill-in parts, 5.0% to 6.1% this
week) and, in diagnostics, the pie held by bench-tier players (8.0% to 9.9%).
The slider (VP-3.4) stays as the reader's override on these groups. OC-2 is
therefore answered "source-implied, from expected starts", and OC-3 "parts by
expected starts, continuous in the native, never reordering a source's
players" (zero inversions at all 12 settings, `tests/test_expected_starts_model.py`).
*Historical (JEG-1393):* that count was measured on one allocation; the
order guarantee does not hold in general today (VP-5.5).

**ES-6 Charts** use the same formula in their own units with the chart
family's `sigma` and no floor; imputed players (VP-2.4) are in the work list
like listed ones. A chart's `l_p` and `w_p` are its own, so its start-worthy
probability is its own view of who starts.

**ES-7 Measured effect** (`output/expected-starts-before-after.md`; before =
today's live values scaled to the fixed pie; bench-tier share = the pie held
by players ranked past the starters on the mean projection; price = median
value per point above waivers, starters over bench tier, QB / RB / WR / TE).

| Setting | Bench tier, before | after A | after B | after A, option form | Price before | Price after A |
| --- | --- | --- | --- | --- | --- | --- |
| standard/8 | 13.8% | 9.6% | 9.2% | 13.7% | 1.0 / 1.6 / 0.7 / 1.0 | 1.2 / 2.8 / 1.7 / 1.2 |
| standard/10 | 14.5% | 9.5% | 9.1% | 13.0% | 1.0 / 1.0 / 0.9 / 1.1 | 1.2 / 2.0 / 2.3 / 1.4 |
| standard/12 | 14.0% | 8.0% | 7.5% | 11.1% | 1.4 / 1.1 / 1.1 / 0.8 | 2.3 / 2.2 / 2.7 / 1.5 |
| standard/14 | 14.7% | 8.3% | 7.4% | 10.8% | 1.1 / 0.9 / 0.8 / 0.7 | 2.1 / 1.9 / 1.9 / 1.6 |
| half_ppr/8 | 14.0% | 9.6% | 9.2% | 13.8% | 1.0 / 1.7 / 0.8 / 1.0 | 1.2 / 3.5 / 1.7 / 1.2 |
| half_ppr/10 | 14.2% | 9.4% | 9.0% | 12.9% | 1.0 / 1.2 / 0.8 / 1.1 | 1.2 / 2.1 / 1.9 / 1.3 |
| half_ppr/12 | 14.1% | 8.2% | 8.3% | 11.5% | 1.5 / 1.3 / 1.0 / 0.8 | 2.2 / 2.5 / 2.4 / 1.1 |
| half_ppr/14 | 14.5% | 8.3% | 7.4% | 10.9% | 1.1 / 1.2 / 0.8 / 0.7 | 2.1 / 1.9 / 2.1 / 1.3 |
| ppr/8 | 14.5% | 9.9% | 9.5% | 14.1% | 1.0 / 1.6 / 0.9 / 1.0 | 1.2 / 2.8 / 1.6 / 1.1 |
| ppr/10 | 14.0% | 8.7% | 8.5% | 12.4% | 1.0 / 1.5 / 0.8 / 1.9 | 1.2 / 2.5 / 2.4 / 2.2 |
| ppr/12 | 14.8% | 8.6% | 8.6% | 12.0% | 1.5 / 1.0 / 1.0 / 0.8 | 2.2 / 1.6 / 2.9 / 1.4 |
| ppr/14 | 14.1% | 8.2% | 7.4% | 10.8% | 1.2 / 1.2 / 0.8 / 0.6 | 2.1 / 2.0 / 2.0 / 1.1 |

- Sensitivity at 12-team full PPR (option A, convention tiers, 2026-10-16):
  `m` at 0.5x to 1.5x gives 9.3% to 10.7%; `sigma` at 0x to 1.5x gives
  9.1% to 10.7%; the fill-in-only bound is 9.3% and plain value above
  waivers (bench starts every week) 20.2%. The VORP ceiling rose from the
  pre-convention 13.4% because the convention's D'Hondt allocation with 7
  bench assigns more bench seats. Displacement absorbs 82% of the gross
  start-worthy gain (docs/research/bench-share-decomposition.md).
- Moot since OC-2 was decided at a fixed 15% (2026-10-09); kept for the
  record. The VP slices with a source-implied share (OC-2 A) would imply a bench share of
  42% at 12-team full PPR, 49% at 8-team standard and 39% at 14-team half
  PPR on live data (QB 47%, RB 42%, WR 43%, TE 37% at 12-team full PPR),
  because every starter's surplus up to the starter line is a bench slice.
  That would have been a large silent move toward the bench (MR-19).
- Expected lineup share of the surplus, ESPN, 12-team full PPR:

| Position | Rank | Player | Points per game | Share of surplus | Start-worthy part |
| --- | --- | --- | --- | --- | --- |
| QB | 1 | Josh Allen | 23.84 | 72.8% | 71.8% |
| QB | 7 | Tyler Shough | 20.45 | 56.6% | 54.2% |
| QB | 12 | Dak Prescott | 19.49 | 49.1% | 46.2% |
| QB | 13 | Jared Goff | 18.95 | 44.3% | 41.3% |
| QB | 18 | Jordan Love | 18.11 | 36.3% | 33.0% |
| RB | 1 | Jahmyr Gibbs | 25.71 | 77.4% | 76.8% |
| RB | 16 | Chuba Hubbard | 14.5 | 70.1% | 65.2% |
| RB | 31 | Josh Jacobs | 10.43 | 53.6% | 40.1% |
| RB | 32 | Jordan Mason | 10.35 | 53.0% | 39.3% |
| RB | 37 | Alvin Kamara | 8.5 | 36.9% | 18.4% |
| RB | 44 | Keaton Mitchell | 7.69 | 28.6% | 9.8% |

- Top movers of the blended DDF Value at 12-team full PPR (before scaled to the pie; eleven-season `m`, from `docs/claude-log/2026-10-09-jeg521-expected-starts-before-after.md`):

| Player | Position | Tier | Before | After A | Change |
| --- | --- | --- | --- | --- | --- |
| Jaxon Smith-Njigba | WR | starter | 51.37 | 66.99 | +15.6 |
| Ja'Marr Chase | WR | starter | 46.24 | 59.98 | +13.7 |
| Amon-Ra St. Brown | WR | starter | 44.48 | 57.42 | +12.9 |
| CeeDee Lamb | WR | starter | 45.56 | 58.22 | +12.7 |
| Puka Nacua | WR | starter | 47.17 | 59.79 | +12.6 |
| Chris Olave | WR | starter | 37.34 | 47.52 | +10.2 |
| Justin Jefferson | WR | starter | 35.09 | 44.12 | +9.0 |
| Jahmyr Gibbs | RB | starter | 71.88 | 80.28 | +8.4 |
| Zay Flowers | WR | starter | 32.3 | 40.64 | +8.3 |
| Nico Collins | WR | starter | 33.63 | 41.88 | +8.2 |
| Bijan Robinson | RB | starter | 65.39 | 73.52 | +8.1 |
| Romeo Doubs | WR | bench | 13.4 | 5.44 | -8.0 |

**ES-8 Left out of the pie, by decision.**

1. *Convex option value* (manifesto section 5). The form
   `avail x E[(X - w)^+ lineup(X)]` pays for the upside of a level change as
   well as its probability. Measured: bench tier 10.8% to 14.1% across the
   12 settings and a starter/bench price of 0.6x to 1.9x, so it gives back
   most of the starter premium the lineup share creates, it is driven by
   `sigma` (the least-measured input), and near the line it values a player
   above his whole surplus. Recommendation: keep the pie on expected starts
   and show option value as its own signal, `P(X > l_p)` for bench players,
   which is the G5 Stash tag (MR-21).
2. *Weekly noise* (the manager's Sunday problem): starters' weekly points vary
   by 38% (QB) to 59% (WR, TE) of their mean (2015-2025, `output/lineup-parameters.md`).
   `sigma` here is level uncertainty, not that. Matchup-driven starts of bench
   players need weekly projections (G4 b) and are a follow-up.
3. *Discounting* (section 9) and the *playoff objective* (section 10): out of
   scope per JEG-521.
4. *Known absences.* `m_p` is the forward hazard of a healthy player. A player
   already out is priced by the projections: ESPN's per-game number is per
   team game (its total through Week 17 over the team's games in those weeks),
   so it already carries his known absence. Since JEG-2192 (2026-12-24) CBS
   rest of season is per team game too, over all the team's games left.
   Razzball publishes only a per-game number. It is per game played for most
   players, so it usually does not carry the absence; for a few it does, and
   that low number counts as it is (JEG-2190; until 2026-12-30 it was held,
   JEG-555, JEG-2098). What is left of
   the source-neutrality gap in VP-0 (MR-20) is Razzball's, not something this
   section fixes. Evidence: `docs/research/per-game-basis-by-source.md`
   (JEG-1830). `m_p` on top of a known absence is not a second cut: it scales
   the games he is expected to play. The waiver line is another matter: it is
   subtracted for the missed games as well (same doc, "Since then").

**ES-9 Options for the glide (JEG-521 G1), argued.**

- *A, replace the slices with the two parts (ES-5).* For: one rule for every
  rostered player, continuous in the native, no calibration solve, so no
  infeasible-window clamp (MR-11: five of the 24 live legs are clamped below
  15% today, for example ESPN half PPR 12 RB at 14.2% and CBS rest of season
  standard 12 RB at 12.8%); the bench share is an output with a meaning
  (expected fill-in starts); the starter premium follows from `m`, `b` and
  the depth, not from a slider; the stash signal (G5) and the drawer's
  "expected lineup share" read straight off it. Against: a new shape within
  the starters (top-12 share up 4 to 9 points) and the chart-unit `sigma` is
  rougher than the projections'.
- *B, keep the slices and set the per-position bench budget from A.* For: the
  smallest change to the VP spec; the same bench-tier share by construction
  (7.4% to 9.5%). Against: it keeps the kink at the starter line, pays every
  starter's bench-level part at the bench rate (so the starter premium is a
  by-product of a budget transfer rather than of lineup share), gives no
  per-player share for the drawer or the stash tag, and needs a second rule
  to carry the shares from A into the weights.
- *C, keep the fixed 15% (OC-2 as decided).* For: no change after JEG-508.
  Against: the bench tier stays near 15% against the 8.0% to 9.9% measured,
  a starter-level point is often worth less than a bench-level point (0.7x
  to 1.9x), and one number is wrong for most settings (about 9.6% at 8
  teams, 8.0% to 8.6% at 12 and 14, falling through the season).
- **Recommendation: A**, with the bench share shown as a computed readout and
  the slider kept only as an override (JEG-533). B is a budget patch on a structure the manifesto
  argues against; A is the manifesto's rule.

**ES-10 Front-end and diagnostics.** `valuePipeline.sources[key].positions
[pos]` gains `waiver`, `starterLine`, `avail`, `bands: [{depth, lo, hi,
fill}]`; each row gains `lineupShare` (the blended mean of the sources'
`share_p(x_i)`) and `startWorthy` (`P(X > l_p)`). The drawer's fixed
"Starter / bench utilization weighting" text (G5) becomes the player's
expected lineup share. Copy: "expected lineup share", "value above waivers";
never VORP, never an abbreviation in a title.

**ES-11 Validation.** The engine, the Python reference and the spec reference
reproduce `tests/fixtures/value_pipeline_worked_example.json` with an
expected-starts variant to 1e-6, then agree with each other to 0.05
(`value_check`). Acceptance on live data: per setting, the engine's bench-tier
share per position and each source's total match
`pipelines/expected_starts_model.py` within 0.05; the 12-combo sweep and
`check_rank_guard.py` at zero inversions; the before/after shown to Jeremy
before publishing (JEG-450).

**ES-12 League week inputs (proposed, JEG-525 item c; not in the spec until
approved).** Today the window is fixed: from the content week + 1 to NFL
week 18. Proposed reader inputs, with defaults that match a standard league:

| Input | Default | What it changes |
| --- | --- | --- |
| Content week `W` | the build's week | already used; becomes visible and settable on the dashboard |
| Last regular-season week `R` | 14 | the "regular" window below |
| Playoff weeks `P` | 15 to 17 | the "season" and "playoffs" windows; week 18 drops out of every window |
| Objective | season | "season" = weeks `W+1` to the last playoff week; "regular" = `W+1` to `R`; "playoffs" = `P` only |

Effect on ES-1 and ES-4, by input:
- `b` (ES-1, ES-4.1-2) is the bye share of the objective window's team-weeks,
  not of weeks `W+1` to 18. "Playoffs" has `b = 0` (no byes after week 14).
- `sigma` drift (ES-1) scales with the square root of the distance from `W`
  to the window's midpoint, so a playoff objective sees a wider bell curve
  (the level at week 16 is further away than the average remaining week).
- `m` (ES-1) is unchanged for "season" and "regular" (a per-game hazard).
  For "playoffs" it is measured in the playoff weeks themselves for players
  healthy at the end of weeks 1-5 / 1-9, which carries the season-ending
  absences that pile up before then: QB 15.6%, RB 19.7%, WR 14.7%, TE 18.6%
  (2015-2025) against 11.0 / 15.3 / 11.7 / 14.4% per game.
- ES-2 to ES-5 are unchanged.

Measured at Week 5, 12-team full PPR (`tools/season_window_effect.py`):
bench tier 8.65% today (weeks 6-18), 8.65% "season" (weeks 6-17), 8.71%
"regular" (weeks 6-14), 8.71% "playoffs" (8.47% if the per-game hazard were
kept). The pie on fill-in parts: 5.31%, 5.43%, 5.89%, 4.71%. So the inputs
matter for the dashboard and for what the numbers mean, but they move the
bench share by less than a point: a playoff window removes the byes but adds
uncertainty and accumulated injuries, and they nearly cancel. The objective
switch does not price eliminated teams, standings or a horizon (manifesto
sections 9 and 10, MR-22): those need the roster import (JEG-481).

**ES-13 What the share does and does not capture (JEG-525 items a and b).**
The share is for an average team in the league setting. It captures, for
every rostered player, the chance his projection sits above the starter line
and the chance a starter ahead of him on an average team is out (bye or
injury). It does not capture:
1. *The handcuff contingency (fundamental, not only portfolio).* A backup
   running back is held for the jump he makes when his own NFL team's lead
   back misses. Measured over 2015-2025 (`tools/handcuff_jump.py`): backups
   score 7.2 points per game with the lead back playing and 12.8 with him
   out; behind a top-12 lead back, 6.9 to 13.4, above the 12-team starter
   line about 55% of the time. The share puts a symmetric bell curve on the
   backup's own projection, which cannot produce that jump, so a pure
   handcuff below the waiver line is valued at 0 (Week 5, ESPN: Sione Vaki
   behind Gibbs 4.16 points per game, value 0; Justice Hill behind Henry
   4.74, value 0) and his Stash signal `P(X > l)` is also 0. Rough size of
   what is missing, Vaki: 0.928 (not a bye week) x 0.153 (lead back out) x
   0.847 (Vaki himself available) x (13.4 - 4.90 surplus at the promoted
   level) x 0.78 (projected to start at that level) = 0.79 points of surplus
   per week reaching a lineup, the same as Keaton Mitchell's whole 0.80
   (RB44, 7.69 points per game, share 28.6%). MR-26. Built as a signal outside
   the pie in `pipelines/stash_signals.py` (JEG-526); the same module holds the
   waiver-upside bar (JEG-529): the best free agents' `avail x E[(X - w)+ ; X > l]`
   against a bench player's `lineup_share x (x - w)`, display only.
2. *The own-handcuff hedge (portfolio).* Holding your own starter's backup
   pays exactly in the weeks your starter is out, so its value to you is
   higher than to the average team. That needs the roster (manifesto
   section 6, JEG-481) and is not a property of the player.
3. The weekly matchup swap (MR-23), discounting and the playoff objective
   (ES-8.3, ES-12), known absences (MR-20).

**ES-14 Reader settings and the bench-share readout (es-value-001, approved
2026-10-09).** The bench share is not an input. The reader sets its causes;
the page shows the result.

| Setting | Where | Default | Enters |
| --- | --- | --- | --- |
| League size, starters, bench size | existing league options | 12 teams, QB 1 / RB 2 / WR 2 / TE 1 / FLEX 1, bench 7 (JEG-563) | ES-2, ES-3 |
| Last regular-season week, playoff weeks | league options (JEG-527) | 14; 15-17 | the window (ES-12) |
| Optimize for | league options (JEG-527) | whole season | the window, and `m` in the playoff weeks for "playoffs" |
| Injury history | Advanced | recent seasons (half-life 5 seasons, MR-25); or all seasons equal | `m` |
| Projection confidence | Advanced | 1 (as measured); 0.5 = trust projections twice as much | multiplies `sigma`, its floor and the chart `sigma` |
| Bench-share override | Advanced, off | off | when on, replaces the computed share as the bench group's weight (VP-3.4); the readout says "override" |

- **Building blocks.** `config/lineup_parameters.json` (schema
  `lineup-parameters-config/2`) holds per position `m` (recent, all),
  `m_late` (the same in the season's fantasy-playoff weeks), `sigma_now`,
  `sigma_weekly`, `sigma_floor`, the bye table, the defaults, and the
  resolved default. `derive_lineup_parameters.resolve(cfg, objective,
  injury_history, league_weeks, content_week, projection_confidence)` is the
  Python reference the engine mirrors: window (ES-12), `b` over the window,
  drift horizon = the gap before the window plus half its length, `sigma =
  sqrt(now^2 + weekly^2 x horizon) x confidence`.
- **Readout.** "Bench share this week: QB x%, RB y%, WR z%, TE w%, from your
  league settings" = the bench tier's share of each position's value and of
  the pie under A (`expected_starts_model.bench_share_readout`, the Python
  reference). Week 6, 12-team full PPR, defaults (convention tiers,
  2026-10-16): QB 6.4%, RB 7.7%, WR 13.0%, TE 2.5%, overall 10.0%. The QB
  artifact (22.6% pre-convention) is resolved: convention-based tiers no
  longer misclassify Lamar Jackson and Patrick Mahomes as bench players
  (JEG-546/555/562).
- **Measured at the defaults** (convention tiers, Week 6, 2026-10-16): bench
  tier 8.7% to 12.5% across the 12 settings (config params on the settled
  convention with default roster 2 WR / 7 bench / K / DEF). The 12-team full
  PPR readout is 10.0%. The earlier decision-build numbers (8.3% to 9.5%,
  Week 5) used pre-convention tiers and the 3 WR / 6 bench roster.
- **Uncertainty measured (JEG-540, 2026-10-09).** `sigma_weekly` is now the
  level drift of weekly projections, measured on 2018-2025 Sleeper weekly
  projections (`derive_lineup_parameters.measured_drift`,
  `docs/claude-log/2026-10-09-jeg540-projection-movement.md`): per week QB
  2.3%, RB 10.4%, WR 7.3%, TE 7.2%, against the stand-in 4.6 / 10.7 / 11.2 /
  13.8%. Matchup noise (2018-2025): 4.5 / 9.5 / 7.2 / 6.6%. With it the
  upside (convex) form gives 11.7% at 12-team full PPR (12.3% with the
  stand-in), the approved form 8.9%; the open choice between them is MR-21 /
  JEG-530.
- **Portfolio.** Where bench value differs most between readers is their own
  roster; that input is the roster import (JEG-481), not a percentage.

**ES-15 Engine rulings (JEG-536, 2026-10-09).** What the three
implementations (`value-model.js`, `pipelines/value_reference.py`,
`pipelines/spec_reference/`) do where ES-0 to ES-14 leave a detail open. The
worked example's `variant_expected_starts` and
`variant_expected_starts_override` pin each one to 1e-6.

1. *Weights without the override (VP-3.4, VP-4).* A source's own weights are
   each group's share of its parts, `w_s[g] = G_s[g] / G_s` (no
   normalization to a bench share). The DDF weights are the mean of `w_s[g]`
   per group over the sources VP-4.1 counts at that position, renormalized
   to sum to 1; the bench share applied (`benchShareApplied`) is the bench
   groups' total, an output. Reader position shares (VP-4.4) apply after.
   With the override on, VP-3.4 and VP-4 run as written with `bs` = the
   override, on the parts.
2. *Starters per team.* `n_p = max(1, round(S_p / T))` with `round` half to
   even (Python's `round`).
3. *Chart sigma (ES-1, ES-6).* Computed each run from the charts in `I`,
   listed natives only (the superflex overlay applied): each chart is scaled
   by `1000 / its total over the players every included chart lists`; per
   position, the players at least two charts list are ranked by their mean;
   `sigma_chart,p` = the median of sample sd / mean over ranks `[S'/2, N')`,
   where `S'` = the position's dedicated slots plus every superflex and flex
   slot it is eligible for (capped at the players available past the
   dedicated ones) and `N' = S' + its bench seats`; 0.2 when that band is
   empty. It is multiplied by the projection confidence; it carries no drift
   term and no floor (`expected_starts_model.chart_sigma_from`).
4. *VORP vs waivers display (VP-5.6).* The factor is `pie / sum of v_i` over
   the work list, so each source's VORP vs waivers still totals the pie; the
   parts no longer sum to `v`. Under the allocation mix it is set per
   allocation and weight-averaged (VP-5.6 states the one current rule).
5. *Readout (ES-14).* Per position, the bench tier is ranks `S_p + 1` to
   `N_p` of the projected-points order (VP-2.2); its share is the sum of
   their blended DDF Value over the sum over every player in that order, and
   `overall` the same over all four positions. Blended over `I`, the reader's
   input selection ignored and hidden sources left out (as the Indexed
   basis, which it reads). It is set in each allocation and weight-averaged.
   This is the "bench weight" of the glossary and Team (app/v2/finder.js
   `benchWeights`); it is not the bench share applied of 1, which averages
   every included source, hidden ones too. With the override on the
   readout reports `override: true` and the shares the override produces.
   `expected_starts_model.bench_share_readout()` computes it through the
   Python reference; the module's standalone analysis run (no fill-in, flex
   per source) differed by up to 1.1 points and is kept as
   `bench_share_readout_standalone()`.
6. *Lineup share and start-worthy (ES-10).* A row's `lineupShare` and
   `startWorthy` are the means over the sources in `I` that have him on
   their work list (listed or estimated); null for nobody.
7. *Window.* The content week is the parameters file's (`content_week`),
   re-derived weekly with the file. If the file does not load, the page
   prices with the VP-2.6 slices at 15% and the readout says
   `method: "fixed-share"` (a warning, not a stop).

**ES-A Data appendix.** `data/inputs/weekly_actuals_2024_2026.csv` and
`data/inputs/nfl_schedule_2024_2026.json` were exported on 2026-10-09 from
Supabase (MCP `execute_sql`, read only) with

```sql
select p.player_key, p.position, g.season, g.week, t.abbreviation,
       round(a.actual_std, 2), round(a.actual_half, 2), round(a.actual_ppr, 2)
from v_player_game_actuals a
join games g on g.id = a.game_id
join players p on p.id = a.player_id
join teams t on t.id = a.team_id
where p.position in ('QB', 'RB', 'WR', 'TE');
-- schedule: select g.season, t.abbreviation, g.week from games g
-- join teams t on t.id in (g.home_team_id, g.away_team_id);
```

A row exists where the player recorded a stat line. The 2026 schedule agrees
with `nfl_byes_2026.json` for all 32 teams (test). G4 (a) should extend this
view week by week rather than start a new table.

`data/inputs/weekly_actuals_nflverse_2015_2025.csv.gz` and
`data/inputs/nfl_schedule_2015_2025.json` (MR-24) come from nflverse's public
releases, `stats_player/stats_player_week_<year>.csv` and `schedules/games.csv`
(2026-10-09): regular season, QB/RB/WR/TE, keyed by nflverse player id, team
codes as `games_remaining.TEAM_ALIASES`. A player who dressed and recorded no
stat has a 0-point row there, so he counts as played. On 2024-2025 it carries
about 1.5% fewer player-games and 0.75% fewer points than the Supabase export
(a few extra rostered players per week there, and a minor scoring-rule
difference); the healthy-starter hazard agrees within 2 points (test). The
cancelled 2022 Week 17 game leaves BUF and CIN with 16 games that season.

### Open choices: decided (Jeremy, 2026-10-09, quoted on JEG-508)

All eight are decided. The "Recommended" column is the first draft's
recommendation, kept for the record; "Decided" governs.

| # | Choice | Options | Recommended (first draft) | Decided 2026-10-09 |
| --- | --- | --- | --- | --- |
| OC-1 | Pie total per league setting | (A) 28 per starting slot: `28 x T x starters per team` (2,688 at the 12-team default of the time, 8 starting slots; 2,352 at today's 7-slot default). (B) 16 per rostered slot: `16 x T x (starters + bench)` (also 2,688 at the default; grows with bench size) | A | **A**, 28 per starting slot; superseded 2026-12-09 by $200 per team, `200 x T` (JEG-1745, VP-5.1) |
| OC-2 | Bench share default | (A) Source-implied; the slider overrides at the source level before averaging. (B) 15% applied to every source, like today. (C) 15% per position, like today's two-tier | A | **15%**: "15% is right. There is no way 35% is rational math." The DDF weights give bench 15% of the pie and every source is normalized to that; source-implied share is not used (VP-3.4, VP-4) |
| OC-3 | How a player's value splits between starter and bench | (A) Slices. (B) Whole player in his role's group | A | **A**, slices; the slice only splits a player's value into the starter and bench groups, whose totals the DDF weights set with bench at 15% (VP-2.6) |
| OC-4 | Flex fill per source | (A) Greedy best remaining by the source's own values. (B) Today's D'Hondt surplus-weighted flex | A | **Best remaining by assumed (projected) points, not VORP**: the mean points per game of the included projections, the same order as slot filling (VP-2.2) |
| OC-5 | A group a source can't fund | (A) Its budget moves to the same position's other group. (B) Left unpaid and reported. (C) That source's group shown unavailable | A | **Fill-in, approved as proposed**: "We need to fill in more players to get to vorp for all rosterable players." Rosterable = starters + bench by projected points; ratio to other charts on the last ~10 shared players, median; else the chart's own curve against projected points; never above the chart's lowest listed player; marked estimated and counted (VP-2.4). The budget move stays as the residual rule (VP-5.3) |
| OC-6 | Weights for the charts-only and projections-only versions | (A) One DDF weight set. (B) Each family's own average | A | **A**, one shared weight set (VP-4.5) |
| OC-7 | Projections in the Indexed tab | (A) Show their Adjusted values. (B) Hide them | A | Available in "Trade charts (as published)" as their Adjusted values, **off by default** (VP-6.4, VP-11) |
| OC-8 | Which players set a chart's Indexed factor | (A) Listed players with a blended DDF Value, zeros included. (B) DDF Value above 0 only | A | **A** (the lead's call after Jeremy found the question unclear; revisit if he wants) (VP-6.4) |

**Follow-up open choice (not part of JEG-508's eight).**

| # | Choice | Options | Recommended | Decision |
| --- | --- | --- | --- | --- |
| OC-9 | After JEG-508 ships, replace the fixed 15% with expected starts (ES-9; decided A, 2026-10-09) | (A) Replace the VP-2.6 slices with the expected-starts parts (ES-5). (B) Keep the slices; set each position's bench budget from expected starts. (C) Keep the fixed 15% as decided (OC-2) | A: bench tier 8.0% to 9.9% across the 12 settings and a starter-level point worth 1.1x to 3.5x a bench-level point, against about 15% and 0.7x to 1.9x under C | **A** (Jeremy, 20:51, JEG-533): the bench share becomes a readout of the reader's settings (ES-14); one override, off by default |

## Trade-Value Contract

> **Superseded (JEG-508)** in this section: the ESPN-anchored scale, the
> comparison of the charts against the built ESPN leg, and the adjustment
> cells. The scale is now the fixed league pie (VP-5), Indexed is set against
> DDF Value (VP-6.4), and there are no adjustment cells (VP-10). The identity,
> null and zero bullets still hold. Until the implementation merges, this
> describes the engine.

The dashboard compares source values on a common, ESPN-anchored fixed-pie scale.
The public chart should answer: how do current source trade values differ after
identity matching, per-position reindexing, and shared-scale normalization?

The stable rules are:

- Identity resolves to canonical numeric `player_key`; names are display only.
- Source values stay native until the reference-compute step reindexes them.
- Missing source values stay absent/null and display as unavailable.
- Genuine source zeros stay zero.
- A player ESPN lists but projects at 0 (injured or out) is a genuine ESPN zero:
  0.0 on the ESPN series, with a badge, so a chart still paying for him shows a
  gap (Jeremy, 2026-10-07). The zero is shown, not added to the anchor: the pie
  every chart is indexed against is unchanged. A player with no ESPN row is
  missing, not 0.
- The same holds below a leg's pricing line: a player ESPN, CBS ROS or Razzball
  projects at or below the lowest projection that leg prices at his position is
  0.0 on that leg, not missing (Jeremy, 2026-10-07); display only, like the
  injured case. A player above that line whom the leg lacks stays missing.
- Published/direct charts are compared against the built ESPN indexed leg.
- Raw ESPN value above waivers is a separate comparison mode, not the indexed
  trade-value anchor.
- Adjusted source projects are derived estimates from raw source values plus
  versioned adjustment cells.

## The Three Views (Jeremy, 2026-10-07)

1. **Value above waivers.** Every source, projections and published trade
   charts alike, is translated to implied value above waivers. The ranker's
   assumed roster, bench shape included, is the standard default league
   settings unless the publisher's own materials state otherwise. From that
   roster and the source's values come the ranker's implied weights by
   position and by starter/bench (flex counted). The waiver line then gives
   each player's implied value above waivers. Position counts always account
   for flex.
2. **Adjusted values.** All value above waivers is re-weighted to DDF weights
   by position x starter/bench group.
3. **Indexed.** The original published trade charts are indexed to match the
   value range of the other charts.

> **Superseded (JEG-508)**: the factor's target. It is still one
> order-preserving factor per chart, but it now matches the blended DDF
> Value's total over the shared players, not the ESPN anchor's (VP-6.4,
> JEG-499). The roster in item 1 is the reader's league setting (VP-2.2,
> VP-9). The DDF weights in item 2 are the average of the source weights
> (VP-4).

**Indexed is one factor per chart (JEG-482, Jeremy 2026-10-08).** "There
shouldn't be some secondary correction layer, the math is clearly off and this
finding is a signal that it is." A published chart's Indexed values are its
native values times ONE factor per chart and combo:

    factor  = anchor total / native total, over the players the chart prices
              that the ESPN anchor also prices
    indexed = native x factor

so the chart's pie equals the anchor's over the same players and its own
ranking survives exactly, across and within positions, at every league setting
(`reindex_comparison_section.order_preserving_rescale` for the saved 12-team
values against the fixture's ESPN leg; `ValueModel.derivePublishedSetup` /6
against the live anchor everywhere else). Per-position and starter/bench
repricing belongs only to VORP vs waivers and Adjusted values. The rank guard
(`pipelines/check_rank_guard.py`, `tests/test_rank_guard.py`, written to
`output/rank-guard.json` and `dist/modules/rank-guard.json` on every
`make sync`) fails the build on any pair of players a chart ranks apart whose
Indexed order differs. What it replaced: from 2026-10-01 each chart was scaled
per (position, starter/flex/bench) bucket to the anchor's total for that bucket
(d4629423, 6a824749), and from JEG-64 the saved values were the chart's value
above waivers put onto our positional maxes (`translate_via_vorp.py`, removed)
-- both repriced positions against each other, so on Week 5 FantasyCalc's #3
(Smith-Njigba) showed #5 and the 12 saved combos carried 15,279 pairwise
inversions.

> **Superseded (JEG-508)**: the CBS ROS and Razzball matching to the ESPN
> anchor, and the `*_adjusted` peak pin. Every projection now goes through
> its own VP-2 to VP-5 onto the fixed pie. The rest of this paragraph and the
> "What the views guarantee today" measurements describe the engine before
> VP. Under VP, each source's VORP vs waivers and Adjusted totals equal the
> pie by construction (VP-5).

Value above waivers and DDF values follow the user's league-settings inputs
(teams, scoring, roster). There is no cap at the anchor's top value: a
publisher whose implied weighting puts its top player above ours shows that.
CBS ROS and Razzball are matched to the ESPN anchor by total only (Jeremy,
2026-10-08): one factor makes their total over the players they share with ESPN
equal ESPN's, so each keeps its own weighting across positions and its own top
values. Aligning each position's top to ESPN's applies only to the fitted
`*_adjusted` series.

### Inspecting the math

Internal page: `modules/math-inspector.html` (live:
https://ddf.galleryparkholdings.com/modules/math-inspector.html).
Noindex, linked from no public page. It runs the chart engine off-screen and
shows, for any scoring, team count, roster and bench share: each source's saved
inputs and provenance (content week, URL, bake, identity rows not resolved to a
charted player); the translation (rostered counts, waiver line and how it was
set, value above waivers in the chart's own units, implied weights by position
and starter/bench); the Indexed pie split by position x starter/bench beside
the anchor's on the same players; VORP vs waivers and Adjusted values per
player side by side with every factor; a one-player drill-down across all
sources and views with the prior week's change; and a CSV/JSON download of
every table. It reads only `TradeValueCurveControls.getInspection()` (a
read-only accessor); `tests/test_math_inspector.py` holds its tables to the
engine's `getAllRows()` in all three views at three settings. Built by
`pipelines/build_inspector_page.py` from `app/inspector/` on every `make sync`.

**What the views guarantee today (views-audit, measured 2026-10-08).** Jeremy
stated the invariants on 2026-10-08. Indexed: "the positions and bench/starter
have different weights but the total pies are the same". VORP vs waivers:
"the differences in deconstructed values of each player on the same exact
scale". Adjusted: "the differences in value of each player, when their
positional and bench/starter weights have been normalized". They are measured
on the players a source and the ESPN anchor both price (QB/RB/WR/TE).

What holds and is gated by `make validate` (`tests/test_view_invariants.py`):
- In every tab, CBS ROS, Razzball, the `*_adjusted` series and the raw
  value-above-waivers series total exactly the anchor's total.
- The raw series are therefore on one scale in VORP vs waivers.

What does not hold yet (measured; options on `docs/math-review-agenda.md`,
"From views-audit" and MR-01/03/04/05; not changed before the review):
- (Fixed by JEG-482: the published charts' Indexed totals now equal the
  anchor's over the players they price -- exactly off the saved setup, against
  the fixture's leg at it.)
- Their VORP vs waivers totals run 0.71-1.00x.
- Their Adjusted group totals are not the DDF weights (70 cap, mixed basis).

The page reports all of it as `TradeValueCurveDiagnostics.viewInvariants`.
`fixedPieIndexed` does not gate published charts. Its rows for them carry the
measured gap, labelled "not gated (published)".

## Source Families And Adjustments

The same transformation rules apply to every source within a family:

| Family | Sources | Native input | Derived output |
| --- | --- | --- | --- |
| Projection-derived | ESPN, CBS ROS, Razzball | The publisher's own projections, per game: ESPN's total through Week 17 and CBS's whole total, each over the team's games in those weeks, and Razzball's own per-game number | DDF value above waivers, priced with starter/bench utilization under the active league settings |
| Published trade charts | CBS, FantasyCalc, FantasyPros, USA Today | The publisher's own trade values | Published/common-scale comparison plus a derived estimate under our valuation assumptions |

> **Superseded (JEG-508)**: the `*_adjusted` series and their fit
> (`build_adjustment_inputs.py`, adjustment cells) are retired. Every source,
> projection or chart, gets Adjusted values through the same VP-2 to VP-5
> (VP-10). The two paragraphs below describe the engine until the
> implementation merges. The rule that each projection keeps its own inputs
> still holds.

ESPN, CBS ROS, and Razzball are exempt from separate `*_adjusted` fixture
sections (JEG-58). Their base sections already apply our DDF methodology to
their own projections. The browser computes their raw value-above-waivers
comparison and utilization-adjusted DDF values separately. Applying the
published-chart adjustment again would double-transform the same input;
adding an alias would create a duplicate output rather than a new estimate.
The three sources must retain their own projection inputs, never substitute
the ESPN projections for CBS ROS or Razzball.

The current published-chart `*_adjusted` sections are fitted transformations
against DDF outputs, not empirical corrections fitted against prior-season
actuals. `build_adjustment_inputs.py` fits position/tier affine cells; its
DDF-native entries use identity targets to support live repricing. Those
entries do not imply a separate projection-source fixture variant.

The VORP translation work (JEG-32/JEG-61/JEG-62) defines the intended next
published-chart transformation: publisher values plus league roster settings
determine the waiver line, publisher-native surplus determines implied
positional weights, and our valuation assumptions determine derived values.
This translation is the VORP vs waivers view's math (the browser's
`translatePublishedVorp`, held to `unified.translate_ranked` by
`tests/test_vorp_translation_js_parity.py`). Since JEG-482 it is no longer
written into the saved Indexed values (JEG-64's `translate_via_vorp.py` stage is
removed): those are the natives times one factor (The Three Views, above).

Every derived output inherits the input's immutable source vintage. Acquisition,
processing, fitting, and promotion times are separate operational timestamps;
none can advance source vintage. Missing cells or unsupported configurations
remain unavailable and must never be presented as an adjusted estimate.

## Published-Chart Configuration Coverage

Table and curve views use the same exact scoring/team configuration key.
Standard is `standard`, half-PPR is `half`, and PPR is `full`, for raw and
adjusted sources alike. No missing configuration borrows a 12-team chart,
another scoring format, or another QB variant. A missing combo disables the
source tile/curve toggle, removes its table column and reference choices,
and yields null values rather than zeros. The source remains listed as
unavailable for the selected scoring/team settings.

> **Superseded (JEG-508)**: the factor against the live ESPN anchor, the
> 40-player fallback to the saved factor, and the live refit of the adjusted
> series. Indexed is set against DDF Value (VP-6.4), and VORP vs waivers and
> Adjusted values come from VP-2 to VP-5 at every setting (VP-9). The saved
> 12-team natives and the "derived" label stay.

**League-settings engine (league-settings-001, JEG-332, 2026-10-06).** Every
published chart (CBS, FantasyPros, USA Today, FantasyCalc) is saved once per
scoring at 12 teams and the standard roster (QB1 RB2 WR3 TE1 FLEX1 BENCH6). At
that setup the chart and table show the saved values unchanged. At any other
team count or roster the browser derives the chart from the saved 12-team
natives with `ValueModel.derivePublishedSetup` (value-model.js,
`league-settings-001/6`, JEG-482): the natives times one factor that matches the
live anchor's total over the chart's players at that setting (the saved factor
when the anchor prices fewer than 40 of them), so the chart keeps its own order.
/1-/5 priced Indexed as value above waivers translated onto our positional
maxes, which reordered players across positions; that translation now feeds
only the VORP vs waivers and Adjusted views. The caption labels these values
derived. The
adjusted series refit live against the ESPN two-tier leg at the chosen setting,
as they already did at 12 teams. A scoring with no saved 12-team setup is still
unavailable and borrows nothing.

**Short charts: waiver line extrapolated from the other charts
(V2-WAIVER-COVERAGE, Jeremy 2026-10-07).** Jeremy: "If needed for
computations, cover them by extrapolating from the average of other charts.
Denote them. Where it's not needed, hide those values." This supersedes the
earlier rule that a chart's waiver line falls back to its last listed value when
it lists no more players at a position than the league rosters
(`insufficient_coverage`), which priced the bottom of a short chart at 0 only
because the list ended (e.g. CBS lists 12 QBs, about 43 RBs, 44 WRs and 17 TEs).
The rule, the same on the server (`unified.impute_extension` /
`translate_ranked(peers=...)`) and in the browser
(`ValueModel.imputeExtension` / `translatePublishedVorp({peers})`), held equal
by `tests/test_vorp_translation_js_parity.py`:

- *Peers.* The other published charts' saved 12-team natives at the same
  scoring (CBS, FantasyCalc, FantasyPros, USA Today minus the chart itself).
  **Superseded (JEG-508)**: the peers are the *included* sources of the same
  family (VP-1, VP-2.4). A hidden (held) chart is a peer, an unpublished chart is not, and a
  short projection is filled from the other projections the same way. The
  imputed players now also fill the source's pie (VP-3, VP-5), not only its
  waiver line. The ratio, cap, loop and hiding rules below are unchanged.
  **Superseded again (JEG-508 OC-5, Jeremy 2026-10-09)**: the ratio, cap,
  loop and hiding rules below are replaced by the VP-2.4 fill-in. Only charts
  are filled; the players filled are the rosterable set by projected points;
  the ratio is fitted on the last 10 shared players and the median over peers
  is taken; a curve against projected points covers players no chart lists;
  and estimated players are shown, marked "estimated".
- *Mapping into the chart's units.* Per position and peer, one ratio: the sum of
  the chart's natives over the sum of the peer's natives, on the players both
  list among the bottom half of the chart's list (value at or below its median
  listed value; at least 3 such players, else that peer is not used). The
  ratio is fitted on the tail because that is where the line is extrapolated.
- *Imputed native* for a player the chart does not list = the mean, over the
  usable peers that list him, of ratio x peer native, capped at the chart's
  last listed value (a chart that leaves a player out values him at most at
  its last listed value). The extension is ordered by that value and appended
  after the chart's own list.
- *Waiver line.* Only a position where the chart lists no more players than the
  league rosters is extended (re-checked after the flex allocation moves). The
  roster allocation and the waiver line then use the extended list; the line
  is the value at the rostered count (`waiver_method:
  imputed_from_other_charts`, `n_imputed` = how far past the list it reads).
  If no peer covers enough players, the old fallback stays and is labelled
  (`insufficient_coverage`). A chart that is never short translates exactly as
  before.
- *Hidden.* Imputed players exist only for this computation. They never get a
  value in any view: the chart still shows "—" for players it does not list
  (CTL-006 still holds: no unpublished player is displayed).
- *Denoted.* The saved combo's `translation.waiver` /
  `translation.waiver_imputation` record each position's method and the
  peers; the engine exposes it (`getSourceInfo()[].waiverNote` / `.waiver`,
  `TradeValueCurveDiagnostics.publishedDerivation[src].waiver`); the main
  chart's caption line names the charts ("waiver line extrapolated from other
  charts: CBS (QB, RB, WR, TE)") and the v2 Sources and Freshness lists add the
  note to the chart's line.
- *Coupling.* The waiver line (VORP vs waivers and Adjusted) depends on the
  other charts' natives. The saved Indexed values do not (JEG-482); the
  comparison chain re-indexes every published chart in the promoted fixture
  against the promoted ESPN leg and runs the rank guard before the fit
  (`rebuild_comparison_chain.run_reindex_fixture`).

> **Superseded (JEG-508)**: VORP vs waivers is now one factor per source to
> the fixed pie (VP-5.6). Adjusted values are now the slices re-weighted to pie
> x DDF weights, with no 70 factor and no ESPN group totals (VP-5.5). The
> saved `vorp_views` are retired (VP-10).

**Other chart views (JEG332-VORP-VIEWS, `published-views-001/1`, 2026-10-07).**
VA-3 decided (Jeremy, 2026-10-09: "Compute live everywhere."): the saved `vorp_views`
(2026-10-03) are retired. At every scoring, team count and roster -- Full PPR /
12 / standard roster included -- `ValueModel.derivePublishedViews` derives
them from the saved 12-team natives on the same translation and waiver line, so
a player at or below the waiver line is 0 in both views (Indexed, one factor
on the natives, does not zero anyone; JEG-482):

- *VORP vs waivers*: each player's value above the setting's waiver line in the
  publisher's units, times one factor per chart so the chart's total equals the
  ESPN anchor's total over the players that chart ranks (no re-tiering: the
  publisher's own cross-position valuation is kept).
- *Adjusted values*: players grouped position × starter/bench (starter = the
  setting's dedicated + flex count at the position); each group shares the
  anchor's total for that group in proportion to value above waivers; one
  factor across all published charts at the setting puts the top player at 70.
  The saved run's blend-reference group budgets are not carried to other
  settings.

Jeremy accepted any working setup ("I'm ok with however you set up values to
get the tool working"); the recipe awaits his review (`docs/math-review-agenda.md` MR-04,
MR-05).

The installed USA Today, FantasyPros, and CBS trade charts have only 12-team
native inputs. Their ingestion adapters currently assign `league_teams=12`
(`save_usatoday_references.py`, `save_fantasypros_references.py`, and
`save_espn_cbs_references.py`); no independently acquired 8/10/14-team variants
exist in these fixtures. This is an ingestion/coverage limit, not proof that
the publishers can never offer other formats. We do not duplicate those
native charts into new league identities. Roster-translated estimates (the
engine above) are labeled derived and retain the original native
configuration/vintage.

FantasyCalc saves only its 12-team 1-QB setup since #361 (league-settings-001);
its own 8/10/14-team and 2-QB pages are no longer saved, so derived 8-team
values will not match FantasyCalc's 8-team page (accepted trade-off). Custom roster shape changes reprice derived
values; they do not silently switch the publisher's native QB basis.

Configuration selection never changes source vintage or acquisition/processing
timestamps. Coverage is independent of freshness and validation status.

## Publisher Flex Allocation

> **Superseded for bench seats and the starter line**: bench seats are now
> filled greedily per VP-2.2d (JEG-1121) and the starter line is the
> midpoint of VP-2.5. The D'Hondt notes below are history.

> **Superseded (JEG-508, OC-4)**: flex is now filled greedily, best remaining
> by the source's own values, with no preliminary waiver line (VP-2.2c). The
> same allocator serves every source, projections included. Bench seats keep
> the D'Hondt apportionment over `BENCH_MIX_12` (VP-2.2d).
>
> **Superseded again (JEG-508 OC-4, Jeremy 2026-10-09)**: flex is filled by
> best remaining by projected points (the mean points per game of the
> included projections), not by any source's own values. One league
> allocation serves every source (VP-2.2).

The translation module shares one roster allocator (JEG-61). Dedicated
starters are excluded from flex candidates. At each eligible position, the
next `teams * flex_count` ranked players define the potential flex range;
missing candidates contribute zero observed surplus. The weight is dedicated
slots per team times average publisher-native surplus above a preliminary
waiver line. That preliminary line comes from slot-proportional flex plus
the configured bench mix, not a scoring-specific constant.

Flex and bench capacities use deterministic highest-averages (D'Hondt)
apportionment. This guarantees exact integer totals and monotone allocations
for fixed weights as capacity grows, but favors larger weights over smaller
ones. A zero-surplus chart falls back to dedicated-slot proportions. Final
waiver lines and implied weights are recomputed from the resulting roster.
This is a one-pass estimate, not a self-consistent optimization of waiver
lines or proof of actual manager lineup preferences. Different formats can
legitimately round to identical allocations; they are never forced apart.
Custom bench/flex settings are calculation-only until storage grain includes
those settings; database writes with nondefault settings fail closed.

## Week-Over-Week Snapshots (2026-10-08)

Weeks are content weeks (Tuesday flip, `pipelines/nfl_week.py`); game weeks (Thursday flip) are
used only where games matter. For week-over-week comparisons each source has exactly one
snapshot per content week: trade-chart articles use the latest revision of that week's article
saved before the week closes; FantasyCalc uses the first pull at or after Tuesday 12:00 UTC of
the week; projection sources use the newest snapshot dated in the week. A closed week's snapshot
never changes; other versions are kept, not used. Full rule and contract: docs/v2-design-notes.md
"Back-end contract: history".

## DDF Composite Value (JEG-455 / JEG-471 / JEG-479 / JEG-497, Jeremy 2026-10-08/09)

> **Superseded (JEG-508)**: steps 1, 2, 5, 6 and 8 and "one DDF Value per
> view".
> - The inputs are now each included source's Adjusted values (VP-6.3), with
>   no `*_adjusted` series.
> - There are three versions (blended, charts, projections), each one number
>   in every view.
> - The charts no longer drop out of any view.
> - Tiers come from VP-7.3.
>
> Steps 3, 4 and 7, the zero and one-source rules, and "same inputs in both
> weeks" carry into VP-1 and VP-6. The identity-fallback bullet under
> "Published Charts On The Rows" is retired with the fit.

The **DDF Composite Value** ("DDF Value" in compact spots) is computed per
league setting (scoring, teams, roster, bench share, position shares) and per
week, by these steps. It is **one number per player in each of three
versions, the same in every view and tab**: the view tabs change what the
chart plots, never the DDF Value. The engine and the Python reference
implement exactly this text.

1. **Inputs and their values.** Seven inputs, each contributing its
   **Adjusted values** value only (Jeremy 2026-10-09: the Indexed and VORP vs
   waivers values never feed it):

   | Input | Value used | DDF series name |
   |---|---|---|
   | `espn`, `cbsros`, `razzball` | the projection's value as the rows carry it (identical in every tab) | `espn`, `cbsros`, `razzball` |
   | `fantasycalc_adjusted`, `usatoday_adjusted`, `fantasypros_adjusted`, `cbs_adjusted` | the published chart's **Adjusted values** (value above waivers re-weighted to our weights, "The Three Views" 2), with the rows' rules ("Published Charts On The Rows") | `<chart>_adj_values` |

   The input keys keep their historical names; a chart input is the chart, not
   its bias-adjusted `*_adjusted` series.
2. **Three versions (JEG-497).** `ddf_value` averages all seven inputs,
   `ddf_value_charts` the four charts, `ddf_value_projections` the three
   projections. Steps 3-8 apply to each version on its own inputs.
3. **Never an input this week** (even when a reader selects it):
   - *Held*: the source's section, or the derived series' own section, carries
     `validationHold: {reason, week, root, kept_week}` (the pipeline sets it
     on every held section, raw and `*_adjusted`; `root` is the source whose
     engine-vs-reference disagreement caused it) or `promotionHold`. Any
     section carrying one is held. A hold on a source holds every
     series derived from it (`fantasycalc` holds `fantasycalc_adjusted`;
     `espn` holds `espn_vorp`; and so on). Reason: `held: <reason>`.
   - *Not yet published*: a weekly chart whose content week is older than the
     current content week (Tuesday flip, `pipelines/nfl_week.py`). Its prior
     section is the only valid one, and it is not used. Reason: `not yet
     published for week N`. Projections are rest-of-season and always current.
4. **Selected and available.** By default every input left by step 3; a reader
   may choose a subset (at least one), and each version uses its share of it.
   An input with no values at this setting (missing section, no saved setup)
   is left out.
5. **Same inputs in both weeks.** For each remaining input, its value is
   recomputed for the prior week at the same setting (the week before the
   week it serves; history rule in "Week-Over-Week Snapshots"). Per version,
   the pair is the newest served week among its inputs (`currentWeek`) and
   the week before (`priorWeek`). An input without that prior week, or
   serving another week, is left out of **both** weeks of that version. A
   chart's Adjusted values for a saved week (JEG-479, Jeremy 2026-10-09
   "Build prior week"): the same `ValueModel.derivePublishedViews` batch as
   the current week, fed every chart's saved natives for that week (its own
   natives and player set, its peers for the waiver-line extension, the batch
   whose top sets the Adjusted 0-70 scale), with the current league, roster
   and the ESPN anchor's eight group totals; no adjustment fit is involved.
   Equal natives keep the order of the chart's served list. Every setting
   derives the charts' views live (VA-3, Jeremy, 2026-10-09: "Compute live everywhere."), so
   every chart has a prior week at every setting. If no input of a
   version has a prior week (a first week, or no history), the current week
   uses the inputs from step 4 and that version has no prior week.
6. **Per player, per week.** The equal-weight mean of the finite values of
   the included inputs. A value that is missing is left out, never counted as
   0. A 0 an input does carry counts: ESPN's 0 for a player it lists at 0
   (GAP-025), a leg's 0 at or below its floor, and a fully loaded chart's 0
   for a player below its floor. When exactly **one** input prices the
   player, the value is that input's value, flagged low confidence ("Only one
   source prices this player"; Jeremy 2026-10-09, replacing the two-value
   minimum). When none does, it is null with the reason "No source prices
   this player". The prior week uses the same inputs and the same rule.
7. **Δ** = this week's value − the prior week's value, when both exist.
8. **Tier.** Rank by the current `ddf_value` and cut at the league's slot
   counts (the engine's value-based slot fill). A one-source value counts. No
   value, no tier.

One value per version for every comparison column (no leave-one-out).

### Published Charts On The Rows (Jeremy 2026-10-08/09)

What a row carries for a published chart (`<chart>`, its VORP vs waivers and
Adjusted values, and `<chart>_adjusted`), in every view and both weeks, and
so what the DDF Value reads for a chart (its Adjusted values):

- **Missing = 0 for a fully loaded chart.** A chart is fully loaded at a
  position when its waiver line there is set by its own list: the waiver
  method of the value-above-waivers translation (`unified.waiver_summary`,
  `ValueModel.publishedWaiverInfo`) is `roster_determined`, i.e. the chart
  lists more players at that position than the league rosters. A player the
  chart does not list there is below its floor: 0 for the chart and 0 for its
  `*_adjusted` series. A listed player a view prices only above waivers (VORP
  vs waivers, Adjusted values) is 0 there too.
- **Too shallow at a position.** When the waiver method is
  `imputed_from_other_charts` (the line is extrapolated from the other
  charts) or `insufficient_coverage` (it sits at the end of the chart's own
  list), an unlisted player has no value: "Chart doesn't list players this
  deep at <pos>".
- **Identity-fallback adjustment cells are blank.** A `*_adjusted` value for a
  player in a cell the fit fell back to identity on (`adjustment-inputs.json`
  `fallback: "identity"`, the starter/bench partition the cells are applied
  on) is null: "Not enough players to fit an adjustment" (fewer than 5 pairs),
  or "Adjustment fit refused (order would invert)" (`non_positive_slope`). It
  is never the unadjusted chart value. (The DDF Value reads a chart's Adjusted
  values, not its `*_adjusted` series, so these cells do not reach it.)
- Every null on a row carries its reason (`missingReasons`).

These are row rules: the pie, scale and view-invariant guards measure the
series as before (`TradeValueCurveDiagnostics` unchanged across the 12-combo
sweep); the rows, and everything read from them (tables, DDF Value, Δ),
carry them.

The engine computes it in the browser (`curve-widget.js`,
`ValueModel.compositeValue`); the API is in `docs/v2-design-notes.md`
"Back-end contract: DDF Value". Open points are `docs/math-review-agenda.md`
MR-17.

## Superflex (JEG332-SUPERFLEX-FLEX, Jeremy 2026-10-08, option A)

A superflex league has a **dedicated superflex slot**: roster key `SUPERFLEX`
(slots per team; the page offers 0 or 1, default 0). It is filled after the
dedicated QB/RB/WR/TE slots and before FLEX, by the best remaining player with
QBs eligible. FLEX stays RB/WR/TE. There is no per-position slot weighting in
the superflex fill -- the `slots[pos] x surplus` flex weight is what kept QBs
out of a QB-eligible flex before (risk register JEG332-SUPERFLEX-FLEX). "Best"
means, per context:

- *Projection series and roles* (ESPN, CBS ROS, Razzball; `projectionRoles`,
  `allocationCounts`): projected points per game, like ordinary FLEX. A lineup
  starts whoever scores more, so on ESPN's 2026 projections every superflex
  slot goes to a quarterback (24 QB starters at 12 teams, 20 at 10).
- *Value-ordered roles* (`roleMap`, the anchor's starter/bench groups): the
  values being split.
- *Published-chart translation* (`vorp_via_roster.allocate_superflex`,
  mirrored by `ValueModel.translatePublishedVorp({superflexCount})`): the
  teams x slots best players left after the dedicated starters by the
  chart's own values (ties: QB, RB, WR, TE, then rank); flex candidates start
  after them. The league-following positional maxes
  (`positionalMaxForSetup`) run the same allocation on our ESPN projections,
  which is where the quarterback scarcity of a superflex league enters every
  derived chart.

**Whose values.** The Three Views say the ranker's assumed setting is the
standard default unless the publisher states otherwise. Where a publisher
publishes superflex / 2-QB values -- FantasyCalc (`numQbs=2`), CBS (2QB QB
column), USA Today (Superflex QB column), FantasyPros (2QB Value for QBs) --
those are the publisher's own superflex numbers and the engine uses them: the
saved 12-team combo's `native_superflex` (same units as `native`, only the
players the publisher prices differently) replaces the 1-QB native for those
players when the roster has a superflex slot or 2+ QB slots
(`savedPublishedNative`, `ValueModel.usesSuperflexValues`; the 2-QB case is
JEG-1365, Jeremy 2026-10-29: "A for now, but back ticket to actually use the
value replacement and starter bench logic here", that follow-up is JEG-1366). Where a
publisher's superflex values are not saved, its 1-QB values go through the
league math above unchanged ("derived from 1-QB values" in
`publishedDerivation[src].superflex`).

**How the publisher superflex values are saved** (GAP-SUPERFLEX-PUBLISHER-VALUES,
2026-10-08). Each producer saves them as `qb_slots = 2` rows beside the 1-QB
rows, in the same bake, `native_value` = the published number:

| Publisher | Column | Positions | Scorings |
| --- | --- | --- | --- |
| FantasyCalc | `numQbs=2`, 12 teams (`pull_fantasycalc_12team.py`) | every position (the whole list is repriced) | its own standard / half / full lists |
| CBS | QB table "2QB" | QB only | one column, reused for the three scorings (IMPLIED, like 1QB-4) |
| USA Today | QB table "SFLEX" | QB only | one column, reused for the three scorings (IMPLIED, like 1QB) |
| FantasyPros | QB table "2QB Value" | QB only | one column, reused for the three scorings (like its base value) |

QB only means the publisher prices no RB/WR/TE differently in superflex: those
players keep their 1-QB numbers from the same chart. A QB the chart prices in
its 2-QB column only (CBS shows "--" in the 1QB columns) has a superflex value
and no 1-QB value. The superflex rows are never reindexed (`value` is NULL
for the reindexed savers; the chart-scale reindex is defined against the 1-QB
ESPN anchor), never counted or dated with the 1-QB rows (the import health and
source-vintage reads take `qb_slots = 1`), and never picked as a week's bake:
the importer carries the superflex rows of the 1-QB snapshot's own week and
bake as `superflex_rows`, the chain carries them (match -> reference ->
section -> reindex -> promote) to the 12-team combo's `native_superflex`, and
a promotion whose publication has none removes the previous one, so an older
superflex column never sits beside a newer week's 1-QB values. With no
superflex slot nothing changes (12-combo sweep, 0 values moved with
`native_superflex` present). Open questions on how the views use them:
`docs/math-review-agenda.md` MR-15.

Saved setup: a roster with a superflex slot is never the saved setup; the
saved 12-team values apply only at SUPERFLEX 0, which reproduces the
pre-superflex engine exactly (`tests/test_superflex.py`, and a 12-combo x
three-view sweep with zero moved values). Versions: `unified-py-jeg62/3`,
`league-settings-001/5`, `published-views-001/3`.

> **Superseded (JEG-508)**: the anchor-based parts of this section. These
> are the value-ordered roles on the anchor, the ESPN projections in
> `positionalMaxForSetup`, and the paragraph below. There is no anchor now.
> Every source fills the superflex slot on its own values (VP-2.2b), the pie
> grows by one starting slot per team (VP-5.1), and the QB weights come from
> the sources' own superflex VORP (VP-3, VP-4). That also removes MR-15's
> "Adjusted values push superflex QBs below their 1-QB values". The publisher
> superflex overlay and how it is saved are unchanged.
>
> **Updated (JEG-508 answers, 2026-10-09)**: the superflex slot is now filled
> by projected points in the one league allocation (VP-2.2b, Lead's reading
> of OC-4), not on each source's own values.

**Not repriced by superflex (open, same as the QB stepper).** The ESPN anchor
is the pipeline's built leg at the reference roster; a roster change reaches
it only through `applyRosterShape`'s top-N average factor, and the raw
value-above-waivers series keep each position's pie at the reference roster.
So with a superflex slot the anchor's QB values barely move (12 teams, full
PPR: QB1 29.5 -> 30.9) while the derived published charts' QB1 reaches 70.
Re-pricing the anchor for roster shape is the open decision in
JEG332-SUPERFLEX-FLEX.

## Two Implementations (JEG-479, Jeremy 2026-10-08)

The math lives in two places on purpose, so one can validate the other: the
browser engine (`curve-widget.js`, `value-model.js`) and the Python reference
(`pipelines/value_reference.py`). Every chain run builds the page, runs the
engine headless and the reference on the same snapshot, and diffs every
value the page shows (`pipelines/value_check.py`): all 14 series and the DDF
Value, in the three views (**superseded (JEG-508)**: the series and DDF
versions listed in VP-11 / VP-12, with the weights and the pie), at 3 scorings x 8/10/12/14 teams on the default
roster and with one superflex slot, plus the DDF Value's prior-week pair.

- *Tolerance* 0.05 on the 0-70 scale: half of the last digit the page shows.
  A value on one side and none on the other always disagrees.
- *Hold.* A disagreeing series holds its source and every series derived from
  it (`value_check.SOURCE_DERIVED`: a published chart with its `*_adjusted`
  series and its VORP vs waivers / Adjusted values views; ESPN, CBS ROS and
  Razzball with their raw VORP vs waivers series). Their fixture sections go
  back to the last published ones, labelled with their own week, and carry
  `validationHold: {reason, week}`; a held source is hidden from the DDF
  Value blend and Indexed basis (VP-6.3, VP-6.4) but stays in the pipeline
  for allocation, weights and pie (VP-1, JEG-569).
  The other sources publish. The hold is released on the first run where the
  two agree.
- *Report.* `output/value-check.json` (schema `value-check/1`, published as
  `modules/value-check.json`) lists every source's verdict, the held series
  and examples of each disagreement.
- *Independence.* The reference composes the series from this document, not
  from the JS. Its arithmetic kernels are separate Python code: the server's
  own published-chart translation (`vorp_translation/unified.py`, which the
  browser ports) and two Python ports of the browser's two-tier and
  value-model helpers (`twotier_reference.py`, `parity/value_model_parity.py`,
  each held to the JS by its own vector check). A JS bug a port copied
  verbatim would not be caught; anything in how the series are assembled
  would.
- *Spec reference (non-blocking).* `pipelines/spec_reference/` is a third,
  clean-room implementation of the two-tier pricing and the value model,
  written from this document and the data files only. `value_check.py` adds
  its comparison as the `spec_reference` section of `value-check.json`. It
  never holds a source. Where this text is silent, its readings are listed in
  `docs/math-review-agenda.md` MR-18.

## Player Universe (JEG-502, Jeremy 2026-10-09)

"All players in the active NFL universe should be available in the search;
even if they are not rostered, on practice squads, etc. The user knowing they
are a 0 is better than the user questioning why they aren't in the tool."

- `players.json` has a row for ESPN's list, every player a current-week chart
  or projection prices, and every active NFL QB/RB/WR/TE.
- Active NFL player, from the Sleeper identity base (refreshed Tue + Thu):
  on an NFL team (active roster, practice squad, injured reserve, PUP or
  another reserve list), or a free agent Sleeper flags active with a news item
  in the 90 days before the pull. Rules and statuses:
  `pipelines/lib/nfl_universe.py`; counts by status in
  `meta.universe.nfl_active` and in the fidelity pulse.
- Unretired players (JEG-1505, Jeremy 2026-11-04: "including all unretired
  players in the universe as there will always be a few per season that reenter
  the picture"): everyone with an NFL game this season or in the three before
  it whom Sleeper lists at QB, RB, WR or TE and who is on the players table.
  Joined on ids from the two weekly points files. No status, no team unless
  Sleeper lists one, no value. `nfl_universe.played_recently`,
  `bake_players.last_season_played`.
- A player in `players.json` stays: the comparison fixture's `player_keys`
  carries every row to the next bake. Only a merged duplicate leaves.
- Practice squad is Sleeper's own status, or inferred for a player on a team
  with status Active and no depth-chart slot (`roster_status_inferred`).
- A universe player nothing prices has ESPN "absent" and no projection
  (`universe_only`, `unpriced_reason` names his status). He is not one of the
  engine's computed rows (getAllRows, the curves, the pies); search
  materialises him on demand (`TradeValueCurveControls.searchPlayers` /
  `getPlayer`) with the same row rules: 0 where a chart is fully loaded, a
  reason elsewhere.
- Every row ties back to the players table (JEG-438). The Sleeper identity
  refresh inserts universe players the table lacks
  (`pipelines/sync_sleeper_players.py`, additive, `metadata.sleeper_id`);
  until then they are listed in `meta.universe.nfl_active.not_on_players_table`.

## Detailed Rule Owners

- `docs/pipeline-rules.md` owns fail-closed identity, null/zero handling,
  freshness, public copy, adjusted-curve rules, and promotion gates.
- `docs/modular-pipeline.md` owns the source-data -> reference-compute ->
  dashboard-build -> frontend/site workflow.
- `docs/risk-register.md` owns known methodology gaps and decisions still
  needing evidence.
- `docs/math-review-agenda.md` collects every open math and logic question
  (MR-01...) for the full math review, with dependencies, measured options
  and the order to decide them. Add new questions there rather than settling
  them one at a time.

## Validation Principle

Pie totals alone are insufficient. Curve shape must be checked against what a
reader actually sees: positional peaks (where each position's curve starts),
shared-player totals, and table/curve consistency. Publisher shape
disagreement with the ESPN anchor is the product, not a defect: the
peak-vs-anchor "source-scale agreement" check on the published charts was
retired 2026-10-08 (GAP-026).

> **Superseded (JEG-508)**: the ESPN tier is replaced by the DDF tier
> (VP-7.3), and the two-tier legs no longer price any series (VP-10). These
> rules describe the engine until the implementation merges.

Two two-tier rules the engine and every leg builder share (server/browser
parity, 2026-10-08):

- The ESPN tier (Starter / Bench / Waiver) shown in every table is the ESPN
  line's own roster: the two-tier pool for the active scoring and team count.
  A player tiered Waiver has no ESPN value.
- When the requested bench share sits below a position's feasible window, the
  share used is one percentage point inside the window's lower edge (halving
  if the window is narrower), never the edge itself, where the bench rate is
  0 and the top starter takes an outsized share of the position pie.

## Refresh Cadence (2026-10-08)

Sources are re-read as often as they change, not on a blind timer. A cheap
probe (`pipelines/source_probe.py`, `source-probe.yml`) fingerprints each source
and the full scrape plus numbers check runs only when the fingerprint moved,
when the last successful scrape is older than the source's max age (20 h;
FantasyCalc 24 h), or when the probe could not read the source. The probe never
changes a number itself: every value still comes from the full, fail-closed
ingest and the rebuild chain's review and `make validate`.

| Source | Change signal | Probe cadence (UTC) | Full ingest when |
| --- | --- | --- | --- |
| FantasyCalc | hash of the three 12-team 1-QB lists (API has no ETag) | hourly | changed and ≥ 6 h since the last save, or 24 h; plus fixed Tue + Fri 13:07 saves |
| USA Today | the week's article, found by the ingest's own discovery, and its `<lastmod>` in USA Today's monthly sitemap | every 3 h Mon–Thu, 00:35 + 12:35 Fri–Sun | changed, or 20 h |
| FantasyPros | the week's article, found by the ingest's own discovery: JSON-LD `dateModified` + tables hash | as USA Today | changed, or 20 h |
| CBS | the week's article, found by the ingest's own discovery, on www.cbssports.com: `dateModified` + tables hash | as USA Today | changed, or 20 h |
| ESPN | hash of the weekly projection blocks the puller sums | every 4 h, 03:25–23:25 | changed, or 20 h |
| CBS rest of season | tables hash of the four stats pages | every 4 h | changed, or 20 h |
| Razzball | the four pages' own "Updated:" stamps + tables hash | every 4 h | changed, or 20 h |

An ingest the probe dispatched acknowledges its fingerprint on success; one
that fails is retried at the next probe slot (after 50 min), at most four times
per fingerprint, then once per max age. When an acknowledged fingerprint is new,
the ingest dispatches the rebuild chain; the chain also runs when the hourly
vintage check sees a new content date and once a day (11:45, with the ESPN
anchor bake). Which saved version is a source's week-N snapshot for Δ is the
week-over-week rule
("Week-Over-Week Snapshots").
