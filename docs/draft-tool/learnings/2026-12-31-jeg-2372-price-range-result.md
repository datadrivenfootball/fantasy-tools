# JEG-2372: the price-range rules on the new starting prices

Rules and marks were fixed first in the [plan](2026-12-31-jeg-2372-price-range-plan.md) (commit c17fbcf5d, 2026-12-31 16:39 CT).
**Every auction was already seen, so this is a backtest on seen data.** No page, price or rule changed.

**Answer:** keep the 50/50 blend. The Floor and "Open at" as drawn don't pass, but one improved version of each does. "Rivals left" still has too few players, and its list of
rivals is the weak part.

| Rule | JEG-2290, old prices | Now | Yahoo as the draft site | ESPN, as on the live board |
| --- | --- | --- | --- | --- |
| Lower of the two prices | Replace, after prices are fixed: $1.21 better | **Drop** | $0.46 worse (0.19 to 0.73) | $0.08 worse (-0.29 to 0.47) |
| Draft site alone | Worse by $1.46 | **Unclear**, no gain seen | $0.05 worse (-0.27 to 0.36) | $0.24 worse (-0.26 to 0.75) |
| Consensus alone | Better by $0.55 | **Drop** | $0.71 worse (0.35 to 1.11) | $0.38 worse (-0.08 to 0.85) |
| Floor as drawn | Improve: edge $0.9, 62% sold under | **Improve**: edge real, but it fires on over half | edge $6.98 (3.49 to 10.40), 57% sold under | edge $8.50 (3.30 to 14.04), 58% |
| Low end (new) | | **Show** | 14% sold under (9 to 20) | 25% (16 to 33) |
| "Open at" as drawn | Improve: 13% overpaid | **Improve**: misses with ESPN | 6.5% (4.0 to 9.2), $0.11 | 11.0% (6.9 to 16.0), $0.23 |
| "Open at", improved | | **Show** | 2.7% (1.0 to 4.8), $0.04 | 4.8% (1.8 to 8.5), $0.08 |
| "No rival left" | Improve: 13 players, 92% right | **Improve**: too few | 13 players, 92% | 5 players, 100% |
| "1 rival left" | Improve: 4 players | **Improve**: too few | 8 players, 88% | 4 players, 75% |

Intervals are 95% (97.5% for the two single-list blends), drawn by buying team and by sale; the wider of the two is shown. Yahoo is USO 2025 and USO 2026, 318 sales. ESPN is USO 2026 only,
159 sales, so its intervals are wide.

## 1. The 50/50 blend

RMSE / bias of "Should sell" in dollars:

| | 50/50, on the board | Lower | Consensus | Draft site |
| --- | --- | --- | --- | --- |
| USO 2025, Yahoo | **3.94** / -0.25 | 4.28 / -1.11 | 4.18 / -0.04 | 4.22 / -0.46 |
| USO 2026, Yahoo | 3.47 / -0.09 | 4.05 / -1.34 | 4.66 / +0.28 | **3.25** / -0.46 |
| Both | **3.71** / -0.17 | 4.17 / -1.22 | 4.42 / +0.12 | 3.77 / -0.46 |
| USO 2026, ESPN | **4.20** / +0.10 | 4.28 / -0.80 | 4.58 / +0.12 | 4.44 / +0.07 |
| Keeper league, ESPN | 4.51 / -0.37 | 5.07 / -1.55 | 5.67 / -0.39 | **4.35** / -0.35 |

- **The lower price won before only by cancelling prices that ran high.** Now it runs $1.22 low.
- **Draft site alone is not settled:** it could still be up to $0.27 better, $0.02 past the plan's line. The two auctions point opposite ways.
- **No single list is good enough to drop the percentage.** The mark was at most $0.25 worse everywhere. Draft site alone misses it by $0.03 in 2025, and the others by more.
- **No other percentage helps.** The best one from the other auction (85% and 50% draft site) does $0.08 worse than 50/50. With ESPN the best in hindsight is 55%, with no gain to the cent.
- **Where 50/50 is weakest:** QB, $2.23 high with Yahoo and $2.82 with ESPN. Draft site alone cuts QB error from 3.63 to 2.41 (37 sales) and 4.11 to 2.88 (20). Seen after scoring, so a lead for a QB test, not a result.

## 2. The Floor

- **Players sold under Consensus did better for their price,** by $6.98 against similar players, in both auctions ($5.54 and $8.50), and by about $6 in the keeper league. The old banded measure agrees ($7.01).
  Consensus alone sets this line, so the ESPN column is just USO 2026.
- **It fails on the other mark:** 57% of players sell under it. An alert that fires on more than half the players says little. The plan expected this.
- **It is really a warning about overpaying** (looked at after scoring, so it decides nothing). Players sold under the Floor were worth $0.77 more than they cost, which could be nothing (-1.59 to 3.15).
  Players sold at or over it were worth $7.60 less. The season they went on to have was about the same either way (-$0.30, -4.46 to 3.40).
