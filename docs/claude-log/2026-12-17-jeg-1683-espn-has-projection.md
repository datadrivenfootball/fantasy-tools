## 2026-12-17 - JEG-1683: ESPN warehouse rows say whether ESPN projected the week

Contract: in `source_weekly_projections`, tell an ESPN padding row (bye, out, no
role) from a real 0, keep every row, and document the read rule. Cloud session,
no Supabase writes, no migration.

### Verified (check named)
- Padding signal in the payload: one public read of
  `lm-api-reads.fantasy.espn.com/.../leaguedefaults/3` (`kona_player_info`, TE slot,
  projections) on 2026-12-17. 2,318 weekly projection blocks for weeks 1 to 18:
  856 had empty `stats` and `appliedTotal` 0, of which 509 were for ACTIVE players.
  The other 1,462 had a non-empty stat dict, a non-zero `appliedTotal`, and non-zero
  points under the stored formula. Only TE was read.
- `espn_weekly.weekly_rows` adds `has_projection = bool(raw stats)`.
  `projection_warehouse.espn_rows` stores it as `stats._has_projection` and does not
  change the input. `espn_has_projection(row)` is the read rule, with a
  `source_points` fallback for older rows. Checked by
  `tests.test_projection_warehouse.EspnPadding` (5 tests) with the fixture
  `tests/fixtures/espn/weekly_padding_jeg1683.json`.
- The fix and the test match: those 5 tests fail on `origin/main` cc3ff7f
  (4 errors, 1 failure, run in a temporary worktree that was then removed) and pass
  on this branch. `python3 -m unittest tests.test_projection_warehouse
  tests.test_espn_weekly_store`: 56 tests OK.
- ruff: no new findings. The RUF100 findings are on main too, with the same count
  per file.

### Claimed, not confirmed
- QB, RB and WR pad the same way as TE. Not read here; JEG-1654's counts fit this.
- The legacy fallback (`source_points` non-zero) is right for rows already stored.
  It is based on the 2026-12-17 payload, not on a query of the warehouse.
- The full gate (`ci/local/pr-gate.sh`) was not run. It runs on the Mac mini.
