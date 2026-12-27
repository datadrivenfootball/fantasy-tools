## 2026-12-27 - The stale ESPN check never says ok when it does not know (JEG-2148)

Files: `pipelines/record_bake_stale_fallback.py`, `stale_bake_fallback_alerts` in `pipelines/monitor_alerts.py`,
`tests/test_bake_stale_fallback.py`, `tests/test_jeg2109_final_week.py`. No workflow, database or published value changes.

### What was wrong, and the fix
| Gap | Before | Now |
|---|---|---|
| 1. A date that can't be read | A Supabase row without a date sorts first, read as "None", counted as 0 days behind: ok | Rows without a date are skipped (`supabase_latest_vintage`). A date that can't be read is unknown, so nothing is recorded |
| 2. Unknown for more than 6.5 hours | The check turns `missed`, and the open alert issue closes as cleared | The issue stays open while the last recorded result is a failure, and says that no run since could tell |
| 3. The new CSV never reached main | The check read the job's own checkout, which has the new CSV even when nothing was published: ok | It reads the CSV on `origin/main` |

**Gap 3 happened.** In the night of 2026-12-24 the Mac runs that started at 00:00, 00:02 and 02:35 UTC baked a new ESPN CSV (sha256 9c1e81ba), handed
over without publishing it, and recorded ok. Main kept the older numbers (7e2f6a27) until 06:11.

### After Thursday's cutoff (JEG-2109)
- The newest save is from before the cutoff: main must hold it, compared by date and numbers, as before the cutoff.
- The newest save is from after it: main's CSV is final. It shows as stale only when the newest save has a later date and the CSV is
  from before the cutoff day (the rule of #2858).
- The save time can't be read: unknown. Nothing newer arriving is ok, and no alert.

### What a later session needs
- **`pushed=true` does not mean the CSV was published.** A failed chain pushes its status files only. Compare with main instead.
- **The record step has no push token.** The fetch works because the repo is public. If it fails, `origin/main` is what the publish
  step last fetched or pushed, which can only be older, so the check can say stale too early but never ok too early.
- **A missed last save is visible only until the next ESPN job after the cutoff.** That job saves main's CSV over the table
  (`keep_final`), and from then on the table and main agree. The first one can be the 21:25 Central probe on Thursday, else the daily
  pull at about 06:41 on Friday.
- **CBS and Razzball have no such check,** so there was nothing to fix there. The nearest is `record_chain_holds.py` (all sources): it reads the
  run's own status file, so a run that did not publish can record "nothing held" while main still shows a held section. Not changed.
- **`rebuild_chain` itself records ok for a paused or handed-over run,** because that job ends green.

### Verified (check named)
- **`test_bake_stale_fallback`, `test_jeg2109_final_week`, `test_monitor_alerts`:** 117 tests pass.
- **76 test files that touch this code, dates or the rebuild workflow** (no render tests), one by one: 69 pass. Five fail with the same counts on main's
  code (`test_check_weekly_freshness`, `test_connector_analyses`, `test_jeg1569_charts_only_split`, `test_jeg1571_qb_flex`, `test_value_check`).
  `test_seeded_hold_build` ran past 2 minutes here and was stopped, so it is not checked.
- **Main's code fails 8 of the new or changed tests,** at least one per gap. 9 of 10 one-line breaks of the fix are caught. The tenth removes a
  guard whose absence also ends in "unknown".
- **Replay with the real CSVs of 2026-12-24:** main's copy gives `numbers_differ=true`, the unpublished one ok.
- **Reading the CSV from GitHub's main** works from a worktree (dated 2026-12-27).

### Claimed, not confirmed
- No workflow was run, so the step has not run on GitHub or on the Mac with this change.
- What the first ESPN job after the cutoff does is from reading the code.
- The full merge gate was not run.
