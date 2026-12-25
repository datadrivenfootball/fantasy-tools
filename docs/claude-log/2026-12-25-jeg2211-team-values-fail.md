# JEG-2211: Team page values-fail message

**Branch:** `claude/jeg-2211-team-load-error`
**Date:** 2026-12-25

## What changed

When `DDF.league.ready` rejects (the value engine did not load) and the reader
has a saved league in localStorage, the Team page now shows "The values did not
load. Reload the page to try again." instead of "Add your league first."

If there is no saved league, the existing "Add your league first" section is
unchanged.

The same fix was applied to explore.html and partners.html, which had the same
root cause: `render(null)` on error regardless of whether a league was saved.

## Files changed

**Source (committed):**
- `app/next/team.html` — added `renderValuesFailed()`, `#values-fail-note`
  paragraph, updated `DDF.league.ready` error handler
- `app/next/explore.html` — error handler now checks saved league before
  calling `render(null)`
- `app/next/partners.html` — same as explore.html
- `app/public-preview/team.html`, `explore.html`, `partners.html` — same fixes
  for the source-neutral build

**Tests:**
- `tests/test_jeg2211_team_values_fail_render.py` — two Playwright render tests;
  require a 2-step wait (league-pending added THEN removed) because the
  module script runs after deferred scripts, creating a race with
  `wait_until="commit"` + single-condition wait
- `tests/registry/jeg2211_team_values_fail_render.txt` — shard registration

## Pages checked but not changed

- `waivers-page.js` — already shows "The values did not load." ✓
- `build-trade.js` — already shows "The value engine did not load." ✓
- `find-page.js` — already shows "The values did not load." ✓
- `settings.html` — already shows "Your league settings did not load." ✓
- `teams.html` / `teams-entry.js` — reads localStorage directly, not via
  DDF.league.ready pattern; no change needed ✓

## Key finding: test wait race

`dist/team.html` loads the team assessment module as `type="module"`, which runs
after all classic `defer` scripts. With `wait_until="commit"`, the test checks
`!league-pending` before the module script has run (before `league-pending` is
even added). The fix is a 2-step wait: first poll for `league-pending` to
appear, then poll for it to disappear.

## Pre-existing failure

`test_team_partners_estimates::test_eleven_partners_leave_estimates_out` fails
on main (no diff to that file). Not related to this PR.
