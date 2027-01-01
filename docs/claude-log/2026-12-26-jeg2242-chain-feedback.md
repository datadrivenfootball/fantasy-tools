# JEG-2242: the "Chain run feedback" job works again

The job records how long each step of a data update took. It failed on every run because GitHub's
CLI refuses `--slurp` together with `--jq`. The pages are now saved first and flattened with `jq`.
The step also uses `shell: bash`, so a failed report can't be hidden by `tee`.

The job reads run timings only. It doesn't touch data, values or the site.

## Verified (check named)
- `python -m unittest tests.test_chain_run_feedback`: passes. The new tests run the workflow's own
  shell step with a stand-in `gh` that refuses the same flags. The first of them fails on the old
  workflow file.
- The same commands against the real run 51983214037 give the full report.

## Claimed, not confirmed
- The job on GitHub itself: it only runs after a data update on main.
