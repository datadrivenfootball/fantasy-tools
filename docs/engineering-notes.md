# Engineering notes (moved from AGENTS.md, 2026-10-09)

Dated incident and design notes that used to live in `AGENTS.md`. Moved verbatim
under JEG-524 so agents load them only when a task touches these areas.
Older briefs cite `AGENTS.md:<line>` for these sections; the content is here now.

## FantasyCalc drift auto-trigger (2026-09-30)
- Standing rule (Jeremy): the project reruns the FantasyCalc pipelines when
  native doesn't match live. `pipelines/check_fantasycalc_drift.py` compares
  the live API (top-25 by value) against the snapshot's native_value; if >20%
  moved by >5%, it exits 1. With `--trigger` it refreshes the snapshot from
  the live API and runs match -> reference -> section -> reindex -> fixture
  -> monitors automatically. (Thresholds tuned 2026-09-30: FantasyCalc updates
  through the day, so 1-3% intraday moves are normal noise — the 5%/20%
  bands prevent constant refresh churn while still catching real corruption
  like the JSN defect.)
- Live-verification bypass (Jeremy 2026-10-04): when the review stage's
  `native_drift` check fails for a source with a live API (currently only
  FantasyCalc), it verifies the top-25 candidate natives against the live
  site before failing. If 80%+ match within 5%, the drift is genuine (source
  moved, not a pipeline bug) and the check passes as "live-verified". Network
  failures fail closed (no pass on unverifiable). `--no-live-verify` skips
  the check for CI/offline (drift fails hard). Sources without a live API
  keep the hard fail. Regression: 4 new tests in test_review_candidate.py.
- The 2026-09-30 JSN defect proved why: `match_source_snapshot.py` was
  dropping `native_value`, so the pipeline used the flattened `value` (50.7)
  instead of the raw FantasyCalc number (9914). The matcher and
  `build_source_reference.py` now carry `native_value` through every stage.
- Regression tests: `tests/test_fantasycalc_drift.py` (5 tests).
- Refresh (updated 2026-10-08): the scheduled FantasyCalc producer is
  `.github/workflows/fantasycalc-weekly-save.yml` (pg_cron
  `trigger-fantasycalc-weekly-save`, Tue + Fri 13:07 UTC): pulls the 12-team
  lists and saves a reindexed bake via `save_fantasycalc_references.py`.
  `fantasycalc-drift.yml` is a manual-only drift check now.
  `refresh_fantasycalc_supabase.py` (wrote raw natives into `value`, hardcoded
  Week 4, no bake_id) was deleted; see docs/watchdog.md "Producer schedules".
- Shared player set (2026-11-16, JEG-1630): all six FantasyCalc lists
  (3 scorings x 1/2 QB) carry the same ~196 player ids, chosen by the 1-QB
  value. A QB at the 1-QB bottom flickers in and out of every list at once,
  so in the 2-QB lists he appears or vanishes far above that list's churn
  line (Kyler Murray: 1-QB 18 to 40, 2-QB 145 to 352). `fc_list_churn`
  judges such a 2-QB entry on the 1-QB list; before that, one QB held
  FantasyCalc red (hidden from DDF Value) on 2026-11-15 03:40Z and
  2026-11-16 00:40Z. Bakes currently land about every 7 hours (00:05, 07:05,
  14:05, 21:05 UTC).

## As-published indexing: proportional scaling (2026-09-30)
- User directive: "there is no need for rounding like this, so figure out a logic that applies to all the ones sourced from trade value charts." The per-position quantile mapping was destroying real value differences (Jeanty 6365 vs Cook 7157 → both 41.4) and scrambling cross-position rank.
- New logic in `pipelines/reindex_comparison_section.py`: sources with `value_provenance == "published"` (FantasyCalc, USA Today, FantasyPros, CBS) use GLOBAL proportional scaling instead of per-position quantile mapping.
- Formula: `indexed = native × (anchor_total / native_total)` over shared players. This preserves exact value ratios (Cook 12.4% above Jeanty stays 12.4% above), cross-position order, and all differences. No quantile mapping, no rounding in storage.
- Fixed-pie invariant holds: sum(indexed) = anchor_total by construction.
- DDF-methodology sources (ESPN) keep the per-position quantile mapping.
- Verified: Jeanty 6365→42.36, Cook 7157→47.63 (ratio 1.1244 preserved); Taylor 70.0→51.71, Walker 57.9→42.77 (ratio 1.209 preserved).

## VORP>0 overlap calibration (2026-09-30 PM)
- Refinement to as-published proportional scaling (Jeremy): "players with vorp>0 should all add up to the same amount. Some trade charts don't go as deep into vorp>0, but they'll all have overlapping players for the first 50-150, so we can set the index on that set and then use the relative values on the remainder of the chart for the balance."
- Implementation: scale is calibrated on the VORP>0 overlap set (players with anchor_value > 0, typically 150-170 players), not all shared players. The deep tail varies in depth by source and shouldn't drive the scale.
- Formula: scale = sum(anchor_overlap) / sum(native_overlap); indexed = native * scale for ALL priced players.
- Fixed-pie target is the anchor's overlap total; the source's overlap players sum to it.
- Method name: `proportional_scaling_vorp_overlap`. Overlap slugs stored in fit metadata for test verification.

## Lineage rebuild must not run in CI without snapshots (2026-10-01)
- The 09-30 "auto-rebuild source value lineage on every deploy" step runs `build_source_value_lineage.py` in CI, where the gitignored `data/raw` snapshots are ABSENT. The builder silently fell back to TRANSFORMED combo natives and compared live raw values against them: served FantasyPros showed 0/25 live matches (live Gibbs 75.1 vs transformed 88.8) — a monitor false-red caused by the build environment, not the data.
- Fix: `require_snapshot_natives()` in the builder now raises SystemExit when any SNAPSHOT_PATHS source loads zero natives. The write happens at end-of-main, so a CI failure leaves the committed (locally built, correct) `dist/modules/source-value-lineage.json` untouched and the deploy proceeds (step is continue-on-error).
- Rule: any committed `dist/modules/*.json` that CI regenerates must be buildable from repo inputs alone, or the rebuild step must fail closed instead of writing degraded output. Same class as the import-health staleness bug.
- Regression: `tests/test_lineage_snapshot_guard.py` (4 tests: empty refuses, partial refuses, full passes, real local snapshots satisfy — the last is `skipUnless` the gitignored snapshots exist, because a test asserting their presence can never pass in CI; the first version of it failed CI validation and blocked the 3c2136bf deploy). Rebuilt locally 2026-10-01: FantasyPros 25/25, CBS 25/25, FantasyCalc 22/25 (3 genuine intraday moves), USA Today 19/25 + 6 no-live (scrape 402, recorded in live_stale_sources), ESPN N/A-by-design.
- Oddity found during the fix: `data/raw/sources/fantasycalc/week-4/snapshot.json` is force-added to git despite `.gitignore` carrying `data/raw/`; the fantasypros/usatoday snapshots are properly ignored. That's why CI loaded 196 fantasycalc natives while fp/usa loaded 0. Left as-is (removing it would change FantasyCalc lineage behavior); flagging for the next snapshot-management pass.

