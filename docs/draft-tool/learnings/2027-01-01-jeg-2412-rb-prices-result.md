## 2027-01-01 - JEG-2412: running back prices in Should sell (result)

**The live board does rate RBs too low: about 4 points of a room's money, $1.73 per RB. The fix tested here fails, because it makes QBs $0.21 worse. Keep it switched off.**

It does what it was built for: the RB average miss falls from $1.73 to $0.66, the RB error from $5.51 to $5.27, and WRs improve too. Method, rooms and marks were pushed first
(`e8871ef48`, `2027-01-01-jeg-2412-rb-prices-plan.md`). Scored once. Nothing was changed afterwards.

### The gap, on rooms kept unseen

38 test rooms from 2025 and 2026, 6,144 sales, the board's own two lists. The 34 design rooms said the same (RB -4.3 points, -$1.83).

| | Money above $1: paid | Today | New | Average miss today (95%) | Average miss, new (95%) |
| --- | --- | --- | --- | --- | --- |
| QB | 7.5% | 7.8% | 7.2% | 0.19 (-0.52 to 0.76) | -0.44 (-0.95 to -0.04) |
| **RB** | **42.0%** | **38.0%** | 40.8% | **-1.73 (-2.01 to -1.35)** | -0.66 (-0.92 to -0.46) |
| WR | 43.2% | 47.1% | 45.1% | 1.09 (0.86 to 1.38) | 0.44 (0.16 to 0.84) |
| TE | 7.2% | 7.1% | 6.8% | -0.17 (-0.78 to 0.28) | -0.46 (-1.09 to 0.01) |

These rooms' average shares had been seen before on JEG-2394, so this confirms the gap only weakly. The prices and errors had not been seen.

### Marks

Typical error in a $200 budget. Negative change is better. Linked groups drawn, which decides.

| Mark | Today | New | Change (95%) | |
| --- | --- | --- | --- | --- |
| 1. RB error $0.15 lower, all 77 rooms | 5.93 | 5.69 | -0.24 (-0.42 to -0.07) | **Met** |
| 1. RB error lower, 2025 and 2026 | 5.51 | 5.27 | -0.24 (-0.41 to -0.01) | **Met** |
| 2. RB average miss $0.50 smaller | -1.73 | -0.66 | -1.06 (-1.26 to -0.81) | **Met** |
| 3. QB no worse | 4.28 | 4.49 | **+0.21 (0.03 to 0.43)** | **Missed** |
| 3. WR no worse | 5.32 | 5.04 | -0.28 (-0.36 to -0.19) | **Met** |
| 3. TE no worse | 3.65 | 3.68 | +0.03 (-0.06 to 0.16) | **Met**; unclear with no margin |
| 4. Ordinary rooms: QB | 4.40 | 4.55 | **+0.16 (0.00 to 0.39)** | **Missed**, just |
| 4. Ordinary rooms: RB | 5.46 | 5.12 | -0.34 (-0.45 to -0.18) | **Met** |
| 4. Ordinary rooms: WR | 5.03 | 4.79 | -0.24 (-0.31 to -0.15) | **Met** |
| 4. Ordinary rooms: TE | 3.60 | 3.61 | +0.01 (-0.08 to 0.16) | **Met**; unclear with no margin |
| 5. Total money unchanged | | | $0.00 in all 77 rooms | **Met** |
| 6. Bid to unchanged | | | 0 players in 77 rooms | **Met** |

### By season, scoring and linked rooms

| Change in typical error | Rooms | QB | RB | WR | TE |
| --- | --- | --- | --- | --- | --- |
| 2025 | 19 | +0.24, missed | **+0.01 (-0.26 to 0.22)** | -0.27 | +0.08 |
| 2026 | 19 | +0.16, unclear | -0.50 (-0.61 to -0.40) | -0.30 | -0.02 |
| Full PPR | 31 | +0.23, missed | -0.26 | -0.29 | 0.00 |
| Half PPR | 7 | +0.07 | -0.15 | -0.23 | **+0.19, missed** |
| Rooms drawn singly | 38 | +0.21, missed | -0.24 | -0.28 | +0.03 |
| One room per linked group | 18 | +0.29, missed | -0.15 | -0.23 | +0.04 |
| No settings twin in the design rooms | 26 | +0.14, unclear | -0.19 | -0.29 | +0.01 |
| 2023 and 2024, real drafts standing in for ESPN | 39 | -0.14 | -0.24 | -0.37 | -0.08 |

**The RB gain on the board's own lists is all from 2026.** In 2025 the average miss shrank ($1.40 to $0.61) but the error didn't, though the design rooms showed a small gain that year (-0.11).

### Why QBs missed (looked at after the marks)

| QB, by place on the consensus list | Paid | Today: miss / error | New: miss / error |
| --- | --- | --- | --- |
| 1 to 3 | $28.84 | -0.99 / 6.95 | **-2.70 / 7.64** |
| 4 to 6 | $15.55 | 0.00 / 5.22 | -0.20 / 5.36 |
| 7 to 12 | $4.67 | 0.74 / 3.63 | 0.36 / 3.70 |
| 13 to 20 | $2.23 | 0.60 / 3.22 | -0.18 / 3.21 |

- **ESPN's list is too cheap on the top three QBs.** FantasyPros ranks them higher, and averaging the two came out close. Giving FantasyPros' QBs ESPN's QB prices removes that help.
- So the cure for RBs (trust ESPN's split between positions) is wrong for QBs. ESPN's split is close on RBs, WRs and TEs, not on star QBs.
- The plan named QBs in 2025 as the likely trouble, from the design rooms.

### What would come next

- **The RB and WR part works and is worth another plan:** the same step for RBs, WRs and TEs, with QBs left where today's board has them. That has not been scored, here or on the design rooms.
  Picking it now, after seeing these marks, means these 77 rooms can't prove it.
- **It needs unseen rooms.** Left: the 49 reserved for the price range (JEG-2372), or a new crawl. 24 of the 49 are from 2025 and 2026, which is thin.
- **RBs 13 to 24 stay $1.99 low** even with the fix (today $3.91). That is the biggest miss left, and it is in ESPN's own prices.

### Limits

- Two seasons have the board's real pair of lists, and only 7 of those test rooms are half PPR.
- FantasyPros' half-PPR list is the September 10, 2026 one for every 2026 room, and 2025 half-PPR rooms use the PPR list.
- ESPN's 2025 and 2026 lists were saved after their seasons began. Both match the order from just before kickoff, so August rooms are priced with a slightly later list. Both versions see the same one.
- Linked rooms come from the order the crawl found them. People in two rooms found far apart can't be seen.
- 102 sales of fringe players had no match ($142 in all).

### Lesson

An average of two lists can hide opposite mistakes, one at each position. Before changing one list, check each position and the top few players, not just the position that looks wrong.
