## 2027-01-02 - A league's own settings survive a reload, and changes survive going Back (JEG-2406, JEG-2416)

Contract: reproduce JEG-2406 (suspected from code only), then fix it and JEG-2416 by reusing JEG-1728's waiting record
(`ddf:pasted.settingsWait`), with no wording or design change.

### What was wrong
- JEG-2406: a first Sleeper or ESPN league kept its settings only as `importSettings`, which Next applied only while the read
  card was showing. After a reload the card is gone, so the rosters ran on standard settings.
- JEG-2416: Next marked a league's settings as used only if it had waited. A first league never waited, so Back then Next
  applied what was read again. Picked scoring was applied again for every pasted league, also while editing.
- Found on the way: after Back, the page the browser kept still held the engine from before Next, so a scoring picked again
  saved that whole old league. League settings also keeps a copy for the tab (`ddf:league`) that won over the new scoring.

### What changed
- `app/next/connect-entry.js`: a first Sleeper or ESPN league waits for Next like any other (`mustWait`), so `applyImported` is
  gone. Picked scoring is marked used once applied; picking again clears the mark. `pageshow` (persisted) reads the settings in
  use again.
- `app/public-preview/` is not changed: it is the old look-and-copy record, and the public build is made from `app/next`.

### Verified (check named)
- JEG-2406 is real: on main, a first Sleeper league (8 teams, Half PPR, SUPERFLEX) reloaded before Next ran as PPR, 12 teams,
  no SUPERFLEX, also on League settings. ESPN too.
- `tests.test_jeg2406_entry_settings_render`: with main's two source files 13 failures in 6 of 7 tests; with the fix 7 of 7 pass.
  The seventh (Back where the browser loads the page again) passes on main too: it guards that path.
- Same tests on the public build (`tests.test_jeg1728_public_render`, `PUBLIC_BUILD_REQUIRED=1`): main's files 13 failures; with
  the fix the whole module passes, 77 tests.
- Pass unchanged: `test_jeg1728_paste_settings_on_next_render`, `test_jeg2171_settings_wait_render`, every `test_entry_*.py`,
  `test_sleeper_*.py` and `test_espn_*.py`, `test_edit_league`, `test_edit_teams`, `test_jeg1689_paste_settings_render`,
  `test_league_card_pasted`, `test_league_view_as_render`, `test_team_names_paste_render`, `test_bookmark_freshness`,
  `test_validate_shards`.

### Claimed, not confirmed
- Left as it was: a first pasted league reloaded before Next loses the scoring picked on the card (League settings shows PPR).
  Making it wait as Sleeper does fixes it, but breaks the rule in test_entry_scoring_buttons_render ("the league's scoring
  changes on Next, not on the tap"). Seen in code, no test.
- Real phone Back: the test browser keeps no pages, so the tests send `pageshow` by hand, with League settings open in a frame
  (same tab storage) and storage events blocked as for a kept page. Not tried on a phone.
- Pasting the same league again after a scoring change on League settings preselects the scoring in use (`save`): read in code,
  no test of its own.
- The full gate was not run.
