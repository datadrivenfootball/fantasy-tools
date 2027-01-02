# Draft card: the true reason to stop bidding (JEG-2415)

- `boardRow` returns `limitReason` ("rivals", "money" or "value"), read from the same caps that set Bid to.
- The card's last step says "That already wins him.", "That's the most you can bid." or "He isn't worth more to you." to match. "Let a rival have him." is unchanged.
- No number changes: the pinned board hash still matches once the new field is left out.

**Verified:** the draft suites, including the card at 1280 px, 375 px and 375 px in Verdana.

**Claimed, not confirmed:** nothing beyond the PR's own gate and live check.
