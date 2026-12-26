# Learn parity test: 146 mismatches on main (JEG-1731)

Session: cloud, 2026-12-17, branch `claude/jeg-1731-learn-parity`, base `origin/main` cc3ff7f.

## Short answer

The 146 mismatches are **not rounding ties** and **not an engine-versus-page math difference**. They come from running
`tests/test_learn_engine_parity.py` on live data with the real clock (2026-12-17, Week 15). At that date CBS Sports,
USA Today and FantasyPros are held ("not yet published for Week 15 (serves Week 13)"), so DDF Value is the average of
one chart, FantasyCalc. The page correctly shows one chart; the test still expects four.

On the gate's pinned data (`tests/data-snapshot`, `DDF_NOW` = the snapshot commit time, 2026-12-06T17:59:03-06:00) the
same test passes: 12 tests, OK. So the PR gate is not red for this. No test was changed, because the JEG-1731 fix
(format ties with `js_fixed`) does not address any of these 146.

## Method

| Run | Setup | Result |
| --- | --- | --- |
| A, live | `python3.12 pipelines/sync_dashboard_artifacts.py` on origin/main, real clock, then `RENDER_TESTS_REQUIRED=1 python -m unittest tests.test_learn_engine_parity` | 12 tests, 5 failures. `test_numbers_match_engine` reports **146** mismatches |
| B, pinned | Fresh worktree, `tests/use_data_snapshot.py --apply --force`, `DDF_NOW` set as above, same build and test | 12 tests, **OK** |

Run A's count was read from the raw `errors` list (the assertion message prints only the first 40).
Environment: the Python `playwright` package was not installed, so it went into a scratch venv (no browser download).
`CHROMIUM_PATH` pointed at the preinstalled headless shell.

## The 146, by cause

| Cause | Count | Detail |
| --- | --- | --- |
| Held charts left out of the blend (live data, Week 15) | **144** | 108 trace rows + 36 pie rows, all `page None` |
| Page prints "under 0.0001" in the worked equation (test regex gap) | **2** | CBS Sports build-up at 12 teams, sf0 and sf1 |
| Rounding ties | **0** | |
| Stale fixtures | **0** | Same fixtures pass on the pinned run |
| Engine versus page math difference | **0** | DDF Value, picker labels and FantasyCalc rows all match the engine |

### 1. Held charts (144)

The page builds its trace and pie tables from the charts that are in the blend. With three charts held there is one row
(FantasyCalc, "÷ 1"). The engine's `getInspection()` still computes per-chart values for the held charts, and the test
reads those, so `tr.dataset.src` finds no row and the test gets `None`. Breakdown: 12 settings x 3 players x 3 charts =
108 trace; 12 settings x 3 charts = 36 pie.

Examples:
- `standard/10/sf0: trace Jahmyr Gibbs cbs page None, engine ['62.0', '1.19529', '74.1', '87.1']`
- `half_ppr/12/sf1: trace Josh Allen usatoday page None, engine ['74.0', '0.473425', '35.0', '49.9']`
- `ppr/10/sf0: pie fantasypros adjusted None, engine 55.5`

Page evidence (standard, 10 teams, superflex off): `#tr-pub` has one row, `data-src="fantasycalc"`; the page text says
"DDF Value is the average of the 1 trade charts" and "A chart that is held this week is left out of the average, never
counted as zero." The engine reports `included: [espn, cbsros, razzball, fantasycalc]` with `ddfSplit: 'charts'`.
The page's own DDF Value for each player still equals the engine's, so this is the intended label-not-zero behaviour.

The four other failures in the file show the same cause (read from the failure text, not fixed individually):
`test_round4_no_held_note_when_nothing_is_held` (a held note is present), `test_round4_notes` ("Josh Allen is not priced
at this setting"), `test_round5_derivations_and_status`, `test_round6_waiver_line_and_notes` (expected
FantasyCalc waiver text not found). All four pass on the pinned run.

### 2. "under 0.0001" (2)

- `standard/12/sf0: build-up cbs worked equation '53.0102 × 1.8418 + under 0.0001 × 0.93352 ≈ 97.635 → 97.6' not in a x b + c x d form`
- `standard/12/sf1: build-up cbs worked equation '52.9830 × 1.5331 + under 0.0001 × 0.70053 ≈ 81.228 → 81.2' not in a x b + c x d form`

The page prints "under 0.0001" when the bench part is tiny. The test regex (line 242) accepts only digits there. This
is a test gap on certain data, and it is not a tie. It needs a one-line regex change plus a decision on what the test
should then assert about the operand, so it is left for its own ticket.

### 3. Rounding ties (0)

None of the 146 involves a tie. The ticket's risk is real but dormant: the test already has `js_fixed` (line 334) and
uses it at lines 486-514 and 584, but `f1`, `fpub`, the factor text and the DDF weight line (~line 500) still use
Python formatting. `f"{0.25:.1f}"` gives `0.2`; the page's `toFixed(1)` gives `0.3`. No current value is a tie.

## Why the gate was green and the live run is not

`CLAUDE.md` says PR gates run on a pinned data copy with the date pinned. This test also runs from `make test-core`/the
registry on the Mac mini; anywhere it runs on live data during a held week it fails the same way. The test has no guard
for "fewer than four charts in the blend".

## Recommended next steps (not done here)

1. New ticket: make the test read the charts in the blend from the engine (`valuePipeline.included` or the page's own
   rows) and compare only those, and assert that a held chart has no row (labelled, not zero). Test-only. Needs
   `review-high-risk` (tests that weaken assertions).
2. New ticket: accept "under 0.0001" in the worked-equation regex.
3. JEG-1731 itself stays valid as a low-risk hardening: switch `f1`/`fpub`/factor/weight-line to `js_fixed` and add a
   unit test on ties (0.25, 0.75, 0.325). It would fail before (Python `0.2`) and pass after.
4. Tell whoever reported "fails on main" that it fails only on live data in a held week.

## Not verified

- I did not check whether the three charts really are unpublished at the source, only what the page and engine say.
- The four non-parity failures were attributed from their messages and the pinned pass, not diagnosed one by one.
