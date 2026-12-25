## 2026-12-25 - JEG-2205: a data file that hangs is asked for again after 15 seconds, on every page

A data file that hung kept each attempt for 60 s, and `ddf-engine.js` gave up at 60 s too, so pages showed their error just as the
retry went out. Rules: `docs/engineering-notes.md`, "A data file that hangs".

**Not what the ticket asked, and why.** The ticket put the stall check in `product-data.js`. Two facts moved it to
`FETCH_SHARE_SHIM`: the shim holds the only connection (readers get clones), and the engine also waits for the history and lineup
files, which had no limit at all. On main, one hang of `lineup-parameters.json` left Values with its error for good.

**Changed**
- Shim: 15 s without data ends a request, three requests in all, 3 minutes at most. It is on the public pages too.
- `ddf-engine.js` waits for files still on their way. `DDF.engine.arrived` lets Values and Learn > Numbers start after their error.
- Values no longer throws: the Overrides tab waited on a promise nobody handled. Its error text was already in place.

### Verified (check named)
Real server, real limits, Chrome, seconds until the page is ready (a scratch script, not in the suite):

| First answer | Values | Learn > Numbers | Team | Find | League settings |
|---|---|---|---|---|---|
| Main: hangs, or stops partway | error at 60 | error at 60 | no values | error at 60 | error at 60 |
| Now: hangs, or stops partway | 16 | 15 to 16 | 16 | 16 | 16 |
| Main: steady over 90 s | error at 60 | error at 60 | no values | error at 60 | error at 60 |
| Now: steady over 90 s | 91 | 91 | 91 | 91 | 91 |
| Now: hangs every time | error at 62 | error at 46 | see JEG-2211 | error at 62 | error at 61 |

- `tests.test_hung_data_file` (39 s, limits a tenth as long): all 6 tests pass, and all 6 fail on main's build with main's limits
  shortened the same way. `tests.test_fetch_share_shim`: 10 pass, 3 of them new.
- Public build, `data/grid.json` hangs once: Values, Learn and League settings ready at 15 s; on main never, with no message.
- No false alarm on a slow phone: Chrome at 16 and 6 KB/s, 6 times less CPU, asks for no file twice and shows no error.
- Page speed: controls ready at 225 ms, 227 ms on main (median of 20).
- 142 test modules that load a page, the engine or the build, run on this branch before the last two merges of main. The reds were
  run again on the gate's pinned data. 22 modules stay red there: `test_team_partners_estimates` and 21 `test_v2_*` modules of the
  test-only v2 page. 21 of the 22 fail in the same cases with the same messages on main (`a640614cf`, same data). The last,
  `test_v2_customize_legend_render`, was still being compared when this was written: the pull request has the result.
- `test_answers_site` fails only under the scratch runner (it replaces the function that the test checks); run normally it passes.
- After the last merge of main (`220e57963`), on live data: `test_hung_data_file`, `test_fetch_share_shim`, `test_edit_teams`,
  `test_public_build`, `test_jeg2169_no_club_no_team` and `test_validate_shards` pass.
- `test_edit_teams` read the settings without waiting for the engine, which failed about 1 time in 11 on main and more often here
  (the engine starts about 7 ms later after the load event). It now waits; 6 of 6 pass.

### Claimed, not confirmed
- The full gate and the live site were not checked.
- A real phone was not used: Chrome's own throttling stands in for one.
- A connection cut three times in a row still leaves Learn with its error, as before. That is not a hang.

### Updated 2026-12-25 (review fix)
Growing stall limits: 15 s, 30 s, 60 s instead of 15 s for all three attempts. A server that takes 20 s to its first byte now succeeds on the second attempt (30 s > 20 s). Tests added for 2 s to first byte and repeated 2.2 s body pauses. Learn > Numbers Glossary view now clears the error on late engine arrival. engineering-notes.md updated.

Update after the first gate run: `test_a_clock_set_back_still_gives_up` (JEG-2171) failed 6 of 6, because a file that never arrives now makes the page give up at 120 s instead of 60 s and the test moved its clock 65 s. It gives up at 120 s with and without the clock change. The test now moves it 125 s, and still fails when the engine's guard against a clock set back is removed.
