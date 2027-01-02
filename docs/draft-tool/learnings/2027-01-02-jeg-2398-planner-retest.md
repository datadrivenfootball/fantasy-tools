## 2027-01-02 - JEG-2398: the roster planner passes again on today's prices, in both league shapes

**Result: PASS with 3 WR and PASS with 2 WR.** Bidding the planner's number beat Bid to by about 1.5 points a week when our values can be
wrong. The line stays on the card; nothing on the page changed. [Plan](2027-01-02-jeg-2398-planner-retest-plan.md), pushed
2027-01-01 8:56 PM CT in a0ba956e6, before the first full-size draft was scored. The run ended 10:27 PM.

Planner (bench 0.35) minus Bid to, points a week, +/- 1 standard error (SE):

| Mark | 3 WR, 5 bench | 2 WR, 6 bench |
| --- | --- | --- |
| (a) Values wrong: +1.0 or more, over 2 SE | **+1.42 +/- 0.14**, met | **+1.64 +/- 0.13**, met |
| above 0 on each seed | +1.46, +1.37, met | +1.68, +1.60, met |
| (b) Values right: not below 0 by over 2 SE | +4.30 +/- 0.12, met | +3.73 +/- 0.11, met |
| (c) Five real seasons: average at or above 0 | +0.74 +/- 0.89, met | +0.20 +/- 1.13, met |
| (d) Values wrong, no claims | +0.31 +/- 0.22, met | +1.15 +/- 0.18, met |
| (d) Values wrong, two claims | +1.37 +/- 0.13, met | +1.66 +/- 0.13, met |
| Older rivals keep the sign | +1.45 +/- 0.17, met | +1.98 +/- 0.17, met |
| Any fail rule | none | none |

600 drafts per shape for values wrong and for values right, 300 with the older rivals, 150 for each real season. Every roster was filled.

**The real seasons don't confirm it**

| | 2019 | 2021 | 2022 | 2023 | 2025 | 2026 (reported only) |
| --- | --- | --- | --- | --- | --- | --- |
| 3 WR | +0.5 | +2.5 | -0.9 | -1.4 | +3.0 | +1.1 |
| 2 WR | +0.3 | +1.1 | **-2.8** | -1.4 | +3.8 | +0.1 |

- Both averages are well inside one SE of 0. With 2 WR, leaving out 2025 takes the average to -0.7. Following the planner would have cost
  almost 3 points a week in 2022.
- They are the same five seasons round 2 used, so this is not new evidence. It only says today's prices didn't turn them into a clear loss.

**What else to know**

- **Waivers carry more of the 3 WR gain than before.** With no claims it is +0.31, about 1.4 SE above 0; round 2 had +0.90. The mark asked
  only for above 0.
- **The gain comes from made-up seasons** that meet 7 of 10 realism targets in each shape, and that assume our values and the market are
  equally accurate.
- **It covers 12-team, one-QB, $200 leagues** with these two rosters. Other sizes and flex spots were not tested.
- **A pass is for these prices.** If Bid to's inputs, rivals' expected prices or our values change again, run it again before relying on it.

**Checks**

- The headline numbers were worked out again from the raw draft files with separate Python code. They match.
- The simulator's planner and Bid to equal the page's own on all 4,552 bids checked. Today's live prices match the saved ones to the cent.
  The engine, planner and mock rivals on main have not changed since the run's commit.
- All 192 chunks came from one version of the code and none failed. A missing score now stops the run; before, it would have been
  read as 0.
- Raw results, logs and the recompute script are in `~/code/draft-private-data/jeg2398/`, not in git.
