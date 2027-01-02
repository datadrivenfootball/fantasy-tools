# The nightly full suite reads the pinned data copy (JEG-1882)

January 2, 2027, DDF Site Lead. Branch `claude/jeg-1882-nightly-pinned`.

**Why.** PR checks and main's test shards moved to the pinned copy on December 25 (PR 2781). The
nightly's `full-suite` job did not, so finished or held sources can change its results from day to day.

**Result: a small gain, not ready to merge.** Full run 53324596629 on this branch against last night's
53310616905 on main, same 405 commands: 47 failing commands became 41. Nine cleared (two of them
`test_check_weekly_freshness` and `test_v2_contract_render`) and three are new:
`test_espn_player_key_join`, `test_razzball_monitor_coverage` and `test_v2_offer_render`. The first two
compare the pinned fixtures with `data/ddf-two-tier`, which the pinned copy doesn't include. The cause
of the third is not known. The other 38 fail on both, so most of the nightly's failures are not caused
by live data.

**What changed**

- `.github/workflows/full-suite.yml`: the `full-suite` job applies the pinned copy and runs
  `make reference` before `make sync`.
  `test-core-live` is unchanged and stays the one live-data run.
- `tests/test_preview_workflow_matches_pages.py`: a guard for that order, with a test that fails without it.
- `tests/test_check_weekly_freshness.py`: keeps `pipelines/` on the path while the tests run. Since
  December 27 (PR 2858) `week_state` imports `lib.final_week` when it is called, after the test had
  removed that folder. The script itself is unchanged and was never broken: main's copy imports `lib`
  when loaded from another folder. (This branch's first commit changed the script by mistake; the
  second puts it back.)

**Verified (check named)**

- `tests.test_preview_workflow_matches_pages`, `tests.test_ci_speedup_workflows`, `tests.test_run_suite`: 76 pass.
- `tests.test_check_weekly_freshness`: 18 pass; 13 error on main with `No module named 'lib'`.
- On live data the value check still agrees on 1,093,671 values (largest gap 5.7e-14). Its failure is
  that USA Today has nothing to compare.

**Claimed, not confirmed**

- That the two fixture tests fail only because `data/ddf-two-tier` stays live. Read from their messages, not tested.
