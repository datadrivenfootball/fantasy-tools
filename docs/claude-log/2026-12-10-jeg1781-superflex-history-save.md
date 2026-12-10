## 2026-12-10 - JEG-1781: Save superflex/2-QB natives in history weeks (pipeline save part)

This PR covers the data-saving side only. The engine-pricing side (reading
`natives_sf` during mixed weeks in `snapshot_natives()`) is a separate T1 Opus
task to be started from the Linear ticket handoff.

**Files changed:**
- `pipelines/build_week_history.py`
  - Supabase fetch grain: `&qb_slots=eq.1` → `&qb_slots=in.(1,2)` to also pull 2-QB rows
  - `published_entries_from_rows()`: separates 1-QB and 2-QB rows; 2-QB rows
    attached as `entry["natives_sf"]` when a matching 1-QB group exists (same
    source/week/bake); no entry if 2-QB rows have no 1-QB counterpart
  - `validate_week_doc()`: accepts optional `natives_sf` with the same
    scoring-keyed structure check as `natives`
- `tests/test_jeg1781_sf_history.py` — 7 unit tests for the new behaviour
- `tests/registry/jeg1781_sf_history.txt` — registers tests on shard 2

### Verified (check named)

- **7 unit tests in `tests.test_jeg1781_sf_history`:** all pass.
  - sf rows saved to natives_sf
  - no sf rows → natives_sf key absent
  - sf-only rows with no 1-QB group produce no entry
  - 2-QB values do not contaminate 1-QB natives
  - multiple scorings in natives_sf
  - validate_week_doc accepts valid natives_sf
  - validate_week_doc rejects corrupt natives_sf
- **`tests/registry/run.py --shard 2`:** all tests pass with the new registry entry.

### Claimed, not confirmed

- Real history capture with qb_slots=2 rows from Supabase: requires a live
  Supabase run on the Mac runner.
- Engine pricing from `natives_sf` during mixed weeks: handled by the separate
  Opus task (see handoff on JEG-1781).
