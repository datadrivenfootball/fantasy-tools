# 2026-12-24: an amber hold no longer blocks the data update (JEG-2140)

- The chain run at 06:22 UTC failed on `test_prior_week_is_engine_math_on_saved_inputs`: "no saved week to check".
- `held_roots()` in `tests/test_week_history.py` counted every `validationHold`. An amber hold is only a label
  (Jeremy, 2026-10-19), and the page keeps showing the source. The three charts and FantasyCalc were red and ESPN,
  CBS and Razzball projections were amber, so the test had no source left.
- It now counts red holds only; a hold with no `hold_level` is red, as on the page.
- Checked on current data with CBS projections set to amber: the old test fails with the run's message, the fixed one
  passes, and the broken-file cases are still caught using the amber sources alone.
- Not changed: `test_delta_guard_fails_on_broken_states` has one case ("not the served version") that fails on live
  data with or without this change, because its only source, FantasyCalc, is red. The chain does not run it.
