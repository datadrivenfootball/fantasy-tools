## 2026-12-29 — JEG-1675 Draft tool injury status view (part 1 of 2)

Ticket JEG-1675 (parent JEG-1667), branch `claude/JEG-1675-injury-view`,
base `origin/main` f78f65a24. New files only; nothing touched in draft-app.js,
draft-core.js, draft-flags.js, draft-data.js, index.html or draft-account.js.

### New files

- `supabase/migrations/draft_injury_status_20261229.sql`: view
  `public.draft_injury_status` (3 cols: `player_key`, `snapshot_date`,
  `injury_status`). Skips null `player_key`. Returns first, change, and latest
  rows per player to keep downloads small. Owner's rights; grants SELECT to
  anon and authenticated only.
- `supabase/rollbacks/draft_injury_status_20261229.sql`: `drop view if exists`.
- `app/draft/draft-news.js`: UMD module. `loadInjuryStatus` pages the view;
  `checkInjuryChange` is pure and returns `changed / unchanged / unknown`.
  NOT wired to the page (part 2 does that).
- `tests/test_draft_news.py`: 24 tests (no network).
- `tests/registry/draft_news.txt`: shard 3.
- `docs/draft-tool/injury-status.md`: doc page.
- `docs/draft-tool/learnings/2026-12-29-jeg-1675-injury-status.md`: learnings.
- This log entry.

### Key decisions documented in migration and module

- Same-day rows count as "before" (not after) pricing.
- `pricingDate` before player's first row -> `"unknown"`, not `"new"`.
- Recovery (`Out -> null`) counts as a change.
- Duplicate `sleeper_id` -> `player_key` resolved by smallest `sleeper_id`.
- The view is NOT applied. Its select was run read-only on production by the
  lead (4,712 rows, 919 players); the create, revoke and grant were not run.
- Lead's corrections: compare with the latest status, revoke the default
  grants of `anon` and `authenticated`, header no longer says "Applied".

### Tests run

`python3 -m unittest tests.test_draft_news` — 24/24 passed.
`bash ci/local/pr-overlap.sh` — exit 0.
