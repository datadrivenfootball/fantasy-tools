# JEG-2215: the Values table stays short after the search is cleared

**Branch:** `claude/jeg-2215-values-search-clear` (cut from main at `c3e9e6902`) · **Date:** 2026-12-25

**Cause.** The rank controls held the only copy of the range. A search or a position filter cut them to the number of players it
left, and nothing gave them the old numbers back: 25 players, a search with one hit, and then 1 player.

**Fix** (`app/next/values-chart.js`). `ranks` holds the range the reader chose. The controls show it cut to the players that are
left; every way to change the range (the number and slider controls, the count buttons, zoom, reset) writes to `ranks`.

- The reader's own range comes back too, for example 5 to 12.
- A range chosen while a filter is on is kept when the filter goes.
- The last rank set to the end of a short list is not a number of its own. A range that already reaches the end of that list stays as
  it was (5 to 40, a search with 9 hits, a drag over the whole chart: still 5 to 40; the first version made it 5 to 25). A range
  that was shorter goes to the count that is switched on.
- Any rank below the end of the list is taken as it is, so a range can always be made smaller, during the search and after it.
- The same holds for "Rank by", where a source lists fewer players.

## Verified (check named)

- Reproduced on main's page, private and public, for the search; for the position filter on the private
  page (All players 760, QB 103, back to all positions: 103). The new tests fail there with 1 player instead of 25.
- New: `test_jeg2215_values_range_render` (private, registry shard 2) and one test in `test_public_site_render` (public), at 1280
  and 375. Nothing in them waits for a time. Five runs in a row pass.
- 60 modules on today's data, every one that names a changed file. Four fail on what this week's data does not hold:
  `test_injury_flag_render`, `test_jeg1393_r7_wording`, `test_values_chart_your_stars_render`, `test_values_page_engine_parity`
  ("no priced player has both CBS and FantasyCalc numbers this week"). All four pass on the gate's pinned snapshot, and so do
  the new tests, `test_public_site_render`, the full-screen chart, phone and player-search tests.

- Second round, same two tests: ranges 5 to 40 and 5 to one more than the hits, a search, a drag over the whole chart, the search
  cleared, then the range made smaller after and during the search. On `315784690` they fail with 5 to 25 instead of 5 to 40.
- Second round: all 60 modules again on today's data, the same four fail, and those four pass on the gate's snapshot together with the new tests and `test_public_site_render`. The new tests passed five times in a row.

## Claimed, not confirmed

- Zoom on the full-screen chart: its own test passes; zoom together with a search is JEG-2227 (older, not changed here).
- The full gate was not run. `test_live_page_synthetic` skips on this machine.

Also here: the JEG-2226 comment in the Makefile named the wrong shard as the shortest. On average it is shard 2.
