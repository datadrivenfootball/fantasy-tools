## 2027-01-01 - Does following the Game plan beat sticking with the first one? The test plan / JEG-2303

**Status:** written and committed before the code it tests existed and before anything was scored. Not run.

**Question** (JEG-2303, 2026-12-29): "check that following the shifts beats sticking with the first plan." The ticket also needs a test
result behind the plan method itself, so a third arm asks whether buying from the plan costs us anything against today's Bid to.

## 1. The arms

All three sit in the same seat, in the same room (`DraftMock` rivals, `varied`), with the same nominations, budget and prices.

| Arm | Plan it reads | What it bids on the player who is up |
| --- | --- | --- |
| **Follow** | replanned after every sale | the rule below |
| **Stick** | the plan before the draft, never changed | the rule below |
| Bid to | none | Bid to, for everyone (today's board) |

**One bidding rule for Follow and Stick,** so only the plan differs. Each open spot has a target, backups and a planned price.

1. He is a target whose spot is open: bid up to his Bid to now.
2. He is a backup for an open spot whose target is gone: bid up to his Bid to now.
3. Anyone else: pass. The exception is an open spot he fits whose target and backups are all gone. Then bid up to the lower of his Bid to
   and that spot's planned price.

A bid is never over our max bid. A spot closes when we buy a player who takes it. Every player can go for $1 at the end, so a spot nobody
was planned for falls under rule 3 at $1. K and DST are $1 in every arm and aren't scored.

Follow reads `DraftGamePlan` as the page would: held Should sell prices, bench at the planner's own weight (`DraftPlan.BENCH`).

## 2. The judge and the worlds

The JEG-2288 season judge fits as it is: average starting-lineup points a week, all 12 rosters played, one waiver claim a week
([round 2 plan](2026-12-29-jeg-2288-round-2-plan.md), sections 1, 2, 8 and 9). Same league: 12 teams, one QB, three WR, five bench.

| World | Drafts | Role |
| --- | --- | --- |
| Our values wrong | 300 on each of two seeds, 10 seasons each | decides |
| Our values right | 300 on each seed | guard |
| Real 2019, 2021, 2022, 2023, 2025 | 150 each | guard; five results, so it can only catch a big loss |
| 2026 | 150 | reported only, already used |

**Seeds 230301 and 230302,** not used by any earlier test. Arms are paired by draft.

## 3. Pass marks

SE is the standard error of the paired difference. Points are points a week.

**Following beats sticking (Follow minus Stick). Pass needs all three:**
- values wrong: at least **+0.5**, more than 2 SE above 0, and above 0 on each seed;
- values right: not below 0 by more than 2 SE;
- real seasons: average at or above 0.

**Fail:** values wrong, the gain plus 2 SE is under +0.5; or values right is below 0 by more than 2 SE. Anything else is unclear.

**Buying from the plan does no harm (Follow minus Bid to). Pass:** values wrong, the difference minus 2 SE is above **-1.0**, the smallest
gap JEG-2288 called worth acting on. **Fail:** the difference plus 2 SE is below -1.0. Anything else is unclear.

**Why 0.5, half of JEG-2288's bar:** the replan is already on the screen, so following it costs nothing to ship. JEG-2288's spread of about
4 to 7.5 points gives an SE of 0.15 to 0.3 on 600 drafts, so a true gain of 1.0 passes the first mark at least 9 times in 10.
After 50 drafts a seed, look at the spread only. If it is over 7.5, add drafts once, to at most 600 a seed.

## 4. How the answer is used

| Result | On the Game plan screen |
| --- | --- |
| Both pass | the headline and the lists can say what to do: lean into, ease off |
| Following passes, no-harm doesn't | same facts, and the screen says Bid to is the limit for players outside the plan too |
| Following is unclear or fails | the shift table stays as facts; the headline stops telling him to lean or ease off |

No result changes Bid to. A weight, a threshold or a rule is never changed and rerun on these seeds.

## 5. What could make it unfair

| Risk | Favors | Check |
| --- | --- | --- |
| Stick is a straw man: nobody sticks once a target is gone | Follow | rules 2 and 3 let it use backups and the spot's money; report how many spots fell to rule 3 |
| Rivals bid on prices that move with the money left, while Should sell is held (JEG-2311) | Stick, a little | report the average miss on expected price, by 30-sale blocks |
| Ignoring bargains outside the plan | Bid to | that is the no-harm question; report money left over in each arm |
| The plan is priced at Should sell; the tested planner priced at the cost to beat the best rival | unknown | report how often a target sold over his Should sell |

**Also report, no pass mark:** targets landed, average miss and roster value against the plan, from the mock check itself.

## 6. Before it runs

The harness gets its own small PR: mirror each sale onto a board state (as `tests/test_draft_plan_board.py` does), a test that two arms with the same plan
draft the same roster, and a review with no arms compared. Speed of one replan is in the
[JEG-2303 learnings](2027-01-01-jeg-2303-game-plan-logic.md); size the run from that, and start only when the
Mac's 1-minute load is under 30.
