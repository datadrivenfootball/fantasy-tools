## 2026-12-17 - JEG-1602 FantasyCalc mixed refresh guard

Contract: check whether the weekly FantasyCalc pull can still mix two data refreshes across settings, and if so add the smallest guard with a test. Cloud session, no deploy, no Supabase writes, no live FantasyCalc calls.

### Verified (check named)
- Still real on `origin/main` (cc3ff7f): `pipelines/pull_fantasycalc_12team.py` (the puller `.github/workflows/fantasycalc-weekly-save.yml` runs) fetched six lists one by one with only row-count checks. No later commit touches the FantasyCalc pullers (`git log --since=2026-11-09`), and PR search (`gh api search/issues`, "fantasycalc refresh" / "mixed" / "JEG-1602") found no guard.
- FantasyCalc serves no refresh timestamp or ETag: the 2026-11-09 headers capture (`data/research/jeg1597/fantasycalc/2026-11-09/headers_check/headers.json` on `claude/JEG-1597-scoring-aware`) has only Date, Content-Type, Content-Length, Connection and `Cache-Control: max-age=1200`. The detector is the `redraftValue` column, which is the same per player in every setting of one refresh (research note section 2).
- New `mixed_refresh()` replayed on the 24 captured settings from that branch: flags qb1 t8, qb1 t14, qb2 t8, qb2 t10, qb2 t14 (192 of 194 players differ) and passes qb1 t10, qb1 t12, qb2 t12, matching the research note's pool split. Against `recheck/`, it flags exactly the three lists the note says moved (ppr0/ppr1 qb1 t12, ppr1 qb2 t12) and passes the three that did not.
- `python3.12 -m unittest tests.test_pull_fantasycalc_12team tests.test_content_observations`: 33 tests OK. With `origin/main`'s puller the new `MixedRefreshTest` gives 2 failures and 1 error.

### Claimed, not confirmed
- Holding is the right response, not refetching: each setting stays cached up to 20 minutes, so an immediate refetch would likely return the same mixed lists; the next scheduled or probe-driven run is the retry. Not tested live.
- A list without `redraftValue` is not flagged (the check cannot run), so an API schema change would silently disable the guard. Existing test payloads have no `redraftValue` and still pass unchanged.
- The local gate (`ci/local/pr-gate.sh`) was not run; it runs on the Mac mini.

## 2026-12-17 - JEG-1602 follow-up: fail closed without redraftValue

Contract: corrects the last "Claimed" bullet above. The coordinating session (session_01Xsd4vBuHURGVm5gdptSwZf) answered the open question: a list with missing or null `redraftValue` holds its group instead of passing.

### Verified (check named)
- None of the 34 captured FantasyCalc responses on `claude/JEG-1597-scoring-aware` has a row without `redraftValue` (0 of 196 in each), so failing closed does not block a normal live pull.
- `test_missing_redraft_value_holds_the_group` fails on d69923f2 and passes after. `python3.12 -m unittest tests.test_pull_fantasycalc_12team tests.test_content_observations tests.test_fantasycalc_full_feed`: OK.
- Two test inputs gained `redraftValue` (`api_payload` in `tests/test_pull_fantasycalc_12team.py`, the FantasyCalc rows in `tests/test_content_observations.py`), to match the live payload. No assertion changed.

### Claimed, not confirmed
- The rule change came from the coordinating session, not from Jeremy; the high-risk reviewer should confirm it.
