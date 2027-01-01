## 2026-12-27 - The week-change tests hold when FantasyCalc is off the newest week, and catch two more breaks (JEG-2116)

Contract: tests only. No value, page or pipeline file changes.

### What was still real on main 5445a7413
1. **The false red in the ticket was gone, and two others were in its place.** The 28 and 29 failures ("no Full PPR values for Week N")
   ended with #2739: under two current charts the engine now prices on the projections. But #2787 records a window change on Week 16
   (ESPN's average ended at Week 18, then at 17), and the test expected a blank prior week only from an open projection serving that very
   week. The page also blanks it when the projections are already on Week 17 (a Week 16 chart is priced beside their saved Week 16 copy)
   and when ESPN is on a red hold (held, it still counts, VP-1). Both states failed `test_prior_week_is_engine_math_on_saved_inputs`,
   **which is in `make data-gate`: the site would not have published** while FantasyCalc was still on Week 16 and the projections on 17 (from Tuesday 12-29 until
   it posts), or on an ESPN red hold in Week 16.
2. A wrong `_adjusted` prior week with no week view: still not caught.
3. CBS alone priced while weeks late: still not caught by any test that has CBS weeks late.
4. The blank-chart check: still never ran on the pinned copy in a browser.

### What changed
- `recorded_window_change` follows the week view: a projection counts when it serves that week, or a later one with that week saved.
- `collect` compares every ESPN, waiver and Adjusted prior week with the saved week before and with the served week, by value, not by label.
- `late_overrides` puts any charts weeks late on real saved weeks with nothing held, on any data. `LateChartsTest` runs the blank-chart check on
  three late charts and on all four (no published chart on the newest week), and plants the breaks for 2 and 3.
- The engine and reference replay named FantasyCalc as on the newest week. It now checks every source by the week it serves.
- `test_pin_uses_data_week_not_build_week` failed once a chart is on Week 18, because no week follows it. It stands on Week 17 then.
- No skip was needed or added.

### To simulate a week
Give the saved Week 16 projections a new Week 17 file, change the Week 16 numbers a little, move the dates in the fixture, `players.json`
and the ESPN file (and its snapshot id), and set `DDF_NOW`. Setting labels alone leaves the two weeks identical, which fails for another reason.

### Verified (check named)
Data states: today's data; the pinned copy; FantasyCalc on 17 with the projections on 16; the projections on 17 with FantasyCalc on 16 (no chart
on the newest week); both on 17; FantasyCalc on 18 with the projections on 17; today's data with ESPN on a red hold. Charts other than
FantasyCalc are weeks late in all but the pinned copy.
- **`tests.test_week_history`** (46 tests, no skips) passes in all seven. The final file was rerun on four: today, pinned, projections on 17, FantasyCalc on 18.
- **`make data-gate`** after a sync: all 20 lines pass on today's data and with the projections on 17 and no chart there. Main's copy of the
  gate's week-history test fails on that same second state, and on today's data with ESPN red.
- **The ticket's failures end with #2739:** the engine of #2741 gives 29 and 28 failures on the two states it names, #2739's gives 0.
- **Ten planted breaks, five clean-run tests each, in the seven states:** every break turned at least one test red in every state where it was
  run. CBS alone or USA Today alone priced while late, and `_adjusted` prior = the served week or two weeks before: `LateChartsTest` in all seven.
  Main's file misses USA Today alone and both `_adjusted` breaks on the pinned copy and today's data, and CBS alone on today's.
- **The old rule put back** fails the two new window-change tests on the pinned copy.
- `test_rank_guard`, `test_public_engine_parity`, `test_bench_budget_cut_render`, `test_chain_data_gate`, `test_validate_shards` pass on today's
  data, the pinned copy, the projections on 17 and ESPN red.
### Claimed, not confirmed
- The full gate, `validate-base` and GitHub's checks were not run. The simulated weeks use today's numbers under new dates, not real Week 17 data.
- `_adjusted` prior weeks are compared with the engine's own answer for the saved week by number, not with an independent price.
