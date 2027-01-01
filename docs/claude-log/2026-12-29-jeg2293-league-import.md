# JEG-2293 Claude log — League import shape matrix
_2026-12-29_

## What was done

Built a shape matrix test file (`tests/test_draft_league_shapes.py`, 60 tests)
covering ESPN API, Sleeper API, ESPN settings-page paste, ESPN tab-format paste,
Sleeper paste, and Yahoo paste across varied league shapes.

Three real bugs were fixed in `app/draft/draft-league.js`:

1. `_espnSlotName`: "Superflex" / "Offensive Player" mapped to FLEX (or null).
   Added a `super\s*flex|offensive\s+player` guard before the generic `/flex/i`.

2. `_parseEspnPaste` tabPair bug: `norm()` removes tabs; calling `tabPair` on the
   already-normalized line always returned null, so teams count and budget were
   never parsed from tab-format pastes. Fixed by passing the raw `lines[i]` to
   `tabPair`.

3. rosterM regexes in `_parseEspnPaste` did not list "Offensive Player" or
   "Superflex". Both were added to all three matcher patterns.

Test design corrections (not code bugs):
- No-kicker and no-DST via settings-page and tab-format paste: real ESPN pages
  always show every slot row (count 0 for unused slots). Tests that omitted the
  row entirely hit `_mergeSlots` DEFAULT_SLOTS fallback = 1. Fixed by using the
  row with count 0.
- `PrivateLeagueMessages._load` had one extra `}` in a Python string
  concatenation, producing invalid JS. Fixed.

## All-synthetic note

No live API fetches were made. All new test fixtures are synthetic payloads
built inline. The existing real-world fixtures were not changed.

## Gate
- `tests/test_draft_league.py`: 167 passed (0 failures, no regressions)
- `tests/test_draft_league_shapes.py`: 60 passed (0 failures)
- Files not touched: draft-app.js, draft-card.js, index.html, draft.css
