## 2027-01-01 - JEG-2412: running back prices, version 2, quarterbacks left alone (result)

**Pass, for full PPR. Every mark is met on 108 new auctions that nobody had priced. Half PPR is left out: tight ends got $0.30 worse there, and the plan said that limits a pass to full PPR.**

Should sell gets closer to what rooms pay: RB, WR and TE error falls from $5.20 to $5.01, and the RB average miss from $1.50 low to $0.54 low. QB prices don't move.
It stays switched off until Jeremy says yes. Method, rooms' rules and marks were pushed first (`f49cdaf27`, `2027-01-01-jeg-2412-rb-prices-v2-plan.md`). Scored once. Nothing was changed afterwards.

### Rooms

| | Test | New, reserved for JEG-2372 | Left out, linked to used rooms |
| --- | --- | --- | --- |
| Rooms | **108** | 41 | 103 |
| 2023 / 2024 / 2025 / 2026 | 21 / 22 / 25 / 40 | 6 / 9 / 10 / 16 | 21 / 18 / 35 / 29 |
| With both of the board's own lists | **65** | 26 | 64 |
| Half PPR | 20 | 6 | 24 |
| Linked groups, biggest | 68, 4 rooms | 8, 12 rooms | 7, 55 rooms |
| Checksum of all auction IDs held | `26ac95b5` | `9453e5a4` | `6fb70626` |

`state.json` starts `ac79dd6a`. No test room is in version 1's file or shares a linked group with another set. Neither reserve was opened.

### Marks

Typical error in a $200 budget, 2025 and 2026 unless it says otherwise. Negative change is better.

| Mark | Rooms | Today | New | Change (95%) | |
| --- | --- | --- | --- | --- | --- |
| **1. Main: RB, WR and TE error $0.15 lower** | 65 | 5.20 | 5.01 | **-0.18 (-0.24 to -0.14)** | **Met** |
| 2. RB average miss $0.50 smaller | 65 | -1.50 | -0.54 | -0.95 (-1.06 to -0.87) | **Met** |
| 3. RB no worse | 65 | 5.77 | 5.67 | -0.10 (-0.25 to 0.05) | **Met** |
| 3. WR no worse | 65 | 5.07 | 4.77 | -0.31 (-0.38 to -0.24) | **Met** |
| 3. TE no worse | 65 | 3.79 | 3.76 | -0.03 (-0.10 to 0.04) | **Met** |
| 4. RBs 13 to 24 no worse | 65 | 6.22 | 5.76 | -0.47 (-0.69 to -0.25) | **Met** |
| 5. Bench 6 to 9: RB | 27 | 5.05 | 5.07 | +0.02 (-0.20 to 0.24) | **Met** |
| 5. Bench 6 to 9: WR | 27 | 4.65 | 4.31 | -0.34 (-0.44 to -0.24) | **Met** |
| 5. Bench 6 to 9: TE | 27 | 3.97 | 3.91 | -0.06 (-0.16 to 0.04) | **Met** |
| 6. Bench 5 or fewer: RB | 33 | 6.40 | 6.03 | -0.37 (-0.50 to -0.25) | **Met** |
| 6. Bench 5 or fewer: WR | 33 | 4.95 | 4.75 | -0.20 (-0.29 to -0.11) | **Met** |
| 6. Bench 5 or fewer: TE | 33 | 3.49 | 3.50 | +0.01 (-0.09 to 0.11) | **Met** |
| 7. 2023, RB, WR and TE | 21 | 5.97 | 5.77 | -0.20 (-0.26 to -0.14) | **Met** |
| 7. 2024, RB, WR and TE | 22 | 5.96 | 5.52 | -0.44 (-0.58 to -0.32) | **Met** |
| 7. 2025, RB, WR and TE | 25 | 5.15 | 5.02 | -0.13 (-0.21 to -0.08) | **Met** |
| 7. 2026, RB, WR and TE | 40 | 5.23 | 5.01 | -0.22 (-0.29 to -0.15) | **Met** |
| 8. Money, QB prices and Bid to unchanged | 108 | | | $0.00; 0 of 2,236 QB sales; 0 rooms | **Met** |

