# JEG-2132: Build a Trade analyst value uses the shared two-of-three rule

## What changed

`app/next/build-trade.js` `rec()` previously computed `r.an` by requiring all three charts
(cbs, usat, fp) to be finite. The fix replaces lines 64-65 (private block) with a call to
`DDF.league.analystCharts()` — the same helper used by `explore.html` and `find-engine.js`.

Key mapping: the helper returns `['cbs','usatoday','fantasypros']` keys; the row uses
`r.cbs`, `r.usat`, `r.fp`. The fix maps `usatoday→usat`, `fantasypros→fp`.

## Cache note

`rec()` caches results in `RC` (reset by `reindex()`). `reindex()` is called whenever the
engine settings or data change. `DDF.league.analystCharts()` reads from
`TradeValueCurveControls.getSourceInfo()`. Chart availability only changes when new chart
data arrives, which triggers a data reload and thus a `reindex()`. Stale cache is not a risk
in practice; each reindex cycle picks up fresh availability.

## Public block untouched

The fix is entirely inside the `/*<private>*/` block. The `/*<public>*/` block at the same
location (`r.an = finite(r.perceived) ? r.perceived : null;`) is unchanged.

## Test

`tests/test_jeg2132_build_analyst_render.py` — modelled on `test_jeg1868_analyst_columns_render.py`.
Opens `build.html?mode=league`, patches `TradeValueCurveControls`, and checks:
- 0 and 1 of 3 current → all dashes
- 2 and 3 of 3 current → oracle average, at least one real value
- null chart for a player → dash (complete=false rule, same as Pick players)
- give-picker and get-picker show identical values for the same player key
