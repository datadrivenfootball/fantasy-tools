# JEG-1622: QB-pool warning on Settings (2026-12-17)

Cloud session, branch `claude/jeg-1622-qb-warning`. Draft PR only; no gate run.

## Change
`app/next/settings.html` (not a hot file): a status note under the position counts shows when QB slots x teams > 32.
Never blocks Continue, never changes a value. Teams options are 8, 10, 12, 14, so the warning fires for 3 QB at 12 or 14
(36, 42) and for 4 QB at 10 or more; 3 QB at 10 (30) and 2 QB at 14 (28) show nothing.

## Verified (check named)
- `tests/test_jeg1622_qb_pool_warning.py` (new, registry shard 4): 7 QB/teams combinations at 1280 and 390; note text,
  count, Continue unblocked, no horizontal overflow. Passes; before the change the note element does not exist.

## Claimed, not confirmed
- The "Values" page note from the ticket is not done: it lives in `app/v2/v2.js` (hot file). Options in the PR body.
- Gate, `make test-core` and review were not run. Python Playwright ran from a scratch venv with `--no-sandbox` here only.

2026-12-23, review of #2694: a fully imported league hides the form, so the note never
showed there. It now also shows in the import summary (`#qb-pool-sum`), never both at once.
