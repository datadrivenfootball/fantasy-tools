## 2027-01-01 - Game plan screen (JEG-2303, PR 2961)

Contract: finish the screen from the previous session: fix known faults and test it during a draft.

### Verified (check named)
- The first plan moved mid-draft when past auctions were loaded (browser probe, then `test_past_auctions_do_not_move_the_first_plan`, which fails on the old screen).
- The plan is held from the first sale through reload and new prices (`test_new_prices_replace_the_plan_only_before_the_first_sale`) and undo (`test_undo_brings_the_earlier_plan_back`).
- Names escaped once, (i) buttons render, keepers read as ours, snake leaves the tab, 375 px fits (`tests/test_draft_gameplan_screen.py`).
- One held plan a draft, found by the draft and not its settings (Codex finding). Leagues with the same settings shared one: `HeldPlanTest`, 14 failures on 7f718ee57. A draft opened part-way says it has no first plan; before, one was made from that day's prices and shown as the first.

### Claimed, not confirmed
- Not checked against the approved mockup, which this session did not open.
