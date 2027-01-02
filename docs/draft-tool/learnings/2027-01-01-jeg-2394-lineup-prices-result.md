## 2027-01-01 - JEG-2394: one lineup adjustment from the shared value logic (result)

**Result: it failed its marks. Keep it switched off.** It gets each position's money close to ESPN's superflex list, but spreads the QB
money too evenly. Plan, method and marks: `2027-01-01-jeg-2394-lineup-prices-plan.md`, committed (`96be916`) before this was run.

### How each tool adjusts for lineup today

The tools share one value build. The differences are in what goes into it and what sits beside it.

| Tool | What it does with the lineup | Where | Shared? |
| --- | --- | --- | --- |
| Value build | Counts league-wide starters from the slots, superflex before flex, then bench. Values are points above the first player left on waivers | `value-model.js:727` (seats), `:1411` (values), mirrored in `value_reference.py:440` | This is the shared logic |
| Rankings, trades, waivers, roster tools (site) | Pass every slot, bench and team count to the value build | `curve-widget.js:588`, `:796` | Yes |
| Values API and AI connector | The same build, with the slots mapped again | `get-values/league.ts:203`, `get-values/pipeline.ts:381` | Build shared, mapping copied |
| Published trade charts | With two QBs or a superflex, use the chart's own two-QB values. Otherwise use the one-QB chart as it is | `curve-widget.js:546`, `get-values/pipeline.ts:162` | The switch is written twice |
| Trade and waiver lineups | Pick a roster's best starters: own spots, flex, superflex | `app/v2/finder.js:419`, copied in `mcp/viability.ts:215` | Own copies |
| Waiver board file | Takes superflex 0 or 1 and a team count, no other slots | `build_waiver_board.py:415`, `:482` | Limited setting |
| Draft: Bid to | The shared build, plus RB/WR and WR/TE spots | `draft-engine.js:206`, `:224`, `:276` | Yes |
| Draft: Should sell | Lists are picked by scoring only. Team count and money are adjusted, lineup isn't | `draft-core.js:149`, `:153`, `:159` | **No lineup step** |
| Draft: roster planner | Answers nothing when there is a superflex spot | `draft-plan.js:195` | Own rule |
| Draft: snake backups | Its own chance that a starter is out | `draft-snake.js:231`, `:246` | Own copy |

Where the same player and league get different answers:

- **Should sell against everything else.** With two QBs, good QBs are far lower in Should sell than in Bid to.
- **Charts.** A one-QB chart run through the shared build for two QBs barely moves: FantasyCalc's QB share goes from 8.7% to 10.1%, and its
  own two-QB values say 27.0%. The chart already has one-QB scarcity inside its numbers. It shows wherever a chart has no two-QB
  values: saved past weeks (`get-values/pipeline.ts:355`), and every lineup that differs in some other way, such as three receivers.
- **Default bench.** The site assumes 7 (`curve-widget.js:117`), the draft tool 6 (`draft-core.js:64`). The same player gets a
  slightly higher value with 6.
- **Chance a QB is out.** 12% in the value build's bench rule (`value-model.js:434`), 6% in the snake board.
- **Seat order.** The value build fills superflex before flex; the lineup pickers fill flex first. They can name different starters when a
  superflex spot would go to an RB or WR. Found by reading, not measured.

### Method in plain words

Ask how good a player must be for DDF to charge what the list charges, in the lineup the list was made for. Then ask what DDF would charge
for a player that good in this league. Last, scale all prices by one number so the list holds the same money.

### Against ESPN's superflex list (10 teams, PPR, 134 players)

| | Today | Method | List swap (not evidence) |
| --- | --- | --- | --- |
| QB typical error (RMSE) | $22.85 | $11.56 | $0 |
| QB average miss | -$17.59 | -$0.71 | $0 |
| QB mean absolute miss | $17.59 | $10.19 | $0 |
| RB / WR / TE typical error | $8.07 / $6.04 / $3.91 | $5.28 / $4.41 / $2.92 | $0 |
| QB money above $1 (ESPN: $560) | $94 | $573 | $560 |
| RB / WR / TE money (ESPN: $587 / $605 / $90) | $812 / $817 / $118 | $587 / $592 / $89 | the same as ESPN |

