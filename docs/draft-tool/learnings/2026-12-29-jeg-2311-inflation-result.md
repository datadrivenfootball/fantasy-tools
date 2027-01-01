# JEG-2311: why expected sale prices run high, and what fixes it

Rules and pass marks were fixed first in the [plan](2026-12-29-jeg-2311-inflation-plan.md) (commit 91fa5c5fb; amendment 1 added two checks later).
**Every auction here was already seen,** so this is a backtest on seen data. No page or price changed.

## The cause: two faults

Average dollars the engine's clearing price is too high, USO 2025 and USO 2026, 318 sales:

| Priced before the draft at | Sales | Starting price | Live inflation | Total |
| --- | --- | --- | --- | --- |
| $30+ | 60 | +6.23 | +4.36 | +10.60 |
| $10-29 | 54 | -0.12 | +5.40 | +5.28 |
| $2-9 | 99 | -2.40 | +2.26 | -0.14 |
| $1 | 105 | -0.89 | +0.22 | -0.67 |
| All | 318 | +0.11 | +2.52 | +2.63 |

1. **Stars start too high, because we stretch a 10-team list.** ESPN's list adds up to $1,977, a 10-team room. `rescaleDollars` raises every dollar above $1 by 21% to
   fill a 12-team room (Yahoo's averages by 21-23%). Two more teams bring more money *and* 26 more QB, RB, WR and TE spots. The room spent it on depth, not on stars.
2. **Live inflation then sends stars' unspent money to the next expensive player.** It really went to $1-9 players, a few dollars each. The factor's moves
   pointed the wrong way: players it raised most sold a bit lower (-0.19 of its move, -0.37 to -0.02; 1 would be fully right).

By stage, live inflation adds $2.28 in the first fifth, $5.70 in the second and $3.42 in the third, then almost nothing. No position is spared; QB is worst (+3.72).

## The candidates

RMSE / bias in dollars:

| Rule | USO 2025 | USO 2026 | Both | Keeper league | Gain on today (95%) | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| A. Today | 7.51 / +2.62 | 5.97 / +2.64 | 6.78 / +2.63 | 6.54 / +1.96 | | |
| B. No live inflation | 5.43 / +0.04 | 4.40 / +0.18 | 4.94 / +0.11 | 5.43 / -0.01 | 1.84 (1.27-2.50) | **Pass** |
| C. Set aside what $1 players cost | 6.84 / +1.86 | 5.51 / +2.07 | 6.21 / +1.97 | 5.88 / +1.11 | 0.58 (0.47-0.69) | **Unclear**: bias over $1 |
| D. Same dollars per open spot | 5.43 / +0.72 | 4.42 / +0.95 | 4.95 / +0.83 | 5.41 / +0.58 | 1.83 (1.33-2.41) | **Pass**, no better than B |
| E. D, from prices as published | **4.14** / -1.10 | **3.58** / -0.86 | **3.87** / -0.98 | **4.71** / -1.54 | 2.91 (2.19-3.69) | **Unclear**: 2025 bias misses by $0.10 |

- **By the rule, B wins.** It is the simplest passer and D does not beat it (0.01 apart, -0.09 to 0.10).
- **E is the most accurate by a wide margin:** $1.07 better than B (0.69 to 1.47) and in all three rooms. It fails only the bias mark, set at $1 in each auction. The mark stands.
- **Stars ($30+ before the draft):** too high by $10.60 today, $6.23 with B, and $0.39 too low with E. With E, $10-29 players run $1.03 low and $2-9 players $1.76 low.
- **With ESPN as the draft site,** as the live board has it: USO 2026 is 5.49 today, 4.46 with B, 4.24 with E.
- **B ignores the room.** Its prices miss the money really left by $54 on average (D and E by $0). Neither auction went far off script, so neither shows what B does in a room that does.

## Two checks added after those scores

They explain the result and change no verdict.

- **The starting price does the work in E.** Published prices plus the opening $2.43-2.63 per spot, then held all draft: 3.76 / -0.33. The live part of E adds nothing measurable.
  This version was not in the plan, so it is a lead, not a pass.
- **The same fault shows in a 14-team room (2022, 77 sales, no order).** There the ESPN list is stretched by 50%. Starting prices only:

| 2022, 14 teams | All 77 | Published at $30+ (23) |
| --- | --- | --- |
| Stretched, as today | 16.54 / +4.36 | 27.77 / +19.68 |
| Published plus $4.39 per spot | 12.36 / -1.88 | 19.28 / +2.47 |

  Squared error is lower by 121 (53 to 205). Different league, year and size. It may include keepers, and only the dearer sales were typed in.

## Bid to does not share the fault. Leave it alone

Season points a week against today's Bid to, plus or minus one standard error, in JEG-2288's simulator and judge:

| | Drafts | Hold our price, no live change | Same dollars per spot |
| --- | --- | --- | --- |
| Our values partly wrong | 600 | **-1.93 +/- 0.16** | **-0.87 +/- 0.15** |
| Our values right | 300 | -2.52 +/- 0.21 | -1.29 +/- 0.16 |
| Five real seasons, average | 500 | -3.47 +/- 0.68 | -1.04 +/- 0.49 |
| Rivals priced by B | 200 | -2.56 +/- 0.26 | -1.34 +/- 0.25 |
| Rivals priced by D | 200 | -2.28 +/- 0.30 | -1.37 +/- 0.26 |

- **Verdict: no fault worth fixing.** Both changes cost points in every room, on both seeds. One season of ten (2022, per spot, +0.24) went the other way.
- **Why it differs.** Expected sale asks what the *room* will do. Bid to asks what *we* can afford, from our own money and spots.
  In both USO drafts the typical seat's own factor fell from 0.90-0.98 in the first fifth to about 0.5 by the third. Holding the price ignores money already spent.
- **The rival room was picked before any arm was compared:** rivals using today's inflation came closest to USO 2026 (squared gap 1.59, against 2.66 for B and 2.30 for D).
  That gap covers rival behaviour only. It is not evidence for A as a price forecast.
- **Limits:** simulated drafts; the made-up worlds met 7 of 10 realism targets in JEG-2288.

## How to use it

- **Where:** `rescaleDollars` stops stretching and adds the same dollars per spot. `inflation()` and `inflatedPrice()` either hold (B) or add per spot (D, E).
- **Reaches:** "Should sell", consensus and draft site now, rivals' limits, nominations, "Open at", the Floor, the push floor. Not Bid to.
- **One side effect to check:** our price for a player with no projection is his rescaled market price (`fixedDollars`), so that one path must keep today's stretch until Jeremy decides on Bid to.
- JEG-2290's Floor, "Open at", "No rival left" and lower-of-the-two-prices results all read today's inflated prices. Rerun them once this is settled.

## Limits

- One league gives both deciding auctions, 12 teams each. The keeper league's 83 unknown buyers were dealt at random.
- 2025 consensus is draft position on ESPN's **2026** dollar curve.
- A 10-team room would barely change, since nothing is stretched there. An 8-team room would now lose dollars per spot, never tested.
- C's fitted cost of a $1 player was $0.56-0.77 above $1 from one auction and $0.45-0.74 from the other.

## More drafts

Nothing else in the repo, its saved pulls or Jeremy's Drive has order, buyer and price. Two exports would add unseen data:

1. **USO on Yahoo, 2024 and earlier:** that season's league page, Draft Results, "by round" view, copied as text (the format he pasted for 2026).
2. **The keeper league on ESPN, any season:** League History, Draft Recap, copied as text with the team names. The 2026 recap would also fill the 83 unknown buyers.

Draft positions for 2019-2025 are already on disk, so consensus can be rebuilt for those years. Yahoo's prices for them are not.

Run it: `BUNDLE_2026=<JEG-2288 bundle> node tools/draft_inflation_test.mjs score` (then `after`), and `SEASON_TOOLS=<JEG-2288 worktree> node tools/draft_inflation_season.mjs rooms`,
`run A`, `summary A`. Tests: `tests/test_draft_inflation_rules.mjs`.
