## 2027-01-01 - JEG-2179: the weekly forced updates also rebuild the player list

Contract: on Wednesdays, the 12:00 UTC update can no longer make the 11:45 UTC player-list rebuild disappear. Jeremy,
2027-01-01: "A (recommended): Yes, change both."

pg_cron jobs 51 and 52 now send `bake_players=true`, as the daily job 30 does. The live change is already made; this adds
the record (`supabase/migrations/rebuild_chain_weekly_bake_players_20270101.sql`) and marks the older file.

### Verified (check named)
- Read back from the live `cron.job`: both commands carry the new input; names, times and `active` are unchanged.
- The daily job ran with the same input on 2027-01-01, decided `bake=false` and left the final Week 17 values alone. The
  input takes effect again next season.

### Claimed, not confirmed
- The two jobs running with it: Tuesday 2027-01-05 8 PM CT and Wednesday 2027-01-06 6 AM CT. Both
  should also decide `bake=false`.
