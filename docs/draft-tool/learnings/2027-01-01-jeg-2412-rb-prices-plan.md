## 2027-01-01 - JEG-2412: running back prices in Should sell (plan, written before the test auctions were opened)

**Status:** the live gap is confirmed on the design rooms. One fix is fixed here and will be scored once: `pricesByPosition` in
`app/shared-value/position-prices.js`. It is switched off and nothing calls it. Nothing on the board changes.

### 1. The live board does rate RBs too low

34 design rooms from 2025 and 2026, 5,252 sales, priced with the board's own code and both its lists. Dollars are in a $200 budget.

| | Money above $1: paid | Should sell | Gap in points (95%) | Average miss (95%) | Typical error |
| --- | --- | --- | --- | --- | --- |
| QB | 6.6% | 7.6% | 1.0 (-0.2 to 1.8) | 0.92 (-0.32 to 1.87) | 4.77 |
| **RB** | **42.5%** | **38.2%** | **-4.3 (-5.1 to -3.3)** | **-1.83 (-2.23 to -1.33)** | 5.75 |
| WR | 43.8% | 47.3% | 3.5 (2.2 to 5.1) | 0.94 (0.55 to 1.41) | 5.33 |
| TE | 7.1% | 7.0% | -0.1 (-0.8 to 0.3) | -0.25 (-0.85 to 0.21) | 4.24 |

- **Smaller than the 7 points first reported,** because that used FantasyPros alone. FantasyPros alone misses by 7.1 here too.
- **Every cut of two or more rooms shows it:** 2025 -3.9, 2026 -4.7; full PPR -4.3 (27 rooms), half PPR -4.5 (7); bench of 5 or fewer -5.2, 6 to 9 -3.6.
- **It is in the middle and the top.** By what Should sell said: RBs at $30 or more run $2.76 low, $15 to $30 $3.64 low, $5 to $15 $2.36 low, under $5 about $0.50 low.
  WRs at $30 or more run $3.88 high.

### 2. The cause: FantasyPros' order across positions, used as if it were prices

| Share of money above $1 | RB 2025 | RB 2026 | WR 2025 | WR 2026 |
| --- | --- | --- | --- | --- |
| FantasyPros' order, on ESPN's dollars | 34% | 36% | 51% | 50% |
| ESPN's own prices | 39% | 44% | 47% | 44% |
| Design rooms paid (average room) | 41% | 45% | 43% | 44% |

- **The list.** FantasyPros' experts put RBs later than ESPN, real snake drafts (FFC: 39% in 2025) and auction rooms do. That is about two thirds of the gap.
- **The averaging passes half of it on.** ESPN alone misses by 1.5 points, FantasyPros alone by 7.1, and the board lands between.
- **Not the dollar curve.** ESPN's own 2025 ranks put through the same rank-to-dollar step give back ESPN's own split exactly.
- **Not scoring.** The gap is the same in full and half PPR. Rooms give RBs 41% to 42% either way.
- **Not the lineup.** Rooms with one, two or three flex spots, or two or three WRs, give RBs 38% to 44% (one odd room: 36%).
- **Not fixed by DDF's own split.** Our projections give RBs 35% and WRs 54%, further off than the board, and swing with the projection source. Tried and worse.

### 3. The method

DDF's value logic never prices a player by his place on one list of everybody. He is worth what his points add at his own position, from that position's
own curve. Do the same with the published prices:

1. FantasyPros says who is the 12th running back. ESPN's list says what its 12th running back costs. He gets that price.
2. Everything after that is as today: starting dollars, the 50/50 average with ESPN, rivals' money and open spots.

- **Fitted numbers: none.** The dollars ESPN's list gives each position are dealt out again inside it, so the total can't move.
- **It follows the lists.** If next year's ESPN list moves money to WRs, so does Consensus.
- **What it costs:** the split between positions now comes from ESPN alone. FantasyPros still sets half the order within each position.
- **Scope:** one-QB leagues of 10 teams or more. Bid to keeps today's input, including for players with no projection.

**Variants tried on the design rooms: 5.** This one; ESPN alone in both places; this one without ESPN's own list beside it; FantasyPros' list moved to DDF's split; both lists
moved to DDF's split. This had the lowest error overall, so its design numbers flatter it.

| Design rooms, typical error | QB | RB | WR | TE | All |
| --- | --- | --- | --- | --- | --- |
| Today | 4.77 | 5.75 | 5.33 | 4.24 | 5.29 |
| **By position (this plan)** | 4.66 | 5.50 | 5.04 | 4.24 | 5.06 |
| ESPN alone | 4.72 | 5.92 | 5.28 | 4.14 | 5.32 |
| By position, without ESPN beside it | 4.62 | 5.55 | 5.11 | 4.50 | 5.14 |
| FantasyPros at DDF's split | 5.02 | 5.50 | 5.74 | 4.86 | 5.47 |
| Both at DDF's split | 6.19 | 6.18 | 6.99 | 6.86 | 6.61 |

