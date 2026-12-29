# Team page trade note (JEG-2195)

Jeremy decided (2026-12-29): keep counting only Natural fits in "Your best move right now", and add a note when fewer than two trade charts are current.

## Change

`app/next/team.html`: added `<p id="opp-trade-note" class="notice" hidden>` to the opportunity card body. In `renderOpportunity`, the note is hidden on each render start and shown at the end of the success path when `DDF.engine.meta().ddfBasis === 'projections'` (the existing site signal for fewer than two trade charts).

The note text: "Trades aren't counted right now, because fewer than two trade charts are current."

States: loading = hidden, error = hidden, no league = section hidden, no move found = shown if basis is projections, move found = same.

Public build: the line is private-only. The public build check refuses the words "trade charts" and "charts", and it stopped the first version (preview-build, 2026-12-29).

## Tests

Added `TeamTradeNoteRenderTest` in `tests/test_team_opportunity_render.py`:
- Note hidden when charts basis (unpatched, pinned data has charts)
- Note visible with correct text when ddfBasis patched to 'projections'
- No horizontal overflow at 390px with note showing
- Must fail on old code (element missing → test fails)
