## 2026-11-30 - USA Today ingest fails on the local runner (JEG-1700)

Contract: find why the USA Today probe "gave up after 4 failed ingests" on
2026-11-30 and fix it before the Week 13 chart.

Two causes, both from the move to the local act runner (JEG-1749):

1. The relay refused the runner's key. usatoday.com walls the Mac's Comcast IP
   just as it walled GitHub's, so the ingest falls back to the `usatoday-fetch`
   relay. The runner sends a new `sb_secret_` key; the relay only knew the
   legacy service-role key and JWT, and answered 403.
2. The runner dropped dispatches. The probe starts one `trade-chart-ingest`
   per source in the same second. `run-workflow.sh` locked on the workflow
   file name, so every dispatch after the first exited "already running".

Fix: `supabase/functions/usatoday-fetch/auth.ts` also accepts the project's
secret keys (from `SUPABASE_SECRET_KEYS`, on either header); `run-workflow.sh`
locks on workflow plus inputs, so a different-input dispatch waits for the run
lock and an identical one still skips.

### Verified (check named)
- Probe log (`public.source_probe_log`): usatoday dispatched at 00:35, 03:46,
  06:35 and 09:35 UTC on Nov 30, each with cbs (and fantasypros at 00:35)
  in the same second except 09:35.
- Monitoring (`monitoring.check_observations`): the only usatoday ingest that
  ran was 09:36 (INGEST_FAILED); cbs ran at 06:36 (ok). The relay's edge log
  has a single call in the window (09:36:04), so the other three never ran.
- Relay edge log, 09:36:04: status 403 from the edge runtime, request from
  Comcast (Hoffman Estates), apikey and authorization prefix `sb_secret_`, no
  JWT role. The last good call (2026-11-29 00:35, GitHub, Microsoft) carried a
  service_role JWT and got 200.
- `tests/test_usatoday_relay_source.py` RelayCaller: fails with the old rule
  (secret key on both headers and on apikey only get ""), passes with auth.ts.
  Anon JWT, publishable key, unknown secret key, empty and unreadable env stay
  refused.
- `tests/test_local_runner_lock.py`: with the old script the usatoday dispatch
  exits "already running" while a cbs run holds the lock; with the fix it
  waits. An identical dispatch (keys reordered) still skips.

### Claimed, not confirmed
- The Edge Function env exposes `SUPABASE_SECRET_KEYS` with the runner's key
  (Supabase docs say every project gets it). Confirm with one relay call after
  deploy.
- The 09:36 run was recorded as INGEST_FAILED rather than SOURCE_BLOCKED;
  likely act not passing a failed step's outputs. Not checked (run logs are on
  the Mac).
- Takes effect on the Mac only after `ci/local/install.sh` copies the scripts.
