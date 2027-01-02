## 2026-12-17 - old main-red sweep (JEG-1581, 1582, 1584, 1585, 1586, 1594, 1604, 1617)

Contract: read-only research. Find which early-November main reds still fail on `origin/main` (`cc3ff7f`). No code or test changes. Table in `docs/research/old-main-red-sweep-2026-12-17.md`.

### Verified (check named)
- JEG-1581: `python -m unittest tests.test_v2_tokens` fails with "Fieldnotes rule not scoped ... ['.v2-inj-chip']"; `grep` shows `font-size: 11px` at `app/v2/v2.css:2810`.
- JEG-1582, 1584, 1585: each named module run alone with `python -m unittest tests.<module>` on a fresh `sync_dashboard_artifacts.py` build; all fail (signatures in the research file).
- JEG-1594: `tests.test_isolate_post_validate` passes (32 tests); `held_pie_problems` is called for every held source at `tests/test_static_export.py:105`.
- JEG-1586: 26 of the named modules run alone; 13 pass, 11 fail, 2 timed out.
- JEG-1617 part 1: `app/v2/v2.js:3982` read; `grep` for the fallback wording in `tests/` finds nothing.
- JEG-1617 part 2: `tests.test_v2_panels_render` timed out twice (300 s, 840 s) after 18 errors; no traceback captured.
- JEG-1604: AGENTS.md "GitHub Actions is off" (JEG-1749); `.github/workflows/health-artifacts.yml:209` still holds the step.

### Claimed, not confirmed
- Cause of the JEG-1584 timeouts being the JEG-1539 stub page: taken from `docs/baseline-reds/flaky-vs-real.md`, not re-proven per module.
- JEG-1582 cause (held CBS, JEG-569 "no calcs on held"): a reading of `tests/_holds.py`, not tested.
- `test_v2_mobile_phase1_render` (JEG-1581): the failures differ from the ticket and were not diagnosed.
- Data-drift and missing-artifact reds in the JEG-1586 sample: this container ran without the gate's pinned data or date, and has no `output/lineup-parameters.json`; Mac results may differ.
- Full nightly module list not re-run: one render module took 9 to 15 minutes, far past the 20-minute limit.
- A session worker restart mid-run killed one batch; the remaining modules were re-run, none is double counted.
- No merged PR for the JEG-1700 change was found with REST search; the commit history here is squashed.
