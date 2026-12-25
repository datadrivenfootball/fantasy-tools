# JEG-2194: League settings starts locked, says why at once, and survives a suspended tab

Branch `claude/jeg-2194-settings-lock-gaps`, 2026-12-24. Follow-up to #2798 (JEG-2171), from its independent review. Both builds.

## What changed
- `settings.html`: the form is `inert` in the markup, so it is never open while `site.js` loads. A short script right after the
  form builds the sticky bar and shows "Loading your league settings" after 400 ms. Before, the bar waited for every deferred
  script, so a stalled one left a dimmed form with no reason.
- `actionbar.js`: `DDF.actionBar.build()`, once only, for a page that cannot wait for `DOMContentLoaded`.
- `ddf-engine.js`: the 60-second limit counts time the page was awake. A tab asleep for two minutes used to fail on waking.
- `ddf-league.js`: a saved league with an empty team entry loads instead of leaving the form locked for good.
- `site.js`: `confirmSettings` does nothing while the form is locked. Only a script could reach it.

## Not changed
Data that arrives after a real minute awake still needs the reload the page asks for.

## Checks
- `tests/test_jeg2171_settings_wait_render.py`: 11 tests. The four new ones fail on main's pages (`65f23e04d`), each on the
  fault it names. The blocked-storage test now also sets a reader's own value, which no test covered.
- 60 existing test files that touch these pages: 55 pass. Four fail on main's pages too (listed in the JEG-2171 log). `test_entry_pages`
  failed once while another suite ran, then passed alone and 24 times in a row under load; cause not found.
- Public build: 141 tests pass; privacy scan 0 findings.
