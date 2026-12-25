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
- `test_public_engine_parity`, `test_public_build`, `test_public_privacy`: pass.
- The modules for the pages touched were run. Eleven had failures, and the same tests fail on the build before this change:
  build_waiver_board, build_lineup_card_render, values_chart_your_stars_render, values_page_engine_parity,
  search_players_universe, injury_flag_render, team_partners_estimates, basis_overrides_render, waivers_view_render,
  public_copy_no_vorp, v2_contract_render.

**Claimed, not confirmed**

- That those eleven pass on the pinned test snapshot. They were not run on it here.
- The whole page suite was not run.

### After the review of efa4caa8e

**Blocker fixed.** In Build a Trade, Add from waivers looked up the drop and the add among priced players only. On the main
build an unpriced drop left every add unevaluated, with a false "No DDF Value for" line. The public build listed such a
player under Starters and called them unevaluated as an add. One lookup (`waiverRow`) now serves the drop, the add, the
bench and the suggestion, in both builds. A name entered on Waivers also reaches the available list here.

**Correction.** The first version of this log said `test_public_site_render` passed. It had skipped every test, because
`dist-public/` was not built. It was run properly this time.

**Verified (check named)**
- `test_search_everyone_render`: 14 pass. With `build-trade.js` from efa4caa8e, the two new Build a Trade tests fail.
- `test_public_site_render` on a one-setting public build, with `PUBLIC_BUILD_REQUIRED=1`: 36 pass. Its new test fails on
  a public build of efa4caa8e.
- With injured reserve players removed from the choice, the new tests pass and the one check that needs them is skipped.
- Build a Trade text is identical to efa4caa8e in both builds with no league, a 12-team league, and that league
  holding one unpriced player.

**No reason text on the public build.** "No chart or projection prices this player." names no source, but
`pipelines/public_privacy.py` rejects "chart" in reader text outside a few drawing phrases. The rule was left as it is.

**Known gap.** In My league, Build a Trade does not list an unpriced rostered player as a drop on the main build. This is
unchanged from before JEG-1505.

Found by the gate (2026-12-25): the player card used the search list's wording, so a free agent with an old team or a dash on his row showed that instead of "Free agent". Fixed in `values-search.js` (`noClub`). `test_status_is_named_only_when_known` now tries an old team directly, because today's data has no such player; it fails on the earlier code.
