## 2026-12-24 - Free agents no longer carry their old NFL team (JEG-2166)

Contract: find why 17 free agents still show an NFL team, fix the cause, and prove what it does to values.

**Cause.** `pipelines/bake_players.py`, `bake()` with `_resolve_team_abbr()`: the order was ESPN's team, then
`players.team_id`, then Sleeper. `sync_sleeper_players.py` sets `team_id` when it inserts a player and nothing in the
repo updates it, so a released player kept his old club. The roster status on the same row comes from Sleeper, so the
two disagreed. The same fallback gave 33 more players a club they had left. One more differs from Sleeper and is unchanged: ESPN lists
Dameon Pierce on PHI, Sleeper on CHI.

**Rule now.** ESPN's team, then Sleeper's, then the players table. A known free agent never has a team, even when ESPN
still lists his last club. Sleeper means the newer of its two files (next section). ESPN's per-game divisor still follows ESPN's own team, as the DDF leg does.

**Review finding, fixed on the same PR: players signed since the identity pull.** `sleeper_identity_base.json` is pulled
Tuesday and Thursday, so a new signing stayed a free agent in it and lost the club ESPN gave him (Darius Slayton, MIN).
`nfl_universe.with_newer_clubs()` now takes the club from `player_status.json` when that file is newer than the base.

- The status file holds every player Sleeper has on a club, injured or not (853 of 853 skill players on 2026-12-24),
  and nobody without one. So it can show a signing but never says "no club", and the bake does not read a missing
  player that way. Since 2 November a club it named was right at the next identity pull 16 of 16 times; a player missing from
  it had no club at the next pull 42 of 58 times.
- A player on a newer club has no `roster_status`: the file does not say active roster or practice squad. He keeps his
  row and key. `meta.universe.nfl_active.n_new_club_since_identity_pull` counts these players.
- A player released since the last identity pull keeps his club until the next one.
- Dameon Pierce stays PHI: both Sleeper files say CHI, and ESPN's club comes first for a player Sleeper has on a club.

| Reader of `roster_status` | With no status |
| --- | --- |
| Universe rule, player keys, `sync_sleeper_players.py` | Read the identity base, not the row: no change |
| `stash_signals.py` | He counts as on a roster (a free agent does not) |
| `coverage_triage.py` | "unclear" instead of "free agent" (warning text) |
| `fidelity_pulse.py` | No excuse from the status; the injury excuse still works. The report's status counts leave him out |
| `unpriced_reason` | "No chart or projection prices this player." |
| `product-data.js`, `curve-widget.js` | Pass it on as null; no value reads it |
| #2776 (open) | No status line; the team shows |

**What reads the row's team**

| Reader | Effect of an out-of-date team on 2026-12-24 |
| --- | --- |
| DDF Value, source legs, market values | None. The legs read the source files; ESPN's divisor uses the CSV's own team |
| `games_remaining`, `rz_ros` | None: every team and the teamless window have 3 games left. Could differ while byes are ahead; no DDF Value reads either |
| Byes (`player-flags.js`, `waivers.js` `byeNote`) | Text only: a wrong or needless bye week |
| Injury status (`player-status-rule.js`, `get-values/injury.ts`) | Shown only when the row's team equals Sleeper's. Hidden for Brandon Aiyuk, Irvin Charles and LaJohntay Wester |
| Roster paste (`roster-paste.js`) | Team only splits players who share a name |
| `answer_tables.cjs` players file, connector, page labels | Printed as is |
| `coverage_triage.py` | Warning text only |
| Depth-chart slot, roster status, Vegas, draft tool projections and market rows | Do not read it |

### Verified (check named)
- Offline re-bake (real `bake()`, committed ESPN file, Sleeper base and comparison fixture; players table, Razzball and
  CBS rates rebuilt from the committed rows): `origin/main` code gives back the committed `players.json` except
  `preseason_ecr_rank` (stubbed) and one `universe_sources` label. The new code changes only `team`, on 50 rows.
- `make sync` build before and after on the same data: all 1,728 answers tables are byte-identical, and the public rows
  for 12 teams at standard, half and full PPR are equal. No DDF Value changed.
- `tests/test_jeg2166_free_agent_team.py`: 12 tests. Each part of the rule has a test that fails without it.

- Page suites run on the corrected build; every red is the same on `origin/main` with the same data (listed in the PR).
- Playwright look at Aaron Rodgers on the built pages: the Find a player card shows "—" for him, not "Free agent".
  `product-data.js` and `curve-widget.js` turn a blank team into "—" first. The 62 free agents with a blank team
  already show it. #2776 covers that card.

- Replay of every ESPN update since 9 October where ESPN had a club and the identity base said free agent: 16 cases in
  the review. Judged at the last update against the next identity pull, for the 9 since the status file began: main 5
  right, the first version of this PR 3, now 8 (Pierce is the miss). The 7 older cases have no status file, so they stay
  as in the first version (1 of 7; main 4). The replay also finds a 17th, David Sills TB: right on main, blank here,
  because neither Sleeper file had him on a club yet.
- Same build comparison for the newer-club rule, today's data: 12 teams, three scorings, 1-QB and superflex, all 694
  rows equal, and all 1,728 answers tables equal. Also equal with 79 signings and 25 moves planted in the status file.
- Bake on the real 23 December inputs (`e524f5777`): Slayton is MIN and is not labelled a free agent.

### Claimed, not confirmed
- The live `players.json` changes at the first chain bake after merge.
- 214 rows outside Sleeper's active list still show a team Sleeper no longer gives them. They have no roster status.
