## 2026-12-27 - JEG-2251, JEG-2252: slot names and priced players in a pasted league

Contract: a team called what a roster slot is keeps its roster, a priced player the player table lacks is never a team, and
every test page reads the same. Where a line can be either one, main's reading stays. No value math, no wording changed.

Causes, both traced. JEG-2251: `roster-paste.js` never took a slot's name for a team's, even with a record beside it, and
`rosterparse.js` took any line with a slot code in it for a roster row. "SF" is the only slot code that is also an NFL team's.
The other way round, `rosterparse.js` did not know "SF" as a slot, so a page with that label got a team called SF.
JEG-2252: `rosterparse.js` knew only the player table. The ticket's likely fix, adding every priced name to it, would lose a
team that has such a name (24 of 24 tries in the layouts where main reads one), so the page has to print the line as a player.

### Verified (check named)
- Today's build (main 7d16cd344): 766 priced players, 112 of them not in the player table. In Node, each of the 112 was put on
  a team in 64 layouts (8 kinds of team header, 8 of row). On main all 112 are read as a team in 24 layouts; now in one, a
  list of bare names with no marks on the teams. The reviewer's 14-team page reads as 15 teams on main and 14 now.
- Node, 25 slot names and names with a slot code in them, same layouts, 5,600 reads each way: 4,556 wrong on main, 1,506 now,
  none right before and wrong now. What is left has no mark, or is a "K" or "Bench" over a table or as a heading.
- Node, a page with "SF" as its superflex label: 16 of 64 layouts wrong on main, none now. A team called KC, SF, DEN or TB
  beside "KC - RB" lines: 134 of 512 wrong on main, none now.
- Node, no player table, as the chat connector reads: 18 of 64 layouts wrong on main, 3 now (bare names).
- Node, the 57 text pages in `tests/fixtures`, whole results compared, with the site's player lists and with no table: all the
  same.
- `node tests/test_team_names_paste.js`: 7 pass; on main's files 6 fail, and the seventh holds what must not change.
  `tests.test_team_names_paste_render`: both tests fail on main's page files and pass now.
- Browser, connect.html of the private and the public build: teams called SF and K keep six players each, and Phillip Dorsett
  (not in the table) is on his team. `tests.test_public_site_render` passes, 43 tests.
- The 13 other Node files that load the paste readers pass, and nine related Python modules, `tests.test_mcp_remote` and
  `tests.test_public_privacy` among them.

### Claimed, not confirmed
- No real league with such a team name was seen; the layouts are made up. The full gate has not run.
- Kept as main reads it, because the line can be either one: a slot's name with no mark; a list of bare names (JEG-2230);
  an empty "BN" slot over a team called KC whose manager is "Chiefs" (the second case in JEG-2252).
- Left alone: "SF" as a label is still not counted in the lineup the paste suggests, so such a page's spot counts are one off.
  A team with the name of a player who is in the table is lost, as before. `app/public-preview/` keeps its older copy.