- Retired 2026-10-08 (chore/retire-extras): the lineage builder, its CI step and `tests/test_lineage_snapshot_guard.py` are gone (last present at `aefb8f7`). The rule above still stands for every other CI-regenerated artifact.

## CI sync must prefer the freshest health file, not the fixture (2026-10-01)
- The 30-min health cron pushes a fresh `dist/modules/source-import-health.json` with every run, but CI's `make sync` (where the gitignored `output/` runtime file is absent) unconditionally fell back to the committed fixture `data/fixtures/current/source-import-health.json` and OVERWROTE the fresh pushed copy before upload. On 2026-10-01 the served monitor read `checked_at` 08:37Z while main held 10:07Z, because the last three health pushes (4e035da, 46638ad, 28b346f) had stopped including the fixture copy.
- Fix in `pipelines/sync_dashboard_artifacts.py::import_health_source()`: candidates (runtime, checked-in dist copy, fixture) are now ranked by `checked_at` and the freshest valid payload wins; the write step skips the self-copy when the source IS the dist file. Regression: `tests/test_sync_health_freshest.py` (4 tests, incl. a simulation proving the OLD code chose the stale fixture against the broken state), wired into `make validate`'s test-unit list.
- Rule: any committed `dist/modules/*.json` that CI rewrites must resolve to the freshest valid input, never a hardcoded fallback. Both candidates must remain committed: the fixture copy is refreshed by the health runs so the fallback path never drifts by more than one cycle. Note the 30-min cron body itself never contained the fixture-copy step -- the fix makes that omission harmless.
- The fixture was also refreshed to the 10:37Z green gate (6/6 ok) in the same push.

## Watchdog: status marker before content words; repo pulls before legacy cache (2026-10-01)
- `ops/watchdog/_common.py::classify_run_line` used to match the standalone word FAILED before checking the run's status marker (`| OK |`, `SUCCESS`, `no-update`). Razzball's pull log legitimately writes detail notes like "1 rows failed PPG consistency" on an OK run (a tolerated single-row anomaly under the gate threshold), which false-tripped `failed` and then cascaded into a false "CRITICAL: artifact rewritten AFTER the failed run". Rule: status marker wins over detail-text words; genuine `| FAILED |` lines are unaffected. Regression test uses the real 2026-10-01 log line.
- Weekly-article watchdog checks (`check_weekly_article`) read the newest `ops/watchdog/pulls/<src>-<date>.json` first and fall back to the legacy goal-workspace cache. The legacy cache (`lottery/data/sources_cache/*.json`) went dead after the repo ingest pipelines replaced the old lottery pullers (Sep 21); reading it first false-alarmed STALE on CBS/USA Today while Supabase already held fresh rows. When a watchdog source false-alarms stale, check which cache path the watchdog reads before assuming the ingest is broken.
- USA Today 2026-09-29 week-3 article layout note: the QB table sits under the generic "Week N fantasy trade charts" h2 (lazy h2->table pairing); `pull_usatoday.py::_clean_title_position` infers the QB title from the 1QB/6-TD/SFLEX header signature. Also 2026-10-01: curl fetches of usatoday.com article pages now return persistent 402 while sitemap + browser render still work. FIXED same day: the 402 is header-based blocking — adding full browser `Accept`, `Accept-Language`, and `Upgrade-Insecure-Requests` headers to `ops/watchdog/_common.py::fetch` restores 200 (verified on the week-3 article). This is the shared fetch, so CBS and any other watchdog puller get the headers too. The 2026-10-01 fresh pull (238 rows, content-identical to 2026-09-30) used this path.

## cbsros wired through Supabase (2026-10-01)
- `public.cbs_ros_projections` table created (DDL: `sql/migrations/002_cbs_ros_projections.sql` — run in Supabase SQL editor; PostgREST cannot DDL). Grain: (player_key, cbs_snapshot_date). Modeled on `espn_season_projections`.
- DDL was run via the browser SQL editor; afterward PostgREST still 404'd the table (PGRST205) until `NOTIFY pgrst, 'reload schema';` was run in the SQL editor. Expect the schema-cache lag on every future DDL.
- PostgREST table-name rule: sbclient builds `/rest/v1/<table>`, so pass the BARE table name (`cbs_ros_projections`). The first save_cbsros run passed `"public.cbs_ros_projections"` and PostgREST looked for a table literally named that (error: "Could not find the table 'public.public.cbs_ros_projections'"). All working savers use bare names; SOURCE_TABLES keeps schema-qualified names only as manifest labels.
- `pipelines/save_cbsros_references.py` uploads snapshot data to the table (fail-closed identity via public.players, same ALIASES as the DDF leg). 2026-09-30: 363 rows (4 fail-closed identity exclusions: Trubisky, Brooks, Knight, Okonkwo).
- `pipelines/import_supabase_references.py`: cbsros added to DB_SOURCES/SOURCE_TABLES. `build_cbsros_snapshot()` emits the NATIVE shape (schema `trade-value-cbsros-snapshot-v1`, top-level `vintage_date`, rows with ros_*/per_game_*/gp/receptions/raw_stats) — NOT the generic comparison shape. cbsros's production chain is snapshot -> DDF leg -> section (rebuild_comparison_chain.py run_cbsros_source); the DDF leg fail-closes on a missing vintage_date, so the first DB-backed import (comparison-shaped) would have broken the chain. pos from public.players.position, team from the fixture players.json map.
- Round-trip verified 2026-10-01: Supabase table -> import -> native snapshot -> build_cbsros_ddf_leg.py (half_ppr, 12t) produces byte-identical values/ppg for all 329 players common with the old file-backed leg, plus 4 previously-unresolvable fullbacks (Juszczyk, Heyward, Beck, Burton) now resolving at 0.0 via canonical names.
- `.github/workflows/rebuild-chain.yml`: cbsros added to the import loop.
- `pipelines/verify_import_health.py`: cbsros moved from SNAPSHOT_ONLY to DB-backed with table config. Health gate GREEN 2026-10-01 (6/6).
- The force-added `data/raw/sources/cbsros/2026-09-30/snapshot.json` (commit ec4f3986) is retired: archived under `_superseded/` after the DB-backed import was verified live (health gate GREEN, DDF-leg round-trip byte-identical).

