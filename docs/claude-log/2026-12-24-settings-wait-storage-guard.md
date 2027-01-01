# JEG-2171: League settings waits for your league; pages work with browser storage blocked

Branch `claude/jeg-2171-settings-wait`, 2026-12-24. The public build got both fixes in #2782 (JEG-2161); this gives them to
the private site by using the same lines in both builds instead of public-only ones.

## What changed
- `app/next/settings.html`: until `DDF.league.ready`, the form is `inert` and Continue is unavailable. After 400 ms the form
  dims and the bar says "Loading your league settings". If the league script does not run, or the engine gives up (60 s),
  it says "Your league settings did not load. Reload the page to try again." and saves nothing. With storage blocked it
  says changes will not carry over.
- `app/next/ddf-engine.js`: `readJSON` and `writeJSON` take the store by name, so the read of `window.localStorage` is
  inside the `try`. With storage blocked that read itself throws.
- `app/next/ddf-league.js`, `app/next/site.js`: the #2782 guard, now in both builds. Start fresh had the same fault: with
  localStorage blocked it stopped half way.

## Reproduced on main (`f6d37dc0f`)
- Slow file (each of `comparison-sources-data.json`, `lineup-parameters.json`, `history/index.json`): the form shows the
  standard league, takes changes, and Continue goes on without saving.
- All storage blocked: script error on Values. localStorage blocked with one team entered: Values, setup, teams. The other
  nine pages showed no script error.

## Checks
- `tests/test_jeg2171_settings_wait_render.py`: holds the real files at the network. On main's pages all fail except the edit
  made right after loading, which already worked there and is kept against a late fill.
- 59 existing test files that touch these pages, on the 2026-12-24 data: 55 pass. `test_build_lineup_card_render`,
  `test_jeg1393_r7_wording`, `test_jeg1571_qb_flex` and `test_team_partners_estimates` fail the same way on main's pages.
- Public build: `test_public_site_render` and `test_public_privacy` pass (141 tests); privacy scan 0 findings.
- Time locked on an ordinary load, measured once each in Chromium with an empty cache: 0.4 s with no network limit (never
  dims), 3.5 s at 10 Mbps, 21 s at 1.6 Mbps.

## Learned
- Holding a file with a Playwright route works if the page is opened with `wait_until="commit"`: a preloaded file delays the
  `load` event. Keep the route and continue it later; do not wait inside the handler.
- A line needed by both builds should have no `<public>`/`<private>` markers. A public-only style is easy to miss: the first
  version locked the private form without dimming it.
