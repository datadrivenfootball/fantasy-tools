## 2026-12-24 - Learn page size limit no longer counts the hourly status file (JEG-2138)

Contract: `tests/test_learn_load_budget.py` failed PRs that changed nothing on the page, because its 450,000-byte total
included `modules/comparison-chain-status.json`, which every chain run rewrites. PR #2755, merged as 9c6374a33. Test only.

### Verified (check named)
- `LearnLoadTest.test_writing_first_then_engine_in_background` on a built copy of the 2026-12-23 site: with the
  17,919-byte status file from 059f89ac8 the new test passes and the old one fails (453,164 bytes). With `site.js` 30 KB
  heavier it fails. With a 46 KB status file it fails on that file's own 40,000-byte limit.
- `preview.yml` checks out the PR's head, not a merge with main (lines 53, 113, 266, 317). A branch that carries a long
  status file fails until it merges main; toggling draft and ready does not help.
- Independent review (Opus agent), approved at 3885a4502: over 2,161 committed versions the file was at most 34,422
  bytes, except one failed run on 2026-10-16 (609,557 bytes).
- Live deploy: pages.yml target 9c6374a33 succeeded, and the live page carried that stamp.

### Claimed, not confirmed
- The page has little room left: 435,185 of 450,000 bytes on that built copy, not on a fresh `make sync`.
