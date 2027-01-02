# JEG-2422: Phone header tabs stuck to two rows

**Date:** 2027-01-02  
**Files:** `app/draft/draft.css`, `tests/test_draft_phone_header.py`

## Problem

After Game plan was added (PR #2961), the seven auction tabs (Board, Drafted,
Rosters, My roster, Game plan, Setup, Values) wrapped to three header rows at
375 px. Before Game plan there were six tabs and two rows.

The root cause: the 979 px media query sets `font-size:14px` and `gap:2px`.
At phone widths (360–390 px) there was not enough room for seven tabs to fit
in two rows at those values. The 389 px override only reduced padding from 4 px
to 3 px and font to 13 px—not enough.

## Fix

Added a 420 px breakpoint that reduces gap to 1 px and sets font to 13 px
(padding 3 px). Tightened the 389 px breakpoint to font 12 px / padding 2 px:

```
@media(max-width:420px){.auction nav.tabs{gap:1px}.auction nav.tabs button{padding:0 3px;font-size:13px}}
@media(max-width:389px){.auction nav.tabs button{padding:0 2px;font-size:12px}}
```

All rules are `.auction`-prefixed so snake layout is unaffected.

## Measured results at 375 × 812 (system font + Verdana)

| Width | Rows (before) | Rows (after) | Font | Height |
|-------|--------------|-------------|------|--------|
| 360   | –            | 2           | 12px | 44px   |
| 375   | 3            | 2           | 12px | 44px   |
| 390   | 3            | 2           | 13px | 44px   |

(All pass in both system font and Verdana. Verdana is about 15 % wider than the
Mac system font and matches the GitHub CI runner.)

## Card and Save sale positions (375 × 812, player nominated)

| State  | Header bottom | Card top | Save sale bottom |
|--------|--------------|----------|-----------------|
| Before | ~183 px (est.) | ~193 px (est.) | ~877 px (est.) |
| After  | 139 px       | 149 px   | 833 px           |

Save sale is at 833 px—21 px below the 812 px viewport. The header fix recovered
roughly 44 px (one tab row). The card itself is 837 px tall, which is why Save
sale still overflows. Fixing the card height is a separate task.

## Lessons

- All auction-only phone CSS must be `.auction`-prefixed—snake is tested by
  the existing suite, desktop by the 1280 px subtest.
- The Verdana proxy (letter-spacing:2px) is conservative enough for 320 px
  but too narrow for 375 px; use actual `font-family:Verdana` injection.
- When adding a new tab, check the 375 px / Verdana row count before merging.
