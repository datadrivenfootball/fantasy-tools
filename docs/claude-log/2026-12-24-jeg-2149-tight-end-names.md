## 2026-12-24 - Three tight ends' names no longer hold the projections (JEG-2149)

Contract: Connor Heyward, Max Bredeson and Qadir Ismail put an amber hold on the CBS, ESPN and Razzball projections on
every data update. Match each to the right player, or record a reviewed exception, without loosening the name rules.

- **Heyward (LV) and Bredeson (MIN), CBS.** They are fullbacks: RB here, at ESPN and at Sleeper. CBS prints them in its
  TE table. Jeremy, 2026-10-12 (JEG-539): use ESPN's or Sleeper's position, not CBS's. So CBS's row stays out, and
  `config/reviewed_position_exceptions.json` records it as reviewed.
- **Ismail (CHI), ESPN and Razzball.** He is a TE and our player table says WR. Sleeper changed him between 2026-12-15
  and 2026-12-17; nothing refreshed that column. The one-row fix is
  `supabase/migrations/players_position_jeg2149_20261224.sql`, **not applied**. The identity refresh now warns about
  out-of-date positions; it can write them once Jeremy allows it.
- The log line for an amber hold now says "labelled, values kept (amber)". A red hold's text is unchanged.

### Verified (check named)
- `tests.test_jeg2149_tight_ends` (16 tests): with main's `fidelity_pulse.py` and `fidelity_hold.py`, the reviewed-name
  test and the amber-line test fail. The position check is a new file, so its tests can't run on main.
- Positions: NFL roster file (nflverse, by gsis_id), ESPN team rosters and Sleeper, all read 2026-12-24.
- The 12:02 UTC pulse's unresolved names replayed against the live player table: CBS has none left. ESPN and Razzball
  still have Ismail, and none once his row says TE.
- DDF Value, Python reference on the 12:08 UTC data, 13 settings, full and half PPR included: with the SQL applied,
  Ismail goes from no value to 0 and nobody else changes. The reviewed exceptions change no input.
- Nothing in the repo or the runner's scripts reads the log line's text.

### Claimed, not confirmed
- A real data update without these holds: after merge for CBS, after the SQL for ESPN and Razzball.
- The new check's first run in the workflow. Its rules were run on a read-only copy of the player table.
- If CBS's two rows were stored instead, Heyward and Bredeson would still be 0, and no DDF Value would move more than
  0.011.
- Fantasy Sharks (not on the site) also lists Heyward, Bredeson and Riley Nowakowski at TE. Left as is.
