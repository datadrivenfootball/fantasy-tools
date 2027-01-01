# Per-game basis by projection source (ESPN, CBS ROS, Razzball)

> **Since then (2026-12-27).** This is the research of 2026-12-17, unchanged below this note. Two decisions by Jeremy
> on 2026-12-24 and one on 2026-12-26 changed what the code does. What holds today:
>
> | Source | Points per game today | Known absence | Bye | Last week counted |
> | --- | --- | --- | --- | --- |
> | ESPN | Its total through Week 17 / the team's games in those weeks | Lowers it | Not a game | 17 (JEG-2109) |
> | CBS rest of season | Its total / all the games the team has left, as CBS counts them | Lowers it | Not a game | 18 (JEG-2192) |
> | Razzball | Its own per-game number, unchanged (the 60% rule, JEG-555, is off since JEG-2190) | Mostly does not lower it | Not a game | 18 |
>
> - **No longer true below:** the CBS row of the Answer table, and every sentence that puts CBS with Razzball as per
>   game played. It is still right about what CBS itself publishes (total / `gp`). D1 is now ESPN and CBS against
>   Razzball. D2 and D4 are settled.
> - **The options.** None of A, B or C was taken as written. CBS was put on the team's games directly from its own
>   total ("Spread CBS's total over all the remaining weeks, as we do for ESPN", JEG-2192). Razzball stays as published.
> - **The 60% rule** is off since 2026-12-30 (JEG-2190): Razzball's number always counts. Until then it
>   compared Razzball with the mean of the ESPN and CBS rates in the table (Jeremy, 2026-12-29, JEG-2098; before
>   that, ESPN per game played through Week 18).
> - **Final values** stop at the first Week 17 kickoff, 2026-12-31 19:15 Central, for all three (JEG-2109, "B").
> - **Tests:** `tests/test_jeg1830_source_basis.py`, one per source plus the 60% rule. They replace the list under
>   "Tests that would pin each basis". Line numbers below are those of 2026-12-17.
>
> **D3 was partly wrong.** It says the missed-game rate `m` cuts games that are already zero, by about `m` times the
> missed share. It does not. With `X` points in each game he plays and a share `q` of games played, the rate is `q X`,
> and `(1 - m) q X` is what a player who can still get hurt in the games he plays should score. So `m` is not a second
> cut for ESPN or CBS. For the few players Razzball lowers itself, Razzball does not say what its cut contains, so an
> overlap can be neither shown nor ruled out.
>
> **What is counted twice is the absence itself, in two places.**
>
> 1. *The waiver line.* Value above waivers is `(1 - m) x (q X - w)`, with `w` the waiver level. In a week he misses,
>    his team starts someone else, so he should be worth 0 above waivers that week. The formula takes off `w` for that
>    week too. Counted game by game it is `(1 - m) x q x (X - w)`.
> 2. *The chance to start.* That amount is then multiplied by his chance of being good enough to start, and the chance
>    is read at the lowered rate `q X`, not at the `X` he scores when he plays.
>
> Example, saves of 2026-12-27, full PPR, 12 teams. CBS gives Drake London 16.0 points a game in 2 of 3 games, so 10.67
> per team game, against a waiver line of 7.4 for receivers. The formula in 1 gives 2.9 now and 5.1 game by game. With
> the chance to start, the 2.9 becomes 1.8 and the 5.1 stays 5.1. DDF Value is 22.9 now and 27.8 game by game. The
> waiver line alone explains 2.0 of that 4.9; the rest comes from the chance to start. This is an estimate: the other
> players' lines were left where they are.
>
> Five players change by 1.8 to 5.1 in DDF Value: London, Carnell Tate, Mike Evans, Deebo Samuel Sr. and Bijan Robinson.
> The game CBS had each of them missing was Week 16, now played. **Expected, not yet seen:** the effect clears for these
> five once a CBS save drops that game. With the same points a game and nothing else changed, DDF Value would be about
> 31.2 for London, 30.3 for Tate, 23.3 for Evans, 20.7 for Samuel and 59.5 for Robinson. It comes back for any player
> CBS expects to miss one of the games left.
>
> The same holds for ESPN whenever a player misses some of the weeks through Week 17; with one week left, nobody does.
> It follows from the per-team-game basis Jeremy chose for both sources, so changing it is a value decision of its own.

