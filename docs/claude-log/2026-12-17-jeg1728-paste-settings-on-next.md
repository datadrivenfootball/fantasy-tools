## 2026-12-17 - JEG-1728: a pasted league's settings never end up out of step with its rosters

Contract: editing a league, reading a pasted rosters page must not change the league's settings until Next, so "Keep my
league" leaves them as they were (as #1536 did for picked scoring and #1548/#1549/#1550 for Sleeper and ESPN).

First version (head `336fdce9b`): every paste's settings waited for Next, held only by the read card being on the page.
The 2027-01-01 review found that leaving Add your league without Next, or reloading it first, kept the pasted rosters
without their settings, and League settings then said "We set the team count to 12" for a 10-team paste.

Second version (head `d79a03283`): League settings hid everything about a waiting paste. The re-review reached it by the
site's own links (wordmark, Menu, "Your team" or "League settings"), where "Looks right" saved the new league at the old
settings and deleted the paste's. `setup.html` is in the menu, so it is not reachable only by address.

Now (`app/next/connect-entry.js` `keepPaste`, `applyPasted`):
- Not editing: the paste's settings are applied when it is read, as before this PR. There is no old league to restore.
- Editing: the record carries `settingsWait` (`ddf:pasted`) until Next, and the league from before the paste is kept in
  `ddf:editwas`, so Next and Keep my league both work after a reload or after leaving and coming back. Next applies the
  waiting settings (and the scoring picked on the card) whether or not the read card is showing, before the league is saved.
- League settings opened before that Next (the menu, the team page) fills its form from the waiting paste: values, picked
  scoring, "From your paste" marks and notice, as main shows them. Looks right saves them and ends the wait; opening the
  page alone stores nothing. Until then the paste's lineup does not count as the league's known roster size
  (`ddf-league.js` `sizeKnown`).
- Back to a page the browser kept in memory starts the edit from the league in use.
- No wording changed. No value math touched. `app/public-preview/connect-entry.js` already applies on read and is only the
  look-and-copy reference (the public site is built from `app/next/`), so it is unchanged.

### Verified (check named)
Current version, Mac, 2027-01-01, Chromium headless shell:
- `tests/test_jeg1728_paste_settings_on_next_render.py`: 21 passed. With `settings.html` from `d79a03283`, 7 fail: both
  menu routes and leaving without Next (each through both readers), and a value changed on League settings while waiting.
- `test_jeg1689_paste_settings_render` 4, `test_edit_league` 9, `test_edit_teams` 12, `test_waiver_open_spots` 16: passed.
- Public build: `pipelines/build_public_site.py` with one value-grid cell built all 89 files, 0 source-name findings, and `tests/test_public_build.py` (source-name scan included)
  33 passed, 1 skipped (the optional comparison with a base ref).
- Node, 138 passed: `test_paste_settings.js`, `test_entry_league_paste.js`, `test_sleeper_rosters_paste.js`,
  `test_team_names_paste.js`, `test_sleeper_import.js`, `test_unpriced_roster_lines.js`.

Second version only, not rerun since (`settings.html`, `setup-entry.js` and a comment changed after it):
- Against the page sources of `336fdce9b`, 11 of the then 17 cases failed: every leave, reload and Back case. Keep my
  league failed on `origin/main`'s sources.
- `test_entry_scoring_buttons_render`, `test_entry_team_on_card_render`, `test_entry_sticky_bar`,
  `test_entry_espn_load_render`, `test_entry_espn_copy_render`, `test_entry_sleeper_username_render`,
  `test_jeg2171_settings_wait_render`, `test_entry_scripts_parse`: passed.

### Claimed, not confirmed
- The real browser back-forward cache: the test sends its event by hand, because headless Chromium did not keep the page.
- Full gate on the pushed head: pending.
- Live site check after merge: pending.

### Found, not changed here
- While editing, after Next on the team page but before League settings is saved, Keep my league still brings back the old
  league, with its old settings. Ending the edit at that Next would keep the new rosters at the old settings, because
  the team page has no engine to apply the paste's.
- "Edit team names" then read again loses the lineup on all three `paste_defaults` fixtures: `readWithNames` reads a
  kicker's two lines as two entries, so no roster passes the slot-label check in `league-paste.js inferSettings`. The team count is still read.
- A Sleeper or ESPN league loaded while editing has the reload fault this PR fixes for pastes: `applyImported` still needs
  the read card on the page (read in the code, not run).
