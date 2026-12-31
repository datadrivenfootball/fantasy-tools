# JEG-2372: plan to rerun the price-range rules on the new starting prices

**Status:** written 2026-12-31, before any rule was scored on the new prices. Results go in a separate file; this one changes only by dated amendment, and an
amendment can't change a verdict.

**Question:** JEG-2290 scored the blend, the Floor, "Open at" and "rivals left" on prices that ran high for stars. The board's prices changed on 2026-12-31
(JEG-2311, JEG-2353). What do the four rules score now? No page, price or rule changes here.

## 1. What is already known

**Every auction here was already seen, so this is a backtest on seen data.** The old verdicts stand beside the new ones. Known before writing:

- JEG-2290's results on the old prices, and JEG-2353's scores for the new ones: "Should sell" misses by 3.71 / -0.17 over the two USO auctions, 4.20 / +0.10 with ESPN as the draft
  site, 4.51 / -0.37 in the keeper league (RMSE / bias in dollars).
- Without live inflation but with the stretch, "lower of the two" gained $0.20 (-0.02 to 0.45), ran $1.20 low, and was $0.37 worse in the keeper league.
- New prices are close to right on average, so about half of players should sell under them. I expect the Floor as drawn to be passed by about half.
- Counted for this plan: 318 USO sales, 233 on both lists with Yahoo; keeper league 118, 83 on both. **In 2025 the ESPN list and Consensus are the same numbers**, so ESPN as the
  draft site can only be scored on USO 2026 and the keeper league (whose site is ESPN).

## 2. Data and prices

| Auction | Draft site | Sales scored | Use |
| --- | --- | --- | --- |
| USO 2025, USO 2026 | Yahoo | 159 + 159 | decides |
| USO 2026 | ESPN, as the live board has it | the same 159 | guard, and its own column everywhere |
| Keeper league 2026 | ESPN | 118; unknown buyers dealt at random 20 times | guard, second look |

- **Prices come from the engine itself:** `roomPrices` on each published list, `openingDollars` once keepers are taken, passed as `heldFactors`, then `opponentModel` and `boardRow`.
  Bid to still moves with our own money, as on the board.
- **Check first:** the five scores above must come back to the cent, or the run stops.
- **A player on one list:** his missing column is blank, and every rule uses the list he is on, as the engine does. The mockup used $1 there. That version is reported, not deciding.
- **Uncertainty:** 2,000 draws, seed 2372, two ways: by buying team within each auction (as before) and by sale. "Clear of 0" means both intervals are. These cover other buyers and
  other players. They do not cover other rooms: there are two drafts of one league.

## 3. Test 1: the 50/50 blend

The board now takes half of each list. The same clearing math is run with three other room prices, so only the blend differs:

- **Lower of the two** (the old winner, so the main candidate), **Consensus alone**, **Draft site alone**.
- Players on one list score the same under all four; they stay in the sample.
- Also reported: the best fixed percentage from the other auction. It shows how much any percentage could gain.

**Change the blend (all):**

1. RMSE at least $0.25 under 50/50 on the 318 sales, and the squared-error difference clear of 0. For Consensus alone and Draft site alone the intervals are 97.5%, as they are extra tries.
2. RMSE under 50/50 in each USO auction.
3. Bias within $1 pooled and in each.
4. ESPN as the draft site, USO 2026: RMSE no worse. 5. Keeper league: RMSE no worse.

**Keep 50/50:** no candidate passes, and each one's possible gain is under $0.25 (interval's end) or its error is clearly higher. **Unclear:** the rest.

**Also asked, because Jeremy wanted the percentages gone:** is a candidate no worse? JEG-2290's mark: RMSE at most $0.25 above in each auction, and the pooled interval's upper end at most
$0.50. I add the same $0.25 for ESPN and the keeper league. Passing this is a reason to simplify, not a gain.

- **Can it see a useful effect?** JEG-2290's interval was about $0.23 either side, so a gain of about $0.35 would show. With ESPN alone, half the sales, about $0.50.
- **If it wins:** `opponentModel` changes how it joins the two prices. It moves "Should sell", rivals' limits and nominations in every auction room, for players on both lists. Consensus, Draft site and Bid to stay.