JEG-1830 · research only, 2026-12-17 · no code, config, fixture or value change.

**Question.** For each projection source, is the per-game number the chart prices from
per game played, per scheduled team game, per calendar week, or a total? And how does the
repo turn it into a per-game rate today?

## Answer

| Source | What the repo publishes as its per-game rate | Basis (evidence below) | Known absences | Bye week |
| --- | --- | --- | --- | --- |
| ESPN | `espn_ppg = espn_ros / games_remaining` (`pipelines/bake_players.py:964-971`) | **Per team game.** The ROS total is the sum of ESPN's weekly rows. A week ESPN projects at zero (out, or no role) stays in the denominator. | **Included** (lowers the rate) | Excluded (`games_remaining` drops it) |
| CBS ROS | `cbsros_ppg = per_game_* = ros_* / gp`, from the snapshot as-is (`pipelines/pull_cbs_ros_projections.py:204-210`, `bake_players.py:1005-1011`) | **Per game played, by CBS's own `gp`.** `gp` is the team's remaining games for 91% of rows and lower for players CBS expects to miss time. | Mostly **excluded**. Some players keep a full `gp` with a near-zero total, so for them the absence is included. | Excluded (`gp` never counts it) |
| Razzball | `rz_ppg` = Razzball's published PPG column, unchanged (`bake_players.py:296-338`, `:990-995`). `rz_ros = rz_ppg x games_remaining` | **Per game played for most rows.** A minority carry a missed-games discount inside the per-game number. The JEG-555 hold catches the largest. | Mostly **excluded**; a discretionary discount on a minority | Excluded |

Downstream, `value_reference._expected_start_parts` multiplies every source's per-game rate
by the same healthy-player hazard, `avail = (1 - bye) x (1 - m_p)` (`pipelines/value_reference.py:793-797`,
`config/lineup_parameters.json`: `m` = QB 0.118, RB 0.144, WR 0.107, TE 0.151; `bye` = 0).

So `docs/methodology.md:1294-1299` and risk-register `GAP-PPG-BASIS` are **right**:
ESPN is per team game, while CBS ROS and Razzball are per game played. The JEG-555 comment at
`bake_players.py:153-161` is **overstated**. Razzball's number is per game played in about
95% of absence events. A missed-games discount shows up only on a minority of rows, and those
are the rows the 60% hold was built for. Neither CBS nor Razzball divides by calendar weeks.

## How the evidence was gathered

- **Dated fixtures.** I used `data/fixtures/current/players.json` as committed at each week's
  `data/history/week-N.json` snapshot date, read with `git show` after
  `git fetch --shallow-since=2026-09-20 origin main`. That gave 11 weekly vintages, from the
  ROS 6-18 window (10-12) to ROS 15-18 (12-17), each with `games_remaining`,
  `espn_expected_games`, `espn_ros`, `rz_ppg`/`rz_held` and `cbsros_ppg`. The commits were:
  wk5 `a7283138e`, wk6 `4dda4a5d5`, wk7 `693c0ca4a`, wk8 `8a3855823`, wk9 `daeeb2164`,
  wk10 `6f33bf7a0`, wk11 `b2c976e96`, wk12 `0946646d8`, wk13 `5845d8c94`, wk14 `2b8b25057`,
  wk15 `15898987f`.
- **Raw files.** I also used the committed raw CBS ROS snapshot
  `data/raw/sources/cbsros/2026-09-30/snapshot.json` (has `gp` and ROS totals), the Razzball
  CSV `data/inputs/razzball_projections.csv` (2026-09-22: Games, per-game stats, health),
  `data/inputs/espn_projections.csv` (12-17: ROS comps, `espn_projected_games`, sum of weekly)
  and `data/inputs/espn_weekly_projections_2026.csv` (one row per player-week).
