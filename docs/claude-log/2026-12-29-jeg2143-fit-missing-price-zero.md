## 2026-12-29 - JEG-2143: trade suggestions and the fit check count a missing chart price as 0

Contract: Jeremy, 2026-12-29: "A: Count 0 there too". When a current analyst chart (CBS Sports, USA Today, FantasyPros) does
not price a player, Trade & Waiver Recommendations and Build a Trade's fit check count him 0 on that chart, as Team, Trading
Partners and Pick players do. Held, late and failed charts never count 0; the two-of-three rule, injury rules and DDF Value
stay. Draft only: no merge before Jeremy has seen the before-and-after trades.

### What changed
- `ddf-league.js`: the estimate-to-0 step of `chartRows` is now `listedRows`, used by `chartRows` and the new `fitRows`
  (current analyst charts only).
- `find-engine.js` `rowsOf` and `pickups`, `build-trade.js` `fitBase`, `otherRow` and `sharedInputs` read `fitRows`. So
  Waivers' pickups and Team's best move follow the rule as well: they use the same two functions.
- Wording: `find-page.js` CHARTS_TITLE, `caveats.js` (mode `live-estimate`, was `estimate`), Learn's missing-price entry, and
  the matching `config/public_build/strings.json` texts.
- Tests changed because Jeremy changed the rule: `test_jeg1393_r7_wording` (asserted "use that estimate too") and the
  independent oracle in `test_find_engine_parity`.

### Recount
Pinned PR-gate snapshot, content week 13. As saved, USA Today and FantasyPros serve week 12, so the test suite's own week pin
(`tests/_served_weeks.py`) made all three charts current. DDF Value averaged the charts. 1 or 2 players a side, my DDF Value
against their Analyst charts, the real find.html before and after.

| League | Natural fits before, after | Dropped | Added | Trades listed before, after |
| -- | -- | -- | -- | -- |
| Real 12-team league, half PPR, rosters of 2026-11-27, every team as mine | 1,464, 1,649 | 172 | 357 | 42,330, 43,535 |
| Seeded test league, full PPR, one team as mine | 176, 197 | 21 | 42 | 6,915, 7,259 |

- A player CBS does not list (109 published rows at half PPR) is behind every change in the real league.
- JEG-1577's "160 natural fits, 10 drop, 29 appear" was not reproduced. Its staging script was not recorded. On its own commit
  with the charts staged current this run gives 702 to 748 (11 drop, 57 appear).

### Not changed
- FantasyCalc is not an analyst chart, so its estimate still counts here. Team and Trading Partners count it 0.
- Buy / Sell's natural-fit tag and the connector's fit still read the raw rows.
- `row.estimated` misses estimates made only in a lighter slot allocation (docs/engineering-notes.md): 5 players at the
  real league's settings, 2 of them on a roster. Counting those as 0 too gives 1,637 natural fits instead of 1,649. The gap is in the engine's label, so Team has it too.

### Verified (check named)
- `test_jeg2143_fit_missing_price_zero`: 7 of 7 pass on today's data and on the gate snapshot. On main's sources 5 of the 7 fail;
  the two that pass there guard what must not change (a chart that is not current, FantasyCalc).
- Every one of the real league's 529 changed trades, and the seeded league's 63, recomputed outside the page from the charts'
  published rows: both sides' numbers, the chart count and the natural-fit result agree before and after.
- Nothing changes today: today's build before and after, only FantasyCalc current. All 12 teams of the real league: 22,391
  trades, 120 cards and 6,096 pickups identical. Two teams of the seeded league: 5,465, 20 and 966 identical.
- On the gate snapshot, 19 other related suites pass, `test_find_engine_parity` and `test_jeg1393_r7_wording` among them.
  `test_find_held_chart` skips its 3 cases there. `make sync-public` passes and no new private name is in the public files.
- `test_team_partners_estimates` fails on the snapshot with and without the change (no estimated player in the rows it reads). No gate list runs it.
- `test_waiver_kdef_toggle.test_jump_to_waivers` timed out once waiting for the page to scroll, then passed 3 of 3.

### Claimed, not confirmed
- A real week with these charts current: only staged with the week pin.
- The full Mac gate was not run.
