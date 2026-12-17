## 2026-12-17 - JEG-2002 page math twin (part of JEG-1575)

Contract: build an independent Python twin of lineupValue, rosterWorth and rosterChangePct plus a brute-force
optimal lineup, compare them with finder.js through node, and report mismatches and greedy gaps. Read-only.
No app code or values changed.

### Verified (check named)
- 0 mismatches between finder.js / ddf-opportunity.js and the twin, in 12,249 cases (seed 2002, 2,000 random
  rosters plus the league fixtures): `python3 -m tools.page_math_twin.compare --random 2000 --seed 2002`.
- 0 greedy-below-optimal cases in 2,120 brute-forced rosters (same run).
- The harness catches six mutations of finder.js (scratchpad run of compare.py on each copy; four of them are
  in `tests/test_page_math_twin.py` `test_harness_catches_broken_builds`).
- `python3 -m unittest tests.test_page_math_twin`: 2 tests OK, 132 s (Python 3.13, node 22, cloud container).
- 38 shown-percent differences come only from finder.js's `+1e-9` truncation tolerance (compare.py
  `tolerance_class`), F1.

### Claimed, not confirmed
- The test is not in the gate registry and was not run through `ci/local/pr-gate.sh` (cloud session, no Mac).
- Not run under the Mac's bare `python3` (3.9); the code uses only 3.9-safe syntax.
- League values are compare_data legs, not the engine's DDF Values. The page math does not read where a value
  came from, but the F2 and F3 sizes on real values are not measured.
