# 2026-12-28: read the newest FantasyCalc save, not the whole week (JEG-2047, second step)

The hourly source vintage check kept hitting 57014 after #2866, now on the read of the
week's rows. The importer read the same rows without timing out.

## Cause

PostgREST prepares each request once and, after five uses on a connection, Postgres keeps
one plan for all values. The check's `qb_slots=eq.1` makes that plan take
`source_trade_values_bake_version_uidx` (week comes seventh), so every page walks all of
the source's rows of the season. The `or=()` filter that finds the next page is no index
condition, so later pages also throw away the earlier ones.

| request (week 16, 26 saves) | plan for fixed values | reused plan |
|---|---|---|
| vintage check, late page, before | 932 pages | 21,337 pages, 1.1 to 3.3 s warm |
| importer and pulse, late page (no `qb_slots` filter) | not run | 1,359 pages |
| read before #2866 (`order=id`), late page | not run | 26,786 pages, 11.9 s |
| newest-save lookup, new | 1,188 pages | 1,188 pages |
| the save's rows, new | 1,359 pages | 1,359 pages |
| same two over weeks 14 to 16 (84 saves) | not run | 3,114 and 3,650 pages, 1.3 to 1.6 s |

Production does use the reused plan: successful later pages of the check read 5,503 pages
on average (309 calls, `pg_stat_statements`), more than any fixed-value plan needs.

Nearly every page was in memory; the same 7,000-page read still took up to 5.7 s. What
counts is how many pages a request touches.

#2866 did not make it worse: retries in 61 of 112 vintage runs from 12-23 to its merge,
9 of 24 after it. The old log line does not say which of the two reads it was.

## Change

`trade_value_reads.newest_save_rows`: look up the newest save, read only its rows, and go
on to the one before while a save has fewer 1-QB rows than its id says. The callers'
`_select_latest_bake` still decides. A newest save without a bake_id, or two saves with
the same newest created_at, are settled from the whole week as before. The vintage check
asks for 1-QB rows inside `or=()`. `bake_id=eq.X` was tried and has the same bad plan
(7,201 pages, 5.7 s once).

Not changed: the pulse needs older saves (the live chart may be older than the newest
save) and week history needs all; both use the good plan. Import health reads all of
FantasyCalc's weeks by id, about 4,300 pages a request.

## Verified (check named)

- SELECT over every stored week of the three sources (37): old rule and new request pick
  the same rows, same md5 of all columns.
- Importer snapshot and manifest and the vintage answer on main and on the branch, 26
  generated saves in the shape of week 16: same sha256. Requests 34 to 7 (importer) and
  19 to 6 (check), rows 29,331 to 1,132 and 14,667 to 568. With 60 saves: still
  7 and 6 requests, against 72 and 38.
- `tests.test_jeg2047_newest_save`: 1,000 generated weeks against the whole-week read;
  15 of 15 planted faults caught.
- 40 test files that touch this code: 39 pass; `test_public_build_why` needs a built `dist/`
  and errors the same on a fresh main.
- PostgREST v14.5 source: `isdistinct` and more than one `or=` are accepted. The database
  reports 14.5.

## Claimed, not confirmed

- The new requests over REST. The first hourly vintage check after the merge is the first.
- That the retries stop: read the vintage logs a day after the merge.
- The full gate was not run here.
