## 2026-12-24 - Warn when a stored player position is out of date (JEG-2149)

Contract: Qadir Ismail (CHI) is a TE, our player table says WR, and ESPN's and Razzball's projections get an amber hold
for it. Sleeper changed him between its 2026-12-15 and 2026-12-17 pulls. Nothing in the refresh updated positions.
Split out of #2765.

- `pipelines/sync_players_position.py` warns when the NFL roster and Sleeper agree, by player id, on a position we
  don't have. It writes only on main with the repository variable `PLAYERS_POSITION_SYNC` set to `write`.
- `supabase/migrations/players_position_jeg2149_20261224.sql` sets Ismail to TE. **Not applied.** Both need Jeremy's yes.
- **Turning the write on would change three players at once:** Ismail (WR to TE), Tanner Conner (WR to TE) and Max
  Hurleman (RB to WR). Only Ismail's values were compared.
- From the review of `0e9f0ad7a`: more than 10 differences now warn and write nothing, with exit 0. The step runs after
  the live `players.active` refresh, so no failure in it can skip that.

### Verified (check named)
- `tests.test_jeg2149_player_positions` (10 tests). With the script and workflow from `0e9f0ad7a`, the "too many
  changes" and step-order tests fail.
- The rules on a read-only copy of the player table: 732 players tied by id, those three out of date.
- Python reference, 13 settings, 2026-12-24 data: with Ismail at TE he goes from no DDF Value to 0; nobody else moves.
- Independent review of `0e9f0ad7a`: on a scratch Postgres the SQL changes only his row and refuses a second run.

### Claimed, not confirmed
- The step's first run in the workflow.
