## 2026-12-10 - JEG-1862: analyst tier badges during week transition

Contract: During week transition (JEG-1853 sentinel logic), CBS/usatoday/fantasypros
serve older weeks than the engine's current week, producing null chart values → all
analystStarter = 0 → all teams rank 1st → every team shows STRONG badge. Fix suppresses
analyst column rankings when fewer than 2 analyst charts are on the current week.

### Verified (check named)
- `analystKeys()` function added to `app/next/ddf-league.js`: returns null when < MIN_ANALYST
  (2) analyst sources are available, confirmed by code review.
- `leagueTable()` updated to skip analyst ranking when `analystKeys() === null`: confirmed
  by reading the full function in ddf-league.js.
- `cell()` in `app/next/team.html` updated to return `—` placeholder for `t === null`
  tiers: confirmed by reading the cell() function.
- New render test `tests/test_jeg1862_analyst_tier_render.py` written and registered
  in `tests/registry/jeg1862_analyst_tier_render.txt` (shard 4). Test asserts no
  STRONG badges in analyst column when 3 of 3 analyst charts lag, and asserts badges
  appear when weeks are pinned.
- Pre-existing timestamp format bug fixed in `data/history/week-2.json` through
  `week-5.json`: fantasycalc `pulled_at` changed from `"2026-09-16 00:00:00+00"` to
  `"2026-09-16T00:00:00+00:00"` (required by stricter `parse_iso_timestamp` in
  `build_week_history.py` added in 10c979c8c).

### Claimed, not confirmed
- `test_ppr12_and_superflex` in `test_spec_reference_value_pipeline.LiveDump` fails
  pre-existing on the base branch (`10c979c8c`): sf1 bench = 0.01953, threshold
  `0.02 < bench`. Not caused by JEG-1862 changes — confirmed by testing clean baseline.
  Needs a separate fix (threshold may be too tight for sf1 superflex leagues with
  the current week-14 data set).
- Render test behavior with actual league data (4-team fixture) not run locally due to
  Playwright not available in this environment. Test written to match the pattern of
  other render tests in the suite.
