## 2026-11-30 - JEG-1755: per-test registry to stop Makefile merge conflicts

Contract: add `tests/registry/` so new deploy-gate tests can be registered as
individual files, stopping the merge conflicts caused by parallel PRs appending
to the same Makefile lines.

### Verified (check named)

- `make -n` equivalence: before/after diff for `test-core` and each shard shows
  only the two new lines appended per target (comment + registry runner call);
  no existing lines modified or removed.
- `python3 -m unittest tests.test_validate_shards` (26 tests) green, including
  the new `RegistryGuardTest` class and two new `ValidateShardsTest` cases.
- `python3 -m unittest tests.test_registry_runner` (26 tests) green, covering
  parsing, shard filtering, failure propagation, malformed files, and duplicate
  detection.
- Validation coverage suite (`tests.test_validate_shards
  tests.test_preview_workflow_matches_pages tests.test_deploy_gate_unconditional
  tests.test_ci_speedup_workflows`) — 98 tests green.

### Claimed, not confirmed

- `ci/local/pr-gate.sh` running in background; result posted when complete.
- Registry runner integration with live CI (no entry files in the registry yet).
