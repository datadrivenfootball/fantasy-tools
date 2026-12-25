## 2026-12-25 - A player on no club shows no team (JEG-2169)

Contract: find what Sleeper says about the rows JEG-2166 left on the players table, blank the ones it shows on no club,
guard against a bad Sleeper pull, and prove values do not move.

**What Sleeper says** about the 232 rows with a team, no roster status and no projection (players.json of
2026-12-25, identity base of 2026-12-24 09:17 UTC, status file of 2026-12-25 13:19 UTC). Matched by Sleeper ID where a verified ID exists
(114), else by name and position (111):

| Sleeper | Rows | Examples (team on the row) |
| --- | --- | --- |
| Listed, no team, status Active | 195 | Nelson Agholor BAL, Hunter Renfrow CAR, Taylor Heinicke LAC |
| Listed, no team, status Inactive | 30 | Equanimeous St. Brown NO, Trishton Jackson MIN, Anthony Firkser KC |
| Listed with a club | 0 | |
| Same name at another position, no team | 3 | Mitch Van Vooren CLE, Scotty Washington BAL, John Rhys Plumlee SEA |
| No record | 4 | Grant Finley NYG, Brock Lampe NE, Lucas Scott BAL, Irv Charles SEA |

They were outside JEG-2166's rule because the active list needs news within 90 days for a player with no club.
It is not an ID problem: every row blanked has exactly one Sleeper record of that name at QB, RB, WR or TE, and the
NFL ID agrees on all 57 where both sides have one.

**Rule now.** `nfl_universe.listed_clubs()` reads every Sleeper record, also outside the active list. When ESPN names
no club, the row takes Sleeper's answer, which may be none. The players table is used only when Sleeper has no record,
or two that disagree. These rows get no roster status, so nothing calls them free agents.

**Guard.** Fewer than 2,500 players in the file (`MIN_FANTASY_PLAYERS`): the new rule is off. Fewer than 15% of players on
a club (21% in every pull since November): the new rule is off, and JEG-2166's too. Then ESPN's club and the players
table stand, nobody has the status Free agent, and the log carries a warning. Before this, such a file would have
blanked every active player, also those ESPN has on a club.

**Values.** The real bake, offline, on the same inputs before and after: 224 rows change, only `team`, none with a
projection or a chart value, and games remaining is equal. All 1,728 answers tables are byte-identical. Three of the 225
keep a team because ESPN lists one (Teddy Bridgewater DET, Xavier Weaver ARI, Ja'Lynn Polk NO), and one row (Nyheim
Hines) drops out of the bake before and after.

**Readers of a blank team** (built sites, checked in a browser). Nothing prints "undefined" or an empty separator.

- Connector (`mcp`, `get-values`): its value rows carry no NFL team. No Edge Function change.
- 218 of the 224 rows are on no values page. Six are, at DDF Value 0.0, because ESPN lists them as ineligible with no
  club: Andre Baccellia, Mason Kinsey, Terrace Marshall Jr., A.T. Perry, Tahj Washington, Desmond Ridder. The private
  Values search shows a dash for their team.
- **Open:** the public build's Values search prints "Free agent" for any blank team (`app/next/values-search.js`), so
  also for these six, who have no status. Not changed here: another lane is in `app/next`.
- Public connect page: the add-a-player list reads "Tyler Lockett (WR)".
- `/answers/` (linked from no page) printed "FA" for a blank team and now prints a dash: its data has no status.
