## 2027-01-01 - JEG-2288: the roster planner's number beside Bid to

Jeremy, 2027-01-01: "A" (show it beside Bid to, switch nothing yet).

### Verified (check named)
- The move changed no simulator output: `tests.test_draft_mock` hashes, including both planner groups.
- The board and the simulator's planner give the same bid in whole mirrored drafts, with keepers and with RB/WR and WR/TE slots: `tests.test_draft_plan_board`.
- Bid to, the bar and the steps are unchanged; the line is absent for K, DST, superflex and `?beta=none`, and fits a 320px phone: same module, Chromium.

### Claimed, not confirmed
- Speed on a real phone. Only the Mac was timed (9 to 14 ms).
- How good the number is outside a 12-team, one-QB league.
