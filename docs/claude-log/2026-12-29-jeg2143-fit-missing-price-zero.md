## 2026-12-29 - JEG-2143: trade suggestions and the fit check count a missing chart price as 0

Contract: Jeremy, 2026-12-29: "A: Count 0 there too". When a current analyst chart (CBS Sports, USA Today, FantasyPros) does
not price a player, Trade & Waiver Recommendations and Build a Trade's fit check count him 0 on that chart, as Team, Trading
Partners and Pick players do. Held, late and failed charts never count 0; the two-of-three rule, injury rules and DDF Value
stay. Draft only: no merge before Jeremy has seen the before-and-after trades.

### What changed
- `ddf-league.js`: the estimate-to-0 step of `chartRows` is now `listedRows`, used by `chartRows` and the new `fitRows`
  (current analyst charts only).
- `find-engine.js` `rowsOf` and `pickups`, `build-trade.js` `fitBase` and `sharedInputs` read `fitRows`. So
  Waivers' pickups and Team's best move follow the rule as well: they use the same two functions.
- Wording: `find-page.js` CHARTS_TITLE, `caveats.js` (mode `live-estimate`, was `estimate`), Learn's missing-price entry, and
  the matching `config/public_build/strings.json` texts.
- The engine's estimate mark (JEG-2306, asked for in review the same day). A flex league is priced over several slot
  allocations, and `vpBlendRuns` kept only the heaviest one's marks. A player estimated only in a lighter allocation kept a
  value above 0 on a chart that does not list him, unmarked: Brenton Strange had 3.3 on CBS while RJ Harvey counted 0. Now any
  allocation's estimate marks the row, in `value-model.js`, `value_reference.py` and `spec_reference/value_pipeline.py`, with
  `docs/methodology.md` and `app/values-explainer/reviewed.json`.
- `find-page.js`: the chart-count tooltip names FantasyCalc's exception only while FantasyCalc is counted.
- `build-trade.js` `otherRow` no longer calls `fitRows`: it gets only players with no engine row, who never carry an estimate.
- Tests changed because Jeremy changed the rule: `test_jeg1393_r7_wording` (asserted "use that estimate too") and the
  independent oracle in `test_find_engine_parity`.
  Also (2026-12-31, first full GitHub run) the independent lineup in `test_build_lineup_card_render`: CBS does not list Jordan
  Addison or Brenton Strange on the snapshot, so Team 9's starters are 136.7 before and 138.1 after, as the page shows.

### Recount
Pinned PR-gate snapshot, content week 13. As saved, USA Today and FantasyPros serve week 12, so the test suite's own week pin
(`tests/_served_weeks.py`) made all three charts current. DDF Value averaged the charts. 1 or 2 players a side, my DDF Value
against their Analyst charts, the real find.html before and after.

| League | Natural fits before, after | Dropped | Added | Trades listed before, after |
| -- | -- | -- | -- | -- |
| Real 12-team league, half PPR, rosters of 2026-11-27, every team as mine | 1,464, 1,637 | 177 | 350 | 42,330, 43,680 |
| Seeded test league, full PPR, one team as mine | 176, 198 | 21 | 43 | 6,915, 7,292 |

- A player CBS does not list (109 published rows at half PPR) is behind every change in the real league.
- JEG-1577's "160 natural fits, 10 drop, 29 appear" was not reproduced. Its staging script was not recorded. On its own commit
  with the charts staged current this run gives 702 to 748 (11 drop, 57 appear).

### Not changed
- FantasyCalc is not an analyst chart, so its estimate still counts here. Team and Trading Partners count it 0.
- Buy / Sell's natural-fit tag and the connector's fit still read the raw rows.

### What the mark changes on pages
No DDF Value, tier, rank or stored number. What a page does with an estimate now also reaches these players:
- Team, Trading Partners, Pick players and Build a Trade's analyst column count the chart 0 (`chartRows`).
- Trade & Waiver Recommendations, Waivers, Team's best move and Build a Trade's checks do too, on the analyst charts (`fitRows`).
- Values and Compare show no published number for that chart, and Buy / Sell's Charts average leaves it out (4/4 to 3/4).
- How the values are built (`value-logic`) says "estimated", not "below rosterable depth".
- get-values: the row marks in the audit answer, and the public Player Agreement letter. On the week 13 snapshot 41 of 16,392
  letters over 24 settings change, low to medium, none for a player above 0.4 DDF Value. On today's data none do.
The endpoint loads the published `value-model.js`, so the site publish carries the change; there is no function to deploy.

### Verified (check named)
- No number moves: old and new engine side by side in the browser over 126 cases (3 scorings, 8 to 14 teams, 8 lineups, 3
  value bases, with and without a loaded league), on the week 13 snapshot and on today's data. Rows, inspection, prior week,
  locks, weights and bench shares are identical to the last digit once the marks are left out. Adding 1e-12 to the new engine is
  caught. 1,095 and 215 marks are added, none lost, and every row's marks equal the engine's own list of estimates.
- `value_check.py compare --strict`, engine against reference: agrees on both data sets. The new engine with the old reference
  is flagged, so the two must ship together.
- `test_fractional_seats_pie.test_every_blended_estimate_is_labelled`: engine and both references; fails on 411979bcf.
- Every one of the real league's 527 changed trades, and the seeded league's 64, recomputed outside the page from the charts'
  published rows alone: both sides' numbers, the chart count and the natural-fit result agree before and after.
- Nothing changes today (main cf33a6a6c's data, only FantasyCalc current): 22,391 trades and 6,096 pickups over the real
  league's 12 teams identical, 2,931 and 966 over two teams of the seeded one, and the cards apart from the tooltip's wording.
- `test_jeg2143_fit_missing_price_zero`: 9 of 9 pass on the gate snapshot and on today's data.
- 28 of 30 other related suites pass on the snapshot. The two that fail do so the same way on 411979bcf: `test_value_check` (2 of 25: "usatoday had 0 values compared") and `test_v2_audit_source_render` (1 of 2: a source with no engine players).
- `make sync-public` passes.

### Claimed, not confirmed
- A real week with these charts current: only staged with the week pin.
- The full Mac gate was not run.
