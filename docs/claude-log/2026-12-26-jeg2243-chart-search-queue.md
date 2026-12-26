# JEG-2243: USA Today's chart search is no longer cancelled

The source probe starts one `trade-chart-ingest.yml` run per chart within about 3 seconds: CBS,
USA Today, FantasyPros. GitHub kept only the newest waiting run, so FantasyPros replaced USA Today
and that search was cancelled. `queue: max` keeps every waiting run, still one at a time. JEG-1700
fixed the same problem on the Mac runner in November.

## Verified (check named)
- `gh run list`: a cancelled middle run on 2026-12-20, 12-21 (twice), 12-24 and 12-26. The probe's
  log gives the order CBS, USA Today, FantasyPros.
- GitHub's docs ("Control the concurrency of workflows and jobs"): `queue: max` keeps up to 100
  waiting runs and is allowed with `cancel-in-progress: false`.
- `python -m unittest tests.test_trade_chart_ingest_ci`: passes, and the new test fails without
  the line.

## Claimed, not confirmed
- Three searches finishing on GitHub. That needs the next time all three start together on main.
