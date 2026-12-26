## 2026-12-25 - Nightly red: hidden-default test could not hide FantasyCalc

Contract: find why `test_view_switch_hidden_defaults` fails on live data, and fix the cause.

Cause: test setup, not the page. The chart never hides its last curve, so the test first switches on another chart. With
CBS, USA Today and FantasyPros finished for the season none was left to switch on, FantasyCalc stayed drawn, and the test
stopped before reaching what it guards. It may now switch on a projection instead. No assertion changed.

### Verified (check named)
- `tests.test_view_switch_hidden_defaults` passes on live data (main e50ca006c) and on the pinned snapshot.
- With the 2026-10-09 bug put back (the hidden set not parked with the selection) it fails on both with the original
  "Curve regression guard failed: defaultGroupedSources".

### Claimed, not confirmed
- The full gate was not run.
