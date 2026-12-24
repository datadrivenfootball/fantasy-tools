## 2026-12-24 - JEG-2146 Stale fallback status: same-date ESPN refusal now shows amber

Ticket JEG-2146, branch `claude/jeg-2146-stale-fallback-status`, base `origin/main` 67d8bd360. Files changed:
`pipelines/record_bake_stale_fallback.py`, `tests/test_bake_stale_fallback.py`, this log.

### The gap

After #2761 (JEG-2145), `check_espn_bake_csv.py` refuses a downloaded ESPN CSV whose numbers differ from what Supabase
stores, even when the date is the same. The workflow then falls back to the committed anchor
(`data/inputs/espn_projections.csv`). `record_bake_stale_fallback.py` only compared dates, so a same-date refusal left the
status page green while the committed CSV held numbers that did not match Supabase's latest rows.

### The fix

`record_bake_stale_fallback.py` now also compares numbers when anchor date == Supabase latest date:

- **Same date, numbers match** → ok (not stale; existing behaviour preserved).
- **Same date, numbers differ** → stale (`p_ok=False`, error code `STALE_FALLBACK_ESPN:anchor=…,numbers_differ=true`; amber on
  the status page, escalates to alert after 24 h as before).
- **Same date, Supabase unreachable** → unknown, treated as ok (no false alarm; same contract as the date-comparison path).
- **Older date** → stale as before; date comparison takes priority.

Three new helpers were added to `record_bake_stale_fallback.py`:

- `_csv_rows(espn_csv)` – reads all rows from the committed CSV, returns None on any read error.
- `_supabase_rows_for_date(vintage)` – fetches Supabase ESPN rows for the given date using `gh_sbclient.get_all`, returns None
  on failure.
- `_numbers_match(espn_csv, vintage)` – calls `content_problems` from `check_espn_bake_csv` (the existing comparison) and
  returns True/False/None; wraps the comparison in a try-except so a bad return from the client never raises.

`build_payload` and `stale_fallback_entry` both gained an optional `numbers_ok: Optional[bool] = None` parameter. The `run()`
function populates it only when anchor == latest, so the second Supabase call (fetching all rows) is skipped on stale-date runs.

The GitHub Actions warning message for the numbers-differ case uses plain words and names no source, as required.

### Tests

New class `SameDateNumbersDifferTest` in `tests/test_bake_stale_fallback.py` (11 cases):

- `test_same_date_numbers_differ_is_stale` — the guard test; would have failed on the old code (old `build_payload` returned
  `ok=True` unconditionally when `days == 0`).
- `test_same_date_matching_numbers_stays_green`
- `test_same_date_supabase_failure_stays_green`
- `test_older_date_still_stale_regardless_of_numbers`
- `test_stale_entry_same_date_numbers_differ`
- `test_stale_entry_same_date_matching_numbers`
- `test_stale_entry_same_date_supabase_failure`
- `test_same_date_numbers_differ_records_not_ok` (end-to-end via `main()`)
- `test_same_date_numbers_match_records_ok` (end-to-end via `main()`)
- `test_recovery_clears_when_numbers_match`

The existing 22 tests in the file all still pass (32 total).

### Verified

```
nice /Users/botcomp/code/fantasy-tools/.venv/bin/python -m pytest tests/test_bake_stale_fallback.py -q --tb=short
32 passed in 0.09s
```

Gate not run (PR-only gate; gate runs on the Mac mini). No value-model, published-number, launchd or Supabase write changes.
