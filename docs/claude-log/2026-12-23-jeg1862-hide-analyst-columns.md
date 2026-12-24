## 2026-12-23 - hide the analyst columns when the analyst charts are not current / JEG-1862

Contract: Jeremy, 2026-12-23: "starter analyst is at 0 at this point in the season here, as is roster analyst. These
should be hidden when the data isn't available." On team.html, hide Starter Analyst and Roster Analyst (and the text
quoting an analyst rank) when fewer than 2 of the 3 analyst charts are current; show them again at 2+. Replaces the
"Held" display of PR #1943 and the dash display of PR #2502.

`ddf-league.js` averages the current analyst charts (two-of-three, Jeremy 2026-11-18) instead of all three;
`leagueTable()` returns null, unranked, when no team has an analyst value. This also lets partners.html and the Analyst
premium card work in a two-of-three week. The DDF columns are unchanged.

### Verified (check named)
- `tests/test_jeg1862_analyst_columns_render.py`: all 4 pass; all 4 fail with main's team.html and ddf-league.js.
- `test_team_engine_parity` (oracle updated for the rule), `test_partners_rank_parity`, `test_public_build`,
  `test_public_privacy`, `test_public_preview`, `test_public_engine_parity`, `test_validate_shards`: pass.
- `make sync-public` passes (the new code is fenced out of the public build).
- Screenshots of both states at 1200px and 375px with the test league (`seeded_league`). The shown state uses made-up
  chart values: no served week has two current analyst charts.

### Claimed, not confirmed
- The live page after deploy.
- `test_team_partners_estimates`, `test_team_opportunity_render` (shifted-threshold guard) and `test_jeg1393_r7_wording`
  (two-QB case) fail the same way with main's two files on this week's data.

### Not changed
- explore.html's per-player Analyst column and premium still average all three (JEG-1868).
- The "How this is sized" popover and the caveats note still describe the analyst charts while the columns are hidden.
