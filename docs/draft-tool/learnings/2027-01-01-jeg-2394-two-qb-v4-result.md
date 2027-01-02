## 2027-01-01 - JEG-2394: two-QB prices, version 4, scored on new auctions (pass)

**Verdict: pass. Every mark is met.** Scored once, by `2027-01-01-jeg-2394-two-qb-v4-plan.md` (plan `099c91e93`; last wording `c3211d9f9`, before the search ended and before any new price was read).
Nothing ships: it stays switched off until Jeremy says yes to a change on the board.

**It is a modest pass.** QBs and WRs clearly improve on today's board. RBs and TEs are met but not proven for 2025 and 2026: they could be a little worse. QBs 1 to 6 are still $5.78 too low.

### The method, in two sentences

Correct the one-QB list as in version 3. Then move it to the league's QB spots with DDF Value by place (the trade charts and their own two-QB lists), not the value build's projections-only fallback.

### Which auctions

- **File:** a copy of the finished search (65,011 calls), SHA-256 starts `2bb1f85e2014`. The search was not extended, because the count was enough.
- **341 auctions fit the rules: 58 used, 283 shut** because they share a person or an unusual scoring with a priced room. Two of version 3's 16 unopened rooms were used. JEG-2372's reserves were not opened.
- **The rule for scoring was met:** 29 ordinary rooms from 2025 and 2026 (20 needed) in 19 linked groups (12 needed), with 57% odds of a pass (50% needed; 42% unclear, 2% fail). Only counts and seen rooms went into that decision.

| Test rooms | 2023 | 2024 | 2025 | 2026 | Linked groups |
| --- | --- | --- | --- | --- | --- |
| Ordinary (bench of 9 or fewer) | 13 | 12 | 11 | 18 | 30 |
| Bigger bench | 1 | 1 | 0 | 2 | 2 |

### The marks: ordinary rooms, version 4 against today

In a $200 budget. 95% intervals from 2,000 draws of whole linked groups.

| Mark | Rooms | Today | Version 4 | Change, or miss (95%) | Result |
| --- | --- | --- | --- | --- | --- |
| 1. QB typical error $0.50 lower | 29 | 14.22 | 7.10 | -7.12 (-7.73 to -6.44) | met |
| 2. QB average miss within $3 | 29 | -10.79 | -1.36 | -1.36 (-2.33 to -0.60) | met |
| 2. Everyone's average miss within $1 | 29 | -0.30 | -0.83 | -0.83 (-1.29 to -0.55) | met |
| 3. QBs 1 to 6, typical error $0.50 lower | 29 | 21.29 | 10.52 | -10.77 (-12.57 to -9.07) | met |
| 3. QBs 1 to 6, average miss at least halved | 29 | -19.89 | -5.78 | $4.17 under half (2.29 to 5.90) | met |
| 3. QBs 7 to 20, typical error $0.50 lower | 29 | 15.37 | 7.39 | -7.97 (-8.99 to -6.88) | met |
| 3. QBs 7 to 20, average miss within $3 | 29 | -13.23 | -1.92 | -1.92 (-3.67 to -0.27) | met |
| 4. RB no worse | 29 | 5.99 | 5.64 | -0.34 (-1.02 to 0.48) | met, not proven |
| 4. WR no worse | 29 | 7.33 | 5.01 | -2.31 (-2.94 to -1.60) | met |
| 4. TE no worse | 29 | 4.44 | 4.19 | -0.25 (-0.81 to 0.42) | met, not proven |
| 5. QB no worse, four seasons | 54 | 15.27 | 8.10 | -7.16 (-7.80 to -6.46) | met |
| 5. RB no worse, four seasons | 54 | 5.92 | 5.43 | -0.49 (-0.96 to -0.02) | met |
| 5. WR no worse, four seasons | 54 | 7.93 | 5.09 | -2.84 (-3.20 to -2.36) | met |
| 5. TE no worse, four seasons | 54 | 4.58 | 4.52 | -0.06 (-0.54 to 0.44) | met, not proven |
| 6. Room's money, Bid to, one-QB leagues | 54, 54, 144 | | | 0 moved | met |

