## 2027-01-01 - JEG-2412: running back prices, version 2, quarterbacks left alone (plan, written before any new auction was priced)

**Status:** one method, the rooms' rules and the marks are fixed here, to be scored once. The method is `pricesKeeping` in `app/shared-value/position-prices.js`.
It is switched off and nothing calls it. Version 1 failed on QBs: `2027-01-01-jeg-2412-rb-prices-result.md`.

**Seen before writing this:** version 1's 144 design and test rooms, in full. Of the new auctions: settings, dates, team spending and counts from an unfinished copy of
the search. No sale price, no miss.

### 1. The method

The board averages two lists. ESPN's has its own prices. FantasyPros' is only an order, so today the player it ranks 20th gets ESPN's 20th highest price. This changes the FantasyPros half only:

1. **QBs keep exactly the dollars they have today.**
2. **RBs, WRs and TEs line up by what ESPN charges for their place at their own position.** FantasyPros says who is the 12th RB; ESPN says what a 12th RB costs, and so where he stands beside the WRs and TEs.
3. **They take the dollars the QBs left, highest first.** These are the same dollars as today, given to different players.

- **The total can't move,** and neither can a QB: nothing is scaled, so the room's money, the opening dollars added to every price and the number of priced players are the same as today.
- **Ties** go to the player FantasyPros ranks higher. A player past the end of ESPN's list at his position comes after everyone on it.
- **No percentage, band or fitted number.** It follows the two lists and DDF's rule that a player is priced from his own position's curve.
- **Why QBs are left out:** ESPN is too cheap on the top three QBs and FantasyPros corrects it. ESPN's split between RB, WR and TE is close to what rooms pay. Version 1's rooms taught us that, so they can't prove it.
- **Bid to** keeps today's input.

**Variants tried on the old rooms: this one only.** It was written down from the logic above and run once.

### 2. On the 72 old rooms with the board's own lists (design, not evidence)

| | Money above $1: paid | Today | New | Average miss, today to new | Typical error, today to new | Change (95%) |
| --- | --- | --- | --- | --- | --- | --- |
| QB | 7.1% | 7.7% | 7.7% | 0.52 to 0.52 | 4.51 to 4.51 | none |
| RB | 42.2% | 38.1% | 40.6% | -1.78 to -0.81 | 5.62 to 5.39 | -0.23 (-0.37 to -0.07) |
| WR | 43.5% | 47.2% | 44.9% | 1.02 to 0.30 | 5.32 to 5.05 | -0.27 (-0.34 to -0.20) |
| TE | 7.2% | 7.0% | 6.7% | -0.21 to -0.54 | 3.92 to 3.95 | +0.03 (-0.05 to 0.10) |

- RBs 13 to 24: error 6.58 to 5.86, average miss -3.74 to -2.03. They would still be priced too low.
- **Where I expect trouble: TEs, mostly in half PPR.** In the 14 old half-PPR rooms TEs got $0.23 worse (0.10 to 0.34).

### 3. Which auctions

- **New:** not in version 1's file. The same search carried on from where it stopped. Once it says DONE, the file is copied, its checksum recorded, and only the copy is used.
- **Same rules as version 1:** one QB, full redraft, August 1 to that season's first game, 10 to 14 teams, no keepers, $150 to $300, normal scoring, no defensive players, every team spending at least half.
- **Linked rooms:** version 1's rule (one person's run of auctions, or the same unusual scoring), worked out over old and new auctions together. New rooms linked to version 1's design or test rooms are left out.
- **Reserved for JEG-2372:** new rooms linked to its 49 reserved ones, then whole groups in an order drawn with seed 24122, to about 20% in each season and scoring type. 20% because 49 are
  already kept, and the test needs the rest for TEs. The code won't open them. The 49 are not opened either.