## 4. Test 2: the Floor

As drawn: Consensus, rounded down, never above Bid to, with "Too cheap to let go" for anyone going under it. It is not on the live board. Players with a Consensus of $2 or more.

**As a bargain line** (what JEG-2290 tested): is a player sold under it worth more than he cost, against similar players who were not?

- Worth is his season in league dollars, minus the price. The old test compared players inside wide price bands, so a $29 player stood against a $10 one. **New deciding measure:** the difference after
  adjusting for Consensus (and its square), position and auction. The old banded number is reported beside it.
- **Show (all):** the difference is clear of 0 and above 0 in each auction, and at most a third of players sell under the line. An alert on half the board tells you nothing.
- **Drop:** the interval's upper end is under $2 a player. **Improve:** the rest.
- **Can it see a useful effect? Probably not.** The old interval was $4.55 either side, so only an edge of about $6.50 would show. Adjusting should narrow it somewhat. A useful edge is $2.
- Keeper league: second look only, using 2026 worth from the USO scoring (half PPR), which is close but not its own.

**As the low end of a range** (what the word says to a reader), one improved version:

- **Low end** = a fixed share of "Should sell", rounded down, for players at $5 or more. The share is the one that a fifth of players sold under **in the other auction**. Nothing is shown under $5.
- **Show:** 10% to 30% of players sell under it in each USO auction, with USO 2026 also inside that range with ESPN as the site. Otherwise **Improve**.
- **Can it see it?** About 60-70 players an auction, so a true 20% reads between 10% and 30% nineteen times in twenty.
- **If it wins:** the card's first price marker becomes "Low end", for every player at $5 or more. It is a forecast, not a claim that he is a bargain.

## 5. Test 3: "Open at"

As drawn: $1 under the smallest of Consensus, Draft site and the second-best interested rival's most, never above Bid to; $1 if fewer than two rivals want him. From every seat that could roster him; each player
counts once. Overpaid = he sold for less than we would have opened at.

- **Show:** of the players where it says more than $1, at most 10% are overpaid, and the average overpay is at most $0.50. Pooled and with ESPN. **Improve:** 10-25%. **Drop:** over 25%. The marks are JEG-2290's; ESPN is new.
- **One improved version:** the same, with a fixed share of "Should sell" in place of the lower list, the share that a tenth of players sold under in the other auction. Players under $5 open at $1. Same marks, and it must
  still open at half the final price or more on average, or it is too timid to be worth showing.
- **Can it see it?** About 150-180 players, so the share is known to about 4-5 points either way. 10% and 13% can't be told apart. A pass whose upper end is over 15% is called a narrow pass.
- **If it wins:** a marker on the card for the player being nominated, for the person drafting. Not on the live board now, so a win adds something and replaces nothing.

## 6. Test 4: rivals left

As drawn, "No rival left" and "1 rival left": the best (second-best) rival who wants him can't go past $1 under what we'd pay, and that is below the average price.
Right = from seats that did not buy him, he sold for less than the shown price ("1 rival left" lets that rival pay more).

- **Show:** right at least 90%, at least 20 different players, and the discount against similar unsignalled players is above 0. **Drop:** right under 75% with 20 or more players, or the discount's upper end under $1. **Improve:** the rest. JEG-2290's marks;
  "with 20 or more players" is new, so a handful can't drop it.
- **Wider sample.** Whether the rival has run out of money does not depend on our own limit. Dropping "within our Bid to" checks the same claim on more players. It has the same marks for right and count, and its result is
  **evidence only**: it can't turn the rule into a Show.
- **Can it see it?** Telling 90% from 75% takes about 40 players. JEG-2290 found 13 in two drafts, so about six drafts. I expect "Improve" again, and will say what would settle it.
- **If it wins:** a line on the card, "No rival left: $X buys him", late in an auction, for a seat with money.

## 7. Reported, not deciding

Every rule on the old prices, from the same code, next to the new. By price band and position for the blend. What each rule would show at the start of a 12-team draft is not needed unless it passes.

No other candidates. If I add a check after seeing scores it is labeled as added later and decides nothing.