| Mark | Needed | Got | |
| --- | --- | --- | --- |
| 1. QB RMSE | at most $11.42 | $11.56 | **Missed** |
| 2. QB average miss | within $3 | -$0.71 | Met |
| 3. QB mean absolute miss | at most $5 | $10.19 | **Missed** |
| 4. RB, WR, TE RMSE | no worse than today | all better | Met |
| 5. Average miss, everyone | within $1 | -$0.26 | Met |
| 6. Charts (weak, not part of Pass) | closer on 3 of 4 | 3 of 4 | Met |

A superflex spot gives the same numbers as a second QB spot, because QBs take every one of those seats.

Mark 6, QB share of the value above waivers:

| Chart | One-QB chart | Shared build today | Method | Chart's own two-QB |
| --- | --- | --- | --- | --- |
| CBS | 6.8% | 6.8% | 22.0% | 24.3% |
| FantasyCalc | 8.7% | 10.1% | 34.7% | 27.0% |
| FantasyPros | 6.4% | 6.4% | 32.1% | 33.0% |
| USA Today | 7.7% | 9.4% | 34.3% | 21.1% |

The method overshoots two of the four. On USA Today that is further off than doing nothing.

### Should sell before the first sale, 12 teams, two QBs, half PPR

Player prices are on JEG-2394, not here: no number is quoted in research until the fix is live and this has been rerun. Today's prices and
the swap match PR 2958 for all five players it lists. The room's total stays within 1% of today's.

- **One-QB leagues:** Should sell is the same for all 927 players at 8, 10, 12 and 14 teams.
- **Two receivers** is the lineup the lists are made for, so nothing moves.
- **Three receivers, 12 teams:** WR money rises from $1,001 to $1,235, RB falls from $910 to $736, QB from $162 to $115, TE from $161 to $146. No list exists to check this against.

### Why it missed

`node tools/lineup_restate_why.mjs --dir DIR`, written after the result. Nothing here changed the method.

- **The spread comes from the shared logic.** The top six QBs hold 54% of QB money on ESPN's list and 36% with the method. DDF's own value
  logic, on ESPN's projections with no list involved, also gives 35%. Each QB gains about the same from a second QB spot, so cheap QBs rise
  too much and stars too little.
- **The list's order is not the problem.** The best-fitting curve that keeps the one-QB list's QB order would miss by $2.7, against $11.6.
- **The bench is only part of it.** With two QBs the value build pays for 33 QBs in a 10-team league, 20 of them starters. With no bench spots
  the top six rise to 44%, but QBs then come out $5.50 too low on average and the error is no better ($11.7).
- **RBs and WRs show it too.** The method cuts them all by about a quarter. ESPN keeps its stars at full price and
  cuts the middle.
- **ESPN may be the odd one out.** The top six hold 52% at CBS, 41% at FantasyCalc, 34% at USA Today and 26% at FantasyPros.

**What a better one needs:** real two-QB auctions, to show whether rooms pay for stars the way ESPN's editor does. JEG-2397 is checking
Sleeper. If they do, the fix belongs in the shared value build (how it pays bench QBs when a league starts two), not in this function. That
would move Bid to, rankings, trades, waivers and roster values in every two-QB and superflex league, so it needs its own ticket and review.

### What this can't show

- Whether rooms pay these prices. ESPN's list is one editor's view, and the check was not blind (see the plan).
- How it does on DDF's projections. ESPN's were used for the shape of each position, as they stood on 2027-01-01, not in August.
- Team count. ESPN's list is for 10 teams. At 14 teams the method gives QBs less in total ($669) than at 12 ($692), which looks
  wrong; the likely cause is reading a 10-team price on a 14-team curve.
- Three receivers, two tight ends or no flex: sanity cases only.

### Recommendation

1. Don't switch it on, and don't tune it to ESPN's list.
2. Score today's price, this method and the list swap on real two-QB auctions with the marks in PR 2958, once JEG-2397 finds some.
3. If it passes there, use it in this order, each with its own before and after for Jeremy:
   - Should sell, the draft tool's room prices.
   - Trade charts with no values for the league's lineup. This goes in the shared build and its Python reference, and moves market values in
     rankings, trades, waivers and roster tools.
   - Snake board ranks.
4. Bid to and DDF's projection-based values need no such step: they already price from points for the league's own lineup.

### Lesson

Check the shape as well as the total. Each position's money was nearly right, while the typical QB was $10 off.
