## 2026-12-11 - JEG-1905 Market Consensus from projections (follow-up on PR #2524)

Contract: apply Jeremy's 2026-12-11 ruling ("use the projection sources instead of the trade value chart avg and make
it clear we switched on site") to the public data: `mkt` and `mkt_sd` from the projection inputs, `grid.json`
`mkt_basis` + `notice` from `config/public_build/market_basis.json`, the adapter's `meta()`. Private site untouched.

### Verified (check named)
- Private `dist/`: sync with origin/main's version of every changed file vs sync with the branch, same commit; 2,103
  files each, 2,097 byte-identical, 6 differ only in wall-clock `generated_at`.
- `value_check.py compare --rerun-engine --strict`: agree, 984,334 values, exit 0.
- Full public grid (`build_public_data.py`, cache cleared): 1,728 cells pass `check_data_dir` with every table
  fingerprinted; about 150 of 680 rows per cell have `mkt` null (under 2 projection inputs).
- `tests/node/public_engine_parity_check.cjs`: a real cell with cbsros and razzball off the current week includes only
  espn and ships `mkt` and `mkt_sd` null on all 680 rows; unit cases for stale and estimated inputs; `meta()` serves
  the basis and notice; parity and mutants unchanged.
- `tests/test_public_data_schema.py` (8 tests), `tests/test_public_engine_parity.py`, `test_public_preview`,
  `test_next_preview`, `test_entry_scripts_parse`, `test_answers_site` CheckerTest and ParityTest pass.

### Claimed, not confirmed
- The notice wording ("trade value lists", chosen because section 7 bans "trade charts") is final; JEG-1908 renders it.
