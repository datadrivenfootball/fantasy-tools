## 2026-12-24 - JEG-2131 DST join on team code

Ticket JEG-2131, branch `claude/JEG-2131-dst-join`, base `origin/main` a5162ae7c.
Changed files: `app/draft/draft-data.js`, `tests/test_draft_core.py`,
`docs/draft-tool/learnings/2026-12-24-jeg-2131-dst-team-join.md`, this log.

### Problem

`assemble()` joined market rows by name. ESPN named defenses "Bills D/ST";
FantasyPros named them "Buffalo Bills". 32 teams × 2 sources = 64 DST entries
on the board instead of 32. Each duplicate held only one source's data
(no ECR rank on the ESPN copy, no price on the FP copy).

### Fix

Added `normTeam()` (JAC → JAX; all other 32 codes matched between sources in
`draft_market_latest`). In the market-row loop, DST rows that fail name lookup
now try `byTeam[normTeam(team) + "|DST"]`. The second source merges its data
onto the first entry. Added `keyAliases` to the bundle for backward compat
info. `boardBundle` in `draft_backtest.mjs` calls `DATA.assemble()` and is
fixed automatically.

### Tests

6 new tests in `tests/test_draft_core.py::DstTeamJoin`. The main test
(`test_dst_joins_on_team_code_produces_one_entry`) was verified to fail on
`origin/main` ("Bills D/ST" and "Buffalo Bills" both appear; 2 ≠ 1).

### Suites run at PR head

| Suite | Result |
|-------|--------|
| `test_draft_core` | 31 passed (25 pre-existing + 6 new) |
| `test_draft_app_render` | 12 passed |
| `test_draft_engine` + `test_draft_snake` + `test_draft_nominations` | 111 passed |

Suites not run in this session: `test_draft_values*`, `test_draft_backtest*`
(these names did not exist in the worktree; the registry shows no such file —
the backtest suite is `test_draft_engine.py::BoardEqualsBacktest` which passed).

### Backward compat note

Links saved before the fix with an FP DST key (`fp:8030`) will not find the
player after the fix (key becomes `espn:-16002`). `bundle.keyAliases` maps the
old key to the new one. Full resolution requires a `draft-core.js` change in a
follow-up if Jeremy has affected links. See learnings file for details.

Done later on this branch: `draft-app.js` moves the old keys itself (`migrateStateKeys`), so no
`draft-core.js` change is needed.
