## 2027-01-01 - Following the Game plan does not beat sticking with the first one / JEG-2399

**Following beats sticking: FAIL. Buying from the plan does no harm: UNCLEAR.**
**On the tab: facts only.** The shift table stays as facts, and the headline stops telling him to lean into or ease off a position. Bid to doesn't change.

Run once, as the [test plan](2027-01-01-jeg-2303-game-plan-test-plan.md) was written, on commit 35648240c (`draft-plan.js` adb15e3ab, `draft-gameplan.js` c50e7145d).
All 84 chunks came from the same code. The means and errors below were recomputed from the saved drafts with separate code and match.
To run it again: `node tools/draft_gameplan_run.mjs start` in an empty run folder; `summary` prints the saved result, but only from commit
466a6fc5a, because it refuses results from different code. No chunk failed or was run twice.

## The two questions

Points a week. The range is the difference plus or minus 2 SE.

| World | Drafts | Follow - Stick | Range | Follow - Bid to | Range |
| --- | --- | --- | --- | --- | --- |
| **Our values wrong (decides)** | 600 | **+0.06** | -0.15 to +0.26 | **-0.74** | -1.01 to -0.46 |
| Our values right | 600 | +1.40 | +1.19 to +1.62 | +1.03 | +0.79 to +1.28 |
| Five real seasons, averaged | 5 seasons | +3.47 | -3.17 to +10.11 | -1.83 | -4.56 to +0.89 |
| 2026, reported only | 150 | +11.39 | +10.06 to +12.73 | +2.53 | +0.77 to +4.29 |

The spread check after 100 drafts read 2.4, under 7.5, so no drafts were added.

| Mark | Result | Met |
| --- | --- | --- |
| Follow - Stick, values wrong: at least +0.5 | +0.06 | no |
| more than 2 SE above 0 | 0.6 SE | no |
| above 0 on each seed | +0.09, +0.03 | yes |
| Values right: not below 0 by more than 2 SE | +1.40 | yes |
| Real seasons: average at or above 0 | +3.47 | yes |
| **Fail rule: values wrong, gain plus 2 SE under +0.5** | +0.26 | **yes, so FAIL** |
| Follow - Bid to, values wrong: minus 2 SE above -1.0 | -1.01 | no, by 0.01 |
| Fail rule: plus 2 SE under -1.0 | -0.46 | no, so UNCLEAR |

Each real season, and why five can't settle it:

| | 2019 | 2021 | 2022 | 2023 | 2025 |
| --- | --- | --- | --- | --- | --- |
| Follow - Stick | +3.12 | +2.11 | -7.80 | +8.07 | +11.86 |
| Follow - Bid to | -2.40 | -3.74 | -4.75 | -1.39 | +3.11 |

Repeat drafts of one season give an SE of 0.5 to 0.8, but that says nothing about how seasons differ, so it looks surer than it is.

## Could the test have found a useful effect?

- **Following against sticking: yes, in the deciding world.** The SE was 0.10. A true gain of 0.5 would almost never show up as 0.06. More drafts of this test would not help.
- **No harm: nearly.** Following the plan did cost points when our values are wrong, somewhere between 0.5 and 1.0 a week. The two seeds read -0.52 and -0.95. If the true cost is near
  0.74, the SE has to be under 0.13 to pass, and it was 0.14. Adding drafts now, after seeing the result, is not allowed.
- **Real seasons: no.** Four of five favor Follow, but the average's range runs from -3 to +10.

**What a better test needs:** a new plan, fixed first, on new seeds.
- **Test the advice as it would be used.** Here Follow bought only its targets and passed on everyone else. "Lean into RB" would more likely nudge someone who still bids up to Bid to on any player. So the arm
  should be Bid to for everyone, moved by a set amount at the lean and ease positions, against plain Bid to.
- **Don't use Stick as the bar.** It is the weaker arm in most worlds, for the reasons below. Beating it says little about beating today's board.
- **More drafts** for the harm question: about 1,800 in the deciding world, set beforehand, to pass 9 times in 10 if the true cost is 0.74.

## Limits

