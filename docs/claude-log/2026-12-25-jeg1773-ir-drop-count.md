## 2026-12-25 - JEG-1773: open spots follow the players who are still on the team

A roster move that dropped my IR player, with an add that was skipped, turned 0 open spots into 1: the number of IR players was
counted before the moves. `ddf-league.js` now counts them after the moves, from the players on the team. No other file on a
page changes, no value math. Rule: `docs/engineering-notes.md`, "Open roster spots".

### Verified (check named)
- `test_open_spots_follow_the_players_after_roster_moves` (nine sets of moves on an import, a league with a line that matched
  nobody, a row read twice and a saved copy; reload; Undo and the cards on waivers.html at 1280 and 375 px): 26 of its cases
  fail with main's `ddf-league.js`, all pass now. Keeping the IR mark after a drop fails 4.
- `test_open_spots_after_a_player_changes_teams` (Edit teams, pasted and saved): passes on main too, kept as a guard.
- 19 of 23 related Python modules and 2 Node files pass. `test_team_partners_estimates`, `test_jeg1571_qb_flex`,
  `test_find_engine_parity` and `test_jeg1393_r7_wording` fail on live data with the same output on main's `ddf-league.js`.
- `test_waivers_one_screen` clicked "Looks right, continue" while it was still locked (JEG-2194), so GitHub's slow machine failed
  this PR once. It now waits for the unlock. With the browser slowed 4 times it passes, and its old version fails as on GitHub.

### Claimed, not confirmed
- The full gate was not run.
