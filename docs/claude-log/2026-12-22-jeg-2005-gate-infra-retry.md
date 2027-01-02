## 2026-12-22 - JEG-2005 — Chromium launch abort is INFRA, retried once

Contract (Jeremy, 2026-12-22, option A on JEG-2005): a gate step that fails with
the headless Chromium launch abort (`mach_port_rendezvous` / `bootstrap_check_in`)
is INFRA, retried once, and never recorded as `failed`; a second abort records
INFRA so the poller may try the head again.

### Changed
- `ci/local/pr-gate.sh`: `is_chromium_launch_abort` (grep of the failing step's
  own log only) and `run_step`; blocking steps that abort are rerun once after
  `DDF_GATE_INFRA_RETRY_DELAY_S` (default 30 s). Abort twice with no real failure:
  result `infra <sha> <time> <log>`, status `error`, PR comment `INFRA`, exit 4.
  A real failure anywhere still gives `failed`.
- `ci/local/merge-pr.sh`: explicit `infra*)` refusal (the catch-all already refused it).
- `ci/local/triggers.py`: `gate_tried` meant one automatic gate per head ever, so an
  `infra` result alone would never be re-gated. `gate_infra_retried` allows one more
  automatic gate per `infra` head, then stops.

### Verified (check named)
- `tests/test_local_gate_infra_retry.py`: 12 tests pass; 5 of them fail against
  origin/main's three scripts (mutation check), 2026-12-22.
- Existing gate-script suites pass: test_local_runner_gate_queue, test_draft_fast_gate,
  test_gate_inherited, test_local_runner_triggers_running (56 tests with the new
  module); `ci/local/test_local_runner.py` 7 tests. shellcheck: no new warnings.

### Claimed, not confirmed
- Not run on the runner and not run against a real Chromium abort; the abort text in
  the test is modelled on the 2026-12-17 logs quoted in JEG-2005.
- A step that fails only as a knock-on effect of an aborted earlier step (no marker in
  its own log) stays `failed`.
