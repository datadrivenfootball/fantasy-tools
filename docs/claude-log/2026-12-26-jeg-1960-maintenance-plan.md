## 2026-12-26 - Draft tool: maintenance plan through August 2027 (JEG-1960)

Contract: write down the data refresh, rollover, rehearsal and backtest steps between the January ship date and the
August 2027 drafts. Docs only.

### Verified (check named)
- `SEASON = 2026` is the only season setting in the pull, and another season's FantasyPros page is refused: read
  `supabase/functions/draft-pull/parse.js` and `tests/test_draft_pull_parse.py`.
- Pull cadence and health limits: read `draft_pull_cadence_20261217.sql` and `tools/draft_pull_health.mjs`.
- `tools/draft_backtest.mjs` and `tools/draft_outcome.mjs` are fixed to 2026: read both.

### Claimed, not confirmed
- When FantasyPros, ESPN and the sportsbooks publish 2027 data. The months come from `data-sources.md`.
- The mixed-season fix the plan relies on is JEG-2247, in its own PR.
