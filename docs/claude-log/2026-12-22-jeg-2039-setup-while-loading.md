# JEG-2039 — Draft tool: no error when a view is chosen before data loads

**Date:** 2026-12-22  
**Branch:** claude/JEG-2039-setup-while-loading

## Summary

Clicking Setup (or any view button) while "Loading draft data…" is shown threw
`TypeError: Cannot read properties of null (reading 'league')` in `setupHtml`,
because `render()` called the view function before `app.state` was populated.

**Fix:** One guard added at the top of `render()` in `app/draft/draft-app.js`:

```js
if (!app.state) return; // still loading; loading message stays in DOM (JEG-2039)
```

`setView()` already stores `app.view` before calling `render()`, so the
chosen view is remembered and shown once `rebuild()` + `render()` run after
data loads (the existing `init()` flow calls both).

## Verified (check named)

- **node tests/test_draft_setup_while_loading.js** — new regression test, 4
  assertions: no throw with null state, loading message unchanged, view
  remembered, all four views safe while loading. PASS.
- **node tests/test_draft_provenance_labels.js** — PASS (0).
- **node tests/test_draft_provenance.js** — PASS (0).
- **node tests/test_draft_values_flow.js** — PASS (0).
- **python -m unittest tests.test_draft_analyst_paste** — 18 tests, OK.
- **python -m unittest tests.test_draft_publish** — 8 tests, OK.

## Claimed, not confirmed

- Full browser render with Playwright (`test_draft_app_render.py`,
  `test_draft_nominations_render.py`) — not run; requires the gate queue.
- Live /draft/ page on ddf.galleryparkholdings.com — not checked; gate
  confirms via published build.
