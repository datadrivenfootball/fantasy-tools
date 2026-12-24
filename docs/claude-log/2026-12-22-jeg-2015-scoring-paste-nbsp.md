# JEG-2015: Scoring paste handles no-break spaces and next-line values

**Date:** 2026-12-22
**Ticket:** JEG-2015
**Branch:** claude/JEG-2015-scoring-paste-nbsp

## Verified (check named)

- `tests.test_draft_league` — 156 tests, OK (153 pre-existing + 3 new regressions)
  - `EspnPasteValueFormatsAndGuard.test_espn_nbsp_in_2pt_label_goes_to_notes_and_unread` — U+00A0 in "2 Point" label is caught (bug 1)
  - `EspnWrappedValue.test_espn_wrapped_stat_value_is_applied` — wrapped stat value paired correctly (bug 2)
  - `EspnWrappedValue.test_espn_2pt_label_wrapped_bare_number_not_applied` — 2PC label does NOT consume next-line number; bare number goes to notes (bug 2 guard)

## Claimed, not confirmed

- Gate (`ci/local/pr-gate.sh`) not run; lead queues it.

## Changes

**`app/draft/draft-league.js`**

1. All three `norm()` helpers (ESPN paste, Yahoo paste, Sleeper paste) now replace `U+00A0`, `U+2007`, and `U+202F` with ASCII space before any further processing, so `_is2PointConvLabel` and other label checks see plain spaces.

2. ESPN paste parser scoring loop: added look-ahead for wrapped values. When a line is a recognized `_espnStatLabel` label with no inline number, the parser checks whether the next line is a bare number (`_wrappedPastePoints`); if so, the stat is applied and `i` is advanced. Added a fall-through to push unmatched bare number lines to `notes`/`unread` instead of silently dropping them.

**`tests/test_draft_league.py`**

Three new regression tests added:
- `EspnPasteValueFormatsAndGuard.test_espn_nbsp_in_2pt_label_goes_to_notes_and_unread`
- `EspnWrappedValue.test_espn_wrapped_stat_value_is_applied`
- `EspnWrappedValue.test_espn_2pt_label_wrapped_bare_number_not_applied`
