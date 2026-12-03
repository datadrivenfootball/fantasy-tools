## 2026-12-02 - Finder teams render test pins served weeks (part of JEG-1842)

Contract: find why `tests.test_v2_finder_teams_render` went red on main (1 usable chart where the test needs 2, and
no partial FantasyPros Total) and make the test run from a pinned premise instead of the day's data.

Root cause: the test's dist pinned holds (CBS held) but not served weeks. Razzball's Week 13 snapshot
(bfe6c9bde, 2026-12-02 17:55 CT) put 4 of the 6 DDF Value sources on Week 13 (CBS held, so not counted), so the
engine's default week view moved from Week 12 (3 of 6, exactly half) to Week 13. With no carry-forward, USA Today
and FantasyPros (still Week 12) drop out of the Week 13 view, leaving only FantasyCalc. The product behaves as
specified (Jeremy, 2026-12-02: DDF never averages stale sources); the test's premise followed live data. The
`Fidelity hold (cbsros)` log line is not the cause (cbsros is a projection, amber, and on Week 13 either way).

Fix: `_built_dist(pin_weeks=True)` in tests/test_v2_finder_render.py (opt-in, default unchanged for the other
finder/waivers tests that share it) runs `tests/_served_weeks.pin_served_weeks_in_dist` after the holds pin, the
same pattern tests/test_v2_contract_render.py uses. The teams render test opts in. No assertion changed.

### Verified (check named)
- Failing before on 3e78a1663: `python -m unittest tests.test_v2_finder_teams_render` FAILED (failures=2), the
  two messages in JEG-1842.
- Page state in the test harness before the fix (scratch diagnostic calling `getWeekState()` and `getSourceInfo()`):
  week 13, servedWeeks usatoday 12 / fantasypros 12 / the rest 13, Week 13 view sources cbsros, espn, fantasycalc,
  razzball; only fantasycalc available among the four charts.
- Runner logs: v2-render-test passed at a9eb6f0c3 (23:16Z) and failed at d23248363 (01:16Z); the commits between
  are data only, and data/history/index.json moved razzball's served week from 12 to 13.
- After the fix: the same module passed twice in a row (7 tests, OK), the mutation guards still catching.

### Claimed, not confirmed
- Other `_built_dist` callers (finder viable/eval/triview/guardrails, waivers, share links) may hit the same
  transition dependence on another day; not changed here to keep scope narrow.