- **Two denominators for ESPN.** ESPN per team game is `espn_ros / games_remaining`. ESPN per
  game played is `espn_ros / espn_expected_games`, where `espn_expected_games` counts the ROS
  weeks in which ESPN projects any stat (JEG-535).
- **Ratios.** All ratios use half-PPR. "Healthy" means `espn_expected_games ==
  games_remaining`.
- **Limit.** The history files carry only the served per-game rates, not totals or game counts.
  CBS `gp` is committed for one vintage only (09-30), and Razzball's Games column for one
  (09-22). Week 2-4 fixtures have no `ros_weeks`, so they are not in the weekly tests.

## Evidence

### 1. Bye week: no source counts it as a game

If a source divided its ROS total by calendar weeks, a player with the bye still ahead would
read lower against ESPN than one already past it, by a factor of `g/(g+1)`. Below are healthy
players with ESPN ≥ 5 ppg, giving the median of source / ESPN per game:

| Wk (ROS) | Razzball: bye ahead | Razzball: bye past | ahead/past | CBS: bye ahead | CBS: bye past | ahead/past | Expected if bye counted |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 6 (7-18) | 0.916 (n=133) | 0.849 (n=29) | 1.079 | 0.962 | 0.990 | 0.972 | 0.917 |
| 7 (7-18) | 0.905 | 0.870 | 1.040 | 0.980 | 0.991 | 0.989 | 0.917 |
| 8 (8-18) | 0.901 | 0.877 | 1.027 | 0.921 | 0.978 | 0.942 | 0.909 |
| 9 (10-18) | 0.903 | 0.897 | 1.007 | 0.953 | 0.939 | 1.015 | 0.889 |
| 10 (11-18) | 0.925 | 0.879 | 1.052 | 0.984 | 0.947 | 1.039 | 0.875 |
| 11 (12-18) | 0.935 | 0.889 | 1.052 | 1.015 | 0.929 | 1.093 | 0.857 |
| 12 (12-18) | 0.925 | 0.897 | 1.031 | 0.994 | 0.972 | 1.023 | 0.857 |
| 13 (14-18) | 0.848 (n=9) | 0.896 | 0.946 | 1.006 (n=10) | 0.919 | 1.095 | 0.800 |

In every week the ahead/past ratio sits near 1.0, never near the calendar-week prediction.
CBS's raw `gp` confirms this. On 09-30 (ROS weeks 4-18: 15 weeks, every team's bye still
ahead) `gp` is 14 for 332 of 363 rows, which is team games with the bye excluded.

### 2. When an absence starts: ESPN's rate falls, CBS and Razzball hold

These are the 44 player-weeks where ESPN went from healthy to expecting at least one missed
game (`espn_expected_games < games_remaining`), with ESPN per team game ≥ 6 the week before.
The table shows each rate's change from the prior week:

| Rate | n | Median change | Share falling >15% | Absences ≥20% of games left (n=9): median |
| --- | --- | --- | --- | --- |
| ESPN per team game (published) | 44 | **0.86** | 48% | **0.51** |
| ESPN per game played | 44 | 0.99 | 11% | 0.96 |
| Razzball `rz_ppg` | 41 | **0.98** | 5% | **0.96** |
| CBS ROS `cbsros_ppg` | 42 | **0.99** | 14% | **0.89** |

Razzball and CBS move like ESPN per game played, not like the per-team-game rate ESPN
publishes. Some examples:

- Drake Maye, wk10, 3 of 7 games: ESPN per team game 24.27 → 8.19 (×0.34). Razzball 17.2 → 17.7.
- A.J. Brown, wk11, 3 of 7 games: ESPN 8.50 → 3.70 (×0.43). Razzball ×0.95, CBS ×0.99.
- Jeremiyah Love, wk9, 4 of 8 games: ESPN 10.71 → 5.43 (×0.51). Razzball 12.6 → 14.5. CBS ×0.86.

