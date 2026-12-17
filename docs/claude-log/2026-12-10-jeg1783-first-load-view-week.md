## 2026-12-10 - JEG-1783: value chart first load uses view's week

Fix `buildSourceFreshness()` in `product-data.js` so the first-load reference
week is the view's week (oldest any weekly source has reached), not the newest.

**Root cause:** `referenceWeek = Math.min(Math.max(...weeklyWeeks), currentWeek)`.
When FantasyCalc published Week 13 and other sources were on Week 12, the content
week had already flipped to 13, so referenceWeek = 13 and Week 12 sources were
excluded on first load — only FantasyCalc showed.

**Fix:** `referenceWeek = Math.min(...weeklyWeeks, currentWeek)`. Reference = view's
week = oldest current source week, capped at the content week. No current source
can be below the min, so the first load always shows the full current set.

### Verified (check named)

- **FreshnessFlagTest (5 tests):**
  - `test_mixed_week_uses_view_week_no_exclusion` — referenceWeek = 4 (not 5) in
    mixed scenario; `first_load_excluded = []`; FantasyCalc "current".
  - `test_negative_max_week_reference_is_caught` — USE_MAX_WEEK mutation
    (old Math.max behaviour) fails the guard.
  - `test_all_older_flagged_but_first_load_kept` — HONEST scenario unchanged (all
    Week 4, contentWeek 5): nothing excluded, sources flagged "older".
  - `test_negative_calendar_only_exclusion_is_caught` — EXCLUDE_BY_CALENDAR
    mutation (referenceWeek = contentWeek) still fails HONEST check.
- **PairRegistryTest:** `test_behind_source_available_on_first_load_in_mixed_weeks`
  — usatoday Week 4 is available, not excluded on first load, reason_code = None.
- **Full suite (30 tests):** `python3 -m unittest tests.test_source_freshness` — all pass.
