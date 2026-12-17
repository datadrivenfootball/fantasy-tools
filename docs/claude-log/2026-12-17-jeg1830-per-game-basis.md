## 2026-12-17 - JEG-1830 per-game basis by source (research)

Contract: settle whether ESPN, CBS ROS and Razzball per-game rates are per game played, per
team game, per calendar week or a total, and how the repo converts each. Read-only research
in a cloud session. Output: `docs/research/per-game-basis-by-source.md`. No code, config,
fixture or CI change.

### Verified (check named)
- ESPN published rate = `espn_ros / games_remaining` (per team game). Read at
  `pipelines/bake_players.py:964-971`. In the dated fixtures, `games_remaining` equals the
  team's window games minus the bye for every row in 11 weekly vintages (scratch script over
  `git show <commit>:data/fixtures/current/players.json`).
- CBS ROS `per_game_* == ros_* / gp` on all 363 rows of
  `data/raw/sources/cbsros/2026-09-30/snapshot.json`. `gp` is 14 (team games, bye excluded)
  on 332 rows.
- Razzball `rz_std_ppg` equals the scoring of its own `pg_*` columns within 0.3 on 510 of 513
  rows of `data/inputs/razzball_projections.csv` (2026-09-22).
- Bye test: the Razzball and CBS bye-ahead/bye-past ratio against ESPN is 0.94-1.10 in each of
  weeks 6-13. A calendar-week basis would give 0.80-0.92.
- Absence-start paired test, 44 events: median change is ESPN per team game 0.86, ESPN per
  game played 0.99, Razzball 0.98, CBS 0.99.
- ESPN ROS equals the sum of its weekly rows (`ros_half_ppr` against `season_block_half_ppr`,
  median absolute difference 0.03). No published `espn_ppg` is 0 in the current fixture.
- Hazard `avail = (1 - bye)(1 - m_p)` applies to every source
  (`pipelines/value_reference.py:793-797`; `config/lineup_parameters.json` bye = 0).

### Claimed, not confirmed
- Razzball's Games/2 = 16 against 15 team games on 09-22 is unexplained. The later Razzball
  vintages in Supabase were not read.
- That CBS keeps the per-CBS-game basis after 09-30 is inferred from the bye and paired tests,
  not seen in `gp`.
- D1 sizes depend on `espn_expected_games` as the games-played count. That count mixes injury
  with role.

### Notes
- To get the dated fixtures I ran `git fetch --shallow-since=2026-09-20 origin main`, which is
  read-only. The analysis scripts stayed in the session scratchpad and are not committed.
- The proposed tests and the follow-up value ticket (option A) are listed in the research
  doc. None were created here.
