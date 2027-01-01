## 2027-01-01 - JEG-2290: squeeze removed

Jeremy decided 2027-01-01 (option A): remove the squeeze and always stop at our limit.

The squeeze was a proposed bid above our limit to push up a rival. It was never live, and the
backtest found it fired 0 times in 3,397 team-by-player chances across two full drafts
(see `2026-12-29-jeg-2290-price-tests-result.md`).

### What changed (PR 2941)

- `draft_price_rules.mjs`: removed `card.squeeze` property and the `squeeze()` method.
- `draft_price_tests.mjs`: removed `squeezeCase`, `scoreE`, and the squeeze funnel from
  `afterwards()`. Score command no longer outputs an E key.
- `draft-app.js`: removed "squeeze and" from a comment.
- `draft-card.js`: fixed the Drain (i) explainer so it is accurate whether or not a Push to
  price is shown. Old text said "stop at Push to" unconditionally; new text covers both cases.
- `draft_range_rules.mjs` already had `squeeze() { return null; }` from earlier in this ticket.

### pushFloor / Push to stays

Push to is at or under our limit. It is not the squeeze and is unchanged.
