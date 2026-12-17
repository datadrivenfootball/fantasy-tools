## 2026-12-17 - JEG-1757 kicker team refresh

Contract: find why four kickers keep a stale `players.metadata.team` and fix the writer. No Supabase writes, migrations or deploys.

### Verified (check named)
- Root cause: the only writer of `metadata.team` is `pipelines/sync_sleeper_players.py` (plan(), insert dict near line 110). It inserts new rows only and never updates existing ones. Its universe (`pipelines/lib/nfl_universe.py:41`, `UNIVERSE_POSITIONS = QB/RB/WR/TE`) also excludes K. It does read Sleeper `team`, via the identity base. Found by grep of `pipelines/`, `supabase/`, `scripts/`; `sync_players_active.py` patches only `active`.
- `tests.test_sleeper_players_team_refresh` passes with the fix and errors (2 errors) on the original file.
- Base has Grupe LAR, Moody ATL, Patterson BAL; York has no team in the base (kept, not overwritten).

### Claimed, not confirmed
- Live rows were not read or written. `main()` wiring (get_all, patch with `--write`) is untested.
- `tests/registry/run.py --shard 2` failed on `public_build.txt` (needs a built `dist/`); not related to this change.
- Board code for LAR is LA (`_TEAM_FIX`), so the patch writes "LA", not "LAR".
- Needs the Mac: gate run, then a `--write` run of the refresh. High-risk review needed (pipelines/**).