**Still wrong after it:** RBs stay $0.79 low on average and 1.5 points short, because ESPN's own list is a little low too. I didn't chase that.

### 4. Which auctions

One-QB Sleeper auctions, full redraft, August 1 to that season's first game. Same rules as the two-QB score: 10 to 14 teams, no keepers, $150 to $300, normal scoring, no defensive
players, every team spending at least half. That leaves 193 of the 288 one-QB auctions.

| | Design | **Test** | Reserved for JEG-2372 |
| --- | --- | --- | --- |
| Rooms | 67 | **77** | 49 |
| 2023 / 2024 / 2025 / 2026 | 18 / 15 / 17 / 17 | 22 / 17 / 19 / 19 | 13 / 12 / 12 / 12 |
| Half PPR | 13 | 14 | 11 |
| Linked groups, biggest | 24, 10 rooms | 28, 11 rooms | 21, 7 rooms |
| Checksum of all auction IDs held | `6ba6c2c2` | `0b904748` | `79410895` |

- **Split before any price was read,** seed 2412, whole linked groups only. `state.json` starts `7aa9f6bd`; `split.json` `23662de5`. The code refuses to open the reserved set.
- **Linked rooms:** the crawl read one person's auctions at a time, so neighbouring rooms in its order count as linked, and so do rooms with the same unusual scoring. The old
  settings rule can't be used here: stock scoring joins 134 strangers' rooms. Rooms with the very same common settings can therefore sit in two sets, and a version without them is reported.
- **Not fully fresh.** Average shares by position for most of these rooms were seen on JEG-2394. That is how the gap was found, so the test can confirm the gap only weakly. No
  player's price, error or price under this method has been seen for a test room.

**Lists.** FantasyPros PPR, saved weekly, the newest from before the room's day. ESPN's own list for 2025 and 2026, both of which match FantasyPros' order from just before the season best (0.96 to 0.97).

- **Half PPR:** the board uses FantasyPros' half-PPR list. We have it only for September 10, 2026, so 2026 half-PPR rooms use that one and earlier seasons use the PPR list.
- **2023 and 2024:** ESPN's lists were overwritten, so real snake drafts from the last week of August (FFC) stand in for ESPN's order. That is not the live board.

### 5. Marks

Every QB, RB, WR and TE sale is priced just before it happened. 95% intervals from 2,000 draws of whole linked groups. Marks use the 38 rooms of 2025 and 2026 unless they say otherwise.

1. **RB typical error at least $0.15 lower,** interval below zero, **all 77 rooms.** And lower in the 38 rooms on the board's own lists.
   Why $0.15: removing the whole average miss would cut the error by about $0.30, because the rest is rooms disagreeing. This asks for half.
2. **RB average miss at least $0.50 smaller,** interval below zero. Half a dollar is what changes the whole-dollar price shown for half the players.
3. **QB, WR and TE each no worse.**
4. **Ordinary rooms (bench of 9 or fewer): QB, RB, WR and TE each no worse.**
5. **Total money unchanged:** within $1 in every room.
6. **Bid to unchanged** for every player, at the start and halfway.

**"No worse"** means typical error up by $0.10 at most, and not clearly above zero. I allow $0.10 (about 2%) because TE prices barely move, so with no margin that mark is a coin flip.
The result with no margin is shown beside it. **Missed** means the interval rules the mark out; for "no worse", that it is wholly above zero. Anything between is **unclear**.

**Verdict:** pass if every mark is met, fail if any is missed, otherwise unclear. Rooms drawn singly, one room per group, each season, each scoring type and no settings twins are
reported and don't decide. No tuning and no rescoring.

### 6. Chance of seeing a useful gain

Drawing test sets of 77 rooms from the design rooms: RB error 95%, RB miss 100%, QB 96%, WR 100%, TE 93% (90% in ordinary rooms), **every mark 83%.** That assumes the test rooms look like the
design rooms, which flatters it. On the 38 rooms alone the $0.15 mark would be met about 60% of the time, which is why it uses all 77.

**Where I expect trouble:** QBs in 2025, $0.15 worse on the design rooms, and $0.26 worse with one room per group.

### 7. Use if it passes

Consensus and Should sell in one-QB auctions, behind a switch, as its own change, after Jeremy says yes. Trade charts and two-QB leagues need their own tests.

### To run it

The top of `tools/draft_rb_prices.mjs` and `tools/draft_one_qb_split.mjs`. Checks on made-up rooms: `tests/test_draft_rb_prices.py`.
