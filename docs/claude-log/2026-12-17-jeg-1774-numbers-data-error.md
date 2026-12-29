## 2026-12-17 - JEG-1774 Learn > Numbers data-file failure shows the error

Updated 2026-12-25: PR #2679 merged as 3d165afbb. Its follow-up JEG-2201 is at the end.

Contract: when one of the engine's data files (for example `assets/comparison-sources-data.json`) fails to load, Learn > Numbers
shows its error box instead of an empty pie.

Cause: a failed `detail` fetch makes `initProductData` throw, `TradeValueCurveControls` never becomes ready, and `ddf-engine.js`
rejects `ready` only after its 60 s wait, so `learn-engine.js` `load()` rejected a minute late (the error box did show, after 60 s).

Fix (`app/next/learn/numbers/learn-engine.js`, PR #2679): `load()` chains off `boot()` (JEG-1762 prefetch) and races
`E.ready` against `TradeValueProductData.detailFailed` — a Promise exposed by `product-data.js` that rejects when `fetchAsset`
exhausts all attempts and sets `status.failed = true`. Because `detailFailed` rejects immediately on the tab click when the prefetch
path has already failed, the error box appears within seconds instead of 60 s. No change to `curve-widget.js`.

Tests: `tests/test_learn_numbers_data_error.py` (registry `learn_numbers_data_error`, shard 1) covers two failures, a normal load
and a slow one:
1. Direct navigation to #numbers with the data file blocked (route abort) → error within 20 s.
2. Writing tab loaded first (JEG-1762 boot/prefetch path), then Numbers tab → error within 10 s of clicking Numbers.
3. Successful load → no error box shown.
4. The file held back for 5 seconds → no error box shown (proves error only fires on real failure).

### Verified (check named)
- Chromium headless shell 1243, python3.12 venv with pip `playwright`, `CHROMIUM_PATH`, `RENDER_TESTS_REQUIRED=1`, after `make sync`:
  `python -m unittest tests.test_learn_numbers_data_error` passes with the fix.
- Probe before the fix: the error box stayed hidden for 55 s and showed at 60 s with "The value engine did not load."

### Claimed, not confirmed
- `tests.test_learn_engine_parity -k test_numbers_match_engine` fails the same way (146 mismatches) with and without this change in
  this container, so it is not caused by the fix; not diagnosed (likely local-only data). Not run: `make test-core`, the PR gate,
  the 12-combo sweep, and the live-site check. A data file other than `comparison-sources-data.json` that fails outside
  `product-data.js`'s tracked fetches (for example history weeks) is not covered.

### Follow-up: a retry makes a new request (JEG-2201)
`FETCH_SHARE_SHIM` (`pipelines/build_v2_page.py`) lets every script on a page share one download per `.json` file. It also handed a
broken response to every retry, so `fetchAsset`'s three attempts were really one. A request is now dropped after an HTTP error, a
network error, a connection cut partway through the file, or a caller's timeout, and the next one skips the browser cache.
Test: `tests/test_fetch_share_shim.py` (shard 1), on a real server that breaks the first request; four of its seven fail on the old shim.
Limit: a hang or stall is only noticed at the 60 s attempt limit, and `ddf-engine.js` gives up at 60 s too, so Learn > Numbers still
shows its error until a reload in that case. JEG-2205 fixed that (`2026-12-25-jeg2205-hung-data-file.md`).