## razzball wired through Supabase: code landed, table created 2026-10-02 but EMPTY (JEG-18)
- `public.razzball_projections` was created 2026-10-02 from `sql/migrations/003_razzball_projections.sql` (Jeremy's explicit yes in the Claude session; applied with the Supabase `apply_migration` tool, followed by `NOTIFY pgrst, 'reload schema'`). Verified read-only afterwards: 21 columns, primary key plus the two indexes, RLS off like `cbs_ros_projections`, **0 rows**. No row has been written yet: the first real save has to run on the machine that has `data/raw/sources/razzball/`.
- `pipelines/save_razzball_references.py`: snapshot -> table. Per-game columns `rz_std_ppg/rz_half_ppr_ppg/rz_ppr_ppg` -> `per_game_standard/half_ppr/ppr`; every other row field verbatim in `raw_stats`; stamped from the snapshot's `vintage_date`. Upsert key `(player_key, razzball_snapshot_date)`.
- `pipelines/import_supabase_references.py`: `razzball` in `DB_SOURCES`/`SOURCE_TABLES`, removed from `HARD_EXCLUSIONS` (ecr/vegas/prediction markets stay). `build_razzball_snapshot()` rebuilds the native shape (schema `trade-value-razzball-snapshot-v1`) the DDF leg reads.
- `pipelines/verify_import_health.py`: razzball is DB-backed, judged on the dated daily rule (not week-designated). `.github/workflows/rebuild-chain.yml`: razzball added to the import loop.
- **Merge order matters:** with this merged, the import-health gate needs a Razzball snapshot from Supabase. Until the table exists and holds a vintage, the gate reports `MISSING razzball` and the 6-hourly chain goes red. Run the migration and the first real save (on the machine that has `data/raw/sources/razzball/`) BEFORE merging.
- Tested with synthetic rows only (the real snapshot lives on the owner's machine). The puller named in JEG-18 (`pipelines/pull_razzball_ros.py`) is not in this repo, so the snapshot row shape is inferred from `data/inputs/razzball_projections.csv` and from what `build_razzball_ddf_leg.py` reads.

## Worked-example tests pin the engine defaults; flags forced off go stale (2026-10-25, JEG-1057)

- `tests/fixtures/value_pipeline_worked_example.json`'s expected-starts variants are generated by `tools/worked_example_expected_starts.py` from `pipelines/value_reference.py` at its defaults. Since #867 (JEG-969, Jeremy 2026-10-23) `flex_bench_seats` is on. `promotion_model` defaults to on but has no effect: the `PROMOTION_MODEL_ENABLED` master switch is off since JEG-1142 (Jeremy, 2026-10-27), so the variants carry no promotion/demotion adjustment.
- #867 regenerated the fixture and dropped the forced-off flags from the spec-reference variant test, but `ExpectedStartsVariantTest` in `tests/test_value_pipeline_engine.py` still forced both off. That test ran in no Makefile target, so it went red unseen. While it was red, its four mutation guards passed vacuously, because the unmutated engine already failed.
- Rule: a test that compares against a regenerated fixture runs every implementation (engine, Python reference, spec reference) at the same settings as the generator. A mutation guard first asserts that the unmutated code passes. The base worked example does not depend on either flag, so its forced-off calls are harmless.
- `tests.test_value_pipeline_engine` is now in `test-core`.

## Week transition: per-source weeks and week views (2026-10-27, JEG-1175 / JEG-1177)

- Sources publish week N+1 at different times. Each source's served week is the history index's `served.<source>.week` (content matched by fingerprint, not the section label). The published fixture copy carries it as `week_state.sources.<source>.served_week` with `published_at`; the chain status carries `source_weeks`.
- The rule lives in one place per language: `ValueModel.weekState` / `defaultWeek` (value-model.js, also loaded by the edge functions) and `pipelines/week_state.py`, pinned to `tests/fixtures/week_state_vectors.json`. Default = N+1 only when more than half of a setting's DDF Value sources (eligible, not hidden) serve it; exactly half stays on N.
- A week view never mixes weeks: a source on an earlier week is left out (named in `missing_sources`); a source on a later week is priced on its own saved copy of the view's week. `curve-widget.js resolveWeekView`/`computePipeline` and `value_reference.Setting.week_view`/`state` must stay twins (value_check compare). `setWeek(w)` / `getWeekState()` on `TradeValueCurveControls` select and report the view.
- Week-history validation checks every source in the view of its own served week (`tests/test_week_history.py by_served_week`). Lag is not a failure; a served file that differs from its own saved week still is. Before this fix the page priced lagging charts against the other week's blend, and the guard failed with one constant factor across the source (0.99946 for CBS on 2026-10-27): a constant ratio means a blend/anchor difference, not a corrupted file.
- One calendar: `nfl_week.today_ny()` (America/New_York) with `set_clock()` / `DDF_NOW` for tests and replays. Never use the UTC date for a content week.

## Week 10 rollover retro: where the hours went (2026-11-12, JEG-1625)

- Week 10 went live Tue 2026-11-10 20:37 Central (Pages deployment of 676afdf18 at 02:37 UTC 11-11). Sources: FantasyPros 08:00, CBS 16:07, USA Today 17:45 Central (`public.source_probe_log.signals` date_modified / lastmod are the publish evidence).
- Largest cause: the chain's data gate was red about 39 hours on replay tests whose premises depended on the week's data (rank guard transition replay, seeded FantasyCalc lagging, view invariants), each fixed by its own PR after the data landed. FantasyPros waited 12.6 hours. A data-gate test that builds a synthetic scenario from live data is a code test in disguise (JEG-1628).
- JEG-1626 root cause (reproduced 2026-11-12 by overlaying run 43187634152's `candidate-evidence` tarball, `data/` `app/` `config/`, on a detached worktree at its head bb633f3db): the fidelity pulse held FantasyCalc red (`publisher_vs_stored`, measured on the 02:05Z save). A chain run that imported that save got the hold (identity match, JEG-799); a run that imported a later save (09:05Z) skipped it. `TestEngineKeepsOrderWhenTheDefaultFallsBack` keeps live holds, so FantasyCalc was hidden and the replay was 1 of 3 charts on the newest week, not 2 of 4. Same sha, red or green by which save was imported. Fix: replays pin their holds (`tests/_holds.without_holds` then the class's own). The previous attempt injected a hold into a locally built dist and did not reproduce; replay the run's own inputs instead.
- JEG-1628 replay proof found one more week premise left in the gate: `TestEngineKeepsOrderEverySetting.test_native_rank_is_the_publishers` compared FantasyCalc's page ranks with its served week, but on a Tuesday when FantasyCalc alone has moved the default view is the previous week and the page ranks it on its saved previous week (JEG-1606). On chain run 42779961289's inputs it failed; it now reads the publisher order for the week the page read the chart in.
- JEG-1628 (Jeremy, 2026-11-12): synthetic replays moved out of `data-gate` to test-core only; the list and the rule are in `docs/week-held-runbook.md` and `tests/test_chain_data_gate.py` (`REPLAYS`).
- JEG-1644 (2026-11-15): a mutation ("drift") test is a premise on the data too. `test_partners_rank_parity` halved the give side and expected the seeded league to reorder; comparison rebuild 757a16aa6 left all 12 settings in the same order, so shard 3 went red with `metric drift not caught: []`. Fix pattern: apply the same mutation to the test's own oracle, search for a case where it must change the observed output (seeded rotations x settings), assert the guard catches it there, and fail on the premise if none exists. To prove a data cause, serve the old `data/fixtures/current/comparison-sources-data.json` as `assets/comparison-sources-data.json` via `serve(DIST, overrides)` on one build.
- Local render tests on the Mac: system `python3` is 3.9 (`make sync` fails on `+00` timestamps); put `/opt/homebrew/bin/python3.12` first on PATH as `python3` and set `CHROMIUM_PATH` to the cached `chromium_headless_shell-*` binary, or `make sync` fails at its render step.
- Detection: the trade-chart probe runs every 3 hours (`35 */3 * * 1-4`), so CBS waited 2 h 28 min (JEG-1627).
- Publish conflict: a finished Week 10 build was discarded because the Fidelity pulse bot committed `dist/modules/fidelity-pulse.json` during the run (cost 42 min, JEG-1522).
- Read a Pages run by its `deploy` job, not its conclusion: under decision A an automated data commit deploys with red test-core shards, so `gh run list` shows "failure" for runs that published.
- Decision B pg_cron jobs (`rebuild-chain-weekly-*`, jobids 51/52) are applied and fired on 11-11. `net._http_response` keeps rows only hours, so dispatch HTTP status is gone by the next day; use GitHub run lists as the record.
- Floor with today's runtimes: probe interval + chain (about 40 min) + Pages (about 35 min). Even with a 20-minute probe that is about 1.5 hours from publish to live.
- Tuesday pre-flight: `python3 pipelines/rollover_preflight.py` (runbooks/weekly-refresh.md step 0).
- Local render tests on this Mac need the repo venv (Python 3.12; the system 3.9 cannot parse Supabase offset timestamps) and `CHROMIUM_PATH` set to the cached chromium_headless_shell-1208 (risk register GAP-PLAYWRIGHT-BROWSER-MISMATCH).

## K and DEF slots: roster spots, not values (2026-11-13, JEG-1632)

- The engine's roster shape carries `K` and `DST` (curve-widget.js, 0-3, default 1 and 1). Only roster-space rules read them: `v2/waivers.js` `rosterSizeOf` (open spots = QB..SUPERFLEX + BENCH + K + DST less players held) and `isRequiredSpecial` (a required kicker or defense is not a drop), and v2 league problems. The value pipeline never sees them: `curve-widget.js pipelineSetting()` passes QB/RB/WR/TE slots and `bench_per_team = BENCH`, and `value-model.js` / `value_reference.py` give all teams x Bench seats to skill players (default-roster-001). `roster_convention.py/.js bench_seats` does give DEF D'Hondt seats, but no live value path calls it.
- The JEG-1539 swap dropped the K/DEF steppers; JEG-1632 restored them on settings.html. Link format: `settings.kdef: [k, def]` in the JSON body, written only when not [1, 1] (absent = 1 and 1), so old links and 1/1 leagues keep their exact token. `DDF.link.kdefSlots(settings)` -> `{K, DST}` is the one mapping; every adapter (ddf-league.js toEngine, ddf-engine.js chat league, connect-entry.js, legacy-routes.js, team.html) uses it. Sleeper imports `K` and `DEF` roster positions.
- A whole league's settings (a link) with no kdef means 1 K and 1 DEF, so a link league resets K/DST; a partial engine apply without K/DST leaves them alone.

## Kickers and defenses in waiver pickups (2026-12-26, JEG-1867)

- They are never an add: only players with a DDF Value are judged. They could be the drop: one past the league's K / DST slots
  is worth 0, so it wins every tie in `v2/waivers.js dropRanking`. Hiding those pickups after the ranking hides all of them on
  a full roster, so the drop itself has to pass over kickers and defenses.
- `DDF.find.teamPickups` (`app/next/find-engine.js`) does that for find.html and waivers.html by marking them `offSpot`, the
  same mark as IR, unless the page's box is checked. `DDF.find.pickups` itself has no such rule, so
  Team's best move (`ddf-opportunity.js`) still counts a spare kicker or defense as the drop. It shows a gain and no name.
- "Past the league's slots" counts active players only (`isRequiredSpecial`): a second kicker on IR cannot fill the slot, so
  the active one is still needed.
- Where they are held: a saved league or a link has them among `team.players`; a pasted league keeps them in
  `team.unmatched`, and `team.kdef` (`ddf-league.js`) lists the ones that hold a spot, read only when the box is checked.
- Dropping one (JEG-2237): the move's `drop` is his `x:POS:name` or line key, and `ddf-league.js dropSpecial` takes out the
  player entry or the line (`team.kdef` and `team.unmatched` both, so the open spots stay right). He leaves only when the add
  joins. Moves are a layer in `ddf:moves` (sessionStorage); the saved or pasted league itself is never written.
- Build a Trade lists no kicker or defense in My league, except the one a pickup link names (`KD` in `build-trade.js`), with no
  value and never as the suggested drop.
- A team's player count (JEG-2238) is `DDF.rosterCount(team)` (`site.js`) on a kept league, and `team.rostered` on
  `DDF.league` teams (after roster moves). Both include every kicker and defense line, on IR too; never `players.length`.
  Connect uses `league-paste.js teamCount`, the same rule, because that file also runs without `site.js`; a test compares them.
- Build a Trade keeps its own roster and available list (`ddf:waivers`) after "Confirm roster move". Waivers' moves
  (`ddf:moves`) and Build's don't know of each other; Build only says so when a link's drop is not on its roster.
- The trade search's waiver comparison reads `teamPickups().all`, the pickups as before this rule, so the box changes no trade.

## Open roster spots: who holds one, and who gave the roster size (2026-12-24, JEG-1759 / JEG-2167 / JEG-2141)
- `DDF.find.openSpots` (`app/next/find-engine.js`) = roster size less the lines my team holds. `team.notHeld`
  (`ddf-league.js`) takes out IR and taxi players and kicker lines read twice. Nothing else on a page reads `slot`: values,
  starters, totals and tiers count IR and taxi players like any other.
- `notHeld` is worked out last, in `ddf-league.js build()`: the players still on the team that are in `team.offSpot`, plus the
  unmatched lines that hold no spot. A roster move changes the players only, so the lines are counted as read. A move that
  drops an IR or taxi player also takes them off `offSpot`: added back later, they hold a spot (JEG-1773).
- `DDF.league.current().sizeKnown` says whether the league (an import's lineup, or a paste that showed the whole lineup) or
  the reader (a changed spot count) gave the size. It is false for the standard 16 spots nobody changed, even after the
  reader confirms them with "Looks right" (a 15-spot reader clicks through too), and for a link, even one with its own
  settings (its teams carry no K or DEF). Then an open spot shows only when my roster is smaller than the one at least a quarter of the teams stay
  at or under. Counts alone cannot tell a full 15 beside rivals with an IR player from a 15 in a 16-spot league, so the
  card names a drop (kept on purpose, 2026-12-25).
- What that costs when `sizeKnown` is false: some real open spots are hidden. In the review's simulation of PR #2807, 3 to
  30% of them with 5% of teams a player short and no IR players (27 to 70% with IR players in a 15-spot league), and 48 to
  82% in 15-spot leagues with 20% of teams short. A full roster read as open falls from up to 48% to at most 7%.
- The saved copy keeps the spot counts the import or paste gave as `rosterRead` (`setup-entry.js bridge`), so a returning
  reader gets the same `sizeKnown`. A league saved before that has none and is judged on its settings: at the standard 16
  spots it takes the strict rule until it is entered again. It also holds no IR or taxi marks until then.
- Who is on IR or taxi (`slot` on a stored player) comes from the Sleeper import (`reserve`, `taxi`), the ESPN import
  (lineup slot 21) and, since JEG-2198, a pasted page whose rows print labels: `league-paste.js markReserve`, run after the
  match. The shared `roster-paste.js extractPlayers` still gives every player `slot: ""`; it is not the place to change this,
  the old shell and the one-team reader use it too. "IR" is also an injury status, so a team is marked only when every player
  read on it has a label on its own line or on the line right above, and IR or NA right under a player's own line is that
  player's status, never the next row's label. A paste without labels marks nobody.
- A player on IR or taxi is never the drop of a pickup, because dropping one frees no spot (JEG-2196): `team.offSpot` ->
  `entriesOf` -> `pickups` -> `waivers.js dropRanking`, and the suggested drop in Build a Trade. With no spot free and nobody
  else to drop, the pickup is left out of the results.
- Nor is one a trade's throw-in (JEG-2200): `DDF.find.offSpotKeys(teams)` -> `searchPartner` opts -> `finder.js findTrades`
  `opts.offSpot`. The team that receives more players adds its cheapest active bench player instead, and an IR player worth
  0.0 everywhere is no package's extra player. One with a value is still offered as a player to trade, although sending them
  frees no spot. Callers that pass no `offSpot` (connector, league view) get the same results as before.
- The saved copy keeps the lines that matched no player as `unlisted` (JEG-2197); each holds a spot. A league saved before
  that uses the paste's `provenance.unresolved`, or none. On Edit teams, a player added by hand takes over the line that has
  their full name. Adding anyone else, or editing a league that only has the count, leaves it alone: "added the missing
  player, dropped another" and "dropped one, added another" leave the same roster size, so the page may hide a real open spot
  but never shows one on a full roster. A new paste clears it.

## Build a Trade must read the league and the waiver list the workspace pages read (2026-11-13, JEG-1633)

- Symptom (Jeremy, live, phone): "Evaluate pickup" on a Waivers Best add card opened Build a Trade in Add from waivers + My league showing "No rosters entered yet" and the "Add your roster" lock card.
- Cause 1: confirming League settings (site.js `confirmSettings`) on a pasted or saved league stores `ddf:league` = {settings} with no teams and `ddf:link` = {source:'manual'}, so `DDF.link.current()` returns a teamless state. ddf-league.js `build()` skips a link with no teams (or a manual one with no players); `build-trade.js readLeague` took it as the league. It now applies the same rule and only falls back to the teamless link when no other league exists.
- Cause 2: Build a Trade's available players came only from its own `ddf:waivers` store, a chat link's list or the old v2 `ddf.v2.waiverCandidates`. It now falls back to the list Waivers and Recommendations judge pickups on (`ddf:available` names, else `DDF.league.current().waivers`), and a saved list that lacks the link's `?add=` is skipped.
- Rule: any page that reads the league or the available players reads them through ddf-league.js (or mirrors its rules exactly). Guard: `tests/test_build_waiver_handoff.py` (clicks Evaluate pickup from both pages, with and without confirmed settings, 1440 and 375).

## Natural fit and the Why percent read one number (2026-11-14, JEG-1639)

The Natural fit test and the Why text's "Theirs -3.2%, clearly worse" used to be two measures: tradeFit allowed their
loss up to the noise floor in points (often wider than 3% of a roster), while the Why text bands the percent of roster
worth. The percent (`rosterChangePct`, its bands and MIN_BASE) now lives in `app/v2/finder.js`, because the connector and
pages without `ddf-opportunity.js` (Partners, Values) evaluate finder.js alone; `rosterImprovementPct` is a wrapper that
adds the wording. Do not re-derive the percent elsewhere: call one of the two. Natural counts moved by under 4% on the
seeded and two real league rosters (PR for JEG-1639).


## A missing chart price is 0 in the fit check too (2026-12-29, JEG-2143)

- One function decides it: `listedRows(rows, keys)` in `app/next/ddf-league.js` turns `row.estimated[k]` into 0 on the charts
  named. `chartRows` (Team, Trading Partners, the ANALYST columns) names the three analyst charts and FantasyCalc and adds the
  average; `fitRows` (trade suggestions, pickups, Team's best move, Build a Trade's checks and Why, Buy / Sell's natural-fit
  tag) names only the analyst charts that are current. A late, held or failed chart is never in `fitRows`' list, so it never counts 0.
- Pages must pass engine rows through one of the two before `tradeFit` or `withChartAverage`. Still on the raw rows: the
  connector (`supabase/functions/mcp/fit.ts`). get-values does not send it the estimate marks, so both functions must change.
- `row.estimated` marks a player on a chart when any slot allocation estimated him there (JEG-2306). The engine blends several
  allocations in a flex league, and `vpBlendRuns` (`value-model.js`) used to keep only the heaviest one's marks, so a player
  estimated only in a lighter one had a value above 0 on a chart that does not list him, and no mark. The row's marks now equal
  `getInspection().players[chart][key].estimated`. Both Python references carry the same rule: `value_check.py` compares the
  marks pair by pair and holds a source when they differ, so change all three together.
- Build a Trade's `otherRow` needs no rule: it only gets players with no engine row, who never carry an estimate.
- To stage a league's roster, pass it to `DDF.engine.apply({..., roster})`. A bare `TradeValueCurveControls.setLeague` after
  `apply` leaves the page's league rows on the old settings.

## Natural fit 2: one test for the card, the Why panel and the connector (2026-11-19)

- The Why panel used to run its own stricter Natural test (need filled and surplus given on both sides) and passed 0 of
  44 offers the card called Natural on the USO 10-29 snapshot. `DDFWhy.explain` now reads tradeFit's label (plus
  find-engine's waiver demotion) and words `naturalMisses`; never add a second test there.
- The public-charts count lives in tradeFit (`fit.natural.charts`, `judgeSums` over `ctx.gateKeys`, default
  `CHART_KEYS`). Pass `gateKeys` equal to the charts the page counts (find-engine `ctx.gate`, opportunities `ctx.charts`,
  the connector its chart keys); on the USO snapshot it equals `rivalOkCount` on all 3,169 offers.
- `NATURAL_RULES` (finder.js) is the only list of Natural rules: `naturalFit` evaluates it into `natural.rules`,
  `naturalMisses` words the failed ones, `naturalChecks` renders them, and `FIT_TIPS.natural` is written from their text.
  Add or change a rule there, never in a page.
- Checklists (Build a Trade `checksHTML`, Buy / Sell `fitHTML`) render `naturalChecks(fit, names)`: one row per rule
  of `naturalFit`, so "checks pass" / the Natural tag is `natural.ok` exactly (`tests/test_v2_finder_fit.py` check 30; 0
  contradictions on the USO snapshot). Their projection-based value is a caution row (ok null), never a ✕.
- `teamFit` carries `starterBefore` / `starterAfter` / `startersIn` / `startersOut` and `lineupBefore` / `lineupAfter`
  (the lineupValue calls it already made), so cards and the Why read the fit's own lineups.
- The connector (`supabase/functions/mcp/fit.ts`) follows through `tradeFit` / `fitText`; it still differs from the page in
  that its partner valuation is the four-chart average (FantasyCalc included), it has no expected depth (so "a position
  they are short at" never fires there) and it applies no waiver demotion.


## One lineup renderer: DDFLineup (2026-11-22, Build a Trade lineup card)

- `app/next/ddf-lineup.js` (`window.DDFLineup`) draws one side's starting lineup before and after in three sizes:
  `line` (Find offer card), `changes` (Build a Trade card) and `full` (the Why panel's table). Its input is
  `DDFWhy.lineupTable(teamFitSide, shape, arrivingKeys, {natural, who})` (ddf-why.js), which only reshapes teamFit's own
  `lineupBefore` / `lineupAfter`; flags come from teamFit depth / `shortFilled` / empty slots and tradeFit's Natural tags.
  Do not compute lineups or flags in a page.
- "Starters" everywhere is lineupValue's best lineup under the league's slots, not a static starter list. K and DEF are
  never valued (never starters in lineupValue); the card lists them as rows marked "not valued" from `lineup*.unvalued`.
- The change chip is the unrounded difference shown to one decimal (same as the Find card and the Why), so it can differ by
  0.1 from the two rounded totals beside it.
- Build a Trade: a full league (every roster entered) always opens in My league; Any players appears only for a partial
  league. Tests of the Any players state seed a league with one roster left out.

## Fringe-player repricing is designed pricing (2026-11-16, JEG-1511 / JEG-1651)
- `OnePlayerPerturbationTest` moves the waiver-line player by +/-1 PPG and bars any other player at the position from moving more than 1.0 Adjusted point. Stars can still move noticeably: the 7-player band moves the waiver line w by 1/7 of the change, every starter's surplus `x - w` moves with it, the starter group total G moves by about avail x starters x dw, and the source budget barely moves, so the rate (budget / G) reprices the whole position. It is largest in thin pools (1QB QB, 8-team TE). Band edges are not the cause.
- Jeremy, 2026-11-16 (option A): this is designed pricing. No value change, the bar stays at 1.0, and the test carries no exemption list (`KNOWN_OVER_BAR_CASES` is gone). A future breach with this signature goes through `docs/exemption-decision-policy.md` (JEG-1518); do not add cases back to the test or widen the bar.
- On current data the worst case is 0.648 (half_ppr/8 razzball TE, +1.0), across 286 held-slot cases. Full diagnosis and the probe are on JEG-1511.
- `_cases` skips a waiver-line seat whose player has no projection record for that source and prints it. ESPN lists players it projects at zero with no `espn_ppg` record (`natives()` carries them at 0.0), so there is nothing to perturb (standard/14 ESPN RB, Adam Randall, was the one that crashed the tests).

## Connector trade search: 3 of 4 charts, viable-first dedupe (2026-11-21, connector walkthrough)
- Bug: find_trades_league gave 0 viable of 179 in a real 12-team league. `find-trades.ts` called the site finder
  without `minCharts`, so it used `SEARCH_MIN_CHARTS = 1` (JEG-1403) while the tool promises 3 of 4; the 50 kept per
  opponent (sorted by DDF edge) filled with lopsided trades that `perceived_fairness` then failed. And
  `viability.ts deduplicateOffers` kept the highest-edge offer per received set, viable or not.
- Fix (no value math): `minChartsFor` passes the finder's `MIN_CHARTS` (3 of 4; all of them when fewer are priced), and
  dedupe prefers viable, then fewest failed checks, then edge. Live, same league: 0 -> 23 viable (34 with the
  league's WR 3 shape). One-team results can still be 0 viable when their lineup never improves (Team 12): real.
- Open (review, 2026-11-21): a chart on hold is still in get-values' `sources_included` and has `chart_indexed`
  values (`get-values/pipeline.ts` hiddenKeys), so the connector's gate and viability still read a held chart.
  Needs get-values to publish the hidden keys; separate ticket.
- Tests: `tests/node/mcp_finder_gate_check.mjs` (run by `tests.test_mcp_remote`).

## Pasted kickers and defenses are never another player (2026-11-19)
- Bug (Jeremy): "Jason Sanders" (K) was read as Ja'Tavion Sanders (TE). Cause: `app/v2/roster-paste.js` fell back to
  an initial form for any two-word name ("jason sanders" -> "j sanders") and took the only player with that form.
  The engine rows carry no K or DEF, so every kicker name falls through to the fallbacks. Same class: Jake Bates ->
  John Bates (TE), and a slot label read as a first name ("TE Tucker Kraft" -> Tre Tucker, "TE Hunter Henry" ->
  Travis Hunter).
- Rules now (paste, `roster-paste.js`; connect.html reads through it via `app/next/league-paste.js`):
  an initial form only reaches a player whose first name starts with what was typed (`firstNameFits`); a K or DEF
  hint only reaches K or DEF rows (`matchCandidate`); a nickname or initial never crosses a position the line names
  (`disambiguate` with the line's `posSet`), while an exact full name keeps its own position (slot labels are not
  always the player's position); a line that is only a team ("Miami", "49ers", "Miami Dolphins") is that team's
  defense; with `window.TradeValueKDef` loaded (`v2/kdef-names.js`, also on connect.html), an untagged kicker name
  is a kicker; ambiguous and off-position lines carry `candidates` ({name, pos, team}), shown on connect.html.
- Chat connector (`supabase/functions/mcp/names.ts`): `positionTag` reads K/DEF/skill tags and team-only defenses;
  K and DEF are left out of rosters as "not valued" (`resolveNames`), never a stop; a skill tag limits the pool; a
  multi-word fuzzy match must keep its surname (`surnameFits`: "Tyler Bass" is not Tyler Badie). The connector has
  no kicker list, so an untagged kicker name is "matches no player" (the model asks), not a kicker.
- Tests: `tests/test_kdef_paste_matching.js`, `tests/node/mcp_kdef_names_check.mjs` (run by `tests.test_mcp_remote`).
- Review follow-up (2026-11-20): "k" is a kicker tag only when it is not an initial. In chat it must not be the first
  word or next to a one-letter word ("K. Walker", "J. K. Dobbins", "K Allen" are names). In a paste it must have no dot
  and not sit next to an initial, so the slot label "K Jason Sanders" stays a tag. A city alone ("Washington",
  "Dallas") is a defense only when no player's name holds that word. Otherwise it is ambiguous, listing those players
  and the defense as an option. A paste also reads spaced initials ("J. K. Dobbins" as J.K. Dobbins).
- Sleeper prints a defense on three lines ("DEF", "NYJ", "Jets"), and the code alone looks like a team's name (JEG-2229).
  `rosterparse.js defenseRows` marks the two lines under a DEF or bench label when both name the same NFL team, only on a
  page that prints players the same way ("QB", "Josh Allen", "QB - BUF"); `league-paste.js blocks` skips them too, so a
  team really called "KC" is not cut at another team's Chiefs. Test paste readers with a player table: without one,
  `rosterparse.js` finds no team on such a page, and `league-paste.js` never gets a second reading to choose.
- A team can be called what a slot is ("SF", "K", "Bench", "Special K") or have a player's name, so a line alone does not say
  which it is (JEG-2251, JEG-2252). A mark makes it the team: a record beside or under it, an "@handle" under it, a "#"
  heading, or a "Pos Player" table under it (`rosterparse.js headerMark`; over a table, or as the whole heading, only "SF"
  and "OP" count, because "K" or "Bench" can title a section). "SF" beside a player, where the page prints its labels, is a slot.
- The player table lacks some priced players, and the chat connector passes no table. `league-paste.js pricedLines` sends their
  lines along, and `markPlayers` takes one for a player only when the page prints it as a player's row. Do not add those names
  to the known players: a team that has one of them would be lost. A list of bare names stays as it was (JEG-2230).
- `league-paste.js read` keeps the reading with the most teams, so one line `rosterparse.js` wrongly takes for a team beats a
  right reading. A page's own lines are ruled out by what is beside them, not by a list of names (JEG-2260): a nickname, city
  or code over its "Kc - DEF" cell, any case (`defenseRows`); any line over a "Tb - RB" cell, also a player in no list
  (`markPlayers`); "Empty", "Pos Kickers", ESPN's "Free Agency" under a player, "SF Josh Allen BUF" (`rowText`). Where the teams
  are marked, a name with no mark is a roster line unless it splits a roster half again as long as the others (`byBlocks`).
- A deep roster is that long on its own (JEG-2262). Rosters open the same way, mostly with a QB, so a line with another
  position after it is inside a roster however deep that is (`insideRoster`). It is used where players have no cells.
  A stray "2 trades" is told from a team called "2 Legit" the same way, but only where three in four rosters open alike.
- `rosterparse.js clean` may cut from a name only what `league-paste.js nameKey` cuts, "1. " or "1) ". It cut every leading
  number, so "1st and Ten" or "12 Monkeys" was looked up as "st and Ten", never found, and its players joined the team above
  (JEG-2261). A fix that lets the second reader find more teams also lets its wrong names win: that lost name had kept pages
  with a stray "98% rostered" right by luck. Put stray lines in the made-up leagues when you change what counts as a name.
- A page can print a number before every player ("1 Josh Allen", "#17 Josh Allen", "24.5 Josh Allen"). A player looked up by his
  whole line is then not found, so `pricedLines`, `markPlayers` and the defense checks look without it (`unnumbered`). Test such
  pages without kickers: one known kicker shows the chat reader, which has no player table, how the page prints a player.
- Sending the connector more names switches `rosterparse.js` on for pages it could not read before, so check any change here
  through `supabase/functions/mcp/league.ts readLeague` too. It loads these files from the live site: they ship at publish.
- Test a change here with players and kickers in no list. The site prices about 770 and knows about 490 more; a page has others,
  and each one read as a team is a wrong league. Fixtures and made-up leagues with only known names miss this.

## Connector league entry (2026-11-21, connector walkthrough)
- Jeremy, 2026-11-21: "Do all recommendations" on the walkthrough page (decisions 2-5 took the recommended option).
- Scoring and superflex are required (`tools.ts settings()`): a missing one is a tool error naming it; never PPR or
  no-superflex by default. A superflex slot in `slots` or a saved state answers superflex (a saved league with no
  SUPERFLEX slot has none). A missing team count is priced as 12 with a note; 4 to 20 teams are priced at the nearest
  of 8, 10, 12, 14 (`league.ts nearestTeams`, a tie goes up) with a note.
- `slots` takes `{QB:1, ..., K:1, DEF:1, BN:5}`, the league's slot text ("QB, RB, RB, ..., W/R/T, K, DEF, BN") or the
  old 6-number array; K/DEF/IR are read and dropped. Slots price through get-values' `league.roster` (JEG-1031) and
  set the finders' lineup shape when `roster_shape` is not given.
- `league_paste` runs the site's own paste reader in a sandbox (`league.ts evalPasteReader`; index.ts loads
  `v2/kdef-names.js`, `v2/roster-paste.js`, `next/rosterparse.js`, `next/league-paste.js` from the site). League
  rosters travel in the state as `work.teams` + `work.my_team` (codec `app/v2/ddf-state.js`; link params `lt=`, `mt=`),
  by key only in replies; `prepare()` turns them back into `league_teams`/`mine`/`theirs` (`#key` entries), so a later
  call needs only the state. The codec is loaded from the published site, so league rosters persist only after the
  site publishes this codec.
- Names: lists split on new lines and semicolons too; a leading "K " before a full name is a kicker; with the site's
  kicker list loaded an untagged kicker name is "kicker, not valued"; a "Closest" guess keeps a surname within two
  edits (no Chris Boswell -> Chris Bell).
- The claude.ai connector caches the tool list it saw when it was connected. The walkthrough's `site_next_steps`,
  `settings`, `slots`, `league_teams`, `my_team` came from the 2026-11-05 handoff build (v24, `09-mcp-server` in the
  handoff folder), not from this repo; after a deploy, reconnect the connector to refresh its list.
- The finders' lineup shape is this call's slots, else the saved league's roster. The trade reply budget leaves out
  the saved state as it leaves out the site link (both grow with every team); otherwise a 12-team saved league hit
  the size error.
- Tests: `tests/node/mcp_entry_check.mjs` (run by `tests.test_mcp_remote`).

## Connector answers (2026-11-21, connector walkthrough)
- Jeremy, 2026-11-21: "Do all recommendations" (part B, clear short answers); decision 4A "Viable trades only, with a
  closest fallback when none". Every reply opens with one plain line, also `structuredContent.summary` (its first key):
  `finish({summary})` in `state.ts`; `week.ts withWeek` keeps the week line after `Settings:`, never above the answer.
- Finders default `viable_only` to true; with none viable the closest 1-2 (fewest failed checks) come back as `closest`
  with `why` (plain words + the check's detail), and the budget trims those rows. Check names stay in `failed`; the text
  uses `CHECK_WORDS`. Name notices fold through `nameLines` (one line per kind; K/DEF counted, named when 3 or fewer).
- compare_trade takes give/get (side_a/side_b still work); the lineup line uses `viability.ts pickStarters` with the
  league's saved slots (`shapeOf`; the finders still use `s.roster` only, so a state's WR 3 is not their shape).
- Reasons for a drop to 0 or a 2.5+ move come only from the trade charts and projections (get-values has no injury
  field). Known: with #1503's gate a 12-team state reply passes the size budget only if the state is not counted.
- One trade count everywhere: find_trades' summary, "Found N trades" line and `total` are the distinct trades after
  dedupe (`ranked.length`), as in find_trades_league; the finder's raw total counts duplicate packages.
- A bare surname follows the surname rule too ("Boswell" is offered no Josh Allen or Chris Bell). A known kicker's
  surname alone is a kicker unless a priced player's name holds that word ("Bell" stays Chris Bell).
- `tests/node/edge_drift_check.mjs` drives its required-list case with get_player_value: compare_trade has no
  `required` since it took give/get. A guard fails loudly if get_player_value loses its own.
- Tests: `tests/node/mcp_answer_format_check.mjs` (run by `tests.test_mcp_remote`).

## Edge drift check: input field comparison (JEG-1049 / JEG-1256, 2026-11-21)
- `tools/edge_drift_check.mjs` now compares top-level `inputSchema.properties` keys and the `required` list for each
  tool present on both sides. A deployed server that advertises a tool but drops or adds fields (e.g. a claude.ai
  connector walkthrough on 2026-11-21 showed `site_next_steps` and fields `settings, slots, league_teams, my_team`
  that the deployed build did not have) now exits 1 (drift) instead of 0.
- The checker also calls `initialize` to read `serverInfo.version` and `serverInfo.build` and prints both. If git
  history is available it checks whether the deployed build SHA is an ancestor of the last commit that touched
  `supabase/functions/mcp/`; a shallow clone or unknown SHA prints "build not compared" and never causes exit 2.
- **claude.ai connector caches its tool list.** After a deploy, reconnect the connector in the claude.ai interface
  to force it to re-fetch the latest tool definitions; stale caches will show the old fields until reconnected.

## A data file that hangs: who waits for what (2026-12-25, JEG-2201 / JEG-2205)

- `FETCH_SHARE_SHIM` (`pipelines/build_v2_page.py`) holds the only connection for every `.json` file on an engine page, on the
  private and the public site. Readers get clones, so a reader can neither see nor stop a request. That is why the hang is
  caught there: no bytes for 15 s (then 30 s, then 60 s) for this file or any other ends each request in turn, three in all. A slow file
  that keeps arriving gets 3 minutes. `fetch()` answers only when the whole file is in.
- The engine reads the history index and weeks and the lineup files before its first build (`curve-widget.js init`), with no
  limit or retry of its own. Only the shim protects those.
- An error with `stalled: true` means the retries are used up: do not retry it (`product-data.js fetchAsset`).
- `ddf-engine.js` rejects `ready` after a minute, but not while `DDFFilesLoading()` is above 0 nor for 15 s after. An engine that
  comes later still starts. `DDF.engine.arrived`, `DDF.league.arrived` and `DDFValues.arrived` resolve then and never reject: use
  them for "start the page", and `ready.catch` for "say it did not load". Values and Learn > Numbers do. The other pages use
  `ready` only, so they need a reload after an error.
- Measured with Chrome slowed to 6 times less CPU and 400 ms latency: 16 KB/s without compression loads in about 4 minutes with
  no file asked for twice.

## Players no source prices: who sees them (2026-12-25, JEG-1505)
- `DDF.engine.players()`, `player()` and `getAllRows()` hold priced players only. Ranks, value lists, league totals, trade
  offers and waiver adds read those, so a player no source prices must never be added to them.
- `DDF.engine.unpriced()` (both builds) is the separate list for search boxes and pick lists: DDF Value 0, no source number,
  `why` = the reason (empty on the public build, which shows only the status). Put it after the priced hits; a priced
  player wins a shared name.
- On a roster such a player holds a spot and shows as "Not priced". `ddf-league.js` resolves the entry by key first.
- `ddf-league.js` keeps `key: null` for such a player, so nothing that values a team counts them, and puts the real key in
  `heldKey` (JEG-2218). Build a Trade's Add from waivers reads it to offer the player as a drop, never one on IR or taxi.
- League paste and the Sleeper/ESPN import read the list since JEG-2216, as `opts.others`, and only for lines that reached no
  priced player. `extractPlayers` (`app/v2/roster-paste.js`) reads the text as before; `secondLook` then reads what is left.
  - A pasted row joins the team when it is the player's whole name with only roster cells around it and says QB, RB, WR or TE
    itself: on the line, or on the "ATL RB" line under it.
  - The line under a name counts only when the page prints its players that way (`nameOverPosition`: two or more priced players
    have their own position and team under them, and three times as many as have it over them). Where "RB - ATL" is over the
    name, the line under a team's name is its first player's, and a team named like an unpriced player would be lost.
  - A pasted line that is only a name is never a player and never listed: it can be a team or its manager. It reads as it does
    without the list. A first version read bare names too, and a team named like an unpriced player lost its whole roster
    (review of #2837). Players in a bare-name list are JEG-2230.
  - A row with a position that names nobody is listed with the page's own "Not found". It never changes the lineup or bench
    that `inferSettings` reads. On an import every line is one player, so every line left over is listed.
  - The finds wait in `extra` until `league-paste.js` has chosen the teams (`addExtra`), so they never decide how a paste is cut.
  - `rosterparse.js` can take his row on a Sleeper page for a team's name. `teamNames` drops that name only when it is an
    unpriced player's and every line with it has "RB - ATL" under it.
  - Without `opts.others` (the draft tool, the chat connector) both readers answer exactly as before.
  - Not covered: an unpriced player whose full name shortens to a priced one's initial form is still read as the priced
    player in a paste ("Tyler Johnson" as Ty Johnson). Imports, which carry the position, get it right.

## Shared machine: stop only your own test processes (JEG-1882, 2026-12-06)
- Several lanes run render tests on the same Mac at once. `pkill -f "unittest tests.test_"` (or any kill by pattern)
  also kills other lanes' runs: on 2026-12-06 it ended a step of PR #1804's gate (Terminated: 15). Record the PIDs
  you start (`$!`, or stop the background task you launched) and stop only those.
- Under heavy load (load average 60 to 120 that morning) render tests fail on timing, not on the product: the sync's
  values-explainer build hits its 120 s limit, and pages read after a fixed 1.2 s wait come back unrendered. Check
  `uptime` before calling a red render test a regression, and rerun when the load drops.

## Full value logic page: a new engine key must be added to the builder (JEG-2110, 2026-12-27)
- `build_values_explainer.py` copies a fixed list of pipeline keys (`trim_pipeline`). A key left out reads as undefined on
  the page, which then picks the wrong text without an error: `ddfSplit` was missing from 2026-11-11, so the page
  described the retired all-source split until 2026-12-27. `tests/test_jeg1393_values_explainer_logic.py` now fails when
  the template reads a `VP.` key the builder drops.
- To review the page: rebuild it on a synced tree with `--skip-sync --out <file> --data-out <file>`, and compare each
  player's shown average with `players[*].ddf` in the data file.
