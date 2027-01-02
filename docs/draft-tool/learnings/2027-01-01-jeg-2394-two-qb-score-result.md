## 2027-01-01 - JEG-2394: two-QB prices scored on real auctions (result)

**Result: neither new version passes, so neither should be switched on yet.**

- **The shared method halves the QB error** ($11.23 to $5.60) and is better on QBs in all 47 rooms. It misses on tight ends, and it makes one-QB
  leagues with extra flex spots worse. Verdict by the plan's wording: **Unclear**, meaning not a pass and not a fail.
- **The list swap fails.** ESPN's superflex list has the top six QBs about $25 above what rooms paid.
- **Today's prices are badly wrong here:** $8.12 too low on the average QB, about $13 on the top 20.

Rules, marks and the auctions' checksum were pushed before scoring: `2027-01-01-jeg-2394-two-qb-score-plan.md` (`6d73e1f`, `56655b8`).

### Marks

47 auctions from August 1 to September 9, 2026: 41 superflex, 6 two-QB, 10,412 sales. Dollars are in a $200 budget; RMSE is the typical error.

| Mark | Shared method | Swap |
| --- | --- | --- |
| 1. QB RMSE at least $0.50 lower than today's $11.23 | $5.60, better by $5.63 (5.01 to 6.29): **met** | $12.75, worse by $1.52 (0.19 to 2.76): **missed** |
| 2. QB average miss within $3 | +$1.01: **met** | +$6.16: **missed** |
| 2. Everyone within $1 | -$0.56: **met** | -$0.04: **met** |
| 3. RB, WR, TE each no worse | RB $1.67 and WR $3.62 better, **TE $0.81 worse: missed** | RB $1.36 and WR $2.22 better, **TE $0.94 worse: missed** |
| 4. Each kind of room better on QBs | two-QB $12.08 to $7.27, superflex $11.13 to $5.39: **met** | both worse: **missed** |
| 5. Bid to unchanged | Same in every room: **met** | Same: **met** |
| 5. One-QB leagues unchanged | Same with ESPN's spots, **moves in all 44 others: missed**, read strictly | Never runs: **met** |
| **Verdict** | **Unclear** | **Fail** |

| RMSE / average miss | Sales | Average paid | Today | Shared method | Swap |
| --- | --- | --- | --- | --- | --- |
| QB 1-6 | 282 | $30.51 | 15.64 / -13.01 | 8.09 / +1.49 | 26.22 / +24.66 |
| QB 7-20 | 658 | $16.48 | 14.30 / -12.75 | 6.46 / +1.44 | 11.30 / +7.72 |
| Other QBs | 823 | $3.69 | 4.75 / -2.73 | 3.37 / +0.50 | 3.24 / -1.43 |
| RB | 3,149 | $10.63 | 6.89 / +1.76 | 5.22 / -2.08 | 5.52 / -1.77 |
| WR | 3,912 | $9.09 | 7.46 / +2.63 | 3.84 / +0.70 | 5.23 / -0.44 |
| TE | 1,588 | $6.07 | 3.84 / -1.28 | 4.65 / -2.41 | 4.78 / -2.49 |

By kind, QBs only:

| RMSE / average miss | Today | Shared method | Swap |
| --- | --- | --- | --- |
| Two-QB, 1-6 | 17.92 / -16.06 | 8.06 / -1.52 | 23.42 / +21.51 |
| Two-QB, 7-20 | 12.14 / -9.27 | 8.22 / +4.41 | 13.49 / +9.91 |
| Two-QB, others | 4.44 / -2.60 | 4.47 / +1.74 | 3.40 / -1.00 |
| Superflex, 1-6 | 15.28 / -12.57 | 8.09 / +1.93 | 26.61 / +25.12 |
| Superflex, 7-20 | 14.59 / -13.26 | 6.16 / +1.00 | 10.95 / +7.41 |
| Superflex, others | 4.77 / -2.74 | 3.29 / +0.41 | 3.23 / -1.46 |

### Does it hold when rooms share people?

- **Shared method: yes, both ways.** Drawing whole linked groups, keeping one room per group (28 rooms), $200 rooms only, or adding June, July and other budgets
  (67 rooms): every mark comes out the same each time. The tight end miss is real too: $0.32 to $1.34 worse with linked groups.
