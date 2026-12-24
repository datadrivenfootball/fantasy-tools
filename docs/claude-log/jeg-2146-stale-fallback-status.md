## 2026-12-24 - JEG-2146 Stale fallback status: same-date ESPN refusal now shows amber; unknown records nothing

Ticket JEG-2146, branch `claude/jeg-2146-stale-fallback-status`, base `origin/main` 67d8bd360. Files changed:
`pipelines/record_bake_stale_fallback.py`, `pipelines/monitor_alerts.py`,
`tests/test_bake_stale_fallback.py`, this log.

### The gap

After #2761 (JEG-2145), `check_espn_bake_csv.py` refuses a downloaded ESPN CSV whose numbers differ from what Supabase
stores, even when the date is the same. The workflow then falls back to the committed anchor
(`data/inputs/espn_projections.csv`). `record_bake_stale_fallback.py` only compared dates, so a same-date refusal left the
status page green while the committed CSV held numbers that did not match Supabase's latest rows.

A second flaw in the original code (JEG-1788): when any read failed (no anchor date, Supabase unreachable), the script
recorded `p_ok=True`. That reset `last_ok_at` and restarted the 24 h alert clock, potentially clearing a real amber.

### What counts as stale (new rules)

| State | Old behaviour | New behaviour |
|---|---|---|
| Anchor date < Supabase latest | amber | amber (unchanged) |
| Anchor date == Supabase latest, numbers match | green | green (unchanged) |
| Anchor date == Supabase latest, numbers differ | green (gap) | amber (JEG-2146) |
| Anchor date == Supabase latest, rows fetch fails or empty | green (flaw) | nothing recorded; previous status stands |
| Anchor date > Supabase latest (freshly baked) | green | green (unchanged; not stale) |
| Any read fails (no anchor, Supabase unreachable) | green (flaw) | nothing recorded; previous status stands |

**Decision – anchor newer than Supabase:** recorded as ok. The committed CSV was freshly baked and is ahead of the sync;
that is not a stale-fallback state. We have full information and the right conclusion is "not stale."

**Why record nothing for unknown:** recording `p_ok=True` moves `last_ok_at` to now, which restarts the 24 h clock and can
clear a real amber. The check runs every 6 h, so one skipped observation is safe and the previous status stands until a
definitive read succeeds.

### Code changes

**`record_bake_stale_fallback.py`**

- Replaced `_supabase_rows_for_date` (used `gh_sbclient`) with a call to `supabase_rows()` from `check_espn_bake_csv.py` (uses
  `sbclient`, which `rebuild-chain.yml` shims to `gh_sbclient.py`). The two checks now share the same comparison and cannot
  drift apart.
- `_numbers_match`: empty row list from Supabase returns None (unknown); `supabase_rows` exception also returns None.
- `build_payload` now returns `None` instead of a payload with `p_ok=True` when any input is unknown. Callers must check for
  None before recording.
- `run()`: when `build_payload` returns None, prints a warning and returns 0 without calling the RPC. The job never fails.
- Removed unused `import json`.

**`monitor_alerts.py`**

- Updated the `# (format: ...)` comment to document both error-code formats.
- Updated the alert body to say "not current — either older than Supabase's latest snapshot, or same-date but with different
  numbers" instead of "older than Supabase's latest ESPN snapshot."

### Tests

36 total (was 32). New tests:

- `PayloadTest.test_same_date_no_numbers_check_is_unknown` — `build_payload(date, date, owner)` returns None. Fails on the
  head before this fix.
- `NoFalseAlarmTest.test_same_date_numbers_unknown_records_nothing` — `numbers_ok=None` with same date → no RPC. Fails on
  the head before this fix.
- `SameDateNumbersDifferTest.test_empty_supabase_rows_records_nothing` — `get_all` returns `[]` → no RPC. Fails on the
  head before this fix.
- `SameDateNumbersDifferTest.test_failed_row_read_records_nothing` — `get_all` raises → no RPC. Fails on the head before
  this fix.

Updated tests (previously pinned unknown=ok, renamed to reflect new behaviour):

- `NoFalseAlarmTest.test_supabase_unreachable_records_nothing` (was `records_ok`)
- `NoFalseAlarmTest.test_mixed_dates_anchor_records_nothing` (was `test_mixed_dates_record_ok`)
- `NoFalseAlarmTest.test_undecodable_csv_never_fails_the_job` — `sent` changed from `[True]` to `[]`
- `NoFalseAlarmTest.test_comparison_guard_is_load_bearing` — asserts None not True for unknown inputs
- `PayloadTest.test_fresh_anchor_produces_ok` — now requires `numbers_ok=True`
- `AlertEscalationTest.test_alert_body_mentions_espn_scrape` → `test_alert_body_covers_numbers_differ_case`

### Verified

```
nice /Users/botcomp/code/fantasy-tools/.venv/bin/python -m pytest tests/test_bake_stale_fallback.py -q --tb=short
36 passed in 0.15s
```

Gate not run (PR-only gate; runs on the Mac mini). No value-model, published-number, launchd or Supabase write changes.
