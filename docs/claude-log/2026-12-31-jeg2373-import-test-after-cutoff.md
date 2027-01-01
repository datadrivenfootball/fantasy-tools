## 2026-12-31 - JEG-2373: an import test that could not pass after the Week 17 cutoff

From 7:15 PM CT every rebuild and site publish failed on `test_no_week_rows_keep_unscoped_read`. After the cutoff a chart
that has stopped is capped at its last week (`final_week.stopped_chart_cap`), and the test's made-up USA Today row has no
week, so the filter drops it and the import refuses an empty result.

- The test now runs without the cap: it is about the read before the cutoff. `test_jeg2109_final_week` covers the cap.
- No change to the import. The real import passed in the same run that failed on this test.
- Lesson: tests of code that reads the real clock should also be run with the clock past each planned cutoff.
