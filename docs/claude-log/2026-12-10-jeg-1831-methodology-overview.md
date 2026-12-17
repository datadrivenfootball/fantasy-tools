## 2026-12-10 - JEG-1831 methodology overview

Contract: add a one-page "how a value is built" section at the top of
methodology.md (12-step table following JEG-1776 section 2), rename the
existing detailed table to make the history label explicit, and mark
docs/math-review-questions-2026-10-12.md:99 (MR-20) stale.

### Verified (check named)
- No dist files changed: only docs/methodology.md and
  docs/math-review-questions-2026-10-12.md were touched (`git diff --stat`).
- MR-20 stale marking: JEG-1776 (2026-12-01) confirmed ESPN is per team game
  (BP:965-974), not per game played as MR-20 claimed; CBS ROS is per game
  played (BP:375-379); Razzball basis is unresolved. The row now records this.

### Claimed, not confirmed
- value_check compare and rank guard: 0 inversions expected (no value-math
  code changed); not run in this session (docs-only change, no dist output).
