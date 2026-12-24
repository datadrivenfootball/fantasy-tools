## 2026-12-24 - The previous-week view keeps its saved holds (JEG-2105)

Contract: when a projection source has moved to the next week, the week before is priced on its saved copy. Use the
holds saved with that copy, so an unlisted player counts 0 and a held one is skipped (Jeremy, 2026-12-23). PR #2752.

### Verified (check named)
- `python -m unittest tests.test_jeg2105_picked_week_holds`: 20 tests pass, 10 on the committed players and the same 10
  on the saved case. With main's `value-model.js` and `pipeline.ts`, both sets fail.
- `python3 tools/research_post9_numbers.py`: output byte-identical to main's. An earlier version of this PR broke it
  (TypeError); the independent review found that.
- Independent review (Opus agent), approved at 9a35b63a0: `get-values`' handler answers byte-identical before and after
  for the current week in 8 settings; Week 16 with Razzball staged on 17 equals Week 16 as served, in the handler and
  the page; Python matches the handler within 1e-13 in 6 settings.

### Claimed, not confirmed
- The author's wider comparison: 24 settings through `get-values`' code, and the public data build on 4 cells.
- The live endpoint. `get-values` is not deployed with this change; that needs Jeremy's yes.
- Live behaviour once Razzball really serves Week 17 before the other sources. It was staged here.
