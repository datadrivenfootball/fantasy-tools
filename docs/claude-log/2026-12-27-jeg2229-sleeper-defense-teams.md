## 2026-12-27 - JEG-2229: a pasted Sleeper rosters page reads as its real teams

Contract: a Sleeper rosters page is never split into teams named after NFL defenses, a team really called "KC" or "Jets" is
still read, and no other test page reads worse. No value math, no wording changed.

Cause: Sleeper prints a defense as "DEF", "NYJ", "Jets". `rosterparse.js` took "NYJ" for the next team's name, and
`league-paste.js` picks the reading with more teams. The test page has 7 defenses and 5 teams, so the wrong reading won. The
14-team page has 14 of each, and its tie goes to the right one. It never worked on connect.html: the page's first version
(c892bf97b, 2026-11-06), given the same player lists, split it into 12. The test of that page passed because it gave the reader no player table.

### Verified (check named)
- Browser, connect.html, a build of main 5445a7413 (766 priced players, 487 unpriced, 41 kickers): the page finds 7 teams and
  65 players. With the new files on the same build: 5 teams and 72 players. The 14-team page: 14 and 224 both times.
- Node, the same player lists, the 57 text pages in `tests/fixtures`, whole results compared: two differ. One is this page.
  The other, `roster_paste/yahoo-team.txt` (one team, not read as a league before or after), no longer lists "Chiefs" among
  its possible team names.
- Node, 1,152 made-up leagues (5 row layouts, 4 kinds of team header, teams called KC, Jets, NYJ, SF and more): 568 read
  fully right before, 756 now, none that was right is wrong now.
- `node tests/test_sleeper_rosters_paste.js`: 8 pass; on main's files 7 fail and the eighth, which holds what already worked,
  passes. Undoing any one of four parts of the fix fails it. `tests.test_sleeper_rosters_paste_render` fails on main's page
  files and passes now.
- The other 12 Node files that load the paste readers pass, `test_unpriced_roster_lines.js` (JEG-2216) among them. So do 18 of
  20 related Python modules, the draft page and chat connector tests included. `tests.test_jeg1571_qb_flex` and
  `tests.test_jeg1213_acceptance_render` fail, with the same failures on main's reader files.

### Claimed, not confirmed
- No real Sleeper page was read: both Sleeper test pages are made up. "DEF", "New York Jets", "DEF - NYJ" and a bench defense
  under "BN" are read too, on the guess that Sleeper may print them.
- Left alone: a team really called "SF" on a page with records is lost, before and after, because `roster-paste.js` takes "SF"
  for the superflex label. `app/public-preview/` keeps its older copy of the reader.
