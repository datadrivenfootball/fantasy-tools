# JEG-2215: the Values table stays short after the search is cleared

**Branch:** `claude/jeg-2215-values-search-clear` (cut from main at `c3e9e6902`) · **Date:** 2026-12-25

**Cause.** The rank controls held the only copy of the range. A search or a position filter cut them to the number of players it
left, and nothing gave them the old numbers back: 25 players, a search with one hit, and then 1 player.

**Fix** (`app/next/values-chart.js`). `ranks` holds the range the reader chose. The controls show it cut to the players that are
left; every way to change the range (the number and slider controls, the count buttons, zoom, reset) writes to `ranks`.

- The reader's own range comes back too, for example 5 to 12.
- A range chosen while a filter is on is kept when the filter goes.
- The last rank set to the end of a short list means "to the end": without the filter, at least the count that is switched on shows.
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

## Claimed, not confirmed

- Zoom on the full-screen chart: its own test passes; zoom together with a search was not tried.
- The full gate was not run. `test_live_page_synthetic` skips on this machine.
