## 2026-12-17 - JEG-1987 PR #2624 merge bypass

Contract: find how #2624 merged with no gate or review on its final head, and make
`ci/local/merge-pr.sh` refuse without a passed gate and a review on the exact head.
Cloud session, draft PR only. The Mac gate and a high-risk review come next.

### Verified (check named)
- Merge commit `63fb7b4db`: author `JB-barrel-droid`, committer `GitHub`, at
  2026-12-14 16:59:06 UTC (`git cat-file -p`).
- PR head `refs/pull/2624/head` is `615089f8b`, committed 16:58:16 UTC by `rv <r@x>` on
  branch `dot/jeg-1882-register-jeg1569-red` (`git ls-remote`, `git log`).
- `rv <r@x>` appears on main only in the 2026-11-29 JEG-1749 runner commits
  (`git log --author=r@x`).
- The old `merge-pr.sh` merges with a passed gate and no review on the head: four cases in
  `tests/test_merge_pr_guard.py` fail against `origin/main`'s script. All nine pass with
  the fix (`python3.12 -m unittest tests.test_merge_pr_guard`).
- `tests.test_validate_shards` passes. `bash -n` passes on both scripts.

- Gate FAILED on `96fa78676`, the Codex review was only on `96fa78676`, and `615089f8b` has
  no commit statuses. Checked with the GitHub REST API (statuses, reviews, timeline), run by
  the coordinator session and relayed here.

### Claimed, not confirmed
- The merge path was most likely a direct `gh pr merge --admin` outside `merge-pr.sh`.
  This is an inference; the Mac logs and the GitHub audit log must confirm it
  (`docs/research/jeg1987-pr2624-merge-bypass.md`).
- The full Mac PR gate was not run.
