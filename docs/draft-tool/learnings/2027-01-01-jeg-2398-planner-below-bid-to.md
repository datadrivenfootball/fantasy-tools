## 2027-01-01 - JEG-2398: why the roster planner opens below Bid to

On a blank 12-team, one-QB league the planner is below Bid to on almost everyone, while its (i)
said it "tends to pay more for stars". The number has no bug. The sentence was wrong.

Planner minus Bid to at the start of a draft, average dollars:

| Prices | Lineup | $40+ | $20-39 | $10-19 |
| --- | --- | --- | --- | --- |
| Tested (December 29) | 3 WR, 5 bench | +3.9 | -6.2 | -10.4 |
| Tested | 2 WR, 6 bench | +3.7 | -3.6 | -4.8 |
| Today's (since JEG-2353) | 3 WR, 5 bench | +2.3 | -3.7 | -7.6 |
| Today's | 2 WR, 6 bench (the page's blank league) | -8.3 | -7.8 | -6.5 |

- **Cause:** JEG-2353 lowered what rivals should pay for stars, and our values for them are higher
  with 2 WR. Stars look cheap, so the plan without a given star gets better and his limit drops.
  It takes both changes.
- **The gap shrinks as players sell.** By pick 60 it averaged $0 to $1.
- **Money isn't left unspent** in 40 simulated drafts: following the planner beat following Bid to
  and left about $0. Those rivals bid much as the planner expects.
- **The pass needs confirming.** The JEG-2288 plan said a price change means testing again before the
  line ships. Prices changed December 31 and the line shipped January 1 without that. A small check
  (50 drafts, values wrong) points the same way: +1.50 (SE 0.46) points a week with 3 WR, +2.56
  (0.36) with 2 WR. It is not the full test. Five real seasons are still too close to call.
- **Lesson:** before shipping a tested number, read its plan for conditions and check each one.
