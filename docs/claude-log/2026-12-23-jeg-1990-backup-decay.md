## 2026-12-23 - JEG-1990: extra backups lose bench value by expected starts

Contract: our k-th backup's bench factor = 0.5 x his weekly start chance
relative to the first (Jeremy, 2026-12-18: "A"). Our team only.

### Changes
- `draft-engine.js`: `WEEKLY_OUT_CHANCE`, `backupStartShare`, `ourNeedFactor`; used by `boardRow` and `rosterValue`.
- `draft-core.js`: `engineState` passes each team's `bench` counts (lead's OK for this entry only).
- `draft-snake.js`: the suggestion score uses `ourNeedFactor` when given `input.slots`.
- `tests/test_draft_backup_decay.py` (10 tests) and its registry entry. No existing assertion changed.

### Verified (check named)
- `test_second_backup_qb_is_worth_less_than_the_first` (real picks through `DraftCore.board`) fails on origin/main dd7a343a8 and passes here.
- Factors match the research table and an independent Python binomial.
- Without bench counts, the new engine equals main byte for byte: main's simulator, 4 policies, real and truth worlds, 10 drafts, real inputs.
- Before/after simulation on real inputs, main's and JEG-1979's simulators: engine.md, "Extra-backup decay in the auction".

### Claimed, not confirmed
- The out chances are assumptions. DST 5% is backed out of the research table; its text omits it.
- The share of the auction loss due to unspent money against undervalued starters was not separated.
- Snake drafts were not re-simulated; the research's snake gains are on the synthetic bundle.
- Full gate not run.
