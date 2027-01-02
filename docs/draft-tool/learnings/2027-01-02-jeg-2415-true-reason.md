# JEG-2415: Card step sentence gives the true reason to stop bidding

**Date:** 2027-01-02  
**PR:** draft against main, after PR 2961

## What was wrong

`stepsHtml` in `draft-card.js` printed "He isn't worth more to you." whenever
`Should sell` was not above `Bid to`. That covers three distinct situations, and
only one of them is about value. Late in a draft with rivals nearly out of
money, the card said "$7: Stop here. He isn't worth more to you." about a player
worth $79 to us. The true reason was that $7 already beats every rival.

## Fix

Added one string field `limitReason` to the `boardRow` return value in
`draft-engine.js`. The field carries the engine's own judgment:

- **"rivals"**: `rivalCeiling + minBid` is the tightest cap on `walkAway`
  (ties included). Sentence: "That already wins him."
- **"money"**: `myMaxBid` is tighter than value and rivals.
  Sentence: "That's the most you can bid."
- **"value"**: `rosterValue` or `own` is the tightest cap.
  Sentence: "He isn't worth more to you." (unchanged from before)

Ties break toward the more informative message (rivals > money > value).
No number changes; the engine test proves numeric fields are identical.

`stepsHtml` now accepts a second argument `limitReason`. The existing
"Let a rival have him." sentence (when clearing > limit) is unaffected.

## What still holds

- When `sell > limit` (clearing above our bid limit), the sentence stays
  "Let a rival have him." — this overrides any reason.
- Snake mode is unaffected (snake passes no limitReason).
- The "No rival left" line and the rivals picture are independent; they do
  not contradict the new step sentence.

## Files changed

- `app/draft/draft-engine.js`: `limitReason` field in `boardRow`
- `app/draft/draft-card.js`: `stepsHtml(bar, limitReason)` updated
- `app/draft/draft-app.js`: passes `r.limitReason` to `stepsHtml`
- `tests/test_draft_card.py`: `TestStepsHtmlLimitReason` class, 6 cases
- `tests/test_draft_engine.py`: `LimitReasonField` class, 4 cases
- `tests/test_draft_app_render.py`: `StepReasonChromium` class, 3 Chromium cases
