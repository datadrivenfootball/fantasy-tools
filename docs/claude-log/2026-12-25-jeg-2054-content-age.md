## 2026-12-25 - JEG-2054 content age in pull health

Contract: extend draft_pull_health.mjs to report and fail on old source
content (source_updated_at), season-aware, without touching the existing
pull-freshness behaviour.

### Verified (check named)
- Live GET confirms fantasypros_ecr has source_updated_at populated (2026-09-10), espn always null, ffc_adp column absent — verified by curl against draft_pulls and draft_adp with publishable key.
- 42 tests pass on new code: `pytest tests/test_draft_pull_health.py -q` → 42 passed.
- New content-age tests fail on original code (confirmed before restoring new code).
- Live run exits 0 with output: `draft pull health: OK fantasypros_ecr ok 7.4h content 106.8d; espn ok 7.4h; ffc_adp ok 7.4h` — correct off-season behaviour, informational only.

### Claimed, not confirmed
- pr-overlap.sh reported no conflicts (run after commit, before push).

## 2026-12-25 - JEG-2054 content age review fixes (new commit)

Contract: apply lead review corrections to fix 5 issues found in PR 2826.

### Verified (check named)
- 49 tests pass after fixes: `pytest tests/test_draft_pull_health.py -q` → 49 passed.
- 4 new fix tests confirmed failing on a7c72cb30 before restoring new code (fixes 1, 3, 4).
- Fix 2 (content unknown year-round): live output shows "content unknown" for espn and ffc_adp.
- Fix 5 ((info) branch removed): confirmed limitDays/limitMs is null when failing=false; branch deleted.
- Live run exits 0: `draft pull health: OK fantasypros_ecr ok 7.5h content 106.8d; espn ok 7.5h content unknown; ffc_adp ok 7.5h content unknown`

### Claimed, not confirmed
- pr-overlap.sh run after first commit still clean; not re-run after second commit (same files).
