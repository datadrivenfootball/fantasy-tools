## 2027-01-01 - JEG-2225: Build a Trade remembers "Add to my roster"

Contract: without a league, "Add to my roster" said that real names were not found while there were no values to look them up in.
Jeremy, 2026-12-29: "A: Remember the click". Keep the click, add the players when the values come; after a failed load show the
page's own "did not load" message there. No new wording. Branch `claude/jeg-2225-roster-click`.

`app/next/build-trade.js`, with JEG-2224's `EARLY` (what the reader did before the values came) and its failure message:

- **Click during the wait.** The click is kept (`EARLY.roster`) and the page switches to Any players, Add from waivers, where the
  roster is. When the values come, the players are added by the code of a normal click, with its message. The focus moves as
  after a normal click, but only when it is still in the panel.
- **Two clicks, or an edit.** The click is remembered once and the box is read when the values come: no duplicates, the newest
  text wins. An emptied box adds nothing.
- **Failed load.** The message shows under the button and the text stays. Values that come after all are added. The message says
  to reload, and a reload empties the box, so the text and the click are kept over a reload (this tab only, `ddf:heldroster`). Any
  other visit to the page drops them.
- **A league comes, or the reader goes to Trade with a team or My league.** Nothing is added; the text stays in the box. Coming back to
  Add from waivers before the values are in counts as not having left. Folding the panel does not take the click back.
- **Values loaded.** The code is the same, moved into `addToRoster`.

Not changed: after a success the panel folds itself, so its message is in the folded part. That was so before.

### The same control elsewhere

- "Add these players" on this page reads names the same way, but its part is hidden until the values are in.
- Waivers (`waivers-page.js`, `#paste-add`) does not have this fault: it reads names from its own table and keeps a name that it does
  not know.
- Connect, Setup and Teams say "Player values are still loading. Try again in a moment." there. Waivers and these were read, not run.
- The older copy in `app/public-preview/` has the old code. Not changed.

### Two shared files

- `app/next/site.js`, two lines. One list entry: Start fresh clears every key a page stores, and `test_edit_league` fails on a key that
  is not listed. One event, `ddf-wiped`, sent after the clearing: Build a Trade saves the held text as the page closes, so without it
  the text came back after Start fresh (found in review). The page now drops the click and empties the box when it hears it.
- `tests/test_public_site_render.py`, one new test: the public build's tests live there (it needs `dist-public/`), as for JEG-2224.

### Verified (check named)

- New: `test_jeg2225_roster_click_render` (9, private build, registry shard 4) and
  `test_public_site_render.test_build_a_trade_remembers_add_to_my_roster` (public build). They wait for the page's state, not for a time. On
  main's `build-trade.js` all 9 and the public one fail.
- `make sync-public` builds.
- 51 modules on today's data: those that name Build a Trade's files, and the registry and shard checks. They ran against the
  `dist/` that was built once from this code. Five fail, with the same messages on main's `build-trade.js` and the same data:
  `test_build_lineup_card_render`, `test_injury_flag_render`, `test_jeg1393_r7_wording`, `test_jeg2215_values_range_render` and
  `test_public_site_render.test_values_a_search_has_a_range_of_its_own`.
- `test_public_build` passed before the key was listed in `site.js`; not run again after.
- In a picture at 375 px the message shows under the button and the name is still in the box.

- After the review: `test_start_fresh_keeps_nothing` fails on the earlier `build-trade.js` ("Josh Allen" still stored) and passes now; all
  10 private tests and `test_edit_league` (9) pass.

### Claimed, not confirmed

- The full gate was not run, nor the gate's pinned data. `test_live_page_synthetic` was not run.
- A reader who is still typing when the values come has the text added as it is at that moment.
