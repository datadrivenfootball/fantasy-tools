## 2026-12-29 - JEG-2291: Auction board card redesign

Contract: Rebuild the top of the DDF draft tool's auction board to match the approved mockup. No changes to draft-engine.js, pricing math, or push/walk-away/buy-limit calculations.

### Verified (check named)
- `tests/test_draft_card.py` (Node.js): 7 boardVerdict cases + TEXTS key/shape check — `pytest tests/test_draft_card.py` passes (1 test, 8 assertions).
- `tests/test_draft_app_render.py` (Playwright headless): 18 tests pass including board cells, block card structure, phone scroll, keyboard shortcuts, and all pre-existing cases — `pytest tests/test_draft_app_render.py` 18 passed, 2 subtests passed.

### Claimed, not confirmed
- Verdict chip colors (Buy=green, Push=orange, Pass=gray) render correctly in light and dark mode.
- (i) popup positions correctly at viewport edges without clipping at 390px phone width.
- Inflation card collapses automatically at +0.0% and expands when the rate moves.
- Max bid by team card shows "You $X · best rival $X" summary line at top.

### Second pass, same day (card rebuilt to match mockup v21)
Verified:
- `tests/test_draft_new_card.py`: the 10 new page checks fail on the first build and pass now (rival lines against the
  model, no list open by itself, sale recorded from the card, Save on the first screen, nothing past the edge at 390 and 320,
  plain card, no untested price, header follows the nomination).
- Pictures at 1300, 1040, 390 and 320 wide against v21 on v21's own sample drafts; the prices match the mockup's.
- Snake: all five screens pixel-identical to origin/main at 1300 and 390 wide.

Replaces the claims above about verdict chips: the Buy / Push / Pass chip is not on the card.
