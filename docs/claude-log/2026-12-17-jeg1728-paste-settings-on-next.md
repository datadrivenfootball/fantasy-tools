## 2026-12-17 - JEG-1728: a pasted league's settings never end up out of step with its rosters

Contract: editing a league, reading a pasted rosters page must not change the league's settings until Next, so "Keep my
league" leaves them as they were (as #1536 did for picked scoring and #1548/#1549/#1550 for Sleeper and ESPN).

First version (head `336fdce9b`): every paste's settings waited for Next, held only by the read card being on the page.
The 2027-01-01 review found that leaving Add your league without Next, or reloading it first, kept the pasted rosters
without their settings, and League settings then said "We set the team count to 12" for a 10-team paste.

Now (`app/next/connect-entry.js` `keepPaste`, `applyPasted`):
- Not editing: the paste's settings are applied when it is read, as before this PR. There is no old league to restore.
- Editing: the record carries `settingsWait` (`ddf:pasted`) until Next, and the league from before the paste is kept in
  `ddf:editwas`, so Next and Keep my league both work after a reload or after leaving and coming back. Next applies the
  waiting settings (and the scoring picked on the card) whether or not the read card is showing, before the league is saved.
- While they wait, `settings.html` shows no paste notice or "From your paste" marks, and the paste's lineup does not count
  as the league's known roster size (`ddf-league.js` `sizeKnown`, `setup-entry.js` `rosterRead`). Saving League settings
  first makes the reader's own values the league's.
- Back to a page the browser kept in memory starts the edit from the league in use.
- No wording changed. No value math touched. `app/public-preview/connect-entry.js` already applies on read and is only the
  look-and-copy reference (the public site is built from `app/next/`), so it is unchanged.

### Verified (check named)
- `tests/test_jeg1728_paste_settings_on_next_render.py`: 17 passed (Mac, 2027-01-01, Chromium headless shell). Against
  the page sources of `336fdce9b`, 11 fail: every case that leaves, reloads or comes Back before or after Next. Keep
  my league fails on `origin/main`'s sources; the two guards of the waiting state each fail with their guard line
  removed.
- Browser: `test_jeg1689_paste_settings_render` (main's version), `test_edit_league`, `test_edit_teams`,
  `test_entry_scoring_buttons_render`, `test_entry_team_on_card_render`, `test_entry_sticky_bar`: 43 passed.
  `test_entry_espn_load_render`, `test_entry_espn_copy_render`, `test_entry_sleeper_username_render`,
  `test_waiver_open_spots`, `test_jeg2171_settings_wait_render`, `test_entry_scripts_parse`: 60 passed.
- Public build: `tests/test_public_build.py` (builds the public site, source-name scan included): 33 passed, 1 skipped
  (the optional comparison with a base ref).
- Node, all passing: `test_paste_settings.js` 25, `test_entry_league_paste.js` 45, `test_sleeper_rosters_paste.js` 8,
  `test_team_names_paste.js` 10, `test_sleeper_import.js` 10, `test_unpriced_roster_lines.js` 40.

### Claimed, not confirmed
- The real browser back-forward cache: the test sends its event by hand, because headless Chromium did not keep the page.
- Full gate on the pushed head: pending.
- Live site check after merge: pending.

### Found, not changed here
- "Edit team names" then read again loses the lineup on all three `paste_defaults` fixtures: `readWithNames` reads a
  kicker's two lines as two entries, so no roster passes the slot-label check in `league-paste.js inferSettings`. The team count is still read.
- A Sleeper or ESPN league loaded while editing has the reload fault this PR fixes for pastes: `applyImported` still needs
  the read card on the page (read in the code, not run).
