# JEG-2414 — Stopped-jobs alert (2027-01-01)

## What was built

`pipelines/stopped_jobs_alert.py`: a standalone script that asks the GitHub API
for the newest `workflow_dispatch` run of `source-vintage-check.yml` on `main`.
If the newest run is more than 3 hours old, it opens one
`ops-alert` GitHub issue with key `scheduled-jobs-stopped`. It closes the issue
when runs resume. When the API is unreadable or returns empty/malformed data it
prints a warning and leaves any open issue alone.

`monitor_alerts.py`: added `in_stopped_jobs_scope(key)` and `_default_scope()`
(the new name for the old inline lambda). Updated the default `scope` in
`plan()` and `reconcile()` — and the one explicit lambda in `main()` — to use
`_default_scope`, which excludes the stopped-jobs key. This prevents
health-artifacts.yml from ever closing the stopped-jobs issue.

`.github/workflows/source-lateness.yml`: added `actions: read` permission and
a new step "Scheduled-jobs stopped alert (JEG-2414)" with
`if: always() && inputs.week_held_drill != 'true'` and `continue-on-error: true`.
Branch runs pass `--dry-run` so they print without touching issues; main runs
call reconcile.

`tests/test_stopped_jobs_alert.py`, `tests/registry/stopped_jobs_alert.txt`
(shard 1), `docs/source-lateness.md`: new test file, registry entry, doc update.

## Verified (check named)

- `tests/test_stopped_jobs_alert.py` passes, including `main` run against a
  faked GitHub: opens when stopped, closes on resume, touches nothing when the
  list is unreadable, and exits 1 when the alert can't be delivered
- With main's `monitor_alerts.py` the new test file fails
- The tests that pin `source-lateness.yml` and the alert keys pass
- Dry run against real repo: newest dispatch run is 4.4 h old → alert text
  printed, "dry run: no issues touched"
- `in_stopped_jobs_scope` and `_default_scope` are unit-tested for both scope
  directions (owner sees its key; non-owner does not)

## Claimed, not confirmed

- GitHub CI gate not run (targeted tests only, per brief)
- Mac ci/local end-to-end not run; behavior reviewed from code:
  - The step sets `GITHUB_TOKEN` to empty on non-main refs, which makes the
    script print "GITHUB_REPOSITORY/GITHUB_TOKEN not set: printing only" and
    exit 0 — same as `--dry-run` for branch runs. On main, `secrets.GITHUB_TOKEN`
    is the Actions built-in token, which has `actions: read` (now declared in
    `permissions`). The Mac runner (`act`) supplies its own PAT from Keychain,
    which already has `workflow` scope (sufficient for `actions: read`).
- No live issue opened or closed (dry-run only per brief)

## Decisions for Jeremy

None. The alert text says "check `github_dispatch_token` in Supabase Vault"
(no token value printed or read). Only Jeremy replaces the token when it expires.

### 2027-01-02, after GitHub's early test
- `test_timestamps.test_no_raw_calls` failed on `0e0ebd6a2`: the alert read the run's time with `datetime.fromisoformat`,
  which breaks on some times before Python 3.11. It now uses `parse_iso_timestamp`. Verified: `test_timestamps` and
  `test_stopped_jobs_alert` pass.
