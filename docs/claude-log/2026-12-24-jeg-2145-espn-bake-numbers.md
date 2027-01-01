## 2026-12-24 - The ESPN bake check compares the numbers, not only the date (JEG-2145)

Contract: a data update could put older ESPN numbers back on the site, because two pulls of one day share a date and
each runner keeps its own file. Refuse a file whose numbers are not the ones Supabase holds, and let GitHub's path try
more than its newest file.

How it works: `check_espn_bake_csv.py` matches the CSV to the saved rows on `player_norm` and compares the 8 stored
numbers. Any difference refuses the file, and so does a saved player it lacks (the save deletes stored players its CSV
lacks and checks the count). Up to 5 CSV players may be missing from Supabase, for names the save can't resolve.

### Verified (check named)
- Real files against the 643 rows dated 2026-12-23, read at 09:41 UTC on 2026-12-24 just before the next save replaced
  them (each save overwrites the last): the Mac's file is accepted with 0 differences. GitHub's 21:42 UTC file is
  refused: 38 players differ (Charbonnet 46.34, saved 31.79) and Joe Mixon is missing.
- Live read of the 2026-12-24 rows with the check's own queries: 643 rows. Both files are refused there on the date.
- The limit of 5: in 88 save logs from 2026-10-04 to 2026-12-24, the save left out 0 players, except 2 on 2026-10-09.
- `tests.test_rebuild_chain_bake` and `tests.test_local_runner_espn_artifact` pass; 8 of the new tests fail on the code
  before.

### Claimed, not confirmed
- A data update on each runner keeps the same ESPN snapshot id: to check after merge.
- The table doesn't store team, `eligible` or `espn_projected_games`, so a file that differs only there still passes.
- A rebuild that reads Supabase while a save is being written finds no match and keeps the committed numbers.
- `record_bake_stale_fallback.py` compares dates only, so the status page doesn't show a same-date fallback.
