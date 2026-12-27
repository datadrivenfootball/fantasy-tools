## 2026-12-27 - JEG-2047: the newest-week lookup uses its index

Contract: the lookup of a chart's newest week on `source_trade_values` stops reading the source's whole range, with no
schema change and the same week chosen.

- New `pipelines/lib/newest_week.py`. Each request names source and season, orders by scoring then week, and takes one row;
  the next asks for the scorings below that one, until none is left. The scorings come from the table, so an unexpected or
  null one counts too. Used by `import_supabase_references.py`, `check_source_vintage.py` and `fidelity_pulse.py`.
- The importer and the hourly check had no season in this lookup. They now ask for `nfl_week.SEASON`, and only when it has no
  row do they send the old request over every season. The one difference: with two seasons in the table, the old request
  could pick last season's Week 17 over this season's Week 2. Only 2026 is stored today.
- `cbs_trade_values` keeps its one request: no such index, 8,047 rows, 4 ms. Its scorings are standard, half_ppr and ppr.
- Test stand-ins: four test files answered the lookup with canned rows whatever it asked. They now use the PostgREST stand-in
  of `tests/test_egress_trims_jeg793.py`, extended with a two-key order, `lte`, escaped values and NULL in comparisons. One
  assertion changed: the order it looks for is `week.desc`, no longer `order=week.desc`.

### Verified (check named)
- Live plans (EXPLAIN ANALYZE, BUFFERS, read-only), FantasyCalc. Before: 6,422 pages for each of the three readers, 0.1 to 1.2 s
  with everything in memory (9.3 s cold, measured earlier by the lead). After: 11, 5, 9 and 9 pages for the four requests, at most
  12 ms each. With a `week<=12` cap that skips four weeks: 46 pages, 36 ms.
- Live week, old request against new (one SELECT): FantasyCalc 16 and 16, FantasyPros 12 and 12, USA Today 12 and 12, CBS 13 and 13.
- `pg_stat_statements`: the three lookups averaged 847, 914 and 1,056 ms over 17,617 calls, the slowest 7.97 s against the 8 s limit.
- Stored scorings: a CHECK allows only full, half and std on `source_trade_values`, and scoring, season, week and qb_slots are NOT NULL.
- `tests.test_jeg2047_newest_week` (11 tests): the requests; the same week as the old request for each reader over 1,500 generated
  tables; errors. On main's three files the request, season, error and reply tests fail. Five planted faults each fail it: null scoring
  dropped, first scoring only, no season, unescaped scoring, an error taken as the end.
- 39 test files that name these modules, plus the new one: 925 pass, 1 fails (`test_nfl_universe`
  `test_universe_count_is_reported`). It counts the active players in the committed `players.json`, which this branch does not touch.
- `tests/test_validate_shards.py` and `tests/test_writer_audit_enforcement.py` pass.

### Claimed, not confirmed
- The requests were not sent through the live REST endpoint (that needs the service key). The plans are for the same SQL by hand.
- That this lookup caused all six timeouts of 2026-12-27: the log names the table, not the request. The read right after it, the
  week's rows by id, is also slow: `order=id` walks the primary key, and the first 1,000 FantasyCalc Week 16 rows took 15,932
  pages, 7.0 s in one run and 1.7 s in the next. Adding season and scoring to that read took 249 pages and 0.18 s. Not changed here.
- `api.source_freshness` (a view) hit the statement timeout when read whole. No code in the repo reads it; changing it is a migration.
- The full gate was not run.
