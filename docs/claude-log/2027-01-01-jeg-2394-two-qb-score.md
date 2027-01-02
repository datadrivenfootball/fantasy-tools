## 2027-01-01 - two-QB prices scored on real auctions (JEG-2394)

Contract: score today's lists, the shared lineup method and the list swap on real 2026 two-QB and superflex auctions, by marks already committed. Research only.

### Verified (check named)
- Rules were pushed (`6d73e1f`, `56655b8`) before any price error was computed: git history.
- Shared method misses mark 3 (TE) and the strict reading of mark 5; the swap fails: `tools/draft_two_qb_score.mjs marks`. QB, RB, WR and TE errors recounted separately in Python.
- The scoring finds known answers in made-up rooms: `tests/test_draft_two_qb_score.py`.

### Claimed, not confirmed
- Who plays in more than one room is inferred from settings only.
- Projections and ranks for 2023 to 2025, which the next test needs, were not checked.
- Full gate not run.
