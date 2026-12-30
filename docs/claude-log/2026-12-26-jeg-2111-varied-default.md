## 2026-12-26 - JEG-2111 varied rivals are the simulator's default

Contract: `simulate()` and the simulator's command line use the varied rivals unless told otherwise. No page file and no engine file changes.

### Verified (check named)
- `test_draft_strategy`: 41 tests pass, including the 1.2x bar on the rebuilt pool.
- The default run equals a run with `VARIED_RIVAL_BIDS` (`sameDefault`).

### Claimed, not confirmed
- The real-room tables in engine.md were not re-run. The varied rule itself did not change, and the USO price files are no longer on disk.
