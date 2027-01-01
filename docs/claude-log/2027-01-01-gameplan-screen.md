## 2027-01-01 - Game plan screen (JEG-2303, PR 2961)

Contract: finish the screen from the previous session: fix known faults and test it during a draft.

### Verified (check named)
- The first plan moved mid-draft when past auctions were loaded (browser probe, then `test_past_auctions_do_not_move_the_first_plan`, which fails on the old screen).
- The plan is held from the first sale through reload and new prices (`test_new_prices_replace_the_plan_only_before_the_first_sale`) and undo (`test_undo_brings_the_earlier_plan_back`).
- Names escaped once, (i) buttons render, keepers read as ours, snake leaves the tab, 375 px fits (`tests/test_draft_gameplan_screen.py`).

- Drafts set up alike keep their own plans, matched by shared sales (Codex finding; `test_two_drafts_set_up_alike_keep_their_own_plans` failed before).

### Claimed, not confirmed
- The held plan lives in the browser's storage. Opening a draft link on another device mid-draft builds the first plan from that day's prices.
- Not checked against the approved mockup, which this session did not open.
