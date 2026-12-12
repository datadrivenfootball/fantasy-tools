## 2026-12-10 - JEG-1913: PR gate stops blocking on failures that also fail on main

When every blocking-step failure (a) is covered by an open `docs/baseline-reds/registry.json`
entry for the `local` context AND (b) also fails on the current `origin/main` head,
the step is now marked INHERITED rather than FAIL and the gate still passes.

**Files changed:**
- `pipelines/baseline_reds.py` — new `pr_gate_inherited()` function; `--check-inherited` CLI mode
- `ci/local/pr-gate.sh` — `check_step_inherited()` and `verify_on_main()` helpers; inherited[] array; updated result-file format (`passed; N inherited from main …`)
- `AGENTS.md` — updated "attribution never waives" line to describe the inherited exception
- `docs/local-runner.md` — documented inherited-failure behaviour and cache file
- `docs/decisions.md` — JEG-1913 decision entry (Jeremy, 2026-12-10)
- `tests/test_gate_inherited.py` — 9 unit tests for `pr_gate_inherited()`
- `tests/registry/gate_inherited.txt` — registers the test on shard 2

### Verified (check named)

- **9 unit tests in `tests.test_gate_inherited`:** all pass.
  - all_known when registry covers failure
  - not all_known when no registry entry (no-registry case blocks)
  - not all_known when wrong context (CI entry doesn't count for local)
  - not all_known when signature mismatch
  - all_known when signature matches
  - not all_known when entry is expired
  - no failures → empty result
  - partial coverage (one of two failures registered) → not all_known
  - real registry loads cleanly
- **`tests/registry/run.py --shard 2`:** all tests pass with the new registry entry.

### Claimed, not confirmed

- Real gate run on a main-red PR: requires the Mac runner during a main-red period.
  `merge-pr.sh` accepts `passed; N inherited …` format (glob `passed*` unchanged).

## 2026-12-11 - rework after review (JEG-1913)

- Rebased on main without the unrelated JEG-1783 commit (`1cbc12978`).
- `--check-inherited` used `entries` before the registry was loaded (NameError), so no step
  could ever be marked INHERITED. It now loads `--registry` itself. New CLI tests run the
  exact command the gate runs.
- The registry and checker now come from the `origin/main` checkout, not the gate's cwd
  or the PR. The old `SCRIPT_DIR/../pipelines` path did not exist in the installed runner.
- The main comparison applies the PR's data snapshot and runs `make sync` before the failing
  tests, the same way the PR's steps ran. Before, it ran main's tests on live data with no build,
  which could call a failure "inherited" for the wrong reason. The cache key now includes the snapshot tree.
- Not done: checking that the registry ticket is still open in Linear. That needs a Linear call
  from the gate. Entry `expires` dates cover staleness for now.
- Checks: `python3 -m unittest tests.test_gate_inherited` (14 OK); `bash -n ci/local/pr-gate.sh`.
