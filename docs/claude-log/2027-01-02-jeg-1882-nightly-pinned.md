# The nightly full suite reads the pinned data copy (JEG-1882)

January 2, 2027, DDF Site Lead. Branch `claude/jeg-1882-nightly-pinned`.

**Why.** PR checks and main's test shards moved to the pinned copy on December 25 (PR 2781). The
nightly's `full-suite` job did not. Every chart except FantasyCalc is final for the season, so its
tests failed together on live data and hid anything new (run 53310616905, all six shards red).

**What changed**

- `.github/workflows/full-suite.yml`: the `full-suite` job applies the pinned copy and runs
  `make reference` before `make sync`. Two test files also needed the file `make reference` writes.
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

- How many nightly failures the pinned copy clears. The run on this branch is recorded on the ticket.
