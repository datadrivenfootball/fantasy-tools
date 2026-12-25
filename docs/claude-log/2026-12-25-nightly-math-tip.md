## 2026-12-25 - Nightly red: the published-number tip rounds FantasyCalc's factor to one digit

Contract: find why `test_v2_values_math_tip_render` fails some nights on live data, and fix the cause.

Cause: the tip showed the rescale factor with three decimals. FantasyCalc publishes thousands, so its factor is about
0.006 and only one digit was left: 10713 x 0.006 = 64.28 beside a value of 68.8. The test compares the shown factor with
the shown totals to 1%, so it failed only on days when the rounding moved the factor more than that. Factors under 0.1
now show four significant digits; larger ones are unchanged. No value changes.

### Verified (check named)
- `tests.test_v2_values_math_tip_render` passes on live data (main e50ca006c) and on the pinned snapshot.
- The new checks (published x shown factor = shown value, for the first row and for a fixed factor of 0.005936) fail on
  main's v2.js with both data sets. A build that rounds to three decimals again is one of the guard's broken builds.

### Claimed, not confirmed
- The full gate was not run. The v2 shell is build-only since JEG-1539, so no published page shows this tip today.
