## 2026-12-23 - explore.html Analyst column uses the two-of-three rule / JEG-1868

Contract: Jeremy, 2026-11-18, option A: the analyst average on the Pick players page (explore.html) uses whichever
of CBS Sports, USA Today and FantasyPros are current, as long as at least two are. With fewer than two current, the
Analyst cell shows a dash, and the premium badge and "Explore analyst premium" strategy text do not appear.

PR #2736 (JEG-1862) already added `analystCharts()` to `ddf-league.js` and exported it on the private interface.
`explore.html` now calls `DDF.league.analystCharts()` (private path) to get the filtered list; the public build
continues to use `DDF.league.RULES.ANALYST` via the existing `/*<public>...</public>*/` fence so `strings.json`'s
`explore.premium-rows` count still matches.

### Verified (check named)

- `tests/test_jeg1868_analyst_columns_render.py` (2 tests):
  - Both pass on this branch with the fixed explore.html.
  - Three boundary fixtures: `pin_low` (ddf_value=30 → gap=1.5 < NOISE_FLOOR=2.0, never badged),
    `pin_missing` (ddf_value=60, first current chart null → complete=false → "—"),
    exact badge-set comparison (not just non-empty).
  - Break (a) planted in dist (badge all players): test fails — `actual={'all 15'}, oracle={}`.
  - Break (b) planted in dist (NOISE_FLOOR=0): test fails — sub-floor player badged, not in oracle.
  - Break (c) planted in dist (skip-null partial average): test fails — pin_missing shows partial avg, oracle says "—".
  - Each restored; test passes again.
- `tests/test_team_engine_parity.py`: oracle updated to derive analyst chart list from `getSourceInfo` directly.
- `tests/test_jeg2102_basis_text_render.py`: passes on the merged tree.

### Claimed, not confirmed

- The live page after deploy.

### Not changed

- `config/public_build/strings.json` (no entry change needed; public fence restores original RULES.ANALYST calls).
- The public build's `explore.premium-rows` replacement still matches its pinned count of 2.
