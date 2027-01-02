# The nightly full suite reads the pinned data copy (JEG-1882)

January 2, 2027, DDF Site Lead. Branch `claude/jeg-1882-nightly-pinned`.

**Why.** PR checks and main's test shards moved to the pinned copy on December 25 (PR 2781). The
nightly's `full-suite` job did not, so finished or held sources can change its results from day to day.

**Result: a small gain. The three new failures are fixed here; a new full run has not confirmed it.** Full run 53324596629 on this branch against last night's
53310616905 on main, same 405 commands: 47 failing commands became 41. Nine cleared (two of them
`test_check_weekly_freshness` and `test_v2_contract_render`) and three are new:
`test_espn_player_key_join`, `test_razzball_monitor_coverage` and `test_v2_offer_render` (causes below).
The other 38 fail on both, so most of the nightly's failures are not caused
by live data.

**Why the three failed**

- `test_espn_player_key_join`, `test_razzball_monitor_coverage`: the fixtures' ESPN and Razzball sections
  are built from each source's newest leg in `data/ddf-two-tier`. The pinned copy had the December 6
  fixtures but not the legs, so December 6 values were compared with January legs. The setup was wrong,
  not the tests.
- `test_v2_offer_render`: the test never set the page's date. In January the browser rightly calls the
  December 6 FantasyCalc chart an older week and shows that notice instead of "Only one series". `DDF_NOW`
  pins Python only; a page needs `window.TRADE_VALUE_TODAY`. On live data it passed only while
  FantasyCalc was current.

**What changed**

- `tests/use_data_snapshot.py` and `tests/data-snapshot/ddf-two-tier/`: the pinned copy now holds each
  projection source's newest legs (36 files, 4.6 MB), taken from the same commit as the rest (`ffd89835f`).
  `--apply` puts them in place and removes newer live legs; older legs stay. The other pinned files are
  unchanged. Every job that applies the pinned copy gets this, PR gates included.
- `tests/test_v2_offer_render.py`: sets the page's date to the data's week with the shared
  `pin_data_week_script`. No assertion changed.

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
- In a scratch export of this branch: the two leg tests pass on live data, fail on the old pinned copy,
  pass with only the legs swapped for `ffd89835f`'s, and pass with the new `--apply`.
- `tests.test_v2_offer_render` on a pinned build: fails with the nightly's exact message before the
  change, passes after (2 tests, including the one that breaks the page on purpose).
- `tests.test_use_data_snapshot`: 10 pass; the new leg test fails on the old script.
- On the pinned build: `value_check.py compare --rerun-engine --strict` agrees on 1,038,254 values, and
  `test_ddf_groups`, `test_spec_reference`, `test_reweight_reference_contract`,
  `test_reweight_inversion_budget`, `test_jeg242_blend_reference` and `test_build_source_fidelity` pass.
- `tests.test_gate_inherited`, `tests.test_run_suite`, `tests.test_preview_workflow_matches_pages`: pass.
- `tests.test_no_real_clock` fails here, as it does in both full runs above. Not touched.

**Claimed, not confirmed**

- That the nightly and the PR gate pass these on GitHub: no full gate or GitHub run since this change.
