## 2026-12-06 - Render gate during source holds (JEG-1882)

Contract. Keep the render guards independent of the current source holds and week rollover. Gate the stacked changes from #1710 on the Mac.

### Verified (check named)

- `git merge-base --is-ancestor c652f5ee8 HEAD` confirmed the prior local stack contains #1710's head. A clean worktree preserved the original worktree's generated changes.
- `git diff --check origin/main...HEAD` passed after the normal main merge. `git diff --quiet origin/main HEAD -- app/ data/ dist/ output/` confirmed the stack has no changes in those paths.

### Claimed, not confirmed

- The prior lane reported that its focused run cleared the hold and week failures. The full local gate and the mutation results still need confirmation on the stacked PR head.
