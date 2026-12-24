## 2026-12-23 - Draft fast lane accepts session logs and draft registry entries (JEG-1955)

Contract: let ordinary draft PRs use the fast lane. Our process has them add a
session log and a `tests/registry/draft_*` entry, and both sent them to the full gate.
Jeremy, 2026-12-23: "Allow both (Recommended)".

- Support paths (`docs/claude-log/`, `tests/registry/draft_*`) count only next to a
  draft path. A PR with only support paths takes the full gate.
- New first step in the lane: the whole registry must parse, with no command repeated
  from the Makefile. A bad entry stops every shard on main, and the lane's own reader
  would have skipped it silently.

### Verified (check named)
- `tests/test_draft_fast_gate.py` and `tests/test_registry_runner.py`: 51 passed.
  `tests.test_draft_fast_gate` also passes under Python 3.9 (25 tests).
- `draft_gate.py --check-draft-only` on live file lists: PRs 2720 and 2738 qualify;
  PR 2722 (runner scripts) does not.

### Claimed, not confirmed
- No PR has run through the lane on the Mac runner yet. The runner uses its own copy of
  `draft_gate.py`, so this change takes effect only after it is merged and copied there.
