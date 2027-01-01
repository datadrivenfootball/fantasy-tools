# JEG-2372, round 3: each rival's limit from what the player adds, results

Rule, marks and scoring code were fixed first in the [plan](2027-01-01-jeg-2372-rival-limits-plan.md) (commit 39a7f68c4, 2027-01-01 13:51 CT).
**This is a backtest on sales already seen, from one league.** Nothing on the page changed.

**Answer: it fails. Keep today's "Should sell".** The rule misses real sales by $0.31 more with Yahoo and $0.89 more with ESPN. It also names the real buyer less often than today's model. The likely reason: rivals bid
mostly by list price. Prices moved only about a quarter to a third as far as the rule says they should when the room's money ran down.

**Corrected after scoring, same verdict:** Codex's review found that a team short of money could fill two spots with one player. Fixed, with a test, and rescored. The ESPN scores are identical. With Yahoo the rule still misses by $4.02,
$0.31 more than today. Other Yahoo figures for the rule move by at most $0.07, and no mark changes. The tables below are from before the fix.
A second finding, also fixed with a test: players of exactly equal value could give a different answer depending on the order they were bought in. Every score is identical after that fix.

## Scores

"Sells without you" against the price paid. Miss is RMSE; miss / bias, in dollars. Intervals are 95%, by buying team or by sale, whichever is wider.

| | Sales | Today | Rule | Rule minus today |
| --- | --- | --- | --- | --- |
| USO 2025, Yahoo | 159 | 3.94 / -0.25 | 4.00 / -0.73 | +0.06 |
| USO 2026, Yahoo | 159 | 3.47 / -0.09 | 4.04 / -0.57 | +0.57 |
| **Both, Yahoo** | 318 | **3.71** / -0.17 | **4.02** / -0.65 | **+0.31 (0.07 to 0.57)** |
| **USO 2026, ESPN as the site** | 159 | **4.20** / +0.10 | **5.10** / -0.27 | **+0.89 (0.38 to 1.39)** |
| Keeper league, 5 deals | 118 | 4.47 / -0.39 | 4.30 / -0.82 | -0.17 |

| Mark | Result |
| --- | --- |
| 1. At least $0.25 better with Yahoo, clear of 0 | **Missed:** clearly worse |
| 2. Better in each USO auction | **Missed** in both |
| 3. Bias within $1 | Met, worst -0.73 |
| 4. $30+: miss no higher, bias within $3 | Met with Yahoo |
| 5. ESPN at most $0.25 worse | **Missed:** $0.89 worse |
| 6. Keeper league at most $0.25 worse | Met |

### Groups

| | Sales | Yahoo: today | Rule | Difference | Sales | ESPN: today | Rule | Difference |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| a. Bench-level, a $30+ player left | 5 | 5.45 / -2.79 | 6.40 / -1.39 | too few | 0 | | | |
| a, wider: 12 better starters left | 18 | 3.42 / -0.45 | 4.22 / +0.66 | +0.79 (0.12 to 1.79) | 9 | 2.68 / -0.29 | 4.70 / +1.47 | +2.02, too few |
| b. Bench-level, later | 72 | 1.74 / +0.07 | 1.80 / -0.40 | +0.06 (-0.08 to 0.23) | 21 | 1.77 / +0.76 | 2.06 / +0.56 | +0.29 (-0.38 to 1.08) |
| c. $30 or more | 55 | 5.09 / +0.39 | 4.95 / -1.35 | -0.13 (-0.74 to 0.35) | 29 | 7.07 / -1.27 | 7.47 / -4.81 | +0.40 (-0.74 to 1.55) |
| $10-29 | 68 | 5.19 / -0.64 | 6.01 / -1.38 | +0.82 (0.19 to 1.48) | 38 | 4.62 / +0.72 | 6.11 / +0.47 | +1.49 (0.28 to 2.63) |
| $5-9 | 79 | 3.41 / -0.63 | 3.59 / -0.61 | +0.18 (-0.03 to 0.41) | 58 | 2.95 / +0.80 | 4.25 / +1.73 | +1.31 (0.41 to 2.26) |
| $2-4 | 79 | 1.58 / +0.34 | 1.97 / +0.22 | +0.38 (0.01 to 0.88) | 0 | | | |
| Under $2 | 37 | 0.52 / -0.22 | the same | 0 | 34 | 1.12 / -0.62 | the same | 0 |