### 3. Per-source numbers (at least 10 players each)

**ESPN** (current fixture, ROS 15-18, half-PPR). `wk15` is ESPN's weekly row for week 15
(`espn_weekly_projections_2026.csv`).

| Player | Team games | ESPN projected games | ROS | ROS / team games (published) | ROS / projected games | wk15 row |
| --- | --- | --- | --- | --- | --- | --- |
| Josh Allen QB | 4 | 4 | 94.90 | 23.73 | 23.73 | 21.72 |
| Bijan Robinson RB | 4 | 4 | 79.13 | 19.78 | 19.78 | 17.69 |
| Jahmyr Gibbs RB | 4 | 4 | 90.41 | 22.60 | 22.60 | 20.04 |
| Ja'Marr Chase WR | 4 | 4 | 68.53 | 17.13 | 17.13 | 17.89 |
| Trey McBride TE | 4 | 4 | 47.78 | 11.95 | 11.95 | 12.15 |
| Bucky Irving RB | 4 | 3 | 55.3 | 13.82 | 18.43 | 0.0 |
| Carson Beck QB | 4 | 3 | 47.5 | 11.86 | 15.82 | 0.0 |
| Tyler Shough QB | 4 | 2 | 36.0 | 9.01 | 18.02 | 0.0 |
| Spencer Rattler QB | 4 | 2 | 37.0 | 9.26 | 18.52 | 14.58 |
| Davante Adams WR | 4 | 2 | 20.0 | 5.00 | 10.01 | 0.0 |
| Colston Loveland TE | 4 | 2 | 15.2 | 3.81 | 7.61 | 0.0 |
| Antonio Williams WR | 4 | 3 | 20.9 | 5.21 | 6.95 | 0.0 |

- **ROS is the sum of the weekly rows.** `ros_half_ppr` matches `season_block_half_ppr` with a
  median absolute difference of 0.03 (max 0.57). For 332 healthy players, the week-15 row /
  (ROS / team games) has a median of 0.991.
- **Zero padding (JEG-1683).** Of the 584 current ESPN rows matched to players, 238 are zero
  for both ROS and week 15. No published `espn_ppg` is zero: those rows bake as
  `espn_status` `absent`/`ineligible` (527 + 286 rows), not as 0. What the padding does reach
  is a player with *some* zero weeks: a zero week stays in the published denominator.
- **A zero week means "won't play", not only "injured".** Rattler's week-15 row is 14.58, but
  he has 2 projected games of 4, so his zero weeks are a role call (backup once the starter
  returns), not an injury.

**CBS ROS** (raw snapshot 2026-09-30, ROS weeks 4-18, 14 team games, half-PPR; `per_game = ros / gp`)

| Player | gp | ROS | per game | Note |
| --- | --- | --- | --- | --- |
| Josh Allen QB | 14 | 341.0 | 24.36 | full schedule |
| Lamar Jackson QB | 14 | 299.0 | 21.36 | full schedule |
| Bijan Robinson RB | 14 | 262.0 | 18.71 | full schedule |
| Ja'Marr Chase WR | 14 | 219.5 | 15.68 | full schedule |
| Trey McBride TE | 14 | 188.0 | 13.43 | full schedule |
| A.J. Brown WR | 10 | 121.5 | 12.15 | 4 games missed, taken out of gp |
| Baker Mayfield QB | 11 | 198.0 | 18.00 | 3 games missed, taken out of gp |
| Josh Jacobs RB | 11 | 82.5 | 7.50 | 3 games missed, taken out of gp |
| Caleb Williams QB | 13 | 284.0 | 21.85 | 1 game missed |
| Jayden Daniels QB | 13 | 272.0 | 20.92 | 1 game missed |
| Dallas Goedert TE | 13 | 130.0 | 10.00 | 1 game missed |
| James Conner RB | 13 | 8.5 | 0.65 | near-zero total over 13 gp: absence left in the rate |
| Tyson Bagent QB | 1 | 0.0 | 0.00 | gp 1, total 0 |

