## 2026-12-27 - The last save before Thursday's kickoff always counts (JEG-2109)

Follow-up to `2026-12-26-jeg2109-final-week-17.md` (PR 2858). The rule is unchanged: every value stops on the newest save from before
2026-12-31 19:15 Central. The code could lose that save. No value changes before the cutoff.

### What was wrong (all reproduced on main 3ea96099d)
| Case | Source | Where on main |
|---|---|---|
| The first job after the cutoff writes over the last save while no build has published it yet | ESPN | `keep_final` hands on main's CSV and `save_source` upserts it |
| The same | CBS | `save_cbsros_references.main` upserts on (player, date), and CBS has one date all day; from Friday on `latest_date_param` in the import reads only the newer date |
| The same | Razzball | `save_razzball_references.main`: an old date saved again takes the row over; a new date hides it from the import |
| The first build after the cutoff does not find the ESPN file and seals main's older CSV for good | ESPN | `FinalWeek.espn_csv`: it looked at the time of the save, not at whether the CSV in hand was that save |
| The bake fails, or ESPN's section is held, and the rest is published: `kept.json` says sealed, main's CSV was put back | ESPN | `projection_identity decide` saves `kept.json` before the bake |

### The fix
- **From the cutoff on, the three jobs write nothing to their tables** (`final_week.save_closed`). It is judged by the save's own stamp
  (`pulled_at`), the same value the builds judge by, so a save is either written and counts or is neither.
- **Why not compare `pulled_at` first:** that needs a read and a time that parses, and it is still a write after the cutoff. Not writing has
  one input, the clock, and cannot lose what is stored.
- **ESPN is sealed only on a CSV whose date and numbers equal that last save.** Otherwise, or when the save or its time can't be read, the
  build uses main's CSV, says so in a warning, seals nothing, and the next build looks again.
- **`replaces` in `kept.json`** is the CSV the sealed one took the place of. If main still has that one, the build did not publish its choice
  and it is made again. A CSV corrected by hand is another one, so it stays.
- **The ESPN job uploads no file after the cutoff** (one condition in `espn-supabase-sync.yml`). A rebuild tries the newest 3 files, so three
  later jobs with main's old CSV would have pushed the right file out. Nothing in Python can skip that step.
- **The history of projections goes on:** `source_projection_captures`, the weekly store and the warehouse are written as before.

### What a later session needs
- **The tables stay closed until `nfl_week.SEASON` and `CONTENT_WEEK_1_START` move to 2027.** A script that needs CBS or Razzball rest-of-season
  rows from January must read the captures.
- **A test that runs a saver must pin its `utc_now`.** On the real clock it writes nothing from Thursday evening on. Five test files got this;
  without it they would have turned the merge gate red on 2027-01-01.
- **The right ESPN file lives 7 days** as an artifact, and only on the runner that made it when that is the Mac. If no build has published it
  by then, main's CSV stays and the stale-bake check (JEG-2148) goes on saying so.
- **JEG-2148's log says a missed last save is visible only until the next ESPN job.** With this change it stays visible until it is published.
- **Left as it is:** a job that dies halfway through its write in the last minutes leaves a mixed table and nothing repairs it. ESPN then stays on
  main's CSV with the warning. If ESPN's section fails in every build, each build bakes players.json again on main's CSV, so a roster change
  could move a value; before this change that happened once.

### Verified (check named)
- **Red on main, green here:** `test_jeg2109_last_save` (14 tests, the real pull, save, file check, import and bake decision over storage in memory).
  8 of the 14 fail on main's code. It covers a save at 18:42 not on main at 21:25, a save at 19:20, a failed, cancelled and late rebuild, 1, 2 and 6
  later ESPN jobs, every day to 1-13, and the second on each side of 01:15:00 UTC.
- **`test_jeg2109_final_week`** (42): passes. Two calls now say that the CSV is the newest save; no assertion changed.
- **23 one-line breaks** of the fix are all caught by these two files.
- **Nothing changes before the cutoff:** main and this branch, run on today's committed ESPN CSV (644 rows) at today 15:00, 12-29 10:00 and
  12-31 19:14, give identical table rows, snapshots, `kept.json` and bake decisions for all three sources. Not compared: the audit's random run id and
  write time.
- **Together with JEG-2148 (PR 2869, head 9a0979a3f):** merges without a conflict; `test_jeg2109_last_save`, `test_jeg2109_final_week`,
  `test_bake_stale_fallback` and `test_monitor_alerts` pass on the merged tree (131 tests).
- **66 test files that use this code,** one by one: 64 pass. `test_supabase_bytes_rollup` and `test_seeded_hold_build` fail with the same tests on main.
- **23 of them, and the new file, with the clock on 2027-01-02:** the same as main (one error, in `test_supabase_import`, is on main too).
- **`actionlint`** gives the same two notes on the ESPN workflow as on main, and `act` reads the workflow.

### Follow-up: three tests the review asked for (tests only)
The review of PR 2871 planted 20 faults, and three were not caught. `test_jeg2109_last_save` now has 17 tests, and each fault turns one red:
- **CBS's trade chart must still be saved after the cutoff.** The same script saves it, and it is not a projection.
- **The upload condition must name the step that pulls.** On the runner an id that names no step is an empty output, so the condition always holds.
- **A comparison that can't be read is not a match.** Tested with the rows or the date unreadable, or no date, while the save's time is known.

Verified: the 17 tests pass with the clock at today and at 2027-01-02, in UTC and in Tokyo.

### Claimed, not confirmed
- No workflow was run. The skipped upload is checked from the workflow's text and the job's output, not on a runner.
- The full merge gate was not run.
