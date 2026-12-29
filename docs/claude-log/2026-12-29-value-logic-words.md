# JEG-2110 Q2–Q7: value-logic words and math review filter

PR: claude/value-logic-words (part of JEG-2110)
Date: 2026-12-29

## Changes

### template.html

**Q2 (projections' own average row):** Added a row in the weights table for the
projections' own average weights when WP is set (charts-split mode: 2+ current
trade charts). Uses `WP` already defined at line 553. Row shows differences
against the DDF weights (trade charts' average).

**Q3 (DDF Value fallback):** Replaced the two sentences containing a ticket
number and old framing with: "With fewer than two current trade charts, DDF
Value is the average of the projections until two charts publish again. With no
current projection either, it stays on the charts, and with none of those it is
blank."

**Q4+Q5 (per-game projection step):** Appended source-specific descriptions and
the 60% Razzball outlier rule to the per-game projection step description (shown
only for projection sources, not trade charts). Text: "ESPN: the average of its
weekly projections through Week 17. CBS: its rest-of-season total spread over
all the games the team has left. Razzball: its own per-game number, which can
include Week 18. We leave out a Razzball number that is under 60% of the average
of the other projections, most likely because it assumes missed games. It is
skipped, not counted as 0." — Verified accurate against bake_players.py
(RZ_OUTLIER_RATIO = 0.60, reference = mean of ESPN and CBS).

**Q6 (DD units):** Added "Values are in DD: $200 per team, 2,400 in a 12-team
league." at the end of the Fixed league pie step description. Verified: Pie(L)
= 200 × T per methodology.md VP-5.1.

**Q7 (math review note):** Updated the note from "Closed questions stay on this
list, and most of these are closed." to "These are the questions waiting for the
coordinated review."

### build_values_explainer.py

**Q7 (math review filter):** Added `_OPEN_MR` frozenset containing the 9 open
items (MR-13, MR-14, MR-20, MR-21, MR-22, MR-24, MR-25, MR-26, MR-27).
`math_review_items()` now filters to only return items whose ID is in `_OPEN_MR`.

Closed items removed from display: MR-01 through MR-12, MR-15–MR-19, MR-23,
MR-28 through MR-34 (never in the open list), plus any VA items (no headers).

### app/values-explainer/reviewed.json

Updated via `python3 pipelines/build_values_explainer.py --skip-sync --mark-reviewed`.
reviewed_at: 2026-12-29.

### tests/test_jeg2110_value_logic_render.py

Added four `@each_state` tests and one standalone class:
- `test_projections_own_average_row_in_weights`: Q2 row present in charts-split
  states (two, held2, chart), absent in projection states.
- `test_ddf_value_fallback_text`: Q3 new wording appears, old ticket number absent.
- `test_per_game_projection_step_descriptions`: Q4+Q5 ESPN/CBS/Razzball sentences
  and 60% rule appear in every projection source card.
- `test_fixed_league_pie_step_mentions_dd`: Q6 DD sentence appears in fixed
  league pie step.
- `TestMathReviewItemsFilter.test_only_open_items_returned`: Q7 Python-level
  check that math_review_items() returns exactly the 9 open items.

## Checks run

- `TestMathReviewItemsFilter.test_only_open_items_returned`: PASSED
- `python3 pipelines/build_values_explainer.py --skip-sync --mark-reviewed`: exit 0
- Template size: 133,352 bytes (well under 450,000 byte limit)
- Full browser test suite (ValueLogicStates): ASSUMED via gate (needs Chromium)
