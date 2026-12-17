## 2026-12-17 - JEG-1728: pasted league settings apply on Next, not on read

Contract: editing a league, reading a pasted rosters page must not change the league's settings until Next, so "Keep my
league" leaves them as they were (as #1536 did for picked scoring and #1548/#1549/#1550 for Sleeper and ESPN).

Change: `app/next/connect-entry.js` no longer calls `pastedSettings(rec)` from `check()` and `readAgain()`. The guessed
settings stay on the league record (`ddf:pasted.pasteSettings`, unchanged shape) and `applyPasted()` applies them on Next,
next to `applyPickedScoring()` and `applyImported()`, only for a paste read on this page (read card showing). Fields the
reader confirmed on settings.html are still skipped (`enginePatch(pasteSettings, confirmed)`); "paste again" mode still
counts every field as confirmed (`keepSettings`). No UI element removed, renamed or reordered; no value math touched.

### Verified (check named)
- Editing, paste then Keep my league: settings equal the saved league's
  (`tests/test_jeg1728_paste_settings_on_next_render.py::test_editing_a_paste_then_keep_my_league_leaves_the_settings_as_they_were`);
  fails on the unfixed `connect-entry.js` (teams 10 vs 14), passes with the fix (cloud session, Chromium headless shell).
- Editing, paste then Next: engine runs the paste's 10 teams and 6 bench, and settings.html marks every read field
  "From your paste" (`...::test_editing_a_paste_then_next_uses_the_paste_settings`).
- `tests/test_jeg1689_paste_settings_render.py` passes once its `paste()` helper taps Next (the rule changed by this
  ticket: settings reach the league on Next, not on read). No assertion values changed.
- Other results: see the PR body (tests run in this cloud session vs assumed).

### Claimed, not confirmed
- Mac gate (`ci/local/pr-gate.sh`) on the pushed head: pending.
- Live site check after merge: pending.