- **It would seldom be seen as drawn.** Bid to cuts it off for most seats: only 29 of 238 players had Bid to at or over Consensus from half the seats. On those the edge is unclear (-7.74 to 21.20).

**Low end:** a share of "Should sell", for players at $5 or more. The share a fifth of players sold under is 0.86 from 2025 and 0.85 from 2026.

| Sold under it | All | $30+ | $10-29 | $5-9 |
| --- | --- | --- | --- | --- |
| Yahoo, both auctions (12% and 17%) | 14% of 181 | 5% of 55 | 18% of 68 | 19% of 58 |
| ESPN, USO 2026 | 25% of 100 | 10% of 29 | 21% of 38 | **42% of 33** |
| Keeper league | 24% of 72 | | | |

- It passes, and it is a forecast only. With ESPN the interval runs past the 30% mark, and $5-9 players go under too often. That was not a mark.
- It is under 20% partly because the price is rounded down.

## 3. "Open at"

- **As drawn it now passes with Yahoo and misses by one point with ESPN** (11.0% against 10%). With 105 players that gap could be chance. About half of the ESPN misses are $5-9 players (18% overpaid).
- **Improved:** a share of "Should sell" (0.68 from 2026, 0.77 from 2025) in place of the lower list, and $1 for anyone under $5. Overpaid 2.7% and 4.8%, 6.8% in the keeper league. It opens at 55-57% of the final
  price, above the plan's half; as drawn it is 63-64%.
- **What this shows:** opening there is safe. **What it doesn't:** that opening above $1 gains anything. No auction here records who opened or at what price.
- Ignoring rivals still overpays on 29% of players.

## 4. Rivals left

- **Still can't answer it.** 13 and 8 players with Yahoo, 5 and 4 with ESPN; the plan asked for 20, and telling 90% from 75% takes about 40. The keeper league is worse (58% and 66%), on about 3 and 5 players with mostly dealt buyers.
- **The wider sample is a warning.** Without the "within our Bid to" condition, "No rival left" comes up for 46 players and is right 74% of the time (60 to 87); 83% on the 41 players priced at $2 or more. With ESPN, 65% of 13.
- **Why it misses:** it counts only rivals the mockup thinks want him. In 10 of the 12 misses a team it left out bought him anyway; in 2 the buyer had no slot
  under the board's roster rule. Every miss sold for $1-4.
- **The fix doesn't need more drafts** (added after scoring). Count every team with a slot and the money. Then nobody *can* bid more, so it is right by the rules of the auction. Here: "no rival" 9 of 9 players and "1 rival" 5 of 5; with ESPN
  2 of 2 each. The nine sold $2.44 under similar players (1.31 to 4.04). The trade is that it is rare: 7 players a draft at most, 2-4 with ESPN.
- **To test the rule as drawn instead:** about six more drafts with order, buyer and price. The two exports to ask for are in [JEG-2311's result](2026-12-29-jeg-2311-inflation-result.md).

## How a win would be applied

None of these is on the live board today, so each one adds a marker and replaces nothing. Each needs Jeremy's pick.

- **Low end:** `opponentModel().clearing` times 0.85, rounded down, shown before "Should sell" for every player at $5 or more. In a 12-team room that is about the top 100 players.
- **"Open at":** $1 under the smaller of 0.73 times "Should sell" and the second-best interested rival's most, never above Bid to. On the card of the player being nominated, for the person drafting.
- **"No rival left", every team counted:** the best max bid among teams that can roster him, plus $1. Late in the draft.
- 0.85 and 0.73 are the shares from both auctions together. The scores above used one auction's share on the other.

## Limits

- Two drafts of one league. The intervals cover other buyers and players, not other rooms.
- **ESPN rests on one auction.** For 2025 the ESPN list and Consensus are the same numbers in our files, so that year can't test it.
- Nine rules or versions were scored, so one lucky pass would not be a surprise. "Open at" passed with room to spare; the low end was near its edges (12% in 2025 against 10%).
- A season's worth is 2025, and 2026 through Week 16. The keeper league's worth uses USO's half-PPR scoring.
- 77 USO sales came after a team had broken the board's roster rule. The engine's price and the test copy agree on all of them; they differ on about 2 keeper-league sales a deal.
- Only rooms of 10 or more. No superflex.

**Checks:** the prices repeat JEG-2353's five scores to the cent, and JEG-2290's old scores come back from the same code (13.0% and $0.39 overpaid, 62% under, 13 players, $4.26). The test room
matches the page's own `buildModel` and `board` on 5,430 player rows over a 60-sale mock draft: Consensus, Should sell and Bid to all equal.

Run it: `BUNDLE_2026=<JEG-2288 bundle> node tools/draft_range_test.mjs blend` (then `range`, `rivals`, `after`), under 20 seconds each. Rules: `tools/draft_range_rules.mjs`. Tests: `tests/test_draft_range_rules.mjs`.
