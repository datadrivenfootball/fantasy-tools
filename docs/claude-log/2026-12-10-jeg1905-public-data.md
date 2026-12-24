## 2026-12-10 - JEG-1905 public data allowlist (PR B of docs/public-build-spec.md)

Contract: the public grid profile in `answer_tables.cjs` (with the prior pass and the private label rules), its
checker and cache, the public engine adapter, and their tests. The private `dist/` and every private number unchanged.

### Verified (check named)
- Private `dist/` unchanged: two syncs on the same commit, one with the change set removed and one with it, compared
  file by file (2,103 files each, no file added or removed): 2,097 byte-identical, 6 differ only in `generated_at`
  wall-clock stamps (`reference-freshness.json`, `consolidated-values.json`, `ddf-group-vorps.json`, `rank-guard.json`,
  `source-divergence.json`, `value-logic/index.html`), which differ between any two syncs.
- `value_check.py compare --rerun-engine --strict`: verdict agree, 984,334 values, 0 mismatches.
- Answers output unchanged: `--print-cell ppr-12-sf0-q1w2f1-b7` equals `dist/answers/data/ppr-12-sf0-q1w2f1-b7.json`
  byte for byte (also `tests/test_public_engine_parity.py` test_answers_profile_unchanged).
- Full public grid: `build_public_data.py` wrote 1,728 cells and passed `check_data_dir` with every table fingerprinted
  (first run about 90 s, cached rerun 12 s).
- `tests/test_public_engine_parity.py`: exact `ddf`, `tier`, `prior` for 680 priced players at 3 cells; both mutants
  fail; API contract; off-grid hook and trade Agreement hook.
- `tests/test_public_data_schema.py`: 7 tests, 25 seeded variants.
- `tests/test_public_preview.py`, `tests/test_next_preview.py`, `tests/test_entry_scripts_parse.py`,
  `tests/test_ci_speedup_workflows.py`, `tests/test_answers_site.py` CheckerTest and ParityTest pass.

### Claimed, not confirmed
- The edge runner rows equal the page engine rows (relied on through `tests/test_endpoint_parity.py`, not rerun here).
- CI shard 3 timing impact (about 15 s per run with a built dist).
