# JEG-2227: a search on Values has a rank range of its own

**Branch:** `claude/jeg-2227-search-range` (PR #2836) · **Date:** 2026-12-25

This replaces the first version of the branch (`0e5beee11`). That one showed a search from rank 1 but wrote what a reader did during
the search into their own range (5 to 40, a search, a drag: 1 to 40), and started a position filter at rank 1 as well.

**Causes** (`app/next/values-chart.js`)

1. One range served both the full list and the hits of a search. Ranks 5 to 12 therefore hid the four best hits, and every
   change during a search stayed after it: 5 to 40, one down and one up, and the search cleared gave 5 to 25.
2. Full screen, pinch: a search also lists players without a value, numbered on after the last rank. With one of them between the
   fingers, a pinch out worked from a rank past the end and gave ranks 1 to 3.

**What it does now** (the coordinator's design)

- A text search has a range of its own. It starts at the best hit and goes to the count that is switched on. Another text starts again.
- Sliders, numbers, nudges, drag and pinch during a search change that range only. When the search is cleared, the reader's
  own range is back as it was. The count buttons and Reset set both.
- **Why the count and not the reader's own last rank:** a reader who looks at ranks 5 to 12, or zoomed in to 1 to 3, would get only the
  first few hits and nothing that says so. The count is on the page, as the button that is switched on. The cost: with 5 to 40 and
  the count at 25, a search with more than 25 hits shows 25 until the reader raises it.
- A position filter alone works as it did: ranks 13 to 24 of the running backs are ranks 13 to 24. `lastRank` is still
  needed for it, so it stays as it was.
- Pinch: a player without a value counts as the last rank. That alone was not enough: after a pinch in on the middle of
  the hits, a pinch out at the side of the chart moved only one end. During a search, what one end cannot take now goes to the
  other, so a pinch out always gets back to every hit. Without a search, pinching works as before.

**Changed expectations in `check_range`** (JEG-2215's test; everything else in it is as on main)

- 5 to 40 (and 5 to one more than the hits) with a search on: rank 1 to the last hit, before and after the drag. It was rank 5 on. A
  search now shows its best hits.
- "Made smaller during the search", then cleared: the reader's own range. It was the smaller one. A change during a search now
  belongs to the search.

## Verified (check named)

- New, private, in `test_jeg2215_values_range_render`: `test_a_search_has_a_range_of_its_own` and
  `test_a_pinch_out_during_a_search_ends_on_every_hit`. Public: `test_values_a_search_has_a_range_of_its_own` in
  `test_public_site_render`, with the same steps. All at 1280 and 375, without timed waits.
- The first one does eight things to the range during a search, each from four ranges, then text changes, count buttons,
  Reset and the position filter. The pinch test fails when no last name has hits with and without a value; it does not skip.
- On main's page both fail for the reasons above, private and public: 1 to 40 comes back as 1 to 25 after one down and one up, and
  the pinch ends on 1 to 3. Without the "other end" part the pinch test fails too. `0e5beee11` fails the range test (private page).
- The new and the changed tests pass five times in a row, private and public.
- All 56 modules that name `values-chart` or `values.html`, on today's data. Four fail, the same four as before this change:
  `test_injury_flag_render`, `test_jeg1393_r7_wording`, `test_values_chart_your_stars_render`, `test_values_page_engine_parity`. All
  four pass on the gate's pinned snapshot, and so do the range tests, `test_values_chart_fullscreen_render`, `test_answers_site` and
  `test_public_site_render`.
- `make sync` works on this branch and on main's page, with `~/ddf-runner/gates/venv/bin` first on `PATH`. The first version of this log
  said that it fails on main; that was the bare `python3` of this Mac: 3.9.6, which
  cannot read a time that ends in `+00` (`build_week_history.py`). Tried both ways.

## Claimed, not confirmed

- The full gate was not run. The pinch test sends pointer events to the page; it was not tried with fingers on a phone.
