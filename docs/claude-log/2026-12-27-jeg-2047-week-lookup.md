## 2026-12-27 - JEG-2047: reads of source_trade_values use its index

Contract: the reads of `source_trade_values` in a rebuild that can reach the 8 s REST limit use an existing index. No schema
change; same week, same rows, same order.

- New `pipelines/lib/trade_value_reads.py`, with two reads that order by scoring first, which `source_trade_values_lookup_idx`
  gives. `newest_row_per_scoring` finds the newest week, one row per scoring. `read_rows` pages through `scoring.desc,id`, 1,000 a
  request, and hands the rows on in id order. The scorings come from the table, so an unexpected or null one is read too.
- Lookup and week read: `import_supabase_references.py`, `check_source_vintage.py`, `fidelity_pulse.py`. Whole-source read for
  FantasyPros and USA Today: `verify_import_health.py`.
- The `[sbclient-retry]` line names the request: the parameter names, and the value only of order, limit, source, season and week.
- `cbs_trade_values` keeps its reads: no such index, 8,047 rows, 169 pages, 4 ms.
- Next September: once `nfl_week.SEASON` is 2027, the first 2027 row wins over all of 2026, and the week's rows are read for 2027
  only. A week stored for only one scoring counts, and the lookup goes on through the other scorings. A scoring with no 2027 row
  yet is absent, never filled from 2026. With no 2027 row at all, the old request over every season still decides. The old request
  would have kept 2026's last week until 2027 passed it.
- Test stand-ins: four test files answered the lookup with canned rows whatever it asked. They now use the PostgREST stand-in of
  `tests/test_egress_trims_jeg793.py`, extended with a two-key order, `lte`, `gt`, or/and lists, escaped values and NULL in
  comparisons. One assertion changed: it looks for `week.desc`, no longer `order=week.desc`.

Reads of `source_trade_values` in a rebuild and the two monitors. "Table pages" is how many different pages of the table (10,331 in
all) the slowest request measured has to touch, which is what a cold read pays for: about 1.5 ms each at the lead's 9.3 s for 6,419.

| read | before | after |
|---|---|---|
| newest-week lookup, FantasyCalc (index pages) | 6,422 | 5 to 11 each, four requests |
| FantasyCalc week, importer and fidelity pulse | 8,111 | at most 579 |
| FantasyCalc week, 1-QB, hourly check | 9,789 | at most 579 |
| USA Today, all weeks, import health | 9,650 | at most 778 |
| FantasyPros, all weeks, import health | 7,736 | at most 1,319 |
| FantasyCalc, all weeks, import health | 2,043 | not changed |
| all three charts, `build_week_history.py` | 1,659 | not changed |

The last two throw little away, because those rows are half of the table; about 3 s cold. The promote step does not read this table.

### Verified (check named)
- Live plans (EXPLAIN ANALYZE, BUFFERS, read-only). FantasyCalc week, first 1,000 rows: 15,932 page reads, 7.0 s in one run and 1.7 s in the
  next; now 411 page reads, 0.21 s. A middle page 412 (4 ms), the last page 336 (0.18 s). USA Today, all weeks: 28,208 before,
  4,690 now. FantasyPros: 14,348 before (17 ms in memory), 2,719 now for a middle page (0.77 s in one run,
  0.03 s in the next).
- Live rows, sha256 of every full row in id order, old filter against the new paging (one SELECT each): the week's rows of FantasyCalc
  (24,181 rows, 25 pages), FantasyPros (630) and USA Today (939), and all weeks of FantasyPros (28,833) and USA Today (13,953). Equal.
- Snapshot files: main's importer and this one, run on those live week rows, write byte-identical files for all three.
  FantasyCalc `031dd11c`, FantasyPros `746166e7`, USA Today `a1067b68`. Player names were replaced by the rows' own `player_norm`;
  for FantasyCalc the team, source link and writer columns were left out of the export.
- Live week, old request against new: FantasyCalc 16 and 16, FantasyPros 12 and 12, USA Today 12 and 12, CBS 13 and 13.
- Stored scorings: a CHECK allows only full, half and std, and scoring, season, week and qb_slots are NOT NULL.
- `tests.test_jeg2047_trade_value_reads` (17 tests): the requests; the same week over 1,500 generated tables per reader; the same rows and
  order as `get_all` over 400 generated tables at five page sizes, with null and odd scorings; seasons; errors. The lookup tests fail on
  main's code. Eight planted faults in the new file each fail it.
- `tests.test_gh_sbclient_retry_57014`: the retry line names the request and shows no other value, key or link.
- The 51 non-browser test files that name these modules: 1,112 pass, 2 fail. Both fail the same way on main (7d16cd344):
  `test_nfl_universe` `test_universe_count_is_reported` and `test_supabase_bytes_rollup` `test_shim_jobs_retain_artifacts`.
- `tests/test_validate_shards.py` and `tests/test_writer_audit_enforcement.py` pass.

### Claimed, not confirmed
- The requests were not sent through the live REST endpoint (that needs the service key). The plans are for the same SQL by hand.
- Cold times are estimates from page counts. No cache was emptied.
- `api.source_freshness` (a view) hit the statement timeout when read whole. No code in the repo reads it; changing it is a migration.
- The savers' own checks of a bake (`save_*_references.py`) were not measured one by one; they are outside the rebuild, and the slowest
  such request in `pg_stat_statements` took 4.5 s.
- The full gate was not run.
