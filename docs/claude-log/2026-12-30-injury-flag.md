# JEG-1675 Part 2: injury flag display on the draft board

Date: 2026-12-30

## What was built

Display-only injury flag in the draft board. Gated by `?beta=news` (off by
default). No prices, rankings, bids, or saved state were changed.

## Files changed

- `app/draft/index.html` — added `<script src="draft-news.js">` before draft-flags.js
- `pipelines/build_draft_page.py` — added `draft-news.js` to PAGE_FILES
- `app/draft/draft-flags.js` — updated stale comment on the `news` flag
- `app/draft/draft-news.js` — updated stale comment (module is now wired in)
- `app/draft/draft-app.js` — added `pricingDateFor`, `fmtMonthDay`, `injuryFlagHtml`
  helpers; flag in board row, nominations, snake row, snake recs, auction card,
  values table; non-blocking `loadInjuries()` call in `render()`
- `app/draft/draft.css` — `.inj-flag { vertical-align: middle; margin-left: 3px; white-space: normal; border-radius: 8px; padding: 2px 6px }`
- `docs/draft-tool/injury-status.md` — added Part 2 sections
- `tests/test_draft_news.py` — 5 new pure-logic tests for display readiness
- `tests/test_draft_injury_flag_render.py` — new headless browser test module (16 tests)
- `tests/registry/draft_injury_flag_render.txt` — shard 5 registry entry

## Key decisions

**Pricing date per source.** `pricingDateFor(key)` maps `prices.source[key]`
to `asOf.vegas`, `asOf.projections`, or `asOf.pullDate`. Manual overrides and
analyst paste signals don't change pricing date; they adjust DDF Value or
target/fade only.

**Non-numeric keys skipped.** Keys like `fp:xxx` or `espn:xxx` are not in the
injury DB (bigint), so `injuryFlagHtml` returns `""` for them.

**Non-blocking load.** The load fires the first time the page is drawn with the
flag on, errors are caught with `console.warn`, and the flags are filled in
place when the data arrives, with no redraw.

**Test bundle fix.** The initial bundle used for headless tests had only 2
players and no projections for key 9001. With a tiny dataset the engine's
market ranking logic does not assign a source, so `pricingDateFor` returned
null and no flag appeared. Fixed by adding a projection to key 9001 and
setting `asOf.projections = "2026-11-01"` (inside history), giving both
players `source="proj"` and a valid pricing date.

## Tests run

- `tests.test_draft_news` (32 tests): OK
- `tests.test_draft_injury_flag_render` (16 tests): OK
- `tests.test_draft_flags` (32 tests): OK
- `tests.test_draft_app_render`: OK
- `tests.test_draft_nominations_render`: OK
- `tests.test_draft_opponent_flags_render`: OK
- `tests.test_draft_card`: OK

## Lead corrections before review (12:31 run)

- **Label:** a cleared player read "Off IR" whatever his old status. In the live
  view, 53 of 71 players cleared since 2026-11-15 were never on IR. The label
  now names the old status ("No longer Out since Nov 5").
- **Typing:** late injury data redrew the page and cleared the board's player
  and team boxes and Setup's league link and paste boxes. No redraw happens
  while a field other than `sold-price` has focus.
- **Date:** dates are read and shown as UTC, so readers ahead of Chicago no
  longer see the day before.

Each has a test that fails on the version before this change.
- **Saved links (Codex finding on `25de8b141`):** opening a saved link swaps the
  page's flags without a reload. The flag now follows the current setting, and
  the history loads the first time it is on.
- **`tests/test_draft_values_flow.js`** failed on GitHub at `25de8b141`: it runs
  `valuesHtml` on its own and had no stand-in for `injuryFlagHtml`. Added one; no
  assertion changed.
- All 53 draft suites in `tests/registry/draft_*.txt` pass after these changes.

## Independent review of `4215c4dc5` (changes needed), and the fixes

- **Phones:** a long label could not wrap, so it pushed Bid to and Should sell
  off the table at 375 to 430 px. It wraps now.
- **`vegas+proj`:** used only the Vegas date. It now uses the older of the two
  dates, and shows no flag if either is missing.
- **Redraw:** arriving data redrew the page, which lost focus and unsaved text.
  Flags are now filled in where each name already is. This replaces the
  focused-field rule above.
- **Tests:** each price source's date, every place the flag shows, phone widths
  and the in-place fill. The first, third and fourth fail on `4215c4dc5`.
