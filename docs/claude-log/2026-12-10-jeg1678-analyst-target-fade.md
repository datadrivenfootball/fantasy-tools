## 2026-12-10 - JEG-1678 analyst target/fade (cf6b81cf4)

Contract: Implement analyst rankings paste → target/fade indicators on the draft board. Free-text numbered list from any analyst's page → parse rank order → compare to our model rank → surface ▲T (target) or ▼F (fade) on the board. Add manual target/fade overrides.

### Verified (check named)

- 18 new tests pass: `python3 -m unittest tests.test_draft_analyst_paste` — Ran 18 tests OK.
- 235 combined draft tests pass: `python3 -m unittest tests.test_draft_core tests.test_draft_engine tests.test_draft_league tests.test_draft_analyst_paste` — OK.
- State round-trip verified via `node -e`: analystRanksPaste, manualTargets, manualFades all normalize and preserve correctly.
- Registry entry `tests/registry/draft_analyst_paste.txt` confirmed by `python3 tests/registry/run.py --shard 3` — passes in shard 3.

### Decisions logged

- **Rank threshold = 20 positions** (JEG-1678, 2026-12-10): chosen as "much stronger or much weaker". A player ranked 20+ spots higher by us than the analyst is a target; 20+ spots lower is a fade. This can be tuned after real use.

### Claimed, not confirmed

- UI rendering in browser not tested (remote environment; no browser available here).
- Review pending.
