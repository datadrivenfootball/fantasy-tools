## 2026-12-17 - JEG-2003 three-way value diff on the pinned data (part of JEG-1575)

Contract: run `tools/value_three_way.py` (JS engine, Python reference, spec
reference) on the PR gate's pinned data across every setting, explain the
disagreements and propose a non-blocking gate step. Read-only: a new research
doc and this log only.

### Verified (check named)
- Engine vs Python reference: 0 disagreements in all 25 settings. Checks:
  `value_check.py compare --rerun-engine --today 2026-12-06` (verdict agree,
  1,030,294 values) and `tools/value_three_way.py` (716,100 values, max abs diff
  0), on `tests/data-snapshot` (from main ffd89835f) applied in a scratch
  worktree of `cc3ff7f`.
- Engine/reference vs spec: 53,430 disagreements, 4,110 in each of the 13
  settings the spec runs, all presence-only (max abs diff 0). Check: per-series
  breakdown of `output/value-three-way.json`.
- Cause: FantasyPros and USA Today serve Week 12 on a Week 13 snapshot
  (`data/history/index.json` served weeks). The spec marks them `unpublished`
  but still writes their values (`pipeline_live.run_setting`). The engine and
  reference omit them (`value_reference.freshness` / `Setting.state`, JEG-1177).
  Check: read of both code paths and the dumps.
- Joe Mixon (3735) is listed only by USA Today and has no projection, so only
  the spec gives him a row. Check: players.json and fixture natives.
- `value_check`'s embedded `spec_reference` section (compare.py, two-tier model)
  reports 23% agreement. Check: `output/value-check.json` `spec_reference`.
- Runtime on 4 cores: make sync 166 s, value_check compare 117 s, three-way 13 s.

### Claimed, not confirmed
- With the spec dropping values for `unpublished` sources, all three pairs would
  show 0 disagreements on this snapshot (inferred, not run).
- The proposed step's runtime on the Mac mini (only measured in the cloud
  container).
- Whether methodology VP-1.4's "still shown" wording should change is
  Jeremy's call. Not decided here.

Setup notes: Python 3.12 venv with `playwright==1.49.1`, and
`CHROMIUM_PATH=/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell`
for `make sync` and the engine run. The scratch worktree and venv were removed
afterwards.
