## 2026-12-24 - Free agents no longer carry their old NFL team (JEG-2166)

Contract: find why 17 free agents still show an NFL team, fix the cause, and prove what it does to values.

**Cause.** `pipelines/bake_players.py`, `bake()` with `_resolve_team_abbr()`: the order was ESPN's team, then
`players.team_id`, then Sleeper. `sync_sleeper_players.py` sets `team_id` when it inserts a player and nothing in the
repo updates it, so a released player kept his old club. The roster status on the same row comes from Sleeper, so the
two disagreed. The same fallback gave 33 more players a club they had left. One more differs from Sleeper and is unchanged: ESPN lists
Dameon Pierce on PHI, Sleeper on CHI.

**Rule now.** ESPN's team, then Sleeper's, then the players table. A known free agent never has a team, even when ESPN
still lists his last club. ESPN's per-game divisor still follows ESPN's own team, as the DDF leg does.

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
- `tests/test_jeg2166_free_agent_team.py`: 3 of 5 tests fail on the code before; each half of the rule has a test that
  fails without it.

- Page suites run on the corrected build; every red is the same on `origin/main` with the same data (listed in the PR).
- Playwright look at Aaron Rodgers on the built pages: the Find a player card shows "—" for him, not "Free agent".
  `product-data.js` and `curve-widget.js` turn a blank team into "—" first. The 62 free agents with a blank team
  already show it. #2776 covers that card.

### Claimed, not confirmed
- The live `players.json` changes at the first chain bake after merge.
- 214 rows outside Sleeper's active list still show a team Sleeper no longer gives them. They have no roster status.