Over the whole snapshot, `gp` is 14 for 332 rows, 13 for 14 rows, 12 for 7, 11 for 6, 10 for 2
and 1 for 2. The rate is exactly `ros / gp` on all 363 rows, and `pull_cbs_ros_projections.py:183-187`
checks it against CBS's own FPPG. Later weeks, from the dated fixtures:

- Malik Willis, wk10: CBS 16.24, against ESPN per game played 15.11 and per team game 9.44.
  That is per game played.
- Tyler Shough, wk14: CBS 8.87, against ESPN per game played 17.78 and per team game 8.89.
  That is per team game.
- Spencer Rattler, wk14: CBS 4.45, against ESPN per game played 18.29 and per team game 9.14.
- Fernando Mendoza, wk6-9: CBS 0.74 down to 0.10, while ESPN per game played was about 18.95
  on 7 of 11 games.

So CBS is per game played when it cuts `gp` and per team game when it keeps `gp` and cuts the
total. Per game played is the common case.

**Razzball** (dated fixtures; half-PPR `rz_ppg`; for held rows, the number from the `rz_held`
reason, standard scoring)

| Player · week | Team games / ESPN projected games | ESPN per team game | ESPN per game played | Razzball | Reads as |
| --- | --- | --- | --- | --- | --- |
| Drake Maye · wk10 | 7 / 3 | 8.19 | 19.11 | 17.7 | per game played |
| A.J. Brown · wk11 | 7 / 3 | 3.70 | 8.62 | 8.4 | per game played |
| Jeremiyah Love · wk9 | 8 / 4 | 5.43 | 10.85 | 14.5 | per game played |
| Davante Adams · wk12 | 7 / 5 | 9.83 | 13.77 | 9.2 | between |
| Spencer Rattler · wk14 | 4 / 2 | 9.14 | 18.29 | 10.7 | between (role) |
| Bucky Irving · wk15 | 4 / 3 | 13.82 | 18.43 | 17.8 | per game played |
| Brock Purdy · wk12 | 7 / 6 | 18.95 | 22.11 | 14.7 | level gap (QB baseline 0.80) |
| Michael Penix Jr. · wk13 | 5 / 4 | 12.73 | 15.91 | 12.9 | between |
| Malik Willis · wk10 | 8 / 5 | 9.44 | 15.11 | **6.1 held** | discounted, below even per team game |
| Josh Jacobs · wk10 | 7 / 6 | 12.73 | 14.85 | 10.3 | discounted (wk9 was 15.1) |
| Lamar Jackson · wk5 | 12 / – | 20.90 | – | **7.1 held** | discounted (JEG-555; 17.4-18.0 once healthy) |
| Patrick Mahomes · wk5-6 | 13 / – | 19.87 | – | **10.5 held** | discounted (13.7-16.7 later) |
| Davante Adams · wk10 | 7 / – | – | – | **4.1 held** | discounted (7.9 the week before) |

- **The 09-22 Razzball CSV.** `rz_std_ppg` equals the scoring of its own per-game stat columns
  for 510 of 513 rows (median gap 0.03). Razzball's Games column varies by player: 32 for 347
  healthy rows, but 24 for Charbonnet and Pacheco, 26 for Jacobs and 22 for A.J. Brown. So
  Razzball divides each player's total by its own expected games, which is per game played.
  The exception is Jayden Daniels (health D): Games 32, but 36.6 snaps a game against about 62
  for a healthy starter. For him the discount sits inside the per-game numbers.
- **The doubling.** Games is "doubled" (`pull_razzball_ros.py`), and a healthy player's 32/2 =
  16 is one more than the 15 team games left on 09-22. One vintage cannot settle that. The
  bye test above shows the rate is not per calendar week later in the season.
