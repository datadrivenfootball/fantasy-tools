## 2027-01-01 - Master and Lead roles / JEG-2395

Contract: write Jeremy's split into this repo's rules. The Master takes his
questions and decisions, and the Lead does the work and reads the decisions
from Linear.

### Verified (check named)
- Only rules and docs files change (`git diff --stat origin/main`).
- `tests/test_draft_fast_gate.py` (25) and `tests/test_merge_pr_either_gate.py`
  (21) pass. `tests/test_static_export.py`: 37 pass,
  `test_inline_players_match_fixture` fails, and it fails the same way on
  `origin/main` 1d86af784 in the same worktree.
- Jeremy's "Yes, ask me directly" was read in the DDF Site Master session's own
  record, typed by him at 19:56 UTC. The rule text was narrowed to match, and
  the three test files gave the same results after merging current main.

- Later the same day Jeremy asked for the plan page rules too. Added
  `docs/ddf-site-process.md`, pointers in `CLAUDE.md` and `AGENTS.md`, and the
  quotes. The record names were checked against the page's own database.

- An independent review of 0b16e2762 asked for clearer wording on three points:
  an answer Jeremy sends from a page is his decision for what it names and never
  the yes for the "every time" list, the process doc points at that list instead
  of restating it, and the doc names the exact Linear filters. All fixed here.
  `app/draft/CLAUDE.md` is changed in PR #2957 by the Draft Master, not here.

### Claimed, not confirmed
- The next `draft-lead` run follows the new wording.
