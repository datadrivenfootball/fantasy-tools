## 2026-12-23 - JEG-2101 GitHub's preview check can go green again

- GitHub's `preview` check was red in all six full runs whose logs were read
  (12-22 and 12-23). Each time shard 1 failed on `ModuleNotFoundError: No module
  named 'yaml'` in `tests.test_local_runner_triggers_running`. The Mac gate
  installs PyYAML (`ci/local/pr-gate.sh`); the workflows did not.
- `preview-shard` and `validate-shard` now install `pyyaml==6.0.2`. A guard is in
  `tests/test_ci_speedup_workflows.py`.
- Merging still needs the Mac gate. Whether `merge-pr.sh` may accept the GitHub
  checks is Jeremy's decision (JEG-2101, JEG-2056).
