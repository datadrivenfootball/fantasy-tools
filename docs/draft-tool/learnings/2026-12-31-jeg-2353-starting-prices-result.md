# JEG-2353: starting prices without the 10-team stretch

Rules and marks were fixed first in the [plan](2026-12-31-jeg-2353-starting-prices-plan.md) (commit 896ecd510, 2026-12-31 08:04 CT).
**Every auction was already seen, so this is a backtest on seen data.** No page or price changed.

**Answer: stop stretching the lists.** Keep the published price and add the same opening dollars to each player a list prices above $1 (Q). Both candidates pass every
mark; the plan's rule for choosing picks Q, by a small margin ($0.05).

## Scores

RMSE / bias in dollars, "Should sell" against the price paid:

| | B, on the board now | P, every spot | Q, listed players only |
| --- | --- | --- | --- |
| USO 2025 | 5.43 / +0.04 | 4.00 / -0.42 | 3.94 / -0.25 |
| USO 2026 | 4.40 / +0.18 | 3.51 / -0.23 | 3.47 / -0.09 |
| **Both, 318 sales** | 4.94 / +0.11 | 3.76 / -0.33 | **3.71 / -0.17** |
| $30+ players, 60 | 8.17 / +6.23 | 4.95 / -0.18 | 4.95 / +0.21 |
| Keeper league, 118 | 5.43 / -0.01 | 4.58 / -0.64 | 4.51 / -0.37 |
| USO 2026, ESPN as the draft site | 4.46 / +0.22 | 4.21 / -0.21 | 4.20 / +0.10 |
| 2022, 14 teams, starting price only, 77 | 16.54 / +4.36 | 12.36 / -1.88 | 12.39 / +1.59 |

| Mark, against B | P | Q |
| --- | --- | --- |
| 1. At least $0.50 better, interval clear of 0 | $1.18 (0.84 to 1.55): met, known before | $1.23 (0.91 to 1.59): met |
| 2. Better in each auction | $1.43 and $0.89: met | $1.50 and $0.93: met |
| 3. Bias within $1, pooled and each | worst -0.42: met | worst -0.25: met |
| 4. $30+: better in each, bias within $3 | met | met |
| 5. Keeper league no worse | met | met |
| 6. ESPN as the site no worse | met | met |
| 7. 14 teams no worse | met, known before | met |
| **Verdict** | **Pass** | **Pass, and chosen** |

Q against P: squared error lower by 0.39 (0.08 to 0.67), and no worse in the keeper league (4.51 against 4.58). That is the plan's test for picking Q.

## How sure

- **Not a fresh test.** P's pooled score was known before the plan, and I picked Q knowing that cheap players ran low.
- **The gain is smaller on today's live board.** Its draft-site price is still ESPN's, not Yahoo's. There the gain is $0.26, and the interval includes no gain (0.65 better to 0.12 worse).
  That is one auction. The full gain needs Yahoo's prices.
- **Stars:** the $6.23 fault is gone in both USO auctions. In the keeper league stars now run $2.13 low (22 sales), against $5.10 high.
- **Two auctions, one league.** The interval covers different buyers, not different rooms.

## Where Q is worse than today

- **QB** runs $2.23 high (was $1.49), though its error is lower (3.63 against 3.99). TE is $0.93 high (was $0.18).
- **Players who end up selling for $1** are priced $0.67 high (was $0.12). The last fifth of the draft misses by 0.70 (was 0.48).
- **A step at the bottom of the list.** In a 12-team room a player listed at $2 shows about $5, and one listed at $1 stays $1. The sales back it up (looked at after scoring, so it
  decides nothing): players on neither list sold $0.22 over $1; Q is $0.02 high on listed players under $3, where B is $1.68 low.
  The step grows with the room: about $7 at 14 teams, more with many cheap keepers.
- **14 teams:** Q is $6.05 high at $30+, P $2.47 high. Overall they tie.

## Room size and other checks (not scores)

ESPN's 2026 list, 15 spots, no keepers. Price of the 1st, 12th, 36th, 72nd and 120th player:

