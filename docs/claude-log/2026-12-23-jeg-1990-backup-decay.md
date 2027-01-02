## 2026-12-23 - JEG-1990: extra backups lose bench value in snake drafts

Contract: our k-th backup's bench factor = 0.5 x his weekly start chance
relative to the first (Jeremy, 2026-12-18: "A"), in snake drafts only (Jeremy,
2026-12-23: "A"). Our team only.

### Changes
- `draft-snake.js`: `WEEKLY_OUT_CHANCE`, `backupStartShare`, `ourNeedFactor`; the suggestion score uses them when given league slots and our bench counts.
- `draft-engine.js` and `draft-core.js` equal main. The first commit (931abfa43) had the rule in the auction too; the second removed it.
- `tests/test_draft_backup_decay.py` (9 tests) and its registry entry. No test that exists on main changed.

### Verified (check named)
- `test_second_backup_qb_needs_less_than_the_first` (snake, real picks) fails on main and passes here.
- `test_bench_counts_do_not_move_the_auction`: board, roster value, buy limits, push floors, nominations and opponent flags are the same with bench counts present.
- Auction simulator with bench counts tracked: 20 paired drafts, 4 policies, both worlds, output byte-identical to main.
- Snake mock drafts on real inputs, 264 pairs: mixed; table in snake.md.

### Claimed, not confirmed
- The out chances are assumptions. DST 5% is backed out of the research table; its text omits it.
- That the snake result holds in another season.
- Full gate not run. The mock-draft harness is not committed.
