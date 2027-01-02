## 2026-12-31 - Simulated rivals the page can run / JEG-2365

Contract: move the rivals out of `simulate()` into a browser-safe
`app/draft/draft-mock.js`, with no change to the simulator's output. No screen,
no price change.

### Verified (check named)
- The simulator's full output is identical before and after:
  `tests.test_draft_mock` compares 13 groups of drafts with hashes recorded from
  `f6c429521` before any code changed (all 8 policies, 3 rival models, truth on
  and off, keepers, checkpoints, planner, RB/WR and WR/TE slots, 10 teams).
- Same again on 521 random setups against the old file, side by side (one-off
  script, not committed): 0 differences.
- The hashes match on Node 22.22.0, 24.13.0 and 24.21.0, all Mac arm64.
- Whole drafts through the module alone, 8 league shapes x 3 seeds, held
  multipliers, bad caller input, and the file run with no `require`, `document`,
  `Date` or `Math.random`: `tests.test_draft_mock`.
- The test fails when it should: five deliberate breaks (`like` 0.31, a renamed
  random key, held multipliers read, our max bid not enforced, a team with no
  money allowed to buy) each failed it.
- `tests.test_draft_strategy`, `test_draft_planner`, `test_draft_sim_room`,
  `test_draft_league_settings`, `test_draft_engine`, `test_draft_opponent_model`,
  `test_draft_nominations`, `tests/test_draft_season.mjs` (11 skipped),
  `tests/test_draft_inflation_rules.mjs`, and the registry check.

### Claimed, not confirmed
- The hashes also match on Linux x64 (GitHub's runners). Only Mac arm64 was run.
- The calibration tools that need private league data still load, but were not
  run end to end.
- The full draft gate was not run in this session.
