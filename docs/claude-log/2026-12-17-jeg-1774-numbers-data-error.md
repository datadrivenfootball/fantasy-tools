## 2026-12-17 - JEG-1774 Learn > Numbers data-file failure shows the error

Contract: when one of the engine's data files (for example `assets/comparison-sources-data.json`) fails to load, Learn > Numbers
shows its error box instead of an empty pie.

Cause: a failed `detail` fetch makes `initProductData` throw, `TradeValueCurveControls` never becomes ready, and `ddf-engine.js`
rejects `ready` only after its 60 s wait, so `learn-engine.js` `load()` rejected a minute late (the error box did show, after 60 s).

Fix (`app/next/learn/numbers/learn-engine.js`): `load()` races `E.ready` against `TradeValueProductData.getLoadStatus()`; the first
asset that has used its 3 fetch attempts and still failed rejects `load()` at once, which `numbers.js` already routes to `#nx-error`.
No change to `curve-widget.js` or `product-data.js`. `app/public-preview/` (a reference copy) is untouched.

Test: `tests/test_learn_numbers_data_error.py` (registry `learn_numbers_data_error`, shard 1) blocks the data file with route abort
and waits 20 s for `#nx-error`.

### Verified (check named)
- Chromium headless shell 1243, python3.12 venv with pip `playwright`, `CHROMIUM_PATH`, `RENDER_TESTS_REQUIRED=1`, after `make sync`:
  `python -m unittest tests.test_learn_numbers_data_error` fails on main's `learn-engine.js` (20 s timeout) and passes with the fix.
- Probe before the fix: the error box stayed hidden for 55 s and showed at 60 s with "The value engine did not load."

### Claimed, not confirmed
- `tests.test_learn_engine_parity -k test_numbers_match_engine` fails the same way (146 mismatches) with and without this change in
  this container, so it is not caused by the fix; not diagnosed (likely local-only data). Not run: `make test-core`, the PR gate,
  the 12-combo sweep, and the live-site check. A data file other than `comparison-sources-data.json` that fails outside
  `product-data.js`'s tracked fetches (for example history weeks) is not covered.
- Open PRs #1632 and #1575 also edit `learn-engine.js`/`numbers.js` (#1632 rewrites the load path); expect a merge of `origin/main`.