- **Jeremy's point about draft order is still untested.** These rooms sell stars first: 5 of 318 sales fit it. The rule does what he asked: if each of the 90 bench-level players had been nominated first, the top rival
  would have started only 4 of them. When they really came up, it was 29. But nothing here shows that rivals bid that way. In the wider group the rule did worse, on 18 sales.
- **Most of the damage is at $10-29,** the middle of the draft, where the rule's rates have moved and the prices haven't.

### The names

| Real buyer was | Yahoo: rule | Today's model | Chance | ESPN: rule | Today's model | Chance |
| --- | --- | --- | --- | --- | --- | --- |
| The top rival | 16% | **26%** | 12% | 16% | **28%** | 12% |
| One of the top two | 35% | **42%** | 23% | 35% | **43%** | 23% |

- **The rule's names shouldn't be shown.** Against today's model the top name is 10 points worse (-15 to -5) with Yahoo and 13 points worse (-20 to -5) with ESPN.
- Today's model is mostly "the richest team with an open starting spot", and that is the better guess. It is still wrong about three times in four.

### Costs to win

It can't be scored: a sale never shows how far the winner would have gone. What can be checked looks bad. On **35%** of sales with Yahoo and 32% with ESPN, someone paid over $0.50 more than our highest limit, so that limit was too low.
(The plan said "more than"; the code allows $0.50 for rounding.)

## Why it lost

Looked at after scoring. This explains the result; none of these versions is a candidate.

- **Prices follow the list, not the money.** By the third fifth of the draft the rule's room rate was down to 0.58 with Yahoo, and it fell to 0.07 by the end. Real prices moved 0.28 of the way with it (0.09 to 0.46), 0.36 with ESPN (0.08 to
  0.57). The rule assumes 1. Live money also lost to held list prices in [JEG-2311](2026-12-29-jeg-2311-inflation-result.md).
- **The rate is jumpy by design.** Late on, little money is left on either side of the division, so a small gap becomes a big change.
- **Roles hardly predict who buys.** On sales of $2 or more, teams he would start for bought 182 players; an even chance gives 171. With ESPN, 89 against 88.
- **No half of the rule beats today:**

| Miss, one part switched off | Yahoo | Against today | ESPN |
| --- | --- | --- | --- |
| Today | 3.71 | | 4.20 |
| Roles only, rates as at the start | 3.85 | +0.14 (0.00 to 0.28) | 4.76 |
| Money only, no roles | 3.86 | +0.15 (-0.04 to 0.33) | 5.01 |
| Weighted list price and max bids, nothing else | 3.80 | +0.09 (0.02 to 0.16) | 4.33 |

- **Weighting the two lists by past closeness didn't help either.** The last row is close to today's price with the fitted weights in place of 50/50, and without the 0.6 for a bench spot.

## What to try next

**One better design: let money cap a rival, not scale him.** A rival's limit is the list price, or what he adds on his finished roster if he is bench-level, until his own plan stops him: money left, less what his other open starting spots cost at
list price. No rates, so nothing swings late in the draft. It keeps the two prices, the team names and the draft-order logic.

**It needs other sales.** These have now been used by three rounds. Sleeper's public feed has draft results with auction amounts ([data sources](../data-sources.md)), so past auctions from many leagues may already exist to backtest on, including
rooms that nominate bench players early. **Not checked:** how many we can find, and whether they come with nomination order and a list price from the time. That check comes first.

## Limits

- Two drafts of one league. ESPN rests on one, and it is the same 159 sales as USO 2026 with Yahoo.
- The plan already knew the rule would run low, and today's score. It didn't know the rule's miss.
- Two assumptions have no source: a team spreads spare money evenly when we ask what it can afford, and the starters still to come count as the weakest ones.
- The keeper league has dealt buyers, and its result points the other way. It is too small to change the answer.
- With RB/WR and WR/TE slots and no FLEX, list prices come back only to within about $2. No auction here has those slots; only unit tests cover them.

**Checks:** today's score came back at $3.71 and $4.20 in the same run. The 14 unit tests pass, including keepers, FLEX, RB/WR and WR/TE slots, superflex and two-QB refused, and the same answer whatever order teams and players come in. Adding the
"why" section didn't change any score. The full gate has not been run.

Run it: `DATA=<folder> BUNDLE_2026=<JEG-2288 bundle> node tools/draft_rival_limits_test.mjs score yahoo` (then `espn`, `keeper`, and `after yahoo`). Rules: `tools/draft_rival_limits.mjs`. Tests: `tests/test_draft_rival_limits.mjs`.
