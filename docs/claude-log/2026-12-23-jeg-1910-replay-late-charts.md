## 2026-12-23 - JEG-1910 week-transition replay when a chart is weeks late

Contract: find why `tests/test_week_history.py` fails on main's live data, fix it without switching the check off, and prove it still catches a real ordering break. Tests only; no engine or value math.

Root causes (both in the tests)
- `KeyError: 'cbs'`: the replay puts CBS and USA Today one week behind the newest week (Week 15) and reads their saved Week 15. They last published Week 13 and Week 12, so there is none. The same crash took out 25 more tests in `test_rank_guard` and `test_bench_budget_cut_render`.
- `test_unmatched_served_week_is_a_warning_not_a_crash`: it clears FantasyPros' hold. FantasyPros is on Week 12 and the page offers views for Weeks 16 and 15 only, so the page leaves it blank, as it should. Two loops in `collect()` compared that blank with Week 12.
- Behind the crash, five `test_rank_guard` tests also assumed FantasyPros is at most one week late.
- Local gates passed because they run on the pinned data snapshot (Week 13); GitHub's deploy workflow runs on live data.

Fix
- `replay_entries` / `slide_history`: a late chart's two newest saved weeks slide to the weeks the replay needs (label moves, values stay, the JEG-1700 rule), in the index and the week files. No new skip.
- A chart with no week view is checked for being blank in every view and tab (`stale_shown`) instead of being compared.
- `test_rank_guard`'s transition classes pin FantasyCalc and FantasyPros to the newest week, so their order is checked.

### Verified (check named)
- See the PR body for the runs (live data, pinned snapshot, merged with JEG-2100) and the planted faults.

### Claimed, not confirmed
- The full local gate and GitHub's deploy workflow were not run on this branch.
