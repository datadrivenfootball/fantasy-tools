## 2026-12-28 - JEG-2261, JEG-2262: team names that start with a number, and four rare paste misreads

Contract: a team called "1st and Ten" keeps its name and roster on every page; the misreads JEG-2262 lists read right; no
league main reads right is read wrong, on the site or through the chat connector. `app/next/rosterparse.js` changes, and one
line of `league-paste.js`. No value math, no wording changed.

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

Review of 8d211b364 found two holes, both fixed. In chat, a bare number before a player ("1 Josh Allen", "#12", points) made him
a team where the page had no kicker: the name was looked up with its number. A "Bye 11" line under each player made teams of
that name. The numbers had also hidden three older faults that then showed: a marked team called "BN" taken for a slot label,
a numbered defense or city, and a player in no list in a numbered list. The known-player check in `candidate` repeated
`hasKnownPlayer` and is gone.

### Verified (check named)
- Node, made-up leagues, main b831f90c1 against this branch's final readers, right = every team with its own players.
  Ordinary Yahoo, ESPN, Sleeper and plain leagues, 22,320 through each reader, new seeds: site 0 right to wrong,
  2,072 wrong to right; connector `readLeague` 0 and 2,414. Leagues with a number before every player (`1 `, tab, `#12 `,
  jersey, points, `1. `, `1) `) or a bye line under him, 27,000: site 0 and 5,438;
  connector 3 (below) and 7,074. Half of these 27,000 were new seeds: 0 right to wrong in both.
- Where the ordinary wrong-to-right are: mostly Sleeper pages with "@manager" and no record, plain Yahoo copies and "#" headings.
- Node, ten real page layouts with players hidden from the lists, 40 tries each: 0 right to wrong.
- Node, 57 text pages in `tests/fixtures`: 55 the same, with and without the player table. `roster_paste/espn-team.txt` and
  `waivers_paste/espn-free-agents-SYNTHETIC.txt` (no league pages) match one more player each and offer no more false names.
- `tests/test_defense_above_bench_paste.mjs`: 47 pass. `tests/test_team_names_paste.js`: 10 pass. Each of 39 rules taken out
  alone fails a test. The other 13 Node paste tests pass.
- On connect.html of a fresh build: `tests.test_team_names_paste_render`, 4 pass; the new case fails with main's file.
- `tests.test_public_site_render`: 43 pass. Also pass: test_public_privacy, test_registry_runner, test_validate_shards,
  test_mcp_remote, test_entry_pages, test_draft_auction_paste, test_draft_league, test_draft_publish,
  test_roster_paste_mutation_proof, test_sleeper_rosters_paste_render, test_unpriced_roster_render,
  test_jeg1689_paste_settings_render, test_v2_kdef_names.
- Page weight: the built learn.html loads neither file; `tests.test_learn_load_budget` passes. `rosterparse.js` grows by 4.3 KB
  (connect, draft), `league-paste.js` by 71 bytes (connect, settings, draft). A 14-team read takes 59 ms in Node, as on main.

### Claimed, not confirmed
- The full gate has not run. The leagues are made up; how often readers have such names is a judgment, not a count.
- "#1 Dad" is shown as "1 Dad". A name that looks like a rank, "1. Real Rank", still loses it.
- A line like "2 trades" between rows is told from a team only where most rosters open with the same position.
- The 3 left, chat only: ESPN pages with a number before the players and a bye line, where one team has no table heading and
  the others have one. Main read them right by luck: without the numbers it reads all 3 wrong. No site is known to print this.
- Names that are only a number or a count ("42", "2 of a Kind", "1st Place") with no record still join the team above,
  as on main.
