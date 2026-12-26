## 2026-12-25 - A rostered player no source prices joins his team (JEG-2216)

Contract: from a Sleeper or ESPN league, or a pasted rosters page, a QB, RB, WR or TE the site holds but nothing prices is
added to his team like any other, and a roster line that names nobody is listed. No priced player loses or gains a line. No
new words for readers, no value, pipeline or config change.

**Before (main 456923c92, week 16 data).** Of the 488 unpriced players, written as an import writes them, 487 vanished with no
message and one was listed as "Not found". The repo's Sleeper test league showed it: 29 roster lines, 26 read. A pasted line
vanished the same way. In a list of bare names it was worse: his line was read as the name of the next team, so one team
became two.

**Change.** The reading of a paste is the same as before. The lines that reached nobody are read a second time against
`DDF.engine.unpriced()` (`secondLook` in `app/v2/roster-paste.js`). The rules are in `docs/engineering-notes.md`, "Players no
source prices". What is found joins the team only after the teams have been chosen.

| Line | Now |
| --- | --- |
| His row, with his position on it, under it or in the slot over it | On the team, "Matched" |
| His bare name between two players in a list of names | On the team, "Matched" |
| His bare name with nothing around it to confirm it, or another position beside it | Listed, "Not found" |
| A roster row that names nobody we hold | Listed, "Not found" |
| A news line, heading or settings line | Left alone, as before |

**Fixtures, matched players before and after (live week 16 players).** Every one of the 41 paste fixtures is unchanged: same
teams, players, unmatched lines and settings. The largest: ESPN 10 teams 139 and 139, Sleeper 14 teams 196 and 196, Yahoo 12 teams
192 and 192, the 12-team rosters page 156 and 156, bare names 156 and 156. Import fixtures: ESPN 156 and 156; Sleeper test league
25 and 28 (three unpriced players who were dropped); the three live Sleeper samples 36, 27 and 26, unchanged.

**Verified (check named)**
- Before and after readers compared on every fixture with two player lists (a scratch script, not in the repo). Without
  `opts.others` the results are byte-identical.
- A priced player swapped for an unpriced one, 609 times over 18 fixtures: 598 joined the right team, 8 were listed, 3 were
  the Tyler Johnson case below. No other player or team changed. A Sleeper page fixture that already reads wrong on main (see below) could not be judged.
- 474 of the 488 unpriced players are in Sleeper's list under the same name and position. All 474 land on the team by import.
- `tests/test_unpriced_roster_lines.js`: 31 pass. All 31 fail with the readers from main.
- `tests/test_unpriced_roster_render.py`: Sleeper at 375 and 1280 px, ESPN data and a paste on the real page, then Team
  assessment ("Not priced"). 3 pass, five times in a row. All fail with the readers from main.
- Suites, final code: entry, settings, Edit teams, search, waivers, public build and privacy (browser and Node) pass. The
  first run of `test_roster_paste_mutation_proof` failed because this change split a line it edits. The line is whole again,
  its list of mutations is untouched, and it passes.
- `test_jeg1571_qb_flex` (4) and `test_platform_spellings` (3) fail. They fail the same way with the readers from main.
- `test_search_everyone_render` failed once, on a build that had stopped halfway (wrong Python). It passes on the full build.

**Claimed, not confirmed**
- Nothing was read from a real, live Sleeper or ESPN league. The answers were fixtures.
- The full gate was not run.

**Known gaps**
- In a paste with no position on the player's own line, "Tyler Johnson" (unpriced) is still read as Ty Johnson, whose initial he
  shares. Main does this too, and changing it would change which player an existing line means. Imports read him right.
- In a list of bare names, a name nobody holds is still read as a team name, or left out at the edge of a list. Nothing in the
  text tells such a name from a team's.
- A Sleeper page that prints a defense as "DEF / NYJ / Jets" can still be cut into teams called NYJ and JAX. Main does this too (JEG-2229).
