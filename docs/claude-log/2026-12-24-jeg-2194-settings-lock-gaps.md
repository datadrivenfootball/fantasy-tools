# JEG-2194: League settings starts locked, says why at once, and survives a suspended tab

Branch `claude/jeg-2194-settings-lock-gaps`, 2026-12-24. Follow-up to #2798 (JEG-2171), from its independent review. Both builds.

## What changed
- `settings.html`: the form is `inert` in the markup, so it is never open while `site.js` loads. A short script right after the
  form builds the sticky bar and shows "Loading your league settings" after 400 ms. Before, the bar waited for every deferred
  script, so a stalled one left a dimmed form with no reason.
- `actionbar.js`: `DDF.actionBar.build()`, once only, for a page that cannot wait for `DOMContentLoaded`.
- `ddf-engine.js`: the 60-second limit counts time the page was awake. A tab asleep for two minutes used to fail on waking.
  A clock set back no longer stops the limit from firing.
- `ddf-league.js`, and `league()` in both engines: a saved league with an empty team entry loads. It used to leave the form locked
  for good and throw on Values.
- Browsers without `inert` (roughly Safari before 15.5): the lock is also set in script and removed as an attribute. The first
  review found that the markup alone let Continue through there while loading and left the form dimmed. Simulated, not run in one.
- `site.js`: `confirmSettings` does nothing while the form is locked. Only a script could reach it.

## Not changed
Data that arrives after a real minute awake still needs the reload the page asks for.

## Checks
- `tests/test_jeg2171_settings_wait_render.py`: 13 tests. Four new ones fail on main's pages (`65f23e04d`), each on the
  fault it names; the older-browser and clock tests fail with their fix undone. The blocked-storage test now also sets a reader's own value, which no test covered.
- 60 existing test files that touch these pages: 55 pass. Four fail on main's pages too (listed in the JEG-2171 log). `test_entry_pages`
  failed once while another suite ran, then passed alone and 24 times in a row under load; cause not found.
- Public build: 141 tests pass; privacy scan 0 findings.