- One room per group leaves only 4 two-QB rooms, too few to test that kind alone.
- **Swap:** it misses marks 1, 3, 4 and the QB half of 2 in every version. With one room per group, or benches of 9 or fewer, its verdict is Unclear rather than Fail. It never comes near a pass.
- People who play in two rooms with different settings can't be found in this file.

### How rooms split QB money

| QB dollars above $1 | Per team | Top 6 | 7 to 20 | Rest |
| --- | --- | --- | --- | --- |
| Superflex rooms paid | $41 | 40% | 49% | 10% |
| Two-QB rooms paid | $36 | 55% | 42% | 4% |
| Shared method, superflex | $50 | 35% | 47% | 18% |
| Swap, superflex | $64 | 47% | 49% | 5% |

- **ESPN and our method each had part of it.** The shared method was marked down for not matching ESPN's stars. Rooms don't pay ESPN's prices.
- **Rooms with short benches pay more for stars.** With benches of 9 or fewer the top six took 50% of QB money; with deeper benches, 35%. The total hardly moved ($41 and $40 a team).
  Those rooms also differ in flex spots and scoring, so the bench may not be the cause.
- The "paid" rows are each room's own dearest QBs. The scores above use the experts' order, so the two don't line up exactly.

### Why the shared method missed

`why` mode, written after the marks. Nothing was changed and rescored.

- **It takes the QB money from the wrong players.** Share of all money above $1, in rooms with benches of 9 or fewer:

  | | QB | RB | WR | TE |
  | --- | --- | --- | --- | --- |
  | Today | 7.4% | 39.8% | 46.1% | 6.7% |
  | Rooms paid | 22.7% | 35.1% | 35.1% | 7.1% |
  | Shared method | 29.2% | 27.6% | 38.4% | 4.8% |

  Rooms pay for QBs mostly out of WRs and leave TEs alone. The method cuts RBs and TEs hardest.
- **In ordinary rooms it is worse on RBs too.** With benches of 9 or fewer (23 rooms) the RB error is $1.50 higher than today's (0.71 to 2.28) and the TE error $2.13
  higher. Deep-bench rooms hide the RB miss in the main score. Most leagues using this tool look like the ordinary rooms.
- **Tight end bonuses are not the cause.** In the 17 rooms with no bonus the TE error is still $1.20 higher.
- **Extra flex spots push the wrong way.** In one-QB rooms with two or more flex spots the method makes RBs, WRs and TEs each worse than today.
  Squared error over all 48 one-QB rooms is higher by 7.07 to 15.37.

### What to do next: a new plan, not a tweak

1. **Keep the QB part of the shared logic.** Change only the QB and superflex spots, so one-QB leagues can't move. That also settles mark 5.
2. **Rework how the other positions pay for it.** Design that on these 2026 rooms, which are now seen. Any score on them is a design aid, not evidence.
3. **Test it on the 508 auctions from 2023 to 2025,** set aside before this scoring and never priced. Fix the method, inclusion rules and marks first. Add one mark: ordinary rooms
   (bench of 9 or fewer) no worse on each position. Use each season's own one-QB list; ESPN serves 2023 to 2025. Projections and ranks for those seasons still need checking.
4. **Use if it passes:** Should sell in two-QB and superflex leagues only. Trade charts are a separate test.

**Don't ship the swap,** even as a stopgap: on QBs it is worse than what we have.

### Limits

- Lists are from the end of 2026 and after the draft season, ranks and projections from September 10 and 11. They know more than an early August room did.
- **Six two-QB rooms.** Enough for the plan's mark, thin for anything finer.
- Half the rooms have benches over 9, and 27 of 47 have 10 teams.
- 58 sales of fringe or retired players had no match ($62 in all, $3 at most). Counting them at $1 changes nothing.
- **Fixed after the first scoring:** one of the 49 one-QB rooms had gained a superflex spot after its draft, so it left that side check. No two-QB room had, and no mark moved.

### To run it again

The top of `tools/draft_two_qb_score.mjs` has the commands (under two minutes). Inputs, checksums and output are in `~/code/draft-private-data/jeg2394/`, which is the only copy.

### Lesson

Check a method against what people paid before marking it down for disagreeing with an expert list. And score ordinary rooms apart from odd ones: the average hid the RB miss.
