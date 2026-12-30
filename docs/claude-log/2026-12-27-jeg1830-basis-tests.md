## 2026-12-27 - JEG-1830: one basis per projection source, written down and tested

Contract: say what "points per game" means for ESPN, CBS rest of season and Razzball as the code is now, correct every
place that says otherwise, pin each with a test, and bring in the research from PR #2690. No value change.

### Verified (check named)
- `tests/test_jeg1830_source_basis.py`: 4 tests, one bake on fixed inputs dated 2026-10-14. In a scratch copy each
  test failed when its source was switched to per game played, per calendar week or another source's games, and the
  hold test failed on four other readings of the 60% rule. The tests also pass with the clock set to 2031.
- No code changed: the five `pipelines/` files compile to the same syntax tree as main once docstrings are left out.
- Learn, Full value logic and the source audit page say nothing false about the basis (searched for games left,
  per game, missed games). They are unchanged.
- The missed-game rate is not applied twice to a known absence. The absence still counts twice, through the
  waiver line and the chance to start: Drake London, computed with `value_reference.py` on the 2026-12-27 saves (`docs/research/per-game-basis-by-source.md`, "Since then").

### Claimed, not confirmed
- Whether Razzball's cut for its few players already contains the general missed-game rate. Razzball does not say.
- That the effect clears for the five players once a CBS save drops Week 16 is an expectation.
- The London size is a what-if on one build: the other players' waiver and starter lines were left where they are.
