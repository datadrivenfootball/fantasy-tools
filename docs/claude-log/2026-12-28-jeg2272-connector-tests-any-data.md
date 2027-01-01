## 2026-12-28 - JEG-2272: the connector tests build the sources they need

Contract: `tests.test_mcp_week` and `tests.test_connector_analyses` failed on main because of the day's data. Make both
pass on any data and still catch a real connector fault. Tests only.

What was wrong. None of it was a product fault:

* `get_values_week_check.mjs` needed four sources it could move back from the newest week. On 2026-12-28 there were three.
* On the pinned data its own rule said Week 13 where the site says Week 12, and the site is right. The rule knew only the
  sources the test had moved. USA Today and FantasyPros were already on Week 12, and it read them as on Week 13. It also
  took the list of sources from the answer it was checking.
* `test_connector_analyses` read a prior week for all four charts. A late or held chart has none, so the check crashed
  before comparing anything (`KeyError: 'usatoday'`), or could not drop an entry that was never saved.
* The three failures against the page modules were one assertion: every row of the first trade needs a net value, and a
  chart that is not priced this week has none. Tool and page agreed on that trade.
* `'fantasycalc' not found` (pinned data only): the test also takes away CBS's week, which left three of six sources on
  Week 13, so the view opened on Week 12, where the test had just removed FantasyCalc's entry.

What changed:

* `tests/_current_sources.py` builds a dist whose seven sources all serve the newest week, from each source's own last
  three saved weeks. It can also make a source late or held.
* The week test moves sources back on that dist. Its rule counts from the weeks the test set. Three new cases have the
  expected week written out: exactly half on the newest week, charts weeks late, and held sources behind.
* `test_a_wrong_week_rule_fails` breaks the site's rule four ways. The check must fail on each.
* `test_late_and_held_sources_stay_out` compares the connector with the Python reference, and the compare tool with the
  page module, in four states: two charts late and a projection held; three charts late (the site's state on this day, so
  DDF Value is on the projections); most sources a week behind; and the day's own data. A source with no column must have
  an empty net. It does not use `tool_errors`: for a source with no values the test driver reports page totals of 0, and
  the page shows a line instead.
* `run_edge` and `run_reference` now make the caller name the build. Review of the first version of this change (f0eacd4c7) found that
  `tests/test_build_waiver_board.py` also imports `run_edge`: it silently got the made-up data and compared it with the
  real build, so `test_matches_get_values_at_12_team_half_ppr` failed. It is the only other file that imports from the
  changed test files (`git grep` for each file's name).

### Verified (check named)
- Before: both files fail on main (e5f935efa) with the errors in the ticket, on its own data and on the pinned data
  (`tests/use_data_snapshot.py --apply --force`, then `make sync`, in a throwaway copy).
- After: 9 of 9 tests pass on both, none skipped (`tests.test_mcp_week`, `tests.test_connector_analyses`).
- After, on four made-up weeks (`make sync` on edited data, then both files): FantasyCalc alone on Week 17; three sources
  on 17 with ESPN held; FantasyCalc on 18 and held; ESPN and FantasyCalc on 17 with Razzball held. 9 of 9 pass each time.
- Faults planted in the product code, on both data sets. Each makes at least one of the two files fail: prior week read
  from two weeks back, a chart read as Adjusted, a held source shown, the newest week always priced, a held source counted
  in the week rule, a late chart carried forward, an empty net read as 0 in the compare tool or in the page's `trade.js`,
  and the under-two-charts fallback switched off.
- The carried-forward fault needs both of its guards in `pipeline.ts` removed. With one removed the other still leaves the
  chart out, so nothing changes and the tests pass.
- The site's own week rule broken four ways fails for the right reason each time (assertion read in the output).
- `tests.test_build_waiver_board`, on both data sets: 84 of 87 pass with main's files and with these, and
  `test_matches_get_values_at_12_team_half_ppr` is one of them. The same three fail with main's files:
  `test_board_on_reference_values`, `test_week_is_the_served_week_not_the_build_day` (its board is for Week 8, the data is
  for Week 16 or 13) and `test_cli_output_matches_the_committed_board_byte_for_byte`. They are not fixed here.

### Claimed, not confirmed
- The full nightly suite was not run. The three files were run in throwaway copies.
