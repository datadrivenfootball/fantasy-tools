## 2026-12-27 - JEG-2251, JEG-2252, JEG-2260: which line of a pasted league is a team

Contract: a team called what a roster slot is keeps its roster; a priced player the player table lacks, or a defense above the
bench, is never a team; no league main reads right is read wrong, on the site or through the chat connector. Where a line can
be either one, main's reading stays. No value math, no wording changed.

Causes, all traced. JEG-2251: `roster-paste.js` never took a slot's name for a team's, even with a record beside it, and
`rosterparse.js` took any line with a slot code in it for a roster row. JEG-2252: `rosterparse.js` knew only the player table.
JEG-2260: it knew a defense's cell only in capitals, so Yahoo's "Kc - DEF" left "Chiefs" free to be a team's name, and
`league-paste.js` keeps the reading with more teams. #2862 did not cause it: its parent reads the same page as 20 teams.
The first head of this branch (541b4499e) sent the connector more names, which switched that reader on for pages it could not
read before: 170 of 3,150 made-up leagues went from right to wrong there, and 6 on the site. That is fixed here.

### Verified (check named)
- Node, made-up leagues, main and this branch, right = every team with its own players. 33,480 leagues through each reader
  (ordinary; uneven rosters, menus, injury tags and players in no list; one odd team name with no mark). Site: 1 right to
  wrong, 8,874 wrong to right. Connector `readLeague`: 0 and 9,357. Half of them were seeds never used while fixing: 0 and 0.
  The one: a team called "Cooks" with no mark, where all the others have one, and a roster too short to give it away.
- Node, ten real page layouts with players hidden from the lists, 40 tries each: 0 right to wrong, 43 wrong to right.
- Node, 57 text pages in `tests/fixtures`: with the site's lists 53 the same, with no table 52. The rest offer fewer false
  names (`Detroit Lions`, `Chiefs`, `Broncos`, `Jaguars`, players); none is newly taken as a league or loses a player.
- Node, 25 slot names in 5,600 reads: 4,556 wrong on main, 1,506 now, none newly wrong. 112 priced players: one layout left.
- `node tests/test_team_names_paste.js`: 10 pass; 8 fail on main's files. `tests/test_defense_above_bench_paste.mjs`: 17 pass;
  all fail on main's files. Each of 21 rules taken out alone fails a test, the two faults the reviewer planted among them.
- `tests.test_team_names_paste_render`: 3 pass; all fail with main's reader files in the build. JEG-2251 and JEG-2252 pages also
  read right on connect.html of the public build. `tests.test_public_site_render`: 43 pass. Nine related modules pass.

### Claimed, not confirmed
- The full gate has not run. The leagues are made up; no real page with these team names was seen.
- A read of a 14-team page takes about 59 ms in Node, 30 on main. Not measured on a phone.
- Kept as main reads it: a slot's name with no mark; a list of bare names (JEG-2230); an empty "BN" over a team called KC.
- A team with a player's name and no mark is kept only when the page prints its players otherwise or the roster would be too
  long. "1st and Ten" loses its "1" and can be lost on pages with no records, on main too (own ticket).