- **Healthy level gap.** Healthy Razzball / ESPN medians by position are QB 0.80, RB 0.96,
  WR 0.89, TE 0.92 (CBS: 1.05, 0.86, 0.95, 1.00). For a healthy player the basis does not
  matter, because team games equal games played. This gap is about level (scoring settings or
  forecast), not basis.

## Where the code's assumption and the evidence disagree

| # | Where | What it assumes | Evidence | Effect on per-game rates |
| --- | --- | --- | --- | --- |
| D1 | ESPN vs CBS/Razzball inside VP-0 (one "native" for all three) | All three natives are the same quantity | ESPN is per team game; the other two are mostly per game played | See the next table |
| D2 | `bake_players.py:153-161` (JEG-555 comment) | Razzball's per-game rate "carries a missed-games discount that ESPN and CBS ROS ... do not" | Razzball holds steady through 95% of absence starts; the discount shows on a minority | Comment only. The hold it guards is still useful. |
| D3 | `value_reference.py:796` hazard on every source | `(1 - m)` is the only availability discount | ESPN's known absence is also in its rate. Razzball's discounted minority carries its own discount. | ESPN known-absence weeks: `m` applies to games already zeroed, over-discounting by about `m x` the missed share. Razzball discounted rows that pass the hold are discounted twice. |
| D4 | `bake_players.py:1005-1011` comment, risk register | CBS `per_game = ROS / gp` is per game played | True when CBS cuts `gp`; not when it keeps `gp` and zeroes the total (Conner, Shough, Rattler) | Paired test: 14% of CBS absence starts fall >15% (ESPN per game played: 11%) |
| D5 | `pull_razzball_ros.py` docstring ("pg_* = season total / games") | Games is doubled, which cancels | Games/2 = 16 for healthy rows on 09-22 when 15 team games were left | Not measurable with one vintage. The bye test shows no calendar-week basis later. |

**Size of D1 by position.** The sample is fantasy-relevant players (top QB 24, RB 60, WR 72,
TE 24 by ESPN per game played, at least half their team games projected), ROS 7-18 through
15-18. The uplift is how much higher per game played is than per team game, i.e. how far
ESPN's published rate sits below a per-game-played source for the same projection.

| Pos | Player-weeks | Share with a known absence | Median uplift when affected | Median ppg gap when affected | Mean uplift over all player-weeks |
| --- | --- | --- | --- | --- | --- |
| QB | 240 | 4.2% | +59% | 7.1 | +2.7% |
| RB | 600 | 6.2% | +12.5% | 1.0 | +1.4% |
| WR | 720 | 4.6% | +16.7% | 1.3 | +1.1% |
| TE | 240 | 2.1% | +33% | 1.9 | +0.9% |

The gap is small on average but large for the player it hits. A QB with a known multi-week
absence gets an ESPN rate about 40% below CBS's and Razzball's for the same health picture.
D3's double discount on Razzball is bounded by the hold. Rows Razzball holds over a week
number QB 1-7, RB 5-16, WR 12-28 and TE 1-4 (wk6-15). Fantasy-relevant rows with
Razzball under 75% of its own positional baseline that were *not* held are QB 3.2%, RB 7.8%,
WR 4.4% and TE 3.8%. That measure mixes in forecast disagreement, so treat it as an upper bound.

## Recommendation and options

**A (recommended): record the bases as measured and pin them with tests. Then, in a separate
value ticket, apply one known-absence feed to all three sources so every native is per team
game.**

- **This ticket (docs and tests only):**
  - State the three bases above in `docs/methodology.md` VP-0 / ES-8.4 and in `GAP-PPG-BASIS`.
  - Rewrite the JEG-555 comment: Razzball is per game played, with a discretionary discount on
    a minority of rows. The hold exists for that minority.
  - Add the tests below.
