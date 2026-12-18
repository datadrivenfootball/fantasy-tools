## 2026-12-17 - JEG-1990 backup bench value research

Contract: investigate why extra backups keep the full 0.5 bench factor in the
draft tool's snake picks and auction `rosterValue`. Backtest options A
(expected-starts decay), B (per-position cap) and C (leave as is) on synthetic
data. Write up the options for Jeremy. No engine code changed.

### Verified (check named)
- `DraftEngine.needFactor` returns 0.5 for a QB whether no QB backups or four
  are held. Checked with a node call on PR 2660's branch (`13c1e94`).
- On the synthetic bundle (`tests/draft_app_fixture.py`), today's rule keeps
  6.55 QBs per draft for our team (132 mock drafts, rivals with noise). With
  no rival noise it keeps 6.61. Checked with the scratch harness running
  `draft-snake.js` from PR 2660.
- Option A: 3.06 QBs, season lineup +6.07% ± 0.23. Option B: 2.00 QBs,
  +6.95% ± 0.23. Paired, B is 0.89% ± 0.08 ahead of A. Same harness.

### Claimed, not confirmed
- The weekly out chances (QB 6%, RB 14%, WR 10%, TE 10%, K 2%) are
  assumptions, not fitted. The sensitivity table only brackets them.
- The auction `rosterValue` over-values extra backups the same way. This
  follows from the code (same `needFactor`). The auction simulator was not
  run, because its third-party inputs are not in the repo.
- Sizes on real data will be smaller than on the synthetic bundle, which
  overvalues QBs.
- The scratch harness was not committed.

### Decision recorded (2026-12-18)
- Jeremy, 2026-12-18: "A" (expected-starts decay). It is recorded in the
  research doc and on JEG-1990. No engine code was changed in this session.
