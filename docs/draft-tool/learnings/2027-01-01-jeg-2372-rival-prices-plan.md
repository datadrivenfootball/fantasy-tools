# JEG-2372, round 2: plan for a price range built from what each rival would pay

**Status:** written 2027-01-01, before any of these rules was scored. The code that scores them is committed with this plan. Results go in a separate file; this one
changes only by dated amendment, and an amendment can't change a verdict.

**Jeremy, 2027-01-01:** the range "needs to be tied to a reference, logic, math. Not just an overly simplified percentage." "Open at": "improve the logic to make it safe always."
No rival left: "see if we can have a similar value that is high conviction based on [competing] teams internal logic as well."

No page, price or rule changes here. The strict "No rival left" is already approved and built elsewhere.

## 1. What was known when this was fixed

**This is a backtest on sales already seen, from one league.** The [first round's](2026-12-31-jeg-2372-price-range-result.md) verdicts stand beside these. Known:

- "Should sell" misses by $3.71 (RMSE) with Yahoo and $4.20 with ESPN. The lower of the two lists runs $1.22 low.
- Opening $1 under the lower list, ignoring rivals, overpaid on 29% of players. The flat-share versions passed: 14% / 25% sold under the low end, 2.7% / 4.8% overpaid at "Open at" (Yahoo / ESPN).
- Teams with an open starting spot buy 1.45 times as often as the rest, but 117 of 309 buys came from teams without one. In 10 of 12 misses of the old signal, a team it left out bought him.
- **Looked at for this plan, with no sale price read into any score:** how often each rule speaks and how wide it is (`counts`). Given below.
- So I expect version A of the range to be too narrow, and the "no reason to bid" signal to struggle. They are tested because Jeremy asked for that logic.

## 2. What each rival would pay

Seen from the draft as it stands at each sale, for every rival with a spot and at least $1 to bid:

- **Price he goes by:** Consensus or the draft site's price, as the board shows them now. We don't know which list he reads, so the low end uses the lower one for everybody and
  the high end the higher one. Nothing is averaged.
- **Money he can spare:** his money, minus what his *other* open starting spots cost, minus $1 for every other spot. An open starting spot costs the price of the last player who would still start if the
  room filled every open starting spot, best first.
- **His roster:** with an open starting spot he fits, he pays the list price. Without one, he pays what the player adds: his price minus the price of the cheapest starter he would replace, or $1 if he replaces nobody.
- **Bidding stops** at the second-best rival's limit plus $1, never over the best's. With one rival or none it is $1.

| Every constant | Where it comes from |
| --- | --- |
| $1 | the league's minimum bid, and the smallest raise |
| 1 rival sits out | the brief's question: what if the most interested rival isn't in? |
| 2 rivals | an auction price needs two: one to bid, one to push |
| 1 place | the smallest way two people can disagree about a ranking (version B only) |
| $2 | the lowest low end shown: nobody can sell under $1, so a $1 low end is a promise of nothing |
| Opening dollars, same for every listed player | the board's prices since JEG-2353: they make the lists add up to the room's money |

"Should sell" still has the 50/50 blend and the 0.6 bench share, and Bid to has its 0.5. Those are the board's own. No rule here reads "Should sell"; "Open at" is capped at Bid to.

## 3. The rules, two versions each

| | A: as asked | B: wider margin |
| --- | --- | --- |
| **Low end** | bidding stops here if the top rival sits out and the rest use the lower list | the same, with each rival reading him **one place lower** at his position |
| **High end** | bidding stops here if every team with a spot is in at the higher list, up to its max bid | the same, one place **higher** |
| **Open at** | $1 under what **two** rivals should each reach at the lower list, never over Bid to; else $1 | $1 under what **three** should reach one place lower, so two are left even if the top one sits out |

**No rival left: $X buys him.** X is $1 over the most any counted rival can bid. Shown when X is under both lists' prices and we have the money; on the card, also when X is within Bid to.

- **Strict** (reference only): every rival with a spot counts at his max bid.
- **"Dollar":** a rival is out when he has no open starting spot he fits *and* the player beats none of his starters on either list. An out rival is good for $1 and no more, so X is at least $2.
- **"Spare":** the same, but an out rival counts at the money his own starting spots leave him.

## 4. Data

| | Draft site | Sales | Use |
| --- | --- | --- | --- |
| USO 2025 and 2026 | Yahoo | 318 | decides |
| USO 2026 | ESPN, as the live board | 159 | decides too: a rule must pass both |
| Keeper league 2026 | ESPN | 118, unknown buyers dealt 20 times | second look, decides nothing |
| Simulated rooms | both | 200 drafts each | reported apart; needed for "no rival left" only |

- **Check first:** "Should sell" must score as it did in round 1, or the run stops.
- **Intervals** are 97.5%, because two versions of each rule are tried: 2,000 draws by buying team and by sale, the wider one shown. They cover other buyers and players, not other rooms.
- A player on one list uses that list. Each player counts once, averaged over the seats it was seen from.

**Simulated rooms.** Rivals bid by `draft-mock.js` on USO 2026's prices, we bid to Bid to, and the board's rules are read before each sale. Here we know every rival's real limit, which a real sale never
shows. Two rooms: bench-only rivals pay 0.6 of the price, as that file has it, and full price (real bench buys paid 0.76).
**What they can't prove:** the rivals follow rules we wrote. They show whether the arithmetic holds and how often a rule speaks. They can't show that real people stop where our logic says.

## 5. Marks

### Range

Players with a low end of $2 or more. Counted beforehand: A 213 with Yahoo, 107 with ESPN, $4.73 and $4.09 wide on average; B 208 and 104, $8.38 and $7.48 wide.

- **Show the low end:** 10% to 30% of players sell under it in USO 2025, in USO 2026 and with ESPN. This is round 1's mark, unchanged.
- **Show the high end:** the same for players sold over it.
- **Show both as a range:** both ends pass, and at least half of players land inside with Yahoo and with ESPN.
- **Drop an end:** over 40% of players are past it with Yahoo, and the interval is all over 30%. **Improve:** the rest. Too wide (under 10% past it) is Improve.
- If both versions pass, take the narrower.
- **Can it see it?** One auction has about 105 players, so a true 20% reads between 10% and 30% about 98 times in 100. From the known $3.71 miss, I guess A holds under half of players and B about two thirds.
- **Beside it, not deciding:** a flat-share band with the same misses, to show what using logic costs or gains.
- **On the card:** "Low end", "Should sell", "High end", on every player whose low end is $2 or more. A forecast, not advice to buy.

### Open at

Counted beforehand: it says more than $1 for 200 and 103 players (A), 179 and 94 (B).

- **Show:** at most 5% of those players are overpaid with Yahoo **and** with ESPN, both intervals end at 10% or less, the average overpay is at most $0.50, and it opens at half the final price or more.
  Round 1 allowed 10%; 5% is tighter because Jeremy asked for "always".
- **Improve:** up to 25%. **Drop:** over 25%.
- If both pass, take the one with the fewer overpaid.
- **No rule over $1 can be safe always.** Any bid over $1 can beat everyone in the room at a price we'd have got lower. The result will say how often.
- **Can it see it?** With 94 players, a rule that is truly at 5% usually has an interval past 10%. So this passes only if the truth is nearer 3%.
- **Real sales can only judge part of it:** they show the price, not how high the winner would have gone, so they count a few openings as overpaid that weren't. The simulated rooms show how many. No auction here shows that opening over $1 *gains* anything.
- **On the card:** "Open at $X" on the player being nominated, for whoever is bidding.

### No rival left, high conviction

Counted beforehand, real sales: "dollar" 42 players with Yahoo (14 within Bid to) and 12 with ESPN (4); "spare" 26 (9) and 2 (2); strict 23 (9) and 2 (2).

- **The claim is about rivals, not our limit,** so it is judged from every seat with the money, which gives enough players. The cases the card would use (within Bid to) must also hold.
- **Right:** from a seat that didn't buy him, he sold for less than X. **Surely right:** also, the buyer wasn't a team we had counted out with the money to top us. The truth lies between.
- **Show (all), on real sales:** right at least 90% with Yahoo, on at least 20 players; surely right at least 75%; right at least 90% within Bid to and with ESPN; the discount against similar players is clear of 0.
  **And in all four simulated rooms,** nobody would top X at least 90% of the time.
- **Drop:** right under 75% with Yahoo on at least 20 players. **Improve:** the rest.
- Simulated rooms can block a Show. They can't give one.
- **Can it see it?** "Dollar" has 42 players, enough to tell 90% from 75%. "Spare" adds three players to strict, so even a pass would be worth little.
- **Why it is right or wrong:** how often teams with no reason to bid buy anyway, against an even chance, on every sale of $2 or more. Reported, not deciding.
- **On the card:** beside the strict line, with its own words, for example "No rival should go past $X".

No other candidates. Anything I look at after the scores is labeled as added later and decides nothing.

Run it: `tools/draft_rival_range_test.mjs` (`counts`, `real`, `sim`). Rules: `tools/draft_rival_range_rules.mjs`.