| Teams | B | Q | Q's dollars per player |
| --- | --- | --- | --- |
| 8 | 46, 38, 18, 5, 1 | 53, 42, 18, 2, 1 | -3.77 |
| 10 | 57, 46, 22, 6, 2 | 57, 46, 22, 6, 2 | +0.07 |
| 12 | 69, 55, 26, 7, 2 | 60, 49, 25, 9, 5 | +3.16 |
| 14 | 80, 64, 31, 8, 2 | 63, 52, 28, 12, 8 | +6.24 |

- **Every check held:** nothing under $1, order unchanged, prices add up to the room's money at 8 to 14 teams and at $100 and $300 budgets.
- **8 teams:** stars go *up* against today ($53, was $46) and cheap players down. That follows from the rule, but no 8-team auction exists here to test it.
- **Keepers:** 24 stars kept at half price raise the dollars to $9.51; at one and a half times, they fall to -$1.94. B would show the best player at $122 in the first case, Q $67.
- **Late draft,** one spot left and $1-5 a team: "Should sell" stays from $1 to $3.09.
- **Our prices are identical,** and so are our price now, Bid to and the push floor row, for every player, at the start and mid-draft. That includes a player priced from `fixedDollars`:
  $67.32 both ways. If `rescaleDollars` itself were changed he would drop to $58.43, so it must not be.

## How a win would be applied

1. **New engine function,** next to `rescaleDollars`, not in place of it: scale the published list to the budget, then add the opening dollars to players listed above $1.
   `buildModel` uses it for the market and draft-site maps. `fixedDollars` keeps calling `rescaleDollars`.
2. **`heldFactors` holds dollars, not a multiplier,** worked out with keepers taken. Leaving the multiplier in would stretch prices again in keeper leagues, a form not tested here.
3. "Room rate" on the page shows a percentage today; it needs a dollar figure or a new label.
4. High-risk tier: outside review, engine tests, then a live check.

**What moves at the start of a 12-team draft** (default league, "Should sell"): $30+ players fall $4.86 on average (33 players, up to $8.37); $10-29 rise $0.18 (27);
$2-9 rise $2.62 (66).

**What else moves:** Consensus, Draft site, rivals' estimated limits, nominations, "Open at", the Floor, tie order in the player list, and every page that compares a price paid with consensus:
sold, drafted, team worth and how hot each rival bids. **Does not move:** our price and Bid to.

**Research tools move too.** `draft_season_data.mjs` and `draft_sim_room.mjs` build their prices with `buildModel`, so simulated rivals and past-season prices would change, and old results would
not repeat on new code. `draft_backtest.mjs` copies the board's `rescaleDollars` calls and a test holds the two equal, so it needs the same edit. The player on neither list stays at $1, as the engine has it now.

## Rerun from JEG-2290 once this ships

1. **50/50 blend first.** The lower of the two prices won mostly by cancelling prices that ran high. They no longer do.
2. **Floor.** It counted sales under consensus, and consensus for stars drops by $5-8.
3. **Open at.** It reads the lower of the two prices, and overpaid on 13% of players. The live-inflation part of that has since gone too.
4. **Rivals left** ("No rival left", "1 rival left"). Last, since it also needs more drafts: 13 and 4 players.

The need classes and the squeeze do not need it: the first is about who buys, and the second never fired.

## Limits

- 2025 consensus is draft position on ESPN's 2026 curve. The keeper league's 83 unknown buyers were dealt at random. 2022 has no order and only its dearer sales.
- Superflex, other roster sizes, and budgets other than $200 were never scored.
- **Data:** `data/private/jeg2290/` is git-ignored and was lost with its worktree. It was rebuilt from the original files with `tools/draft_price_extract.py` and `draft_price_prep.mjs`, and
  every JEG-2311 score I checked came back to the cent. SHA-256 starts `627b9bbc` (raw.json) and `15a519d3` (auctions.json). Copy it before removing a worktree.

Run it: `BUNDLE_2026=<JEG-2288 bundle> node tools/draft_start_test.mjs score` (then `checks`), a few seconds each. Rules: `tools/draft_start_rules.mjs`. Tests: `tests/test_draft_start_rules.mjs`.
