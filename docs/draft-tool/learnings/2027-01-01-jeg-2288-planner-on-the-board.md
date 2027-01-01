## 2027-01-01 - The roster planner's number on the card / JEG-2288

- **Show the version that was tested, even where the board has moved on.** Since
  the season test, the board holds rivals' prices at the opening (JEG-2311). The
  planner could have read those, so both ways were run through the 2026 auction
  simulator on today's prices: 100 drafts on each of two new seeds, starters
  only, points against Bid to, +/- one standard error.

  | Judge | Live rival prices (shown) | Held rival prices |
  | --- | --- | --- |
  | Our values right | +29.0 +/- 1.3 / +29.9 +/- 1.2 | +30.1 +/- 1.3 / +32.1 +/- 1.2 |
  | Our values wrong | +9.7 +/- 1.6 / +5.9 +/- 1.7 | +6.0 +/- 1.7 / +1.7 +/- 1.7 |
  | Real 2026 points | -5.0 +/- 5.0 / +1.2 +/- 4.7 | +2.2 +/- 5.2 / +6.0 +/- 3.9 |

  Held loses 3.7 and 4.2 points to live when our values are wrong. That is not
  the last word: the simulator's rivals bid on live prices themselves, so the
  live planner predicts them better than it would a real room, where held prices
  were closer. Judging held fairly needs rivals that bid like real rooms.
- **This was a check, not a new verdict.** It covers starters only, and the
  season result stands: passed in simulated seasons, +0.5 +/- 1.1 points a week
  over five real ones. Bid to stays the limit.
- **Cost:** 9 to 14 ms after a new sale on the Mac. It runs after the card is
  drawn, so it is not in the recompute time.
