# JEG-1946: render modules in no run list

Branch `claude/jeg-1946-render-sweep`, base origin/main cc3ff7f.

## What was wrong
`tests.test_render_sweep_coverage` failed 4 tests on main. The ticket listed 5 modules; main now has 8:
- Not wired anywhere: `test_phone_320_render`, `test_values_chart_fullscreen_render`, `test_values_compact_table_render`, `test_values_range_box_render`.
- Wired through `tests/registry/*.txt` (shards 1 and 5), which the guard did not read: `test_draft_app_render`, `test_draft_tendencies_render`, `test_header_week_render`, `test_render_server_backlog`.

## Change
- Makefile: the 4 unwired modules go into `test-render-extra` and `test-render-sweep-4` (the shortest sweep shard, 20 modules against 22 to 26).
- Guard: `tests/test_render_sweep_coverage.py` now also counts `tests/registry/*.txt` as run lists. The assertion was wrong, not the code: the registry is the required home for new deploy-gate tests (`tests/registry/README.md`), and adding the 4 registry modules to the Makefile would double-count them. No assertion was weakened; the four tests still catch an unwired, a new and a stale-exempt module.
- No module is in `KNOWN_RED`.

## Verified (check named)
- Before: `python3.12 -m unittest tests.test_render_sweep_coverage`: failures=4 (8 unwired modules).
- After: `python3.12 -m unittest tests.test_render_sweep_coverage tests.test_render_sweep_shards tests.test_validate_shards`: OK, so no module is twice or missing across the sweep shards.

## Claimed, not confirmed
- The 4 newly wired modules were not run; they need the built `dist/` and a Mac run. If one is red, move it to `KNOWN_RED` with a ticket.
- Shard timings were judged by module count, not seconds.
