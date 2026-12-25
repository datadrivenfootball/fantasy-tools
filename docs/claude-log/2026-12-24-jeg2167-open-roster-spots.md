## 2026-12-24 - JEG-2167, JEG-2141: open roster spots with IR and taxi players

Contract: a full roster never reads "Nobody (open roster spot)" because someone's IR player was counted, and a Sleeper team
with a real open spot shows it. No value math. Rules: `docs/engineering-notes.md`, "Open roster spots".

- `find-engine.js openSpots`: a stricter cap when `current().sizeKnown` is false. `ddf-league.js`: `sizeKnown`; IR and taxi
  hold no spot, in the saved copy too. `sleeper-import.js`: `reserve` and `taxi` become the player's slot, never part of the
  line, so names match as before. `teams-entry.js`: a moved player leaves the slot behind.
- The `mixed` case of `test_waiver_open_spots` (15 x5, 16 x4, 14 x3) still shows its open spot when the size was given.
  From a default size it now names a drop: the same counts fit a 15-spot league with IR players.

After the review of `21eec083f` (2026-12-25):
- `setup-entry.js` keeps the import's or paste's spot counts in the saved copy (`rosterRead`); a 16-spot import showed its
  open spot during the visit and hid it from the saved copy. The same field stops a partly read lineup from counting as a
  given size once saved. Leagues saved before this load as before.
- `sleeper-import.js` ignores a `reserve` or `taxi` that is not a list; it failed the whole import.
- Kept: the standard 16 confirmed with "Looks right", and a link's own settings, still get the strict rule. The notes now
  say so, with the real open spots it hides.

### Verified (check named)
- `test_saved_copy_keeps_who_gave_the_size` (writes the copy with setup.html's own `bridge`, then loads the page again)
  fails with the reviewed `ddf-league.js` or `setup-entry.js`; the new `test_sleeper_import.js` case fails with the
  reviewed `sleeper-import.js`.
- Pickup cards naming a drop, find.html and waivers.html, before -> after (browser, old and new page files on one build):
  15 spots with three rival IR players 0 of 29 -> 29 of 29; 14 spots with my own IR player 0 of 30 -> 30 of 30; import with
  14 active + IR + taxi 23 of 23 -> 0 of 23 (one spot is open); import with 15 active + IR + taxi 23 of 23 both times.
- Same run: the text of team, partners, build, compare, explore, teams and settings is identical before and after for five
  leagues. `test_import_ir_and_taxi_hold_no_spot` pins values, starters, totals, tiers and ranks with and without the marks.
- New tests fail on the old code: `tests.test_waiver_open_spots`, `tests.test_ddf_opportunity` (the `open` argument),
  `node tests/test_sleeper_import.js`, `tests.test_edit_teams` (the moved player; that module was in no gate list, so
  `tests/registry/jeg2141_moved_ir_slot.txt` runs the new test).

### Claimed, not confirmed
- The simulated rates in the notes are the reviewer's; they were not run again here.
- No live Sleeper league and no real Yahoo page was read: fixtures and stubbed answers only.
