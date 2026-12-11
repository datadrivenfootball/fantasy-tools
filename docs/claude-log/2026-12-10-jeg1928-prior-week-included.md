## 2026-12-10 - JEG-1928: usatoday/fantasypros missing from ddf_value_charts

Root cause: VP-1.2 set `included = paired` when `priorAvailable=true`. With
fantasycalc/cbs having Week 13 prior data, `priorAvailable=true`, which set
`included` to only the paired sources (fantasycalc + cbs). usatoday/fantasypros
had no Week 13 data, so they were absent from `included` and fell into `dropped`
in `setCompositeInputs`.

Fix in `app/trade-value-chart/assets/curve-widget.js` line 972:
- Before: `const included = priorAvailable ? paired : [...eligible];`
- After: `const included = [...eligible];`

`paired` still controls which sources have prior-week deltas (the excluded push
for "no prior week" remains). All eligible sources are now always in the pipeline.

Also fixed pre-existing `HistoryError` in `data/history/week-{2..5}.json`:
fantasycalc `pulled_at` timestamps used space-separated format
(`2026-09-16 00:00:00+00`) instead of ISO 8601 (`2026-09-16T00:00:00+00:00`)
required by `parse_iso_timestamp` (tightened in 10c979c8c). Without this fix
the test runner's `ensure_built()` call fails before the target tests run.

### Verified (check named)

- `test_three_versions_from_adjusted_values_the_same_in_every_tab` PASS
- `test_unheld_fixture_has_no_held_series` PASS

### Claimed, not confirmed

- `test_ppr12_and_superflex` fails with bench=0.01989 vs threshold 0.02 — this
  failure exists on `origin/main` before any edit (confirmed by running the test
  on the unmodified worktree at base). Not caused by JEG-1928 changes.
