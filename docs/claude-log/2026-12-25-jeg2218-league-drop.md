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

### After the review of e7b97c123 (tests only)

- The tests took "my team" from a fixed draft order, so a data update could leave it without a bench. The team is now picked by
  value from the engine's own list (`MY_TEAM`: the starting spots, then the four best players left), on both builds.
- The same weakness from #2823 is fixed here: the Edit teams test needed 13 listed players to stay priced, the paste test
  needed one, and the public tests took an unpriced player without checking that no priced player shares the surname.
- One #2823 test could fail on timing: it left Waivers before the add was saved. It now waits for the "added" message. With the
  names file held 300 ms, #2823's version fails and this one passes.

**Verified (check named):** `test_search_everyone_render` (18) and the two public waiver tests pass on three data sets: today's,
the gate's pinned snapshot (2026-12-06), and the data committed at 930074984 (2026-12-13). On each, the same-drop and chat link
tests fail with 731c64ffe's page code. The public test fails on a public build of 731c64ffe, checked on today's data only.

Second gate run: `test_add_from_waivers_with_an_unpriced_drop` read the player list before the public build's values had arrived. The helper and both public tests now wait for them. With the values file held for 2 s, the test without the wait errors and the new one passes.
