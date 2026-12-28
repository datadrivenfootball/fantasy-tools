## 2026-12-28 - JEG-2261, JEG-2262: team names that start with a number, and four rare paste misreads

Contract: a team called "1st and Ten" keeps its name and roster on every page; the misreads JEG-2262 lists read right; no
league main reads right is read wrong, on the site or through the chat connector. Only `app/next/rosterparse.js` changes. No
value math, no wording changed.

JEG-2261, cause: `rosterparse.js clean` cut every leading number, `league-paste.js` then looked up "st and Ten", did not find
it, and gave its players to the team above. Now only a rank ("1. ", "1) ") is cut. Main loses such names on pages with no
record or table by the name: plain Yahoo copies, Sleeper pages with only "@manager", "#" headings, name lists. A reader can well hit
this; "1st and Ten" is a common kind of name.

JEG-2262, how likely and what was done:
- Very deep roster (23 players beside 15) in a list of names: possible in uneven dynasty leagues. Fixed: a line with
  another first position after it than the rosters open with is inside a roster.
- ESPN's doubled names with a slot called "SF": rare, ESPN prints "OP" there. Fixed.
- A defense printed as "Los Angeles" on two teams: no big site prints that. Fixed.
- Rules no test covered: the all-marked rule, both limits of "DEF" over a nickname and the 1.25 limit are kept and now tested.
  Two conditions that changed no result for the better are gone (a cell check in `markPlayers`, the third clause in
  `defenseRows`' first loop). The 1.25 limit looked idle in 3,060 leagues; without it 2 of 22,320 went from right to wrong, so it stays.

### Verified (check named)
- Node, made-up Yahoo, ESPN, Sleeper and plain leagues, main b831f90c1 against this branch, right = every team with its own
  players. 44,640 leagues through each reader. Site: 0 right to wrong, 4,336 wrong to right. Connector `readLeague`: 0 and
  4,977. Half of them were seeds never used while fixing: 0 right to wrong there too, 2,171 and 2,502 wrong to right.
- Where the wrong-to-right are: mostly Sleeper pages with "@manager" and no record, plain Yahoo copies and "#" headings.
- Node, ten real page layouts with players hidden from the lists, 40 tries each: 0 right to wrong.
- Node, 57 text pages in `tests/fixtures`: 55 the same, with and without the player table. `roster_paste/espn-team.txt` and
  `waivers_paste/espn-free-agents-SYNTHETIC.txt` (no league pages) match one more player each and offer no more false names.
- `tests/test_defense_above_bench_paste.mjs`: 33 pass. `tests/test_team_names_paste.js`: 10 pass. Each of 24 rules taken out
  alone fails a test. The other 13 Node paste tests pass.
- On connect.html of a fresh build: `tests.test_team_names_paste_render`, 4 pass; the new case fails with main's file.
- `tests.test_public_site_render`: 43 pass. Also pass: test_public_privacy, test_registry_runner, test_validate_shards,
  test_mcp_remote, test_entry_pages, test_roster_paste_mutation_proof, test_sleeper_rosters_paste_render,
  test_unpriced_roster_render, test_jeg1689_paste_settings_render, test_v2_kdef_names.
- Page weight: the built learn.html does not load the file; `tests.test_learn_load_budget` passes. The file grows by 3.6 KB
  and loads on connect.html. A 14-team read takes 59 ms in Node, as on main.

### Claimed, not confirmed
- The full gate has not run. The leagues are made up; how often readers have such names is a judgment, not a count.
- "#1 Dad" is shown as "1 Dad". A name that looks like a rank, "1. Real Rank", still loses it.
- A line like "2 trades" between rows is told from a team only where most rosters open with the same position.
