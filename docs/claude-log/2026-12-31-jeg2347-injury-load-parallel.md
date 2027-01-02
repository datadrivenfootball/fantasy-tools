# JEG-2347: load injury history pages in parallel

Date: 2026-12-31

## What changed

`app/draft/draft-news.js` — `loadInjuryStatus` now uses parallel paging:

1. Page 0 is requested with `Prefer: count=exact`. Supabase returns a
   `Content-Range: 0-999/4725` header (confirmed exposed via
   `Access-Control-Expose-Headers` for browser cross-origin requests).
2. The total is parsed from the header. Remaining pages are fetched
   simultaneously with `Promise.all`, keeping the stable order
   `player_key,snapshot_date`.
3. If `Content-Range` is missing or unparseable, the loader continues
   sequentially from page 1 using the rows already in hand (no wasted
   first request).
4. If the assembled row count does not match the declared total, the
   loader falls back to a full sequential re-fetch from offset 0.
5. Any HTTP error still rejects.

`checkInjuryChange` and `buildMap` are unchanged.

## Wording fixes

- `app/draft/draft-app.js:1264` — comment still said `?beta=news`; updated
  to reflect that the flag is on by default since JEG-2342.
- `tests/test_draft_values_flow.js:25` — same stale wording; updated.
- `docs/draft-tool/process.md` — `news` added to the DEFAULT_ON list in
  the Git section.
- `docs/draft-tool/injury-status.md` — `loadInjuryStatus` description
  updated for parallel paging.

## Tests added (`tests/test_draft_news.py`)

- `test_single_page_makes_exactly_one_request`
- `test_parallel_pages_all_fetched_simultaneously` (Content-Range present,
  2001 rows, 3 total fetches)
- `test_missing_content_range_falls_back_to_sequential`
- `test_count_mismatch_falls_back_to_sequential`
- `test_http_error_on_later_page_rejects`

All 37 tests pass.

## Real-data check

Old sequential: 920 players, 1855 ms (5 requests serial).
New parallel:   920 players,  968 ms (1 + 4 parallel requests).
Maps deep-equal; `checkInjuryChange` identical for all 920 players on
pricing dates 2026-10-09, 2026-11-15 and 2026-12-30.
