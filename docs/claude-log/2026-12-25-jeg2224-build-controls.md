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

**Second round, after review: a link that says something else.** The start wrote the link's "Your valuation" over the
reader's, and on the public page "Their valuation" too (the private page keeps that one in `history.state`). A select that the
reader changed during the wait (`EARLY.chosen`) is now skipped; the other one still comes from the link. Every control that can
be used during the wait, against each kind of link:

| Control | Address | Find | Chat link |
|---|---|---|---|
| Your valuation | **was lost** | **was lost** | **was lost** |
| Their valuation, public page | **was lost** | **was lost** | **was lost** |
| Their valuation, private page | kept before | kept before | kept before |
| Add my roster, opened (Add from waivers, without a league) | **a pickup link folded it shut** | kept before | kept before |
| Any players / My league | kept before | kept before | kept before |
| Trade with a team / Add from waivers | kept before | kept before | kept in the first round |
| Minimum gain, the six search boxes | kept in the first round | same | same |
| Include any player (both), Advanced trade filters, Add available players, ESPN / Yahoo, both paste boxes | kept before | kept before | kept before |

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

- Second round: `test_what_the_reader_chose_wins_over_every_kind_of_link` (private) and the same steps in the public test use every
  control in the table, with five links, with and without a league, and compare all of them before and after the start. They also
  check that a link still fills in what the reader did not choose. On `40052502c` they fail on the three bold rows and nothing
  else.
- Second round: all 46 modules again on today's data, the same three fail, and those three pass on the gate's snapshot together with the new tests, `test_jeg2222_build_trade_load_render` and `test_public_site_render`. The new tests passed five times in a row.
- After #2830 was merged, main was merged into this branch (its two conflicts were #2830's own lines). On the result the new tests,
  `test_jeg2222_build_trade_load_render`, `test_public_site_render` and the shard and registry checks pass on today's data.

## Claimed, not confirmed

- The full gate was not run. `test_live_page_synthetic` skips on this machine.