- **Should sell differs in the deciding world.** When our values are wrong it uses an opening multiplier, while the page adds opening dollars. Values-right and real-season drafts use the page's way.
- **Stick had handicaps, and they favor Follow.** It got 2 to 4 players a draft without bidding in the 2026-price worlds (at most 0.5 a draft in real seasons), because it nominated them, passed, and so did the
  room. With values right they were worth $0.73 each against $6.03 for the players it had planned there, and it left $30 unspent. So part of the +1.40 is Stick's weakness. With values wrong they were worth
  slightly more than planned ($2.28 against $1.71). The pre-run review saw no clear lean on made-up players; on real prices there is one outside the values-wrong world. It can't turn the fail into a pass.
- **Made-up worlds** met 7 of 10 realism targets and assume our values and the market are equally accurate ([round 2 plan](2026-12-29-jeg-2288-round-2-plan.md), section 9).
- **2026 was already used** by earlier tests. It decides nothing.
- One league shape: 12 teams, one QB, three WR, five bench.

Why the gain disappears when our values are wrong wasn't tested. One guess: each new plan chases the players we overrate most.

## The other numbers the plan asked for

Averages a draft. Rule 1 is a target, 2 a backup, 3 anyone who fits once both are gone. Every roster was filled.

| World | Arm | Rule 1 / 2 / 3 / no bid | Spots fallen to rule 3 | Targets sold over Should sell | Money left | First-plan targets landed, of 13 | Roster value minus plan |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Values wrong | Follow | 12.98 / 0 / 0 / 0.02 | - | 60% | $3.82 | 5.60 | -26.44 |
| | Stick | 6.77 / 1.38 / 1.23 / 3.62 | 1.24 | 55% | $9.42 | 7.40 | -30.99 |
| | Bid to | - | - | - | $3.05 | 4.20 | -27.79 |
| Values right | Follow | 12.91 / 0 / 0 / 0.09 | - | 67% | $2.92 | 4.37 | -22.27 |
| | Stick | 8.22 / 2.25 / 0.49 / 2.04 | 0.49 | 79% | $30.10 | 8.22 | -43.07 |
| | Bid to | - | - | - | $1.84 | 4.03 | -29.09 |
| Real seasons (range of five) | Follow | 12.41-12.97 / 0 / 0 / 0.03-0.59 | - | 66-75% | $1.49-2.68 | 6.39-7.10 | -17.28 to -9.02 |
| | Stick | 8.91-11.26 / 0.99-2.59 / 0.73-1.41 / 0.01-0.53 | 0.73-1.42 | 66-77% | $4.55-15.64 | 8.91-11.26 | -27.56 to -16.63 |
| | Bid to | - | - | - | $1.07-2.18 | 4.77-5.85 | -25.25 to -16.07 |
| 2026 | Follow | 12.95 / 0 / 0 / 0.05 | - | 66% | $3.03 | 4.31 | -21.38 |
| | Stick | 8.21 / 2.27 / 0.49 / 2.03 | 0.49 | 78% | $30.49 | 8.21 | -42.89 |
| | Bid to | - | - | - | $1.83 | 3.97 | -29.35 |

**A target sells over his Should sell more than half the time**, in both arms that have targets.

Average miss on the first plan's expected price, by block of 30 sales. In brackets: the room paid more (+) or less (-).

| World (Follow arm) | Whole draft | 1-30 | 31-60 | 61-90 | 91-120 | 121-150 | 151-156 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Values wrong | $2.18 (-0.74) | $3.72 (+0.54) | $2.66 (-1.46) | $2.21 (-1.25) | $1.36 (-0.63) | $1.25 (-0.96) | $0.61 (-0.56) |
| Values right | $2.31 (-0.73) | $3.68 (+0.56) | $3.38 (-1.88) | $2.40 (-1.06) | $1.30 (-0.47) | $1.21 (-0.86) | $0.36 (-0.32) |
| Real seasons (range) | $2.17-2.23 (-0.50 to -0.44) | $3.59-3.74 (+) | $3.20-3.40 (-) | $2.25-2.47 (-) | $1.20-1.27 (-) | $0.83-0.94 (-) | $0.12-0.27 (-) |
| 2026 | $2.32 (-0.74) | $3.71 (+0.56) | $3.30 (-1.89) | $2.39 (-1.00) | $1.33 (-0.54) | $1.24 (-0.92) | $0.35 (-0.31) |

Stick and Bid to are within $0.40 of these in every block; `summary` prints them all. The first 30 sales run $0.54 to $0.85 over Should sell on average, and everything after runs under it.
