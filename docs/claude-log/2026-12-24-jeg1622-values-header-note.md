# JEG-1622: QB-pool note on the Values header (2026-12-24)

Branch `claude/jeg-1622-values-note`. PR #2694 Option A: shared helper.

## Decision
PR #2694 recommended Option A (shared helper). The rule lives in one new file
(`app/v2/qb-pool-note.js`) that sets `window.DDFQbPoolNote(qb, teams)`. Both pages
load it; neither duplicates the threshold (32) or the message.

## Change
- **New**: `app/v2/qb-pool-note.js` — `DDFQbPoolNote(qb, teams)` → note string or `""`.
- **`app/next/settings.html`**: loads `v2/qb-pool-note.js`; `qbPool()` calls `DDFQbPoolNote()`.
  Inline `NFL_TEAMS = 32` and the message string removed.
- **`app/v2/shell.html`**: adds `<p id="v2QbPoolNote" role="status" hidden>` after `v2RosterLine`.
- **`app/v2/v2.css`**: 2-line rule: `v2-ctx-qb-pool` takes full width at `order: 11` (below the
  "On the chart" basis line), hidden when `hidden` attribute is set.
- **`app/v2/v2.js`**: 2 lines in `renderHeader()` — calls `DDFQbPoolNote(r.QB, s.teams)` and
  sets the element's text and `hidden` attribute.
- **`pipelines/build_v2_page.py`**: `qb-pool-note.js` added to both the `v2_scripts` injection
  list (the page's `<script>` tags) and the file-copy loop (so `dist/v2/qb-pool-note.js` exists).
- **`tests/test_jeg1622_qb_pool_warning.py`**: extended with `QbPoolValuesHeaderTest`: 5
  QB/teams combinations at 1280 and 375 px on the values page; note text, count, no overflow.

## Verified
- `tests/test_jeg1622_qb_pool_warning.py` (all 3 classes, 10 passes, 8 subtests): run on the
  built dist with Playwright. All pass.
- Screenshots at 1280 and 375 px with 3 QB at 12 teams: note visible, no overflow.
  Paths: `/private/tmp/claude-501/s/719506109139/scratchpad/jeg1622-values-header-1280px.png`
         `/private/tmp/claude-501/s/719506109139/scratchpad/jeg1622-values-header-375px.png`
- Settings existing tests unchanged.

## Not run
- Full gate (`pr-gate.sh`) — needs the Mac runner.
- `make test-core` — same.
