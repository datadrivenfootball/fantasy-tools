# JEG-2353: plan to test starting prices without the 10-team stretch

**Status:** written 2026-12-31, before any candidate was scored. Results go in a separate file; this one changes only by dated amendment, and an
amendment can't change a verdict.

**Question:** ESPN's and Yahoo's dollar lists don't fill a 12-team room, so the board multiplies every dollar above $1 by about 1.2. That lands on stars.
Is it better to keep the published price and give every spot the same few extra dollars? No page or price changes here.

## 1. What is already known

Every auction here has been seen (JEG-2290, JEG-2311). **This is a backtest on seen data.** RMSE / bias in dollars:

| | USO 2025 | USO 2026 | Both | Keeper league |
| --- | --- | --- | --- | --- |
| B, on the board now: stretched, opening multiplier held | 5.43 / +0.04 | 4.40 / +0.18 | 4.94 / +0.11 | 5.43 / -0.01 |
| E: published plus dollars per spot, recomputed each sale | 4.14 / -1.10 | 3.58 / -0.86 | 3.87 / -0.98 | 4.71 / -1.54 |
| The lead: E's opening dollars, held | not reported | not reported | 3.76 / -0.33 | never scored |

- Players at $30+: B is $6.23 high, E $0.39 low. E is $1.03 low at $10-29 and $1.76 low at $2-9.
- ESPN as the draft site, USO 2026: B 4.46, E 4.24; the lead never scored. 2022, 14 teams: stretched 16.54, the lead's form 12.36.
- E stays Unclear. Nothing here rescores it.

**So the lead's pooled score is known and P below will repeat it.** What is new: its score in each auction, on $30+ players, in the keeper league,
with ESPN as the site, and everything about Q.

**Data.** The joined sales file went with JEG-2290's worktree. It was rebuilt from the same source files with the committed scripts and the recorded command.
Row counts and price totals match the old log on every line. Before any candidate is scored, the known scores above must come back to the cent, or the run stops.

## 2. The form a win would ship in

1. **Budget.** Published price above $1 times (budget - $1) / $199, since both lists assume $200. Every auction here is $200, so this does nothing to the scores.
2. **Opening dollars per spot.** When the first player is sold, keepers taken: money above $1 a spot, minus the published value above $1 of the best players who will fill
   the open QB, RB, WR, TE and bench spots, shared equally. If the room is short the dollars are taken off equally, never below $1.
3. **Held all draft,** as B holds its multiplier. Consensus and draft site each get their own number. Need, bench share, blend and max bids stay as they are.
4. **Our prices** keep `rescaleDollars` untouched, `fixedDollars` included. The new math is a separate function used only for the two room lists.

| | Who gets the dollars | Player on neither list |
| --- | --- | --- |
| **P**, the lead | every open spot | $1 plus the dollars |
| **Q** | only players a list prices above $1 | $1, as on the board now |

- A player on one list uses that list, and his missing column stays blank, as now.
- **Why Q.** Someone no list prices is someone the lists say goes for $1. P gives about $2.40 to each of hundreds of them, and about 20-35 of those spots' dollars are money the listed
  players could get. Q gives it to them, so each listed player gets a little more. That should help the known low bias at $2-29. Nothing is fitted.
  The bias was known when I chose it, so Q is a reasoned guess at a fix, not an independent idea.
- No third candidate. A number fitted to the $2-29 bias would only copy these two auctions.

**Small gap from the shipped form:** the stored lists stop at the room's last spot, so a few Yahoo players just over $1 are missing. I will report the highest price lost.

## 3. Measure

RMSE and bias of the clearing price ("Should sell", observer's seat) against the price paid: 318 USO sales; 118 keeper-league sales, unknown buyers dealt 20 times.
95% intervals resample buying teams within each auction (2,000 draws, seed 2353). $30+ means the board's price before the draft (B's), the same 60 players for every rule.

## 4. Marks, against B

**Pass (all):**

1. Pooled RMSE at least $0.50 under B, and the interval on the squared-error difference below 0.
2. RMSE under B in each USO auction.
3. Bias within $1 pooled and in each USO auction.
4. $30+ players: squared error under B in each auction, and pooled bias within $3.
5. Keeper league RMSE no worse than B.
6. ESPN as the draft site, USO 2026: RMSE no worse than B. That is what the live board uses.
7. 2022, 14 teams, starting prices only: RMSE no worse than stretched.

**Fail:** the squared-error interval is above 0, or the RMSE gain is certainly under $0.50. **Unclear:** the rest.

**Where they come from.** 1, 2, 3 and 5 are JEG-2311's marks word for word, with B in A's place. I kept $1 although E missed it by $0.10, and did not move it either way.
4 is new because stars are the fault being fixed; $3 is 10% of the cheapest price in the group. 6 and 7 are the rooms a win would be used in; they only guard against harm.
The lead's pooled numbers already meet mark 1 and the pooled part of 3, so those two are not real tests of P. Marks 2, 3 by auction, 4, 5 and 6 are.

**Keeper-league bias has no mark,** as in JEG-2311, because 83 of its buyers are unknown. E ran $1.54 low there. If a passer is more than $1 off, that goes beside the verdict and to Jeremy.

**Choosing between two passers:** P, unless Q's squared error is lower pooled with the interval below 0 and Q is no worse than P in the keeper league.

## 5. Sanity checks (not scores)

ESPN's 2026 list, 15 spots, unless stated. Each must hold; a failure means that room size does not ship until fixed.

- **8, 10, 12 and 14 teams.** Prices never below $1; players stay in the same order; the best players who fill the room add up to its money (within $1 a room). Report the
  dollars per spot and the prices at ranks 1, 12, 36, 72 and 120 beside B's. At 8 teams the dollars should be negative, at 10 near zero.
- **Budgets of $100 and $300,** 12 teams: the top price moves with the budget.
- **Keepers:** 24 cheap keepers raise the dollars per spot; 24 overpriced ones lower it.
- **Late draft:** one spot left a team and $1-5 each. "Should sell" stays from $1 to the most a rival can bid.
- **Our prices:** identical with either candidate, every player, including one priced from `fixedDollars`; the same for our price now and Bid to.

## 6. Reported, not deciding

Error by stage, position, price band and price paid; Q against P; E as a reference; how far each rule's prices are from the money left; which board numbers move at the start of a
12-team draft and by how much.
