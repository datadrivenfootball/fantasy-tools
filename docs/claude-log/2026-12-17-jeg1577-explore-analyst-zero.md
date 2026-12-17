## 2026-12-17 - JEG-1577: Explore analyst average counts a fill-in estimate as 0; glossary "Value above waivers" reworded

Contract: Jeremy 2026-11-08 (JEG-1393 review): "Explore still counts a chart's fill-in estimate in its analyst average; apply
the same implied-zero rule as Team and Trading Partners, with the one-line explanation." And reword the glossary clause on
"Value above waivers" so it is true at every position. Value model unchanged.

### What changed
- `app/next/explore.html`: the ANALYST column and the analyst-premium gaps read `DDF.league.chartRows(...)` (an estimate on a
  chart counts as 0, a real null stays a dash) instead of raw engine rows. Line under the table: "A chart that doesn’t price a
  player counts him at zero." Not a hot file.
- `app/next/learn.html`, `app/public-preview/learn.html`: "So top starters have a higher DDF Value than value above waivers,
  and bench players a lower one" -> "So a starter’s DDF Value usually sits above his value above waivers, and a bench player’s
  below it." (false for 9 of 12 TE starters as written).
- `tests/test_jeg1577_explore_analyst_zero.py` (new): see below.

### Rule source and conflicts
- Rule: JEG-1393 follow-up, option (a), `docs/claude-log/2026-11-08-jeg1393-estimates-team-partners.md`; code in
  `ddf-league.js` `chartRows`. Explore was the page that file named as out of scope.
- Two-of-three charts rule (JEG-1717/JEG-1868): not found anywhere in the repo (searched docs/, app/, tests/, pipelines/), so
  not checked. Explore keeps `withChartAverage` over the three analyst charts as before; only the estimate-to-0 step is new.
- CLAUDE.md "never shown as missing without a label": the 0 is labelled by the new line, the same as Team and Partners.

### Verified (check named)
- `tests/test_jeg1577_explore_analyst_zero.py`: renders explore.html for two rosters with synthetic CBS / USA Today /
  FantasyPros values injected into the engine rows (every third row's CBS marked estimated) and compares each ANALYST cell
  with an independent recomputation with estimates at 0. Failed before the change (raw averages shown, e.g. 14.0 vs 9.0),
  passes after. The glossary test failed before and passes after.
- `test_launch_copy_guard`, `test_jeg1130_copy_glossary`, `test_v2_copy_names`: pass on a local `make sync` build.

### Claimed, not confirmed
- This container's data has no weekly analyst charts, so the real-data case is covered only by the synthetic rows. No
  before/after table on live data; not rendered at 390 px.
- `test_learn_engine_parity` (5 failures) and `test_team_opportunity_render` (1) fail here; they depend on the pinned data
  and look unrelated to this change, but were not run on clean main. `test_team_partners_estimates` also fails here (no
  estimated analyst row in this data).
- Review tier: `app/next` pages are not on the high-risk floor list; standard review suggested. Gate not run (Mac mini).
