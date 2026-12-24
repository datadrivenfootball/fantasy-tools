## 2026-12-24 - Keepers hold their rank slot in league history (JEG-2147)

Contract: a keeper in a past auction takes the slot this season's market ranks him at, and past prices are scaled by the
money left after keepers. Rule and limits: `docs/draft-tool/engine.md`, "League tendencies".

### Verified (check named)
- `tests/test_draft_tendencies.py` `KeepersHoldTheirRankSlot`: all 6 fail on the old module and pass on the new one.
- Old and new modules compared on the USO XVIII paste (no keepers): `readPast`, `normalizeDrafts`, `prior` ($200 and
  $250 budgets) and `heat` (0 and 10 sales) are JSON-identical. One-off check, not a committed test.
- The tendencies, auction paste, opponent model, nominations, core, flags and page render suites pass locally.

### Claimed, not confirmed
- How Yahoo, ESPN and Sleeper mark keepers, and whether Yahoo's starting budgets are net of them: no real keeper page
  has been read.
