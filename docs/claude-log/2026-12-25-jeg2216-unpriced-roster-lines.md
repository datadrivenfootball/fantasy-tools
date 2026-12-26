## 2026-12-25 - A rostered player no source prices joins his team (JEG-2216)

Contract: from a Sleeper or ESPN league, or a pasted row that says QB, RB, WR or TE, a player the site holds but nothing prices
is added to his team like any other, and such a row that names nobody is listed. A pasted line that is only a name reads exactly
as before. No priced player loses or gains a line. No new words for readers, no value, pipeline or config change.

**Before (main 456923c92, week 16 data).** Of the 488 unpriced players, written as an import writes them, 487 vanished with no
message and one was listed as "Not found". The repo's Sleeper test league showed it: 29 roster lines, 26 read. A pasted row
vanished the same way, and on a Sleeper page it could be read as the next team's name.

**Change.** The lines that reached nobody are read a second time against `DDF.engine.unpriced()` (`secondLook` in
`app/v2/roster-paste.js`). What is found joins the team only after the teams have been chosen. The rules are in
`docs/engineering-notes.md`, "Players no source prices".

| Line | Now |
| --- | --- |
| Any line of a Sleeper or ESPN import | On the team, or listed as "Not found" |
| A pasted row with his position on it, or "RB - ATL" under it on a page that prints players that way | On the team, "Matched" |
| A pasted row with a position that names nobody, or him at another position | Listed, "Not found" |
| A pasted line that is only a name, with or without a bench label or a team code | As before |
| A news line, heading or settings line | As before |

**Corrected after review.** The first version (0dc92b101) also read bare names. A team or manager with an unpriced player's name
could then lose its roster to another team, or be listed as "Not found", which also cleared the lineup and bench counts. Bare names are out
again. A "Not found" row no longer changes the lineup, bench or team count. Players in bare-name lists are JEG-2230.
The second version (02a13b926) still lost a team with such a name on a page that prints "RB - ATL" over the player: the line under
the team's name is its first player's. The line under a name now counts only when the page's own priced players show that
layout. Checking just the first player was not enough: he can be unpriced, unknown, or printed with an old team.

**Fixtures, matched players before and after (live week 16 players).** Every one of the 41 paste fixtures is unchanged: same
teams, players, unmatched lines and settings. The largest: ESPN 10 teams 139 and 139, Sleeper 14 teams 196 and 196, Yahoo 12 teams
192 and 192, the 12-team rosters page 156 and 156, bare names 156 and 156. Import fixtures: ESPN 156 and 156; Sleeper test league
25 and 28 (three unpriced players who were dropped); the three live Sleeper samples 36, 27 and 26, unchanged.

**Verified (check named)**
Scratch scripts, main's readers against these, week 16 players (not in the repo):
- 316 fixture texts as they are: the same result. Then up to five teams in each renamed to 14 unpriced players, 2,478 times:
  the same teams, names, players and settings.
- The review's three-team paste in four row layouts, with the name on the first, middle or last team, as the team, as its manager
  or under a manager's line, with and without a record, for 487 unpriced names (35,064 pastes): byte-identical to main.
- "RB - ATL" over the name, 3 small teams or 10 full ones, the name on the first, middle or last team, 30 unpriced names, each team
  starting with a priced, unpriced, unknown or traded player, a kicker or a defense (6,480 pastes): byte-identical to main. The
  same pastes with the name first (6,480): no team and no player lost.
- One priced player at a time swapped for an unpriced one in four bare-name pastes, 206 times: byte-identical to main.
- The same in 14 pastes with positions, 497 times: 489 joined the right team, 6 were bench rows with no position and 2 the Tyler
  Johnson case (both below). No other player or team changed.
- With only part of the player list known, 2,498 rows became "Not found" over 93 readings. No lineup slot, bench or team count was lost.
- 474 of the 488 unpriced players are in Sleeper's list under the same name and position. All 474 land on the team by import.

In the repo:
- `tests/test_unpriced_roster_lines.js`: 40 pass, five times in a row. 30 fail with the readers from main. The other 10 hold main's
  own behavior. 9 of the 40 fail on the first version and 4 on the second.
- `tests/test_unpriced_roster_render.py`: Sleeper at 375 and 1280 px, ESPN data and a paste on the real page, then Team
  assessment ("Not priced"). 3 pass, five times in a row. All fail with the readers from main.
- Suites on this code: entry, settings, Edit teams, Edit league, waivers, search, Sleeper entry, draft paste, mutation proof,
  public build, public site and privacy (browser and Node) pass.
- `test_jeg1571_qb_flex` (4) and `test_platform_spellings` (3) fail the same way with the readers from main.

**Claimed, not confirmed**
- Nothing was read from a real, live Sleeper or ESPN league. The answers were fixtures.
- The full gate was not run.

**Known gaps**
- A pasted line without a position still loses an unpriced player with no message, also a bench row like "BN Name DEN". In a list of
  bare names he can be read as a team's name (JEG-2230). Main does both.
- In a paste with no position on the player's own line, "Tyler Johnson" (unpriced) is still read as Ty Johnson, whose initial he
  shares. Main does this too, and changing it would change which player an existing line means. Imports read him right.
- A Sleeper page that prints a defense as "DEF / NYJ / Jets" can still be cut into teams called NYJ and JAX. Main does this too (JEG-2229).
