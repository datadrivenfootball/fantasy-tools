# JEG-2243: USA Today's chart search is no longer cancelled

The source probe starts one `trade-chart-ingest.yml` run per chart within about 3 seconds: CBS,
USA Today, FantasyPros. They shared one queue, and GitHub keeps only the newest waiting run, so
FantasyPros replaced USA Today and that search was cancelled. Each chart now has its own queue, so
the three run side by side, as they already do inside one `source=both` run. JEG-1700 fixed the
same problem on the Mac runner in November.

`queue: max` was tried first and works on GitHub. The independent review found that `act` 0.2.99,
which the Mac runner uses, refuses a file with that key.

A `source=both` run (started by hand, or by a push to `ingest/dry-*` or `ingest/write-*`) can now
overlap a run for one chart.

## Verified (check named)
- `gh run list`: cancelled middle runs since 2026-11-27, 11 in the last 100 runs. For all of them
  the probe's log shows the order CBS, USA Today, FantasyPros.
- `act --validate` and `actionlint` accept the file.
- `python -m unittest tests.test_trade_chart_ingest_ci`: passes, and the new test fails with one
  shared queue and with `queue: max`.

## Claimed, not confirmed
- The next real start of all three on main.
