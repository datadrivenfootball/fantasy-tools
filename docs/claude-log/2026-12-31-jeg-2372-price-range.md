# JEG-2372: price-range rules rerun on the new starting prices

Date: 2026-12-31. Research only: nothing on the board changed. A backtest on auctions already seen.

- Result: [the write-up](../draft-tool/learnings/2026-12-31-jeg-2372-price-range-result.md). Plan committed first (c17fbcf5d).
- **Keep 50/50.** The lower of the two prices is now $0.46 worse, not better.
- **Floor and "Open at" as drawn:** Improve. One improved version of each passes: a low end (0.85 of Should sell) and a more careful "Open at".
- **Rivals left:** still too few players. Counting every team with money and a slot is right by the auction's own rules and needs no more drafts.
- `tools/draft_range_rules.mjs`: `LiveRoom` replays an auction at the board's current prices (published lists, opening dollars, held).
  Use it, not `Room`, for any new price test. It matches the page's own board on 5,430 rows.
- `tools/draft_range_test.mjs`: the scores. `draft_price_tests.mjs` only gained a choice of interval for two scorers and two exports.

Next: Jeremy picks whether the low end, "Open at" and "No rival left" go on the card.
