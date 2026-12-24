## 2026-12-23 - JEG-2101 merge-pr.sh accepts either full gate

- A full Mac gate took 99.6 minutes (`5a4452282`) and the Mac runs one at a time.
  GitHub runs the same checks in parallel in about 30 minutes.
- `ci/local/merge-pr.sh` now accepts GitHub's `preview` and `v2-render` at the PR's
  exact head when the Mac has no result for it. It refuses if either is missing,
  unfinished or not green, or if any other GitHub Actions workflow on that head failed
  or is unfinished. Only the newest run of each workflow counts: on #2693 a superseded
  run left cancelled placeholder jobs that would have blocked the merge for good. A Mac failure still blocks. The draft-lane check is unchanged.
- Tests: `tests/test_merge_pr_either_gate.py` runs the real script with a fake `gh`.
- Jeremy, 2026-12-23: "Yes, either one counts (Recommended)". After merge it needs a copy of `merge-pr.sh`
  into `~/ddf-runner/ci/local/`. PRs #2676 and #2722 edit the same file.

Review follow-up, same day: GitHub's docs-only path reports green with the build
and tests skipped, and decides from new file names only. `merge-pr.sh` now checks
the PR's files itself (old and new names) whenever those jobs did not run. It also
refuses on a failed `local-gate` status, on an empty Mac result, and on required
checks from any workflow file but `preview.yml` and `v2-render-test.yml`.
