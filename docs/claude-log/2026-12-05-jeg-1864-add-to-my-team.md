## 2026-12-05 - JEG-1864 review fixes: "Add to my team" on find.html

Contract: find.html's waiver pickup cards offer "Add to my team" (as waivers.html does) with a league loaded. Review fixes on
top of the rebase onto the JEG-1867 fix head (fbabd5007).

- K/DEF drops: ddf-league.js `applyMoves` drops priced players only, so a move whose drop is a kicker or defense (possible only
  with "Include kickers and defenses" on) would add the player and keep the K/DEF. Simplest path, same on both pages: such a
  card shows no "Add to my team" and says to make the move on the league site (`DDF.find.isKDefPickup`).
- find.html's confirm takes the added player off the list entered on Waivers (ddf:available), as waivers.html does; the
  unused `var box` is gone.
- `tests/test_find_add_to_team_render.py` rewritten: full rosters plus a spare DEF, an entered available list, the move made
  on the second card.

### Verified (check named)
- `tests.test_find_add_to_team_render` passes at 1280 and 390 wide: the second card's confirm names its add and drop;
  ddf:moves holds that card's data-add / data-drop; the add joins my team and the drop leaves; the add leaves ddf:available;
  status and moves lines; undo empties ddf:moves and restores the roster; with the toggle on, K/DEF-drop cards on find.html and
  waivers.html show the league-site note and no button; no page errors. On the rebased commit without these fixes it fails
  twice (the add stays in ddf:available; a DEF-drop card offers "Add to my team").
- `test_waiver_kdef_jump`, `test_waiver_open_spots`, `test_waiver_gain_basis`, `test_waivers_one_screen`,
  `test_find_result_boxes`, `test_find_waiver_alternative`, `test_waivers_views`, `test_find_engine_parity` pass on this head.

### Claimed, not confirmed
- `ci/local/pr-gate.sh` and `make validate` were not run in this session (lead's instruction).
