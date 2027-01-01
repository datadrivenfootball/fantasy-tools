## 2027-01-01 - JEG-2290: squeeze removed

Jeremy decided 2027-01-01 (option A): remove the squeeze and always stop at our limit.

The squeeze was a proposed bid above our limit to push up a rival. It was never live, and the
backtest found it fired 0 times in 3,397 team-by-player chances across two full drafts
(see `2026-12-29-jeg-2290-price-tests-result.md`).

### What changed (PR 2946)

- `draft-card.js`: the Drain (i) is now true whether or not a Push to price is shown. It used to
  say "stop at Push to" even when there was none.
- `draft-app.js`: a comment no longer lists the squeeze as a price waiting for a test.
- **Kept on purpose:** the squeeze scoring in `tools/draft_price_rules.mjs` and
  `tools/draft_price_tests.mjs`. Nothing on the page loads it, and the December 29 result can't be
  rerun without it.

### pushFloor / Push to stays

Push to is at or under our limit. It is not the squeeze and is unchanged.
