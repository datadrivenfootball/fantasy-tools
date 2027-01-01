## 2026-12-17, finished 2026-12-24 - JEG-1577: Pick players and Build a Trade count a chart's fill-in estimate as 0

Contract: Jeremy 2026-11-08 (JEG-1393 review), "no price is an implied 0": when a current analyst chart does not price a
player and the engine only has a fill-in estimate (`row.estimated[k]`), that chart counts 0 in his analyst average, as on
Team and Trading Partners. Also reword the glossary clause on "Value above waivers" so it is true at every position. The
value model and published values are unchanged. PR #2687.

### What changed
- Pick players (`explore.html`): the ANALYST column and the analyst premium tags read `DDF.league.chartRows`, which also
  applies the two-of-three rule (#2748).
- Build a Trade (`build-trade.js`): `r.an` reads `chartRows` too. Before, one estimated chart made it a dash.
- Both pages show "A chart that doesn’t price a player counts him at zero." while two of the three charts are current.
- Glossary: "So the better he ranks at his position, the higher his DDF Value tends to be relative to his value above
  waivers, and for most bench players it is below it", in `app/next/learn.html`,
  `app/public-preview/learn.html` and `config/public_build/strings.json` (the public page's copy).

### What each use of r.an does on Build a Trade
- Roster tables' ANALYST column: the average with the 0.
- "Start here" sell suggestion: the average with the 0, so it agrees with Pick players' premium tag. An unpriced chart only
  lowers a player's gap.
- Trade chart's Analyst charts row, and its vote in "Sources split": the average with the 0. The chart's note says so when a
  player in the trade is affected. The CBS Sports, USA Today and FantasyPros rows still need every player listed.
- Search results' label and sort: used only when a player has no DDF Value. All 694 have one today.
- Offer message (`build-offer.js`): kept on listed prices (`r.anListed`, null when a current chart leaves him out). With
  the 0 it would call RJ Harvey (DDF Value 3.4, analyst 0.8: standard scoring, 12 teams, CBS Sports, USA Today and
  FantasyCalc current) "an add-in" in the text sent to the other manager, and replace "not every player listed" with a
  verdict.

### Measured with charts made current (2026-12-24 data, seeded 12-team league, full PPR, 180 rostered players)
Each chart counted as current serves the content week, is not held and has a saved prior week (its last saved numbers), so
DDF Value averages the current charts, as it would in such a week. FantasyCalc is current too.

| Current analyst charts | Averages that change (rostered / all 694) | Premium tags before, after |
| -- | -- | -- |
| all three | 29 / 64 | 67, 61 |
| CBS Sports, USA Today | 29 / 62 | 64, 51 |
| CBS Sports, FantasyPros | 29 / 64 | 75, 60 |
| USA Today, FantasyPros | 9 / 31 | 66, 66 |

With FantasyCalc held, as it is today, the averages change for the same number of players, and the tags go 67 to 63, 63 to
50, 77 to 63 and 62 to 62. The same players go from a dash to a number on Build a Trade. One "Start here" suggestion changes
across the 12 teams and 8 mixes (My Squad, with CBS Sports, FantasyPros and FantasyCalc). Nothing changes today, because all
three analyst charts are late.

**Corrected 2026-12-24.** The first version of this log and of the PR gave tags of 78 to 72 and 79 to 66, natural fits of
2,581 and 2,801, and a player worth 16.5. Those were wrong. The holds were lifted and the served week moved, but the charts
had no saved prior week, so the engine left them out and DDF Value was still the projections' average.

### Not changed: the trade search still counts the estimates
`find-engine.js` `searchPartner` averages the engine rows as they are (`withChartAverage(rows, ctx.analyst)`), and so does
Build a Trade's fit check (`fitBase`). `find-page.js` CHARTS_TITLE, `caveats.js` and the Learn glossary all say so. With
all four charts current, 1 or 2 players a side, your DDF Value against their Analyst charts, my team against 11 partners:
160 natural fits with estimates and 179 with zeros; 10 drop out and 29 appear.

### Verified (check named)
- `test_jeg1577_explore_analyst_zero`: passes. On main's sources, 4 of its 6 tests fail.
- The glossary clause: `test_clause_holds_at_every_position` passes on the built data and with two or three analyst charts
  current. The review found the previous wording ("usually above it for the best starters") false for superflex QBs in weeks
  when DDF Value averages the charts; this wording and its test are the reviewer's. The review checked 16 chart mixes.
- `test_team_engine_parity` and `test_build_page_engine_parity`: oracles moved to this rule. They pass on a fresh build, and
  with two mixes of two analyst charts current and with all three.
- Public build before and after: apart from the build tag and time, only the glossary clause in `learn.html` differs.

### Claimed, not confirmed
- A real week with two or more current charts: only staged.
- The Mac gate was not run.
