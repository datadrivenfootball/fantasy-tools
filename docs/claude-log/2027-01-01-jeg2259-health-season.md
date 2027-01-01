## 2027-01-01 - JEG-2259: import health follows the season

Contract: the health check must not pick 2026's Week 17 as the newest week once 2027 rows are stored beside it.

**Cause.** `verify_import_health.py` read each chart over every season and took the newest date, or without dates the
highest week. CBS and FantasyCalc have no date, so 2026's last week beat 2027's Week 1. USA Today and FantasyPros have
dates and were right.

**Fix.** The four charts also read `season`, and `this_season_rows` keeps the rows of `nfl_week.SEASON`. It filters in
Python because a `season=eq.` request ordered by id would walk the whole table for a new season's few rows (JEG-2047).

**While 2027 has no rows** (quiet period), all rows count, as before and as in the import. Each chart reports `ok` with
its 2026 week. That matches the import but is not a correct freshness verdict: Week 17 counts as ahead of Week 1. In
August ESPN, CBS rest of season and Razzball fail with NO_VINTAGE, so the overall result is red. Once they
save in September, a chart that has not posted yet still reads `ok` with 2026 values. Not changed here.

### Verified (check named)
- `tests/test_jeg2259_health_season.py`: both seasons stored, quiet period, and around 2027-01-01T01:15Z. On main's check
  it fails for CBS and FantasyCalc only.
- Today's data (stored rows read 2027-01-01, rebuilt as counts per save and position, manifests from the published health
  file): main's check and this one give equal entries for all seven sources, and the published statuses and reasons.
- No stored row of the seven sources has a season other than 2026 (SQL count).
- With the calendar moved to 2027: CBS's import and hourly check pick Week 13, loading `data/history` raises HistoryError, the
  chain's folder pick is week-4 over week-1, and the three projections fail with NO_VINTAGE in August.

### Other reads that pick a newest week with no season (not fixed)
Paths are in `pipelines/` unless they start with `tools/`.

| read | September 2027 |
|---|---|
| `import_supabase_references.py:346` | **CBS: imports 2026 Week 13 through 2027 Week 12.** Main's health check would pass it as `ok`; it now fails or warns, depending on the week (weeks are compared as text, so "Week 2" sorts after "Week 13"). Promotion refuses both, so CBS stays on old data. Other charts: only until their first 2027 row |
| `check_source_vintage.py:112` | the same for the hourly check: CBS reads "Week 13" and never sees a new week |
| `rebuild_comparison_chain.py:187`, `bake_players.py:679` | folders sort by week. The committed 2026 `data/raw/sources/fantasycalc/week-4` beats weeks 1 to 3; promotion refuses it (vintage differs), so FantasyCalc is held |
| `build_source_fidelity.py:56`, `production_verify.py:112`, `build_player_trace.py:43` | same folders, sorted by name; an old week is checked or shown |
| `build_week_history.py:590` | `data/history/week-N.json` has no season in its name. Loading 2026's files with the 2027 calendar raises HistoryError, which stops the chain |
| `build_week_history.py:951`, `:996` | if they did load, the served week is the highest matching one, and 2027's Week 1 lands in 2026's frozen file as a superseded version |
| `derive_lineup_parameters.py:457` | `content_week` only moves up, so 2026's 16 stays and only Week 17 is left to count |
| `derive_lineup_parameters.py:804`, `check_source_divergence.py:235` and `:338`, `score_lineup_values.py:601`, `build_root_pages.py:187` | newest week taken from the same history files or index: 2026's weeks are used as current or as the baseline |
| `week_state.py:53`, `value_reference.py:1976` and `:2347` | the highest served week wins. One source still on 2026 Week 17 makes 17 the newest, and sources on 2027 Week 1 count as old |
| `tools/research/chart_agreement.py:684` and `:758` | research only: "latest saved week" is 2026's |

Ordered by a full date or time, so right once a 2027 row exists; until then they return the last 2026 save:
`import_supabase_references.py:365`, `check_source_vintage.py:91`, `fidelity_pulse.py:658`, `export_cbsros_snapshot.py:45`,
`check_espn_bake_csv.py:125`, `build_source_fidelity.py:151`, `projection_identity.py:142`, `check_projection_warehouse.py:169`,
`tools/draft_pull_health.mjs:119`, `:150` and `:158`.

**Season written as 2026 in code.** Moving `nfl_week.SEASON` does not move these. The chart savers would label 2027 rows
2026, and then neither the import nor this check can tell them apart: `save_fantasycalc_references.py:110`,
`save_espn_cbs_references.py:312` and `:436`, `save_usatoday_references.py:251`, `save_fantasypros_references.py:150`. Also
`fidelity_pulse.py:102`, `build_week_history.py:96`, `refresh_vorp_translation.py:59` (its freshness check then passes on
2026's weeks), `vorp_translation/unified.py:47`, `save_projection_warehouse.py:47`, `source_probe.py:89`,
`fidelity_sources/espn.py:97`, `export_weekly_store.py:160`, `bake_players.py:915`.

### Claimed, not confirmed
- The list comes from searching `pipelines/` and `tools/` and reading the hits. SQL views and edge functions were not searched.
- The effects in `build_week_history.py:951`, the promotion refusal, `derive_lineup_parameters`, `week_state`, `value_reference` and the research tools are read from the code, not run.
