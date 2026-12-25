## 2026-12-25 - Build a Trade, My league: an unvalued player on your bench is offered as the drop (JEG-2218)

Contract: Any players and My league suggest the same drop for the same roster, an unvalued add lands on the bench on the
public build, and a league with only priced players shows exactly the same text. Built on #2823.

**Cause.** The league read gives a player no source prices `key: null`, and Build a Trade kept only priced keys for my team.
So My league never listed the player. On the public build, My league also looked rows up in a list where such a player has
no value, and a row with no value does not count as bench.

**Change.**
- `ddf-league.js` adds `heldKey` to such a player. `key` stays null, so values, lineups and other pages read as before.
- `build-trade.js`: Add from waivers adds my team's held players to the drop list, for a pasted, saved or chat link league.
  One on IR or taxi is left out. Trades still read my team without them, until a waiver move is confirmed in this tab:
  the roster saved by that move holds everyone who was listed.
- Both modes now use the same row lookup (`waiverRow`).

**Verified (check named), on week 16 live data**
- `test_search_everyone_render`: 18 pass. On #2823's code the same-drop test and the chat link test fail.
- `test_public_site_render` on a one-setting public build: its new test fails on a public build of #2823.
- Build a Trade text compared with #2823 in both builds, with no unpriced player in the league: no league, pasted, pasted
  with IR slots, imported and chat link. Trade and waivers views, then after picking an add, confirming it and going back
  to trades. All identical. The public build used here has no values at the chat link's setting, so that case shows the
  no-values page.
- The IR and taxi test passes on both versions: it guards the rule, it does not show a fix.
- 20 more modules on the pages this touches: 19 pass, `test_public_site_render` among them with 37 tests and none skipped.
  `test_build_lineup_card_render` fails as it does before this change, because too few trade charts are current this week.

**Claimed, not confirmed**
- The whole page suite and the pinned snapshot were not run.
