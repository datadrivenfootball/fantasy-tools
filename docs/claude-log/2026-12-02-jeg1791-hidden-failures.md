## 2026-12-02 - JEG-1791 hidden test failures

Contract: triage every test that failed on main but stayed hidden because the
gate's `make test-core` stops at the first failure; fix stale tests without
touching value math; retire `check_twotier_parity`; make the gate list every
failure.

Why they were hidden: `make test-core` stops at its first red line (on main
today, `tests.test_superflex`, JEG-1781), and the named value-model suites were
not in test-core at all: `test_fractional_seats_pie` and
`test_league_levels_real` ran only in `test-unit-modules` (the nightly
full-suite workflow, off with Actions since JEG-1749), and
`test_basis_overrides`, `test_jeg1569_charts_only_split` and
`test_jeg1393_values_explainer_logic` ran in no target.

### Verified (check named)
- Gate: `ci/local/gate_steps.py` now emits `python3 tests/run_suite.py
  test-core` (checked with `gate_steps.py .`); `tests/registry/run.py` keeps
  going (`tests.test_registry_runner`, 26 OK); shard guard
  `tests.test_validate_shards` OK with the four new registry entries.
- `test_fractional_seats_pie`: 4 OK after the harness uses
  `src.budgets || result.budgets`, the same line as
  `curve-widget.js fixedPieDiagnostics` since #1366 (JEG-1569).
- `test_league_levels_real`: the JS engine at `ddf_split: "all"`, seat_sigma 0
  reproduces the pinned baseline for 741 of 741 players on both leagues; at the
  default (charts) 176 (USO) and 181 (Charlotte) differ. Baseline check now
  runs on "all"; `test_no_league_baseline_unchanged` OK.
- `test_basis_overrides`: JS, Python reference and spec reference agree on all
  six cases on the current code (0 differing leaves). First drift from the
  pinned default at 2458aeb76 (JEG-1047, #1077; Jeremy "Yes, merge it",
  2026-10-29), found by running each value-model commit since 2026-10-24.
  Regenerated with `tests/build_basis_fixtures.py`; only numbers moved, plus one
  `ddf_tier` in two cases. 44 OK.
- `test_jeg1569_charts_only_split`: the engine leaves Razzball (served Week 12)
  out of the Week 13 view, the Python reference without `hist` had no week view
  and kept it. Passing `hist=History(HISTORY)` (as test_jeg1366 has since #1487)
  and reading the spec check on the served data's day: 6 OK.
- `test_jeg1393_values_explainer_logic`: split note copy changed in #1367 and
  #1485; 39 OK.
- `test_rebuild_chain_source_resiliency`: the fake python3 swallowed
  `candidate_evidence.py run ... -- make validate-data` (JEG-1521, e1bc511d6),
  so validate never ran. Fixed; 21 OK, and dropping the ESPN revert line from
  the workflow still fails `bake_revert_problems`.
- `check_twotier_parity`: 21/22 fail with `TradeValueTwoTier` undefined; the JS
  module was deleted in c6a06f571 (JEG-508, #491). Script and its vectors
  deleted; `tests.test_calibrate_feasible_floor` (uses twotier_reference) OK.

- Full test-core (`python3 tests/run_suite.py test-core`, after `make sync`,
  RENDER_TESTS_REQUIRED=1, on 2bb89f00c): 180/185; the registry runner,
  with the four new entries, passed. The five reds:
  - `test_v2_examples` live week: fewer than 3 charts. Week 13 view holds
    FantasyCalc and CBS only (Jeremy 2026-12-02: "It shouldn't average in stale
    sources."). Now the priced charts must equal the charts served on the view's
    week, at least 2; below MIN_DEAL_CHARTS (3) the picker must give no examples
    (the JEG-1190 sample fallback). 4 OK.
  - `test_missing_section_render`: FantasyPros (Week 12) out of the Week 13
    view, so "fantasypros valued > 100" failed. Served weeks pinned with
    `tests/_served_weeks.py` (#1487 pattern). 7 OK, pre-fix check still fails.
  - `test_bench_budget_cut_render` TransitionReferenceTest: the replay hid the
    really-lagging FantasyPros and Razzball, 3 sources < 5. `pin_newest` for every
    non-lagging source (JEG-1700 pattern). 17 OK.
  - `test_value_overrides`: rmtree race on `dist/answers/data` from my own
    parallel test in the same worktree; 3 OK alone.
  - `test_bench_share_readout_matches_reference`: not fixed, below.
  - `test_superflex` and `test_static_export` passed on this data.

### Not fixed (decision needed)
- `test_bench_share_readout_matches_reference.test_twelve_settings_at_the_defaults`:
  the engine equals the reference; the overall bench share is under the 5%
  floor of the 5-18% plausibility band (Jeremy, JEG-1034) at standard/14
  (4.97%) and half PPR/12 (4.76%), window weeks 13-17.
- `test_waiver_band_line.OnePlayerPerturbationTest` (2): Kyle Pitts -1.0 PPG
  moves Trey McBride by 1.017 Adjusted (bound 1.0) at half PPR, 8 teams,
  Razzball TE, allocations held; reported `mechanism=unclassified`. Reporting
  only since #1316; a new breach is decided under JEG-1518, not here.

### Claimed, not confirmed
- Render tests ran on a shared Mac beside another gate; a pass there is not a
  claim about CI timing.
- The mixed-week reds clear on their own once FantasyPros, USA Today and
  Razzball publish Week 13; the fixes keep them green through the next transition.
