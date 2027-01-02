## 2026-12-17 - Math audit inventory (JEG-1997, part of JEG-1575)

Contract: write `docs/research/math-audit-inventory.md`, a read-only map of
every computation behind DDF Value and the page numbers. For each one it gives
the code location in the three implementations, the methodology section, the
pinning tests and an independent check, then flags gaps by severity and ranks
the first checks. Cloud session; no code, config or fixture changed.

### Verified (check named)
- Function names and line numbers in the inventory were read at `cc3ff7f` with
  `grep -n` over `app/trade-value-chart/assets/value-model.js`,
  `pipelines/value_reference.py`, `pipelines/spec_reference/*.py`,
  `app/v2/finder.js`, `app/v2/waivers.js`, `app/next/ddf-opportunity.js`,
  `app/next/find-engine.js` and `app/next/ddf-league.js`.
- `value-model.js` and `curve-widget.js` live in
  `app/trade-value-chart/assets/`, not `app/v2/` (checked with `find`).
  CLAUDE.md's pointer is stale.
- Gate membership of each named test was checked with an awk pass over
  `Makefile` targets plus `grep` over `tests/registry/*.txt`, `.github/`,
  `ci/` and `tests/run_suite.py`. These six are in none of them:
  `test_natural_pct_agree`, `test_waiver_gain_basis`,
  `test_projection_influence`, `test_value_three_way_helpers`,
  `test_audit_pie` and `test_jeg1393_values_explainer_logic`.
- `tools/value_three_way.py` and `spec_reference/pipeline_live.py` are
  referenced by no Makefile target, workflow or `ci/` script (grep).
  `value_check.spec_reference_section` calls `spec_reference.compare.compare`
  and is non-blocking (read at `pipelines/value_check.py` L742–750).
- `whereToLook` (`app/next/ddf-opportunity.js`) appears in no file under
  `tests/` (grep).
- The worked-example fixture's `note` says the later regenerations
  (JEG-804, JEG-1073, JEG-1569) were filled from the spec reference or
  `value_reference.py` (read from
  `tests/fixtures/value_pipeline_worked_example.json`).
- The page-level parity tests describe their "independent read" as the same
  `TradeValueFinder` / `TradeValueWaivers` modules in the browser (docstrings
  of `test_team_engine_parity`, `test_find_engine_parity`,
  `test_partners_rank_parity`).

### Claimed, not confirmed
- No test was run. This session only read code, and the gate and the review
  are pending on the Mac.
- The Methodology column is matched by reading section headings and the
  methodology step table, not by tracing every formula against the text.
- "Greedy lineup fill can be suboptimal" (G9) is a hypothesis to test in
  check 2, not a reproduced case.
- The "Independent check" column proposes checks. None of them was written
  or run.
- The gaps are not yet in `docs/risk-register.md`. The brief limited this PR
  to the doc and this log, so the lead should decide whether G1 to G3 get
  rows.
