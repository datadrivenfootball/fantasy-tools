## 2026-12-17 - JEG-1955 draft fast gate (PR 2646)

Contract: a PR that touches only draft paths (`app/draft/`, `docs/draft-tool/`, `tests/test_draft_*`, `tests/draft_*`,
`tools/draft_*`) runs the draft gate (draft suites, `dist/draft/` build, page render test, about 5 minutes) instead of the
full local gate, and records a `draft-lane` result. Any other path takes the full gate.

Files: `ci/local/draft_gate.py`, `ci/local/pr-gate.sh`, `tests/test_draft_fast_gate.py`,
`tests/registry/draft_fast_gate_paths.txt`, `docs/local-runner.md`, this log.

Codex P1 fixes (2026-12-17, Draft Lead):
- `pr-gate.sh` lists changed paths with `git diff --no-renames`, so a file moved into a draft path still reports its old
  non-draft path and the PR takes the full gate.
- This session log.

### Verified (check named)
- `bash -n ci/local/pr-gate.sh`: syntax OK.
- Synthetic repo, `git mv app/next/ai.html docs/draft-tool/ai.html`: `git diff --name-only` lists only the new path;
  `--no-renames` lists both. `draft_gate.py --check-draft-only` on both paths exits 1 (full gate).
- `python3 -m unittest tests.test_draft_fast_gate`: OK, including the two new rename tests.

### Not verified
- The runner at `~/ddf-runner` runs its own copy of `ci/local/`. The fast lane takes effect there only after the install
  step, which needs Jeremy's yes (runner config).
