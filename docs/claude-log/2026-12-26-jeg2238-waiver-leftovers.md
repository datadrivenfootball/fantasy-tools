## 2026-12-26 - Waivers leftovers: one player count, Undo, and Build's separate roster (JEG-2238)

All four points of the review of #2846 reproduced on main (624e56adb).

- One player count for a team. Pasted test league, my team: Setup 13 to 16; Team "13 players" to "16 players (3 not priced)",
  and Team's "Not priced" row now names the three, as it does for a saved league. Waivers and Edit teams stay at 16. With a
  kicker on IR, Waivers goes from 16 to 17, like Edit teams. A kicker line that was also read as a player counts once, so Edit
  teams shows one fewer for such a team; its list still has both rows.
- Counts that keep their meaning: Pick players ("n of N players included", starters and bench: players with a value), Team's
  "offense starters", Waivers' "available players", and Find a trade's targets and pickups. Partners and Find a trade show no
  player count for a team. Connect and the older league pages already counted kickers and defenses.
- Undo on Waivers puts the player back in his place on an entered list, also after a reload and with several moves. The list
  remembers who a move took off (`moved` in `ddf:available`). Clearing the list forgets them.
- Undo in a browser that keeps nothing says "That did not save. Try again."
- Build a Trade, opened by a pickup whose drop is no longer on its roster, says "Malik Washington is not on your roster on this page,
  so a different player is picked to drop." Before, it named another drop without a word. The sentence goes once the
  reader picks a drop, confirms, or switches tab, and only a fresh load brings it back. Sharing moves between the pages is a
  product decision and is not built.
- `app/public-preview` is a separate copy and is unchanged.

### Verified (check named)
- `tests/test_waiver_leftovers.py` (6 tests, Chromium): all pass on `dist/` and `dist-public`. The first five fail on main's build; the
  sixth, when Build's sentence goes, fails on 4756abfed in all three cases.
- One-off, main's build against this branch in 4 leagues: open spots, pickups, trades and their gains are the same. Team's text differs
  only in the count and the "Not priced" row, and only for a pasted league.
- Pass on this head: K/DEF drop and toggle, open spots, gain basis, one screen, status; edit teams and league, entry pages,
  legacy links, view as; team engine parity, opportunity, unpriced roster; Build (any waivers, handoffs, parity, root pages,
  load, controls); search everyone; muse audit; public build, privacy and why; shard layout; league paste in node.
- Fail with the same messages on main's build: `test_team_partners_estimates` (1), `test_jeg1571_qb_flex` (4).
- GitHub's shard 2 failed on 70c991e4b: on the pinned data all three entered players were small gains at one position, so after one
  add none was left ("No available player improves your starters or your bench right now", which is right). The tests here and in
  `tests/test_waiver_kdef_drop.py` now leave the three best running backs and receivers off every other team, by the build's own
  values. Both files pass on the pinned data (`tests/use_data_snapshot.py`) and on today's; the Undo test still fails on main's build.
### Claimed, not confirmed
- The full gate, Safari and a real phone were not run.
