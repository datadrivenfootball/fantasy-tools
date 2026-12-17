## 2026-12-17 - JEG-1731 Learn parity mismatches

Contract: build and run `tests/test_learn_engine_parity.py` on origin/main, sort the 146 reported mismatches by cause,
and fix the test only if the cause was rounding-tie formatting. Result: it was not, so no test or code was changed;
a write-up is in `docs/research/learn-parity-mismatches.md`.

### Verified (check named)
- 146 mismatches reproduce on origin/main cc3ff7f on live data: `RENDER_TESTS_REQUIRED=1 python -m unittest
  tests.test_learn_engine_parity` after `python3.12 pipelines/sync_dashboard_artifacts.py` (5 failures; the raw `errors`
  list had 146 entries: 108 trace, 36 pie, 2 build-up).
- The same test passes (12 tests, OK) on the gate's pinned data: `tests/use_data_snapshot.py --apply --force` in a
  fresh worktree, `DDF_NOW=2026-12-06T17:59:03-06:00`, then the same build and test.
- Cause of the 144: a DOM probe of `#tr-pub` and `#pie-table` showed one row (`data-src="fantasycalc"`), and the
  engine reported `included: [espn, cbsros, razzball, fantasycalc]`; the page text says CBS Sports is "not yet published
  for Week 15 (serves Week 13)".
- The working tree has no changes outside the two new docs (`git status` empty before writing them).

### Claimed, not confirmed
- That the analyst charts are really unpublished at the source (read from the page, not the source).
- That the four other failing tests share the held-chart cause (inferred from their messages and the pinned pass).
- That a js_fixed change would fail before/pass after on tie values (reasoned from Python's half-even, not run).

### Setup notes
- Python `playwright` was missing; installed into a scratch venv only (no `playwright install`), with `CHROMIUM_PATH`
  at the preinstalled headless shell.
- Removed my build output (untracked `dist/` files, the temporary worktree).
