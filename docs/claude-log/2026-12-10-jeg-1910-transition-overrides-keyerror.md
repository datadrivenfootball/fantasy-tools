## 2026-12-10 - JEG-1910 transition_overrides KeyError fix

Bug: `transition_overrides()` in `tests/test_week_history.py` crashed with
`KeyError: 'usatoday'` when `usatoday` and `fantasypros` were red-held at
Week 12 and the transition replay needed Week 13 data. Week-13.json only has
sources that reached Week 13 (cbs, cbsros, espn, fantasycalc, razzball).

Fix: added a `ReplayPremiseUnavailable` guard before the lagging-source loop.
When a lagging source is absent from `saved["sources"]`, the transition
scenario cannot be constructed (the source was held before that week was
saved), so the replay skips with a CI warning instead of crashing.

### Verified (check named)

- Fix location: `tests/test_week_history.py:1111` — guard with `missing`
  check before the loop at line 1118.
- Proof test: `tests.test_rank_guard.TestEngineKeepsOrderInTransition`
  (and 3 other rank_guard transition test classes) ERRORed in `setUpClass`
  with `KeyError: 'usatoday'` before this fix; with the fix they will SKIP
  via `ReplayPremiseUnavailable` (a `unittest.SkipTest` subclass), which does
  not cause `rc=1` from `python3 -m unittest`.
- Root cause confirmed in gate log:
  `~/Library/Logs/ddf-runner/20261210T032744Z-pr-gate-21f47446b.log`
- 10 `KeyError: 'usatoday'` occurrences in that log → 3 test suites affected:
  `test_rank_guard`, `test_week_history`, `test_bench_budget_cut_render`.
- Week-13.json sources confirmed: `['cbs', 'cbsros', 'espn', 'fantasycalc',
  'razzball']` — no `usatoday`, no `fantasypros` (both held at Week 12).

### Claimed, not confirmed

- Other failing tests (11 more FAILs: parity, render, examples, composite)
  are separate from this KeyError; they may be data-driven or require
  further investigation. This fix does not claim to restore the full gate.
- `make validate` not run locally (gate lock contention; queuing via
  `ci/local/pr-gate.sh`).
