## 2026-12-24 - The public Why test sets its own Market Consensus (JEG-1968)

Contract: `tests/test_public_build_why.py` could fail on live data with "changing Their valuation never changed the
Why". In a projections week the public Market Consensus nearly equals DDF Value, so the result depended on the day's
numbers. The test now writes its own Market Consensus into the one-cell build it makes. PR #2753, merged as 83457d025.
Test only.

### Verified (check named)
- `PublicBuildWhyTest.test_why_follows_both_valuations` on 2026-12-23 data: passes, and fails with the script from
  before #2746 (`JEG1968_OLD_WHY=1`). With the two valuations made equal it gives the reported failure.
- Full public build of that data, cell ppr-12-sf0-q1w2f1-b7: 522 players have both values, at most 1.10 apart.
- Independent review (Opus agent), approved at 65d623576: passes on projections data and on a staged charts week. The
  merged head added only a merge of main (same patch-id).
- Live deploy: pages.yml target adbc0d145, which contains it, succeeded, and the live page carried that stamp.

### Claimed, not confirmed
- A real week with two or more current charts: only staged.
