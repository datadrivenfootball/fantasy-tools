# JEG-1622: QB-pool note on the Values header (2026-12-24)

Branch `claude/jeg-1622-values-note`. PR #2773. Option A: shared helper.

## Decision
PR #2694 recommended Option A (shared helper). The rule lives in one file
(`app/v2/qb-pool-note.js`) that sets `window.DDFQbPoolNote(qb, teams)`. Both pages
load it; neither duplicates the threshold (32) or the message.

## Change
- **New**: `app/v2/qb-pool-note.js` — `DDFQbPoolNote(qb, teams)` → note string or `""`.
- **`app/next/settings.html`**: loads `v2/qb-pool-note.js` with `defer` before `ddf-engine.js`.
  Deferred scripts execute in document order before DOMContentLoaded, so `DDFQbPoolNote` is defined
  before `DDF.league.ready.then(fill)` fires form events that trigger `qbPool()`. Both sync and defer
  pass the preload test; defer is the right choice because the inline script has nothing to call early.
- **`app/v2/shell.html`**: adds a `<div class="v2-qb-pool-bar" id="v2QbPoolBar" hidden>` OUTSIDE
  `v2-context-inner`, between `v2-context` and `v2-weeknote`. The note `<p id="v2QbPoolNote">` lives
  inside this bar. Placing it outside the flex row means it cannot affect header element layout at
  any width and is visible even when the bar collapses to the mobile summary on 375 px.
- **`app/v2/v2.css`**: 3-line rule, same style as `v2-weeknote`: surface background, border-bottom,
  12.5 px muted text. `[hidden]` → `display:none`.
- **`app/v2/v2.js`**: 2 lines in `renderHeader()` toggle `v2QbPoolBar.hidden` and set
  `v2QbPoolNote.textContent`. No value logic changed.
- **`pipelines/build_v2_page.py`**: `qb-pool-note.js` in both the `v2_scripts` injection list
  and the file-copy loop.
- **`tests/test_jeg1622_qb_pool_warning.py`**: extended with:
  - `QbPoolSettingsPreloadTest`: writes 3 QB/12 teams to `localStorage['ddf.v2.league-settings']`,
    reloads fresh, touches nothing, and verifies the note shows via `DDF.league.ready.then(fill)`.
    Both sync and defer load pass (deferred scripts execute in document order before `DDF.league.ready`
    resolves); the test proves the real case, not the load-order claim.
  - `QbPoolValuesHeaderTest`: 1280/768/375 px; note visible (non-zero box, inside viewport,
    `elementFromPoint` returns the note, bar below `ctxBottom`); header element boxes unchanged
    when note appears; no sideways scroll; updates without reload. 11 passes total.

## What failed on 29d28d0cc (old head)
- Old `v2QbPoolNote` was inside `v2-context-inner` (flex row). At 1280 px (`flex-wrap: nowrap`)
  the note text occupied the same row as buttons, squeezing the roster line and covering "Week 16".
- At 375 px the bar collapses to a summary line and the note element was hidden with it.
- `v2QbPoolBar` did not exist → `CHECK_NOTE_VISIBLE` returned `{error: 'missing elements'}`.
- Settings timing: the previous test claimed `qb-pool-note.js` must be synchronous, which was wrong.
  Both sync and defer work because `qbPool()` fires when `DDF.league.ready.then(fill)` triggers form
  events, by which point all deferred scripts have already run in document order.

## Verified
- `tests/test_jeg1622_qb_pool_warning.py` (all 4 classes, 11 passes, 8 subtests): Playwright.
- Screenshots at 1280, 768, 375 px with 3 QB at 12 teams: note in its own bar below the header.
  Paths: `/private/tmp/claude-501/s/719506109139/scratchpad/jeg1622-fixed-{1280,768,375}px.png`

## Not run
- Full gate (`pr-gate.sh`) — needs Mac runner.
- `make test-core` — same.
