## 2026-12-26 - JEG-2239 position money share in league tendencies

Contract: add a compact `#tend-share` table in Setup section 6 that shows how the room's past auction money split across QB/RB/WR/TE vs the market's split over the same ranks.

### Verified (check named)
- `positionShare()` returns fractions that sum to 1.0 for both room and market, confirmed by `PositionMoneyShare::test_hand_computed_no_keepers` with hand-computed Python totals from `prior()` output.
- Keeper + different-budget case: each draft's per shares also sum to 1.0, confirmed by `PositionMoneyShare::test_hand_computed_with_keepers_different_budget`.
- Zero total returns null (not 0 or NaN): `PositionMoneyShare::test_zero_total_returns_null`.
- Two-draft per-draft shares: `PositionMoneyShare::test_two_draft_per_draft_shares`.
- Heat, hookFor, prior factors and board numbers unchanged: `PositionMoneyShare::test_heat_and_board_numbers_unchanged_with_history` and existing `test_board_numbers_do_not_use_heat`.
- `#tend-share` renders with four rows and percentage strings: `TendenciesPage::test_tend_share_table_renders_with_history`.
- `#tend-share` absent with no history: `TendenciesPage::test_tend_share_absent_without_history`.
- 390px no sideways scroll with `#tend-share` present: `TendenciesPage::test_390px_no_horizontal_scroll_with_share_table`.
- New tests fail on `origin/main` code (7 failures with main's files, confirmed by temporary swap).
- All 55 tests in `test_draft_tendencies.py`, `test_draft_tendencies_render.py`, `test_draft_app_render.py` pass on this branch.

### Claimed, not confirmed
- Real keeper page with `#tend-share` renders correctly (no real keeper auction paste in the repo yet).
