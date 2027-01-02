# Fidelity pulse divergence history week fix (JEG-2280)

**Problem:** `history_rows()` in `pipelines/fidelity_pulse.py` set divergence row `week` from
`chart_week or stored_week` only. Projection sources (espn, cbsros, razzball, draftsharks,
fantasysharks) have both as `None`; `fidelity_divergences.week` is NOT NULL, so every batch
was refused (HTTP 400, 23502). No divergence rows had been saved since 2026-12-06.

**Fix:** Line 2970 — added `or r.get("content_week")` to the divergence row's week expression,
matching the fallback already present on line 2958 for the runs row.

**Test:** `Parsers.test_history_rows_projection_source_week_not_null` in
`tests/test_fidelity_pulse.py` — a razzball publisher difference produces rows where every
NOT NULL column on `fidelity_divergences` is non-None and `week` is an integer.
