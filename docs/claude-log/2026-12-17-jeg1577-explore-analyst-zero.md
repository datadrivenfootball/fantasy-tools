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
- Glossary: "So the better he ranks at his position, the higher his DDF Value is relative to his value above waivers:
  usually above it for the best starters, and below it for most bench players", in `app/next/learn.html`,
  `app/public-preview/learn.html` and `config/public_build/strings.json` (the public page's copy).

### What each use of r.an does on Build a Trade
- Roster tables' ANALYST column: the average with the 0.
- "Start here" sell suggestion: the average with the 0, so it agrees with Pick players' premium tag. An unpriced chart only
  lowers a player's gap.
- Trade chart's Analyst charts row, and its vote in "Sources split": the average with the 0. The chart's note says so when a
  player in the trade is affected. The CBS Sports, USA Today and FantasyPros rows still need every player listed.
- Search results' label and sort: used only when a player has no DDF Value. All 694 have one today.
- Offer message (`build-offer.js`): kept on listed prices (`r.anListed`, null when a current chart leaves him out). With
  the 0 it would call Sean Tucker (DDF Value 16.5, analyst 0.5) "an add-in" in the text sent to the other manager, and
  replace "not every player listed" with a verdict.

### Measured with charts made current (2026-12-24 data, seeded 12-team league, 180 rostered players)
| Current charts | Players whose average changes (rostered / all 694) | Premium tags before, after |
| -- | -- | -- |
| all three | 29 / 64 | 78, 72 |
| CBS Sports, USA Today | 29 / 63 | 79, 66 |
| CBS Sports, FantasyPros | 29 / 64 | 80, 70 |
| USA Today, FantasyPros | 9 / 31 | 73, 73 |

The same players go from a dash to a number on Build a Trade. No "Start here" suggestion changes for any of the 12 teams.
Nothing changes today, because all three charts are late.

### Not changed: the trade search still counts the estimates
`find-engine.js` `searchPartner` averages the engine rows as they are (`withChartAverage(rows, ctx.analyst)`), and so does
Build a Trade's fit check (`fitBase`). `find-page.js` CHARTS_TITLE, `caveats.js` and the Learn glossary all say so. With
three charts current, 1 or 2 players a side, your DDF Value against their Analyst charts, my team against 11 partners:
2,581 natural fits with estimates and 2,801 with zeros; 92 drop out and 312 appear.

### Verified (check named)
- `test_jeg1577_explore_analyst_zero`: passes. On main's sources, 4 of its 6 tests fail.
- The glossary clause at all 12 settings and 4 positions on the built data: the best three starters keep a larger share of
  value above waivers than the last three, and those more than the bench. The earlier draft ("a starter's DDF Value usually
  sits above") was false at QB: 6 of 12 starters.
- `test_team_engine_parity` and `test_build_page_engine_parity`: oracles moved to this rule. They pass on the built data, and
  with holds lifted (all three charts current, and two).
- Public build before and after: apart from the build tag and time, only the glossary clause in `learn.html` differs.

### Claimed, not confirmed
- A real week with two or more current charts: only staged.
- The Mac gate was not run.
