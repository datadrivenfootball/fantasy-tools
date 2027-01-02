## 2027-01-01 - JEG-2394: two-QB prices, version 2 (result)

**Result: fail, on one mark. Keep it switched off.** On 157 auctions from 2023 to 2025 that nobody had priced, version 2 cuts the QB error from $12.61 to $7.12 and is better
overall on every position. But in ordinary rooms (bench of 9 or fewer) it is $0.34 worse on RBs, and the plan said no position may be worse there.

Method, rooms and marks were pushed first (`d4e5a62`, `2027-01-01-jeg-2394-two-qb-v2-plan.md`). Scored once. Nothing was changed afterwards.

### Marks

RMSE in a $200 budget, 33,463 sales. Negative change is better.

| Mark | Today | Version 2 | Change (95%) | |
| --- | --- | --- | --- | --- |
| 1. QB at least $0.50 lower | 12.61 | 7.12 | -5.49 (-5.98 to -4.98) | **Met** |
| 2. QB average miss within $3 | -9.40 | -0.33 | (-0.79 to 0.13) | **Met** |
| 2. Everyone within $1 | -0.07 | -0.44 | (-0.49 to -0.40) | **Met** |
| 3. RB | 6.55 | 5.23 | -1.32 (-1.66 to -0.99) | **Met** |
| 3. WR | 9.49 | 4.98 | -4.51 (-4.74 to -4.26) | **Met** |
| 3. TE | 4.75 | 3.64 | -1.11 (-1.28 to -0.93) | **Met** |
| 4. QBs in superflex rooms (149) | 12.36 | 6.68 | -5.69 (-6.13 to -5.22) | **Met** |
| 4. QBs in two-QB rooms (8) | 17.91 | 14.48 | -3.43 (-6.68 to -0.96) | **Met**, few rooms |
| 5. Bid to unchanged; one-QB leagues unchanged | | | 0 of 157 rooms and 0 of 145 moved | **Met** |
| 6. Ordinary rooms (79): QB | 14.24 | 9.02 | -5.22 (-6.02 to -4.46) | **Met** |
| 6. Ordinary rooms: RB | 5.97 | 6.31 | **+0.34 (0.03 to 0.64)** | **Missed** |
| 6. Ordinary rooms: WR | 9.38 | 5.66 | -3.72 (-4.10 to -3.33) | **Met** |
| 6. Ordinary rooms: TE | 4.82 | 4.37 | -0.45 (-0.74 to -0.18) | **Met** |

### By season, kind and linked rooms

| Change in RMSE | Rooms | QB | RB | WR | TE | RB, ordinary rooms |
| --- | --- | --- | --- | --- | --- | --- |
| 2023 | 47 | -7.73 | -2.11 | -5.19 | -1.60 | +0.10 (-0.78 to 0.83) |
| 2024 | 54 | -4.65 | -0.85 | -4.30 | -0.88 | +0.30 (-0.12 to 0.73) |
| 2025 | 56 | -4.14 | -1.10 | -4.21 | -0.90 | +0.57 (0.13 to 1.01) |
| Superflex | 149 | -5.69 | -1.48 | -4.57 | -1.16 | +0.28 (-0.06 to 0.61) |
| Two-QB | 8 | -3.43 | **+1.19** | -3.42 | -0.08 | +0.84 (0.50 to 1.13) |
| Linked groups drawn (79) | 157 | -5.49 | -1.32 | -4.51 | -1.11 | +0.34 (0.02 to 0.63), missed |
| One room per linked group | 79 | -5.36 | -1.01 | -4.37 | -0.99 | +0.25 (-0.16 to 0.65), unclear |
| Without leagues set up like a 2026 room | 142 | -5.52 | -1.43 | -4.55 | -1.16 | +0.43 (0.08 to 0.77), missed |

Every other mark is met in every row where it can be tested, except RBs in two-QB rooms. One room per group leaves too few two-QB rooms to test.

### Why RBs missed (looked at after the marks)

**The one-QB list is too low on RBs before any QB is added.** Share of money above $1:

| | QB | RB | WR | TE |
| --- | --- | --- | --- | --- |
| One-QB rooms, 2023 to 2025 (145): list | 9.5% | 32.4% | 51.6% | 6.5% |
| One-QB rooms: paid | 9.7% | **39.9%** | 42.6% | 7.9% |
| Ordinary two-QB rooms: today | 9.9% | 32.5% | 51.0% | 6.5% |
| Ordinary two-QB rooms: version 2 | 27.2% | **25.9%** | 40.3% | 6.6% |
| Ordinary two-QB rooms: paid | 25.8% | **33.0%** | 34.0% | 7.2% |

- **The QB step is about right.** It gives QBs 27.2% where rooms paid 25.8%.
- **The RB gap is the same 7 points with one QB or two.** Today's RB price looks fine in two-QB rooms because two mistakes cancel: the list is low on RBs, and nothing is taken out for QBs. Version 2 fixes only the second.
- **Scoring may matter.** The RB miss is +$0.72 in the 16 half-PPR rooms and +$0.24 (not clear) in the 63 full-PPR ones. The saved lists are PPR only, which may rate RBs lower than a half-PPR list would.
- **The board averages two lists, the test had one.** With ESPN's 2025 list added, RBs in ordinary rooms come out $0.34 better (-0.80 to 0.12). That is one season and was not the deciding score.

### What else it shows

- **The top six QBs are still $7.52 too low** (today: $13.93). QBs 7 to 20 are right on average, and the rest are $1.56 too high.
- **Tight ends were the mark I expected to miss,** and they passed.

### What would come next

- The next step is the list, not the QB method: how one-QB lists split money between RBs and WRs. That would change one-QB leagues too, so it is a separate question with its own plan.
- These 157 auctions are now seen. A later version can be designed on them, but not proved on them.

### Limits

- Eight two-QB rooms, and their QB error is still $14.48.
- Rooms share people, and people who play under different settings can't be found.
- The 2023 projections are from September 6 and 2024's have no exact date. They only shape each position.
- 47 sales of fringe players had no match ($63 in all, $7 at most).

### Lesson

Check a list against one-QB rooms before blaming the step that adds a QB. And check the date of a past-season list: ESPN overwrites its own during the season.
