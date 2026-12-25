# JEG-2224: Build a Trade's controls while the player values are missing

**Branch:** `claude/jeg-2224-build-controls-no-values` (cut from #2830's `4323133ef`) · **Date:** 2026-12-25

All three cases of the ticket happen on `4323133ef`, private and public (`app/next/build-trade.js`).

1. **Controls that throw.** The six search boxes and the four "Minimum gain" buttons work on the page's state, which is only made
   when the values come. During the wait, and after a failed load, they now keep what the reader did: the gain button shows it
   and the page opens with it; text typed in a "Find a player" box stays and is searched for. The partner list does not throw: it is
   empty without values, so it cannot be changed.
2. **A pressed button that did not stick.** The start took "Add from waivers" from the chat link again. The reader's click now
   wins (`EARLY.kind`).
3. **A league from another tab.** The cards that ask for a league were only looked at once. They now follow the browser's
   `storage` event, both ways, and so does the wording of the message after a failed load.

On the public page the parts of the page are hidden soon after the wait starts and after a failure, so there a reader can
only meet these in the first moment.

**Not changed:** with all rosters in, the page has no "Any players" view, so that choice still ends in "My league". "Add to my
roster" says that names were not found while the values are missing: JEG-2225, it needs something else to say.

## Verified (check named)

- New: `test_jeg2224_build_controls_render` (4, private; registry shard 2) and one test in `test_public_site_render` (public).
  They wait for the page's state, not for a time. On `4323133ef` every check fails for the reason above; the one that a chat link
  opens Add from waivers without a click passes there too, as it should. Five runs in a row pass.
- 46 modules on today's data, every one that names a changed file. Three fail, as they did before this change:
  `test_build_lineup_card_render`, `test_injury_flag_render`, `test_jeg1393_r7_wording`. All three pass on the gate's pinned
  snapshot, and so do the new tests, `test_jeg2222_build_trade_load_render` and `test_public_site_render`.

## Claimed, not confirmed

- The full gate was not run. `test_live_page_synthetic` skips on this machine.