- **The split reads no player's price.** It runs after this plan is pushed.
- **Dry run on the unfinished copy:** 77 test rooms in 49 groups (43 with both of the board's lists), 27 reserved, 70 left out as linked. The final numbers will be a little higher and go in the result.
- **Lists:** version 1's, from before each room's day. **2025 and 2026 have both of the board's own lists and count most.** For 2023 and 2024 real snake drafts stand in for ESPN's order.

### 4. Marks

Every RB, WR and TE sale is priced just before it happened, in a $200 budget. 95% intervals from 2,000 draws of whole linked groups. Typical error is the root of the average squared miss.
**Marks 1 to 6 use 2025 and 2026 only.**

1. **Main: RB, WR and TE typical error, together, at least $0.15 lower,** interval below zero.
2. **RB average miss at least $0.50 smaller,** interval below zero.
3. RB, WR and TE each no worse.
4. RBs 13 to 24 no worse.
5. RB, WR and TE each no worse in ordinary rooms (bench of 6 to 9).
6. RB, WR and TE each no worse in rooms with a bench of 5 or fewer.
7. RB, WR and TE together no worse in each of 2023, 2024, 2025 and 2026.
8. Total money the same to the cent, every QB's Should sell the same, and Bid to the same for every player (at the start and halfway), in every room.

- **Why $0.15:** most of the error is rooms disagreeing with each other. Pricing each player at the average of the other rooms' sales would still miss by $4.78, against $5.26 today, so about $0.48 can be won.
  This asks for a third of it.
- **Why $0.50:** it is what changes the whole-dollar price for about half the RBs. To someone bidding, the change is $1 or more on about half the players priced at $5 and up.
- **"No worse"** is version 1's rule: up by $0.10 at most, and not clearly above zero.
- **Met, missed, unclear.** Marks 1 and 2 are missed when the whole interval falls short of the amount asked for. A "no worse" mark is missed when the whole interval is above zero. Mark 8 is met or missed. Anything else is unclear.

**Verdict:** pass if every mark is met, fail if any is missed, otherwise unclear. Scored once: no tuning, no rescoring, no rule changed afterwards.

**Reported, doesn't decide:** rooms drawn singly, one room per group, rooms with no settings twin among the used rooms, full and half PPR, each position in each season, benches over 9.

### 5. What the test can see

400 made-up test sets of the dry run's size, drawn by linked group from the old rooms:

| If the real change is | Main mark met | RB miss met | Every TE mark met | Pass | Unclear | Fail |
| --- | --- | --- | --- | --- | --- | --- |
| The same as in the old rooms | 98% | 100% | 83% to 89% each | 71% | 14% | 15% |
| Half as big | 82% | 42% | 98% or more each | 41% | 55% | 5% |
| Nothing | 0% | 0% | 100% | 0% | 0% | 100% |

- **It can find a useful gain and can't pass an empty one.** No redesign was needed for that.
- **The 15% chance of a wrong fail is all TEs,** which barely move and are few. I kept the marks, because dropping them after seeing this would hide the one place I expect harm.
- These odds assume the new rooms look like the old ones, which flatters them.

### 6. Use if it passes

- **Where:** Consensus and Should sell on the draft board, in one-QB auctions of 10 teams or more, behind a switch, as its own change, after Jeremy says yes. Bid to doesn't move.
- **Size:** on the old rooms, $1.37 on average for players priced at $5 and up. RBs up, WRs down, TEs down a little, QBs not at all.
- **Half PPR:** if RB, WR or TE is clearly worse there, a pass covers full PPR only.
- **One DDF value logic for every tool:** this is a step on the list, in `app/shared-value/`, and not a draft-board formula. It comes first and gives the corrected one-QB list. The two-QB method (JEG-2394,
  `restateForQbs`) then takes that list and re-prices it for the league's QB spots. It reads only the list's prices and its order at each position, and this step changes neither its inputs' shape nor that order.
  Its one failed mark was RBs in ordinary rooms, which traced back to this same list. The two together need their own test, and so do trade charts.

### To run it

The top of `tools/draft_rb_prices_v2.mjs`. Checks on made-up rooms: `tests/test_draft_rb_prices_v2.py`.
