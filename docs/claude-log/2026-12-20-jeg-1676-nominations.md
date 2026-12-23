## 2026-12-20 - JEG-1676 nomination suggestions (Phase 2 flag `?beta=nominations`)

Contract: build the top-three nomination suggestions per Jeremy's N1-N4 (2026-12-14, JEG-1668) on the opponent
model of PR 2650, show them on the board only with `?beta=nominations` (flag module, PR 2658), and keep the board
byte-identical with the flag off. Stacked on 2650 and 2658.

### Verified (check named)
- `tests/test_draft_nominations.py` (29 tests, node): each play and each N2/N3 rule on hand-built rooms whose
  inflation factors are exactly 1 (asserted), the top-three assembly, labels and one-line reasons, and a whole mock
  auction in the USO XVIII room: drain and discovery lead under a third spent, then tier cliff and drain, uncontested
  buys from about 77% spent, endgame last.
- Mutation check by hand: changing the N3 margin (3 to 2), the payer count (2 to 1), the N2 drain suppression, the
  third, the tier-cliff guard and pick, the endgame ceiling, the Uncontested requirement or the early order each
  fails at least one test.
- `tests/test_draft_nominations_render.py` (5 tests, Chromium): flag off (no `beta`, `opponents`, unknown) equals the
  page with both new scripts blocked, board and saved link, on load and after a sale; flag-on board minus the card
  equals the flag-off board (a planted flag-off change in `draft-app.js` fails it); three labeled suggestions; click
  selects; the link keeps the flag; 40 sales under 200 ms; no horizontal scroll at 375 px.
- One-off, Chromium: `#app` with this branch's `draft-app.js` and `index.html` (flag off, and `?beta=opponents`) equals
  the same page served with HEAD's `draft-app.js` and `index.html`, on load and after a keyboard sale (timer text
  normalized).
- Focused draft suites with `.venv/bin/python -m unittest`: nominations, nominations render, opponent model, strategy,
  flags, publish, tendencies, tendencies render, app render, engine, core: 204 tests OK. Registry validators
  (`test_registry_runner`, `test_validate_shards`): OK.
- Speed: one suggestion under 20 ms in the mock auction; board + heat + suggestions per sale under 200 ms (test).

### Claimed, not confirmed
- The full local gate was not run (serial gate queue, JEG-2005). `pipelines/build_draft_page.py` changed (two new page
  files), so this PR needs the full gate, not the draft fast lane.
- The mock auction's bidding (English auction on the opponent model's estimates) is a test harness, not the seeded
  simulator (`tools/draft_sim.mjs` still uses `nominationPlays`).
