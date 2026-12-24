## 2026-12-23 - Public Find and Build a Trade fixes (JEG-1968)

Contract: fix what the public build got wrong on Find and Build a Trade, with the private pages unchanged.
PRs #2661 (merged as f2a6992de) and #2746 (merged as b795d5442).

### Verified (check named)
- #2661, `tests/test_public_build.py` with `BuildTest` on a fresh `make sync`: 30 run, 1 skipped (an opt-in check).
- #2661, the page crawl from #2662: fails on the old public build, where Find crashed on load, and passes on the new one.
- #2746, `tests/test_public_build_why.py`: 8 trades with all 4 valuation pairs. Passes, and fails with the old script
  (`JEG1968_OLD_WHY=1`). Its dependence on the day's data was fixed later in #2753.
- #2746, private output identical to main (the `PUBLIC_PRIVATE_BASE` check).
- Both: `preview` and `v2-render` green, independent review approved. Live deploys f2a6992de and afc08f6c0 (which
  contains #2746) succeeded.

### Claimed, not confirmed
- Public Find with a league loaded was not tested.
