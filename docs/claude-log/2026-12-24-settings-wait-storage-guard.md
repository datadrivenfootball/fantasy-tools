# JEG-2171: League settings waits for engine; pages work with storage blocked

**Branch:** `claude/jeg-2171-settings-wait`  
**Date:** 2026-12-24

## Problems fixed

### 1. Settings form showed defaults while engine loaded

Until `DDF.league.ready` resolves, `settings.html` displayed the standard 10-team defaults
rather than the reader's saved league. Clicking "Looks right, continue" navigated without saving.

**Fix:** Added `/*<private>*/` fence block to lock the form (`inert`, dimmed) on page load.
After 400 ms a loading message appears. When `DDF.league.ready` resolves, the form unlocks and
fills from the saved league. If the engine errors, the form says so in plain words and blocks
Continue. Cross-tab listener (`DDF.engine.on()`) re-fills if another tab changes the league.
Storage-full warning appears on submit if `storageWorks()` returns false.

### 2. Script errors when browser storage is blocked

`ddf-engine.js` called `localStorage` as a bare property in `readJSON(localStorage, key)`.
When the browser blocks storage, accessing `localStorage` throws a `SecurityError` before the
try/catch can catch it.

**Fix:** Changed `readJSON(store, key)` and `writeJSON(store, key, value)` to use `window[store]`
inside the try/catch. Added the same `localStorage` guard to `ddf-league.js` and `site.js` for
the private build (mirroring the existing public-build guard from PR #2782).

## Files changed

- `app/next/ddf-engine.js` — `readJSON`/`writeJSON` use `window[store]` inside try/catch; call sites updated
- `app/next/settings.html` — private-build form lock, loading message, NOT_KEPT warning, cross-tab listener, error handler, storage submit check
- `app/next/ddf-league.js` — private guard before `readJSON(localStorage, WS_KEY)` in `fromSaved()`
- `app/next/site.js` — private guard before `json(localStorage, 'ddf.v2.workspaces')` in `savedLeague()`

## Tests

- `tests/test_jeg2171_settings_wait_render.py` (6 tests) — form locking, loading message, fill after unlock, edit saved, two "also locks" cases
- `tests/test_jeg2171_storage_guard_render.py` (5 tests) — values/settings/setup/teams without errors; settings warns
- `tests/registry/jeg2171_settings_wait.txt` — gate registration (shard 5)
- `tests/registry/jeg2171_storage_guard.txt` — gate registration (shard 5)

## Test approach: JS-level engine hold

Network route interception blocked DOMContentLoaded in Playwright (preload links fire before
the route handler's threading.Event could safely hold them without deadlocking the event loop).
Instead, `_HOLD_ENGINE_INIT` overrides `window.TradeValueProductData` via `Object.defineProperty`
to wrap `initProductData()` in a held Promise. This freezes the engine mid-init without touching
network, keeping DOMContentLoaded clean.

## Checks run

- `tests.test_jeg2171_settings_wait_render` — 6 OK
- `tests.test_jeg2171_storage_guard_render` — 5 OK
- `tests.test_edit_league` — 9 OK
- `tests.test_jeg1689_paste_settings_render` — 4 OK
- `PUBLIC_BUILD_REQUIRED=1 tests.test_public_site_render` — 35 OK
- `python3 pipelines/public_privacy.py dist-public` — TOTAL 0
