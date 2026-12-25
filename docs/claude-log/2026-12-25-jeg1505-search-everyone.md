## 2026-12-25 - Search and pick lists find every player we hold (JEG-1505, step 1)

Contract: a reader can find the QB, RB, WR and TE in players.json that no chart or projection prices, and nothing changes
for a reader who does not pick one. No pipeline, value or config change. Jeremy, 2026-11-04: "We need a way of including
all unretired players in the universe as there will always be a few per season that reenter the picture."

**Before.** players.json held 1,165 players at those positions and the pages searched the 761 priced ones. The other 404
were 22 on injured reserve, 46 on a practice squad, 62 free agents, 6 active and 268 with no status.

**Change.** The engine has a second list, `DDF.engine.unpriced()`, that only search boxes and pick lists read.

| Place | Now |
| --- | --- |
| Values, Find a player | Found after priced players. The card shows 0.0, dashes for the ranks and the reason |
| Values, chart and table search | Found by a search of two letters or more. No rank, no Set or Buy/Sell button |
| Build a Trade | Found by search, by link and in its own pastes. The chosen player shows DDF 0.00 and the reason |
| Waivers | Name offered when typing, and read from a pasted list. Still never a suggested add |
| Paste my league, typing a roster by hand | Name offered and accepted |
| Edit teams | Name offered and accepted. Team assessment lists the player under "Not priced" |
| League settings, Find a Trade | No player picker, nothing to change |
| Learn, Numbers | Left alone. It says no player by that name has a DDF Value, which is true |
| Values, Overrides | Left alone. An override on such a player has no effect on the lists |
| League paste, Sleeper and ESPN import | Left alone, see below |

**Paste left out.** The matcher drops an unknown QB, RB, WR or TE line without reporting it, so there is nothing to look up
afterwards. Finding these players there means changing the matcher or reading the raw text again. Filed as JEG-2216.

**Also found.** Clearing a search on the Values table leaves it at the search's row count. Main does this too: JEG-2215.
The new rows stay out of the rank range, so they do not trigger it.

**Verified (check named), all on week 16 live data**

- Before and after builds compared in Chrome: every row, engine record and position share is byte-identical at the 12
  settings (PPR, half PPR and standard, with 8, 10, 12 and 14 teams).
- Page text of Team, Find a Trade, Waivers, Partners, Explore, Values and Build a Trade is identical with no league, with a
  made-up 12-team league, and with that league holding three unread player lines. League tables and lineups match too.
  The public build gives the same result at its one test setting, leaving out a status line that hides itself on a timer.
- With the three players put on rosters by name: values, starters and trade offers stay the same. Team lists the player
  under "Not priced" and the roster counts one more.
- `tests/test_search_everyone_render.py` (registry `search_everyone`) passes at 1280 and 375 px, and fails on the build
  before this change. It picks its players by roster status, not by name.
- `test_public_engine_parity`, `test_public_build`, `test_public_privacy`, `test_public_site_render`: pass.
- The modules for the pages touched were run. Eleven had failures, and the same tests fail on the build before this change:
  build_waiver_board, build_lineup_card_render, values_chart_your_stars_render, values_page_engine_parity,
  search_players_universe, injury_flag_render, team_partners_estimates, basis_overrides_render, waivers_view_render,
  public_copy_no_vorp, v2_contract_render.

**Claimed, not confirmed**

- That those eleven pass on the pinned test snapshot. They were not run on it here.
- The whole page suite was not run.
