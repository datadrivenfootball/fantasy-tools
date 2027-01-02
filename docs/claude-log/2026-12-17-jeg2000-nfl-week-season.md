## 2026-12-17 - JEG-2000 (part): calendar reports dates past the 2026 season as unsupported

Contract: `pipelines/nfl_week.py` stops clamping dates past the 2026 season to
Week 18 / 22 and raises `UnsupportedSeasonError` instead, so the 2027 season
cannot be filed as 2026 Week 18. The `validate_week_doc` season check (the other
half of JEG-2000) is deferred: open drafts #2663 and #2522 (JEG-1781) edit that
function. Cloud session, branch `claude/jeg-2000-nfl-week-season`.

### What changed
- `nfl_week.py`: `SEASON_LAST_DAY = 2027-02-15` (Monday after Super Bowl LXI,
  Sun 2027-02-14), `UnsupportedSeasonError(LookupError)`, `season_supported()`.
  `content_week`, `content_week_or_none`, `game_week`, `current_nfl_week` and
  `week_of_date` raise past `SEASON_LAST_DAY`. Preseason answers are unchanged.
- `tests/test_week_calendar.py`: `SeasonBoundTest` (2027-09-07 unsupported,
  Super Bowl week and last day, Week 1 and Week 18 boundaries, New York and DST
  flip instants, injected clock, CLI exits non-zero with the cause).
- `tests/test_source_freshness.py`: the JS/Python calendar parity sample now
  stops at `SEASON_LAST_DAY` (it ran to 2027-03-13). The rule changed (JEG-2000):
  Python has no week past the season to compare the page's clamped week with.
- `tests/test_razzball_supabase.py`: 2029 vintages used to be saved as 2026
  Week 18. The test now asserts the saver raises for them. The season mapping
  is asserted on `season_for_vintage` directly, and 2027-02-01 still saves as
  season 2026, Week 18.

### Verified (check named)
- 6 new `SeasonBoundTest` tests fail on origin/main's `nfl_week.py` and pass
  after; the boundary tests pass on both (`python3.12 -m unittest tests.test_week_calendar`).
- `tests.test_razzball_supabase tests.test_source_freshness tests.test_week_calendar`:
  73 tests OK.
- Equivalence script (scratch): old and new `content_week`, `content_week_or_none`,
  `game_week`, `current_nfl_week`, `week_of_date` agree on every day
  2024-01-01..2027-02-15 (1,142 days); every day 2027-02-16..2030-12-31 raises.
  The pinned data date is in the 2026 season, so no published value can change.
- AST scan of `pipelines/ ops/ scripts/ tools/ producers/`: four calendar calls sit
  inside broad `except`. Three log `::error` with the exception text
  (`pull_cbs_ros_projections` weekly pull, `save_cbsros_references` and
  `save_razzball_references` captures). `check_source_fidelity` falls back to
  `expected_week=None`. None turns the error into Week 18.
- 73 test modules that touch the calendar: 1,449 tests. Every failure except
  the three above also fails with main's `nfl_week.py` in this container.
- `run_suite.py test-core-shard-4`: 38/41. The three failing commands
  (`test_v2_examples`, `test_bench_budget_cut_render`, registry shard 4
  `test_jeg1569_charts_only_split`) give the identical failing set with
  main's `nfl_week.py` (environment reds, not this change).

### Claimed, not confirmed
- Super Bowl LXI date (2027-02-14) is from memory; confirm before review.
- `make validate` and the local PR gate were not run (cloud session).
- Not changed, follow-ups: the JS twin `product-data.js contentWeekForDay` and
  the SQL `public.nfl_content_week` still clamp to 18 (display and DB, a migration
  needs Jeremy's yes); dates before the 2026 season still return week 1 / None.
- After 2027-02-15 every caller that reads today's week stops with this error
  until a 2027 calendar lands. That is the requested visible hold; the offseason
  window end is a reviewer decision point.
