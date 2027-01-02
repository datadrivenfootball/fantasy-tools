# JEG-2110 Q2–Q7: value-logic words and math review filter

PR: claude/value-logic-words (part of JEG-2110)
Date: 2026-12-29

## Changes

### template.html

**Q2 (projections' own average row):** the weights every projection is paid on now
have their own row, under the budget row, whenever a trade chart is shown. That
includes today, when DDF Value is on the projections. With no chart at all, the DDF
weights row already is the projections' average, so the row is left out.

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

One sentence is added to the approved text, because the rule skips low scorers
(`RZ_OUTLIER_MIN_REF`): "Players the other projections average under 3 points a game are
exempt."

**Q6 (DD units):** Added "Values are in DD: $200 per team, 2,400 in a 12-team
league." at the end of the Fixed league pie step description. Verified: Pie(L)
= 200 × T per methodology.md VP-5.1.

**Q7 (math review note):** "Closed questions stay on this list, and most of these are
closed." is now "Only questions that are still open are listed."

### build_values_explainer.py

**Q7 (math review list):** `math_review_items()` leaves out what the status table in
`docs/math-review-agenda.md` marks Closed or Decided, so the list follows that file.
Still listed: MR-20, MR-26, MR-27, MR-28, MR-31, MR-32 and MR-34.

The table was out of date, so it now records answers already given: MR-13 and MR-14
(JEG-450), MR-21 and MR-22 (Jeremy, 2026-10-12), MR-24 and MR-25 (JEG-533), MR-29 (moot
since the $200 pie, JEG-1745) and MR-30 (Jeremy, 2026-10-22). MR-34's heading was
missing its dash, so the page never listed it.

### app/values-explainer/reviewed.json

No change: PR 2895 set the date to 2026-12-29 the same day, and no hashed file moved.

### tests/test_jeg2110_value_logic_render.py

New checks in all eight page states: the new row's numbers against the engine's own
weights, the fallback wording, the projection sentences and the DD sentence. The open
question list has its own two tests.

## Checks run

- `tests.test_jeg2110_value_logic_render`: 19 of 19 pass (Chromium, live data).
- Not run here: the full gate.
