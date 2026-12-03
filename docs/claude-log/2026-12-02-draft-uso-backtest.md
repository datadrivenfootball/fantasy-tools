## 2026-12-02 - Draft tool: USO Season XVIII backtest (part of JEG-1667)

Contract: run the third backtest on Jeremy's pasted USO XVIII Yahoo draft
results with the existing paste parser and `tools/draft_backtest.mjs` at
USO's settings, and report error per player by position for ours, market and
platform, the bias, and the picks that didn't match. Commit the results doc
and the sales file on `claude/draft-uso-backtest`, cut from f47cb6739. No
engine, parser or value change.

### Changes
1. `docs/draft-tool/backtest.md`: the USO section now has the results, the
   breakdown by price band and by source, the parser gaps, and the inputs.
2. `tools/draft_leagues/uso-season-xviii-2026-sales.json`: 159 skill-player
   sales (name, price, keeper only).

### Verified (check named)
- `node tools/draft_auction_paste.mjs` read 180 picks: 159 skill, 21 K/DEF,
  $2,365. This needed two hand fixes: the nomination-order table was cut,
  and Tyreek Hill was added to the parser's player list.
- `node tools/draft_backtest.mjs ... --auction uso=...`: 158 players scored,
  1 unmatched (Tyreek Hill). All-player MAE: ours $4.65, market $3.27,
  platform $3.30. Bias: +0.21, +0.32, +0.31.
- The rebuilt FP and Vegas inputs reproduce the published source counts
  (25 / 88 / 286).

### Claimed, not confirmed
- USO's auction date isn't in the paste, so how far its look-ahead reaches
  is unknown.
- ESPN values were re-read on 2026-12-02, not at draft time.