### By position, 29 ordinary rooms of 2025 and 2026

| | Share paid | Share: today, v3, v4 | Average miss: today, v3, v4 | Typical error: today, v3, v4 |
| --- | --- | --- | --- | --- |
| QB | 24.0% | 8.5, 28.7, 23.6% | -10.79, 1.88, -1.36 | 14.22, 8.26, 7.10 |
| RB | 33.5% | 37.8, 31.1, 31.9% | 1.30, -1.78, -1.45 | 5.99, 6.00, 5.64 |
| WR | 35.9% | 46.6, 33.6, 37.2% | 3.15, -1.52, -0.39 | 7.33, 5.38, 5.01 |
| TE | 6.5% | 7.1, 6.6, 7.2% | 0.42, -0.37, 0.21 | 4.44, 4.14, 4.19 |

### Against version 3 (not part of the verdict): unclear

On the same sales, QBs (-1.16, interval -1.80 to -0.51), RBs (-0.35, -0.63 to -0.10) and WRs (-0.37, -0.72 to -0.06) are better. QBs 7 to 20 are better by $1.11, but the interval crosses zero (-2.49 to 0.28). TEs are $0.05 worse (-0.24 to 0.28).

### What weakens it

- **One room per linked group comes out unclear,** on TEs: $0.10 worse in 2025 and 2026 (-0.55 to 0.78) and $0.12 over four seasons (-0.35 to 0.57). The TE gain leans on a few groups with several rooms. Drawing rooms singly passes.
- **2023 and 2024 suit it less.** QBs 1 to 12 are about $10 to $11 too low there, and QB error is $9.12 against version 3's $8.14. Today's board is at $16.38. Those seasons use real snake drafts in place of the site's own list.
- **QBs 1 to 6 stay too low** in every season, by $4 (2026) to $12 (2023). Nothing in the value logic explains it.
- **The charts are from October 2026,** newer than every auction here. Only values by place are read, never a player's.
- **Mostly superflex:** 51 of 54 rooms. True two-QB leagues have 3, too few to judge alone.
- **Bigger benches are unclear:** 4 rooms in 2 groups. Full PPR only; half PPR was not tested.

### Corrected after scoring: how the rooms were grouped (2027-01-02, same verdict)

Codex's review of PR 2975 found that two test rooms linked only through a shut room were counted as separate groups. The plan says links run "on down the chain".
The fix links every room first, priced and shut ones included, and only then picks the test rooms. The corrected count was made before the marks were counted again.

- **Nothing was priced again.** The same 58 rooms and the same saved prices were used, so every error and average miss above stays. Only the groups, and so the intervals, changed.
- **Groups:** 17 in place of 19 for 2025 and 2026 (12 needed), and 25 in place of 30 over four seasons. The odds in the table above don't depend on these groups.
- **Verdict: still pass, every mark met.** The widest change that matters: QBs 7 to 20, average miss -3.74 to -0.09. TE 2025 and 2026: -0.87 to 0.33. RB over four seasons: -0.93 to -0.00.
- **One room per group is still unclear,** now on TEs over four seasons only ($0.09 worse, -0.43 to 0.60).

The tables above show the intervals as first scored.

### A correction to version 3's write-up

Version 3 called its 65 rooms new and unlinked. **44 of them shared a person with a room from version 1 or 2.** Its linking rule looked at neighbours in the search and missed people who showed up in both. The rooms themselves had not been priced, so its
numbers stand, but its test was less fresh than it said. Version 4's rooms share nobody with any priced two-QB room, including version 3's.

### If Jeremy says yes

Section 7 of the plan: Should sell and Consensus, full PPR, two-QB and superflex, behind a switch, as its own change. In August it needs a saved set of charts from the season before, because none exist yet then.

### Checks

- The marks, and version 4 against version 3, were counted again in Python from the saved rows, with fresh draws: every error and miss by position matches to the cent, and the intervals to within $0.15.
- 33 sales ($48) had no matching player and were left out.
- Made-up data: `tests/test_draft_two_qb_v4.py`. The full gate was not run.
