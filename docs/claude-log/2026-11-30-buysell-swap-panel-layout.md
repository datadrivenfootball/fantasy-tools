## 2026-11-30 - JEG-1761 Values Buy / Sell: "After selecting" swap panel layout on desktop

Contract: on desktop the swap panel's heading spans the panel and Value comparison and Roster fit share the width;
phone layout unchanged.

Root cause: `.bs-detail` was a three-column grid (`.9fr 1.3fr 1.3fr`) above 1100px, and `renderDetail` in
app/next/values-buysell.js inserts the injury-flag box `#bs-inj` (empty when there is no flag) before `#bs-fit`. The
flag box took the third cell, so Roster fit wrapped into row 2's narrow first column (230px at 1280 and 1440) and the
right half of the panel was empty; the heading sat in that same narrow column.

Fix (CSS only, app/next/values.html): two columns (`1fr 1.35fr`); the heading and `#bs-inj` span the panel; above
760px the flag sits on row 2 under the heading so the two cards share row 3; an empty flag box is not laid out.
Phone (one column) keeps its order.

### Verified (check named)
- tests/test_values_buysell_swap_layout_render.py: desktop test fails on origin/main (heading 230px of 934px) and
  passes with the fix at 1280 and 1440, with and without an injury flag; phone test passes before and after.
- Measured at 1280/1440: Value comparison 389px, Roster fit 525px, same row; phone 375px geometry identical before/after.
- tests.test_values_page_engine_parity, test_injury_flag_render, test_values_player_search_render,
  test_league_card_pasted: OK (12). `tests/registry/run.py --shard 4` with the 3.12 venv: OK.

### Claimed, not confirmed
- Jeremy's Diggs → Downs pair was not reproduced; the seeded league selects Brown → Allen, same layout path.

### Re-land, 2026-12-23
- Main merged in. The render test waited for the Roster fit checklist, which the page
  replaces with a note when too few charts are in (2 of 4 in the gate's pinned data). It
  now measures the layout with the live content and with a full checklist.
- The public build (added after this branch) has no Value comparison card. Its style
  block now keeps the heading beside Roster fit; without that line the heading would
  span the panel and squeeze Roster fit into the narrow column. New test covers it.
