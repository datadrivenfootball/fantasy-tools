## 2026-12-17 - JEG-1774 Learn > Numbers data-file failure shows the error

Updated 2026-12-25 to reflect the final merged state (PR #2679).

Contract: when one of the engine's data files (for example `assets/comparison-sources-data.json`) fails to load, Learn > Numbers
shows its error box instead of an empty pie.

Cause: a failed `detail` fetch makes `initProductData` throw, `TradeValueCurveControls` never becomes ready, and `ddf-engine.js`
rejects `ready` only after its 60 s wait, so `learn-engine.js` `load()` rejected a minute late (the error box did show, after 60 s).

Fix (`app/next/learn/numbers/learn-engine.js`, open PR #2679 at b7545f890, pending merge as of 2026-12-25): `load()` chains off `boot()` (JEG-1762 prefetch) and races
`E.ready` against `TradeValueProductData.detailFailed` — a Promise exposed by `product-data.js` that rejects when `fetchAsset`
exhausts all attempts and sets `status.failed = true`. Because `detailFailed` rejects immediately on the tab click when the prefetch
path has already failed, the error box appears within seconds instead of 60 s. No change to `curve-widget.js`.

Tests: `tests/test_learn_numbers_data_error.py` (registry `learn_numbers_data_error`, shard 1) covers three failure cases and one
slow-but-successful case:
1. Direct navigation to #numbers with the data file blocked (route abort) → error within 20 s.
2. Writing tab loaded first (JEG-1762 boot/prefetch path), then Numbers tab → error within 10 s of clicking Numbers.
3. Successful load → no error box shown.
4. 5-second delay via `route.fetch` + `time.sleep(5)` → no error box shown (proves error only fires on real failure).

### Verified (check named)
- Chromium headless shell 1243, python3.12 venv with pip `playwright`, `CHROMIUM_PATH`, `RENDER_TESTS_REQUIRED=1`, after `make sync`:
  `python -m unittest tests.test_learn_numbers_data_error` passes with the fix in open PR #2679 at b7545f890.
- Probe before the fix: the error box stayed hidden for 55 s and showed at 60 s with "The value engine did not load."

### Claimed, not confirmed
- `tests.test_learn_engine_parity -k test_numbers_match_engine` fails the same way (146 mismatches) with and without this change in
  this container, so it is not caused by the fix; not diagnosed (likely local-only data). Not run: `make test-core`, the PR gate,
  the 12-combo sweep, and the live-site check. A data file other than `comparison-sources-data.json` that fails outside
  `product-data.js`'s tracked fetches (for example history weeks) is not covered.