- **Follow-up value ticket:**
  - Scale CBS and Razzball by ESPN's availability, `espn_expected_games / games_remaining`.
    ESPN is the only source that publishes week-by-week zeros.
  - Rows CBS already zeroed (kept `gp`) and Razzball rows that were already discounted need a
    guard so the absence is not applied twice.
  - This keeps Jeremy's JEG-702 decision ("Undo ESPN only", 2026-10-16: ESPN stays per team
    game so a part-timer's few projected games do not price him like a starter) and extends
    that basis to the other two. It also fixes D3 for ESPN: apply `m` to projected games only.
  - Ships with a before/after on live data, `value_check` at 0 and rank guard 0.
- **Why A:** one basis, decided once, matching the published rule. It closes MR-20 along the
  lines of JEG-521 G4 (b), "one status feed applies known absences to every source".

**B: convert ESPN to per game played (`espn_ros / espn_expected_games`) and leave CBS and
Razzball as they are.** It is the smallest code change and matches two of three sources. But
it reverses JEG-702 and brings back the part-timer problem (Rattler would go 9.26 → 18.52).
It also takes known absences out of the chart entirely, so a QB out for half the remaining
games is priced as healthy minus `m`. It needs Jeremy's yes.

**C: document only and accept a mixed basis.** No value change. It relies on the three-source
average and the Razzball hold to dampen the gap. The cost is that the D1 gap stays on exactly
the players whose value is most in question, and the methodology keeps a known
source-neutrality hole.

## Tests that would pin each basis

None are written in this ticket (no code changes). Proposed tests, each in
`tests/registry/<name>.txt` under the shortest shard:

1. **ESPN per team game** is already pinned by `tests/test_espn_ppg_basis.py`
   (`espn_ppg = ROS / games_remaining`) and `tests/test_games_remaining.py`. Add a sentinel
   row with `espn_expected_games < games_remaining` and assert
   `espn_ppg < espn_ros / espn_expected_games`, so a silent switch to per game played fails.
2. **CBS per CBS game:** `test_cbsros_gp_basis.py` on
   `data/raw/sources/cbsros/2026-09-30/snapshot.json`.
   - `per_game_* == round(ros_* / gp, 3)` on every row.
   - `gp <=` team games in the window (bye excluded) for every row with a team.
   - The modal `gp` equals the team-game count. That pins "bye not counted" and "per game
     played" together. It fails if CBS (or the puller) starts dividing by calendar weeks or by
     season games.
3. **Razzball per game played:** `test_razzball_ppg_basis.py`.
   - (a) The bake copies `rz_*_ppg` unchanged and `rz_ros == rz_ppg x games_remaining` (the
     source-accounting audit already enforces this in the build).
   - (b) On the committed 09-22 CSV, `rz_std_ppg` equals the component-implied scoring of
     `pg_*` within 0.3 for ≥ 99% of rows.
   - (c) A fixture-level check on the latest served `players.json`: for healthy players, the
     bye-ahead/bye-past median ratio of `rz_ppg / espn_ppg` stays within 0.93-1.10. That fails
     on a calendar-week basis.
4. **Razzball discount minority:** `tests/test_razzball_outlier_guard.py` already pins the
   hold. Add Willis (6.1 vs a 15.7 reference) and Jacobs (wk10, 69%) as sentinel rows. Willis
   must be held. Jacobs, which passes the hold, must be named in a review warning, so a
   discounted row that gets through is visible.
5. **Cross-source absence start** (warning, not gate): on each bake, compute section 2's
   paired ratios. Flag when Razzball's or CBS's median change at an ESPN absence start falls
   below 0.90, which would mean a source switched to per team game.

## Not confirmed

- Razzball's Games value of 16 against 15 team games on 09-22 is not explained.
  `public.razzball_projections` has the later vintages; it was not read (no Supabase in this
  session).
- CBS `gp` is seen for one vintage only. That CBS keeps the per-CBS-game basis later is
  inferred from section 1 and section 2, not from `gp` itself.
- `espn_expected_games` counts any non-zero week, so it mixes injury with role (Rattler). The
  D1 sizes use it as the "games played" denominator.