Drawn singly, with one room per group, or without settings twins, every mark is also met.

### Code fixed after review (2027-01-01): same prices, same verdict

Codex found two faults on PR 2972. Both are fixed, and the plan, marks and rules are as they were. This is not a second score.

- **A QB could lose his price, or gain one, in a tie for the room's last spot.** The board prices only as many players as the room has spots, and breaks a tie by name. Reproduced on made-up players, where a QB
  went from $7.60 to no price. `pricesKeeping` now takes the number of spots and keeps every QB as he is today.
- **Mark 8 was printed but didn't count towards the verdict.** Now it does: a change in total money, any QB's price or any Bid to fails it. The result is still a pass.
- **The same 108 rooms priced again, into a new file: all 17,505 rows are identical,** and so is every other mark. The first file is untouched.
- **The first QB check covered sold players only.** Checked now for every QB on the board, 10,302 in the 108 rooms: none gained or lost a price and no QB's Should sell moved, with the old code or the new one,
  before the first sale. With the new code it also holds halfway through. Only 1 room has more listed players than spots, and its cut does fall on a tie, but no QB was moved by it.

### Before and after by position

| | Money above $1: paid | Today | New | Average miss today (95%) | Average miss, new (95%) |
| --- | --- | --- | --- | --- | --- |
| QB | 7.4% | 7.5% | 7.5% | 0.03 (-0.58 to 0.61) | the same |
| RB | 42.3% | 38.5% | 41.1% | -1.50 (-1.81 to -1.18) | -0.54 (-0.83 to -0.26) |
| WR | 43.2% | 47.0% | 44.6% | 1.06 (0.84 to 1.29) | 0.35 (0.12 to 0.58) |
| TE | 7.1% | 7.0% | 6.7% | -0.14 (-0.50 to 0.19) | -0.44 (-0.79 to -0.11) |

Players priced at $5 and up move by $1.41 on average, and about half of them by $1 or more.

### What is weaker than the verdict sounds

- **Half PPR TEs: 4.19 to 4.49, +0.30 (0.18 to 0.45), 11 rooms in 7 groups.** The old rooms showed the same (+0.23). Most of it is the second TE on the list, who moves up. RBs (-0.25) and WRs (-0.20) got better there.
- **Most of the error gain is WRs.** RB prices are much closer on average, but the RB error gain alone isn't proven (-0.10, -0.25 to 0.05), and in 2025 it is +0.09 (-0.12 to 0.29).
- **The top 12 RBs' error doesn't improve** (9.66 to 9.69), though their average miss goes from $2.08 low to $0.49 high.
- **RBs 13 to 24 are still $1.27 low** (today $3.04), and the top 12 WRs $3.06 high (today $4.93).
- **The gain is small beside how much rooms disagree:** $0.18 of a $5.20 error. The interval on the main mark allows $0.14.

### Limits

- Linked rooms are found from the search order and unusual scoring. People in rooms found far apart can't be seen, and everyone was reached through other auction leagues.
- FantasyPros' half-PPR list is the September 10, 2026 one for every 2026 room; 2025 half-PPR rooms use the PPR list. ESPN's prices are its PPR list everywhere. That may be why half PPR behaves differently. Not tested.
- ESPN's 2025 and 2026 lists were saved after their seasons began. Both versions see the same ones.
- 76 sales of fringe players had no match ($131 in all).

**Also after review, 2027-01-01:** a mark with no sales used to be left out of the verdict. It now counts as unclear. All 19 marks had sales here, so the verdict is the same: pass, full PPR only.

### What would come next

1. Jeremy's yes or no on using it in full-PPR, one-QB auctions of 10 teams or more, behind a switch, as its own change.
2. Half PPR needs a dated half-PPR list for both sources before another plan. These 108 rooms are now seen and can't prove it.
3. Test this list step followed by the two-QB step (JEG-2394), whose one failed mark came from the same RB gap.

### Lesson

Fix a list only at the positions where the other list is wrong, and hand out the same dollars again instead of scaling. Then the rest of the board can't move, and there is less to test.
