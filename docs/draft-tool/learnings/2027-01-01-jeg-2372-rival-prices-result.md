# JEG-2372, round 2: a price range from what each rival would pay

Rules, marks and scoring code were fixed first in the [plan](2027-01-01-jeg-2372-rival-prices-plan.md) (commit a74cfce31, 2027-01-01 13:18 CT).
**This is a backtest on sales already seen, from one league.** Nothing on the board changed. [Round 1's](2026-12-31-jeg-2372-price-range-result.md) verdicts stand beside these.

**Answer:** the price range works without percentages, in its wider version. "Open at" is safer than it was but misses the 5% mark with ESPN. Counting teams out by their own rosters is wrong too often, because
teams with full lineups still pay $2 to $6 for their bench.

| Rule | Verdict | Yahoo, 318 sales | ESPN as on the live board, 159 sales | Round 1's flat share |
| --- | --- | --- | --- | --- |
| Low end, A: top rival sits out, lower list | **Improve** | 23% sold under it (17 to 30) | 35% (24 to 46), limit 30% | |
| **Low end, B:** the same, one place lower | **Show** | 11% (7 to 16) | 25% (15 to 35) | 14% / 25% |
| High end, A: everyone in, higher list | **Show** alone | 25% sold over it (19 to 32) | 28% (19 to 38) | |
| **High end, B:** the same, one place higher | **Show** | 20% (14 to 26) | 21% (13 to 31) | |
| Range A, both ends | **Improve** | 51% inside (44 to 59), $4.73 wide | 37% (26 to 48), $4.09 wide | |
| **Range B, both ends** | **Show** | 69% inside (62 to 76), $8.38 wide | 54% (42 to 64), $7.48 wide | |
| Open at, A: two rivals should go past it | **Improve** | 5.3% overpaid (2.8 to 8.1) | 9.6% (5.1 to 14.8) | 2.7% / 4.8% |
| Open at, B: three rivals, one place lower | **Improve** | 3.3% (1.3 to 5.9), passes | 6.9% (3.1 to 11.6), limit 5% | 2.7% / 4.8% |
| No rival left, "dollar" | **Drop** | right on 71% of 42 players (53 to 88), limit 75% | 72% of 12 (42 to 97) | |
| No rival left, "spare" | **Improve** | 88% of 26 (73 to 100), limit 90% | 2 of 2 | |
| No rival left, strict (approved, for reference) | | 91% of 23 (76 to 100) | 2 of 2 | |

Intervals are 97.5%, by buying team or by sale, whichever is wider. They cover other buyers and players, not other rooms.

## 1. The range

Sold under / inside / over, in percent:

| | USO 2025, Yahoo | USO 2026, Yahoo | USO 2026, ESPN | Keeper league |
| --- | --- | --- | --- | --- |
| A | 30 / 42 / 28 | 17 / 60 / 23 | 35 / 37 / 28 | 26 / 46 / 29 |
| B | 12 / 63 / 25 | 10.3 / 75 / 15 | 25 / 54 / 21 | 16 / 67 / 17 |

- **B passes every mark, one of them barely.** In USO 2026 with Yahoo, 10.3% sold under the low end and the mark was 10%. One player fewer would have been "too wide".
- **With ESPN it is a weaker promise:** just over half inside. The same soft spot as round 1: 42% of the 31 players at $5-9 sold under it. At $30 and up, 38% of 29 sold over it.
- **It is no sharper than a percentage.** A flat band of the same width catches as many: 68% against B's 69% with Yahoo, 57% against 54% with ESPN (added after scoring, and the band was picked on the same sales, which flatters it).
  What it gains is a reason for each end, and no number we made up.
- **Early on, the lists do the work.** While most teams have room and money, one rival sitting out changes nothing, and the range is the gap between the lists plus one place either way.
- "Should sell" was never outside either range.

**If it ships:** "Low end" and "High end" either side of "Should sell", for players whose low end is $2 or more, about 100 a draft. Say what it is: "about half to two thirds of players sell in this range."

## 2. Open at

- **B meets the mark with Yahoo and misses with ESPN.** It opens at about 60% of the final price. When it overpays, it is by $1.80 on average with Yahoo and $1.68 with ESPN, and at worst $6.
- **The logic version is not safer than the rejected percentage** (3.3% and 6.9%, against 2.7% and 4.8%). With these samples the gap could be chance.
- **Real sales overstate the risk.** They show the price, not how far the winner would have gone. In simulated rooms B looked overpaid on 2.0% to 3.4% of players by the real-sale measure, but cost more than waiting on 0.3% to 0.8%.
  Those rivals follow rules we wrote, so this shows the direction, not the size.
- **The honest choice:** only $1 is safe always. Anything higher is sometimes wrong, and no auction here shows that opening higher gains anything.

## 3. No rival left, from rivals' own rosters

- **"Dollar" fails.** It came up for 42 players, and 12 went for the shown price or more, at $2 to $6. In 9 of the 12 a team we had counted out bought him; in the other 3 the buyer had no spot under the board's roster rule.
- **Why:** teams with no reason to bid, by this logic, still bought 42 of the 246 players sold at $2 or more. That is 0.73 of an even chance with Yahoo (0.53 to 0.94) and 0.92 with ESPN (0.70 to 1.14): a bit less likely, not out.
  An empty bench spot is a reason to bid.
- **The discount is real** ($1.44 under similar players, 0.80 to 2.17), so these players do go cheap. Just not for the price shown.
- **"Spare" is close to right and adds almost nothing:** 3 more players than strict in two drafts.
- **For the strict version being built:** it was wrong on 2 of 23 players. Both went to teams that had only a kicker or defense spot left under the board's roster rule, and bought a back or receiver anyway. So "no team can" holds only where the draft
  site enforces roster spots. None of the nine players within Bid to was wrong.

Simulated rooms, 200 drafts each, share of the time nobody would top the shown price:

| | Yahoo, bench pays 0.6 | Yahoo, full | ESPN, 0.6 | ESPN, full | A draft |
| --- | --- | --- | --- | --- | --- |
| "Dollar" | 63% (52 to 74) | 75% (67 to 81) | 53% (44 to 63) | 68% (57 to 78) | about 1 from our seat |
| "Spare" | 97% (93 to 100) | 92% (87 to 97) | 91% (80 to 98) | 94% (86 to 99) | 0.4 to 0.9 |
| Strict | 100% | 100% | 100% | 100% | 0.3 to 0.7 |

Strict is 100% because the simulator enforces the roster rule. The range did a little better there than in real drafts (B: 68% to 78% inside). **These rooms can't show what real people do:** the rivals price
players off the same lists the rules read.

## Limits

- Two drafts of one league. ESPN rests on one auction.
- Two versions of each of three rules were tried, on sales that round 1 had already used.
- "Should sell" still has a 50/50 blend and a 0.6 bench share, and Bid to has its 0.5. No rule here reads the first two; "Open at" is capped by Bid to.
- The low end runs out near $1: 105 to 110 of the 318 players had a $1 low end and would show no range.
- Only 12-team rooms, no superflex.

**Checks:** "Should sell" repeats round 1's scores to the cent for USO (keeper league bias is $0.02 off: the engine and round 1's copy differ on about 2 sales a deal). After the first run I fixed two reporting slips: the keeper column for "no rival"
was blank, and the simulator's copy of the real-sale measure counted a player no rival could roster as a miss. No rule, mark or verdict changed.

Run it: `DATA=<folder> BUNDLE_2026=<JEG-2288 bundle> node tools/draft_rival_range_test.mjs real` (then `after`, or `sim yahoo 0.6 200`). Rules: `tools/draft_rival_range_rules.mjs`. Tests: `tests/test_draft_rival_range_rules.mjs`.
