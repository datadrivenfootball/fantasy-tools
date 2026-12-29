# JEG-1188: a loaded league's own rosters set the bench on the live pages (2026-12-29)

Jeremy, 2026-12-29: "B: Yes, now". Not to be published until he has seen a before-and-after for his league.

## Built
- `curve-widget.js`: `setLeagueRosters({teams, off} | null)` and `getLeagueRosters()`. `leagueCompleteness` is judged at
  every rebuild, so a settings change that breaks the fit goes back to the standard bench. On: `pipelineSetting()` adds
  `league_rostered`, `league_reserve`, `bench_level: "ddf"` (current week, prior week and saved weeks alike); the four
  charts and `getAdjustmentWeights().allocation` are overlaid from the market level.
- `ddf-engine.js`: builds the league from storage by player key (link, then pasted, then saved), applies `ddf:moves`, and
  shows one line under the page's basis notice. Loading a league adds one rebuild.
- `setup-entry.js`: an import from Sleeper or ESPN now records a read time and its unmatched count. It recorded neither,
  so an imported league would never have qualified.
- `settings.html`: the "Use my league's rosters" switch, saved in `ddf.v2.league-settings` as `rosters: "off"`
  (no new storage key: `site.js` lists the keys Start fresh clears and has about 15 bytes of Learn budget left).
- The engine may not read the real clock (`test_no_real_clock.py`): the page passes `now`, and none means too old.

## Works on the projections basis (JEG-2063)
The ddf level sets the waiver line in every source, projections included, so DDF Value moves the same way with or
without charts. The market level then only shows in the chart columns and the accepting side's depth.

## Found while measuring
- **Rosters and values must be from the same time.** One 12-team league, rosters fixed, values from later weeks. Mean
  change per rostered player: same week 2.6, one week on 3.7, two 3.6, three 5.3, four and five 13.1. The 7-day limit
  covers the bad range. A before-and-after on old rosters and today's values is not a fair test; use
  `getWeekValues(source, week)` for the roster's own week, which prices saved weeks at the league's levels.
- **One free agent can set a position's values.** With old rosters in Week 17, a top-10 RB showed as free: RB value
  across the league was 235 of 2,400, and 830 once the best free agent at each position was picked up.
- **The best free agent prices at about zero**, so Waivers stops suggesting him. Open decision for Jeremy.
- The committed `app/trade-value-chart` files at an old commit hold older data than their date. Do not use them as a
  dated snapshot; use `data/history` or the saved weeks.

## Not covered
The chat connector (`get-values`) has no roster input and prices the standard bench, so it differs from the site for a
league that qualifies.
