## 2026-11-30 - JEG-1762 Learn page (/learn) loads too slowly

Contract: measure why /learn is slow on a cold load and make its text render fast, with the engine and its data
loading after the text or on demand. No content, wording or element changed.

### Verified (check named)
- Cause, measured with `tools/perf/learn_load.py` (Playwright + CDP, cold, cache off, local gzip server of
  origin/main's `make sync` dist, median of 3): learn.html carried the whole value engine although only How we get
  our numbers reads it. HTML 1.24 MB raw / 119 KB gz, of which the players-data island is 1.13 MB; 6 engine scripts
  and 6 head preloads of engine data (comparison-sources-data.json 215 KB); 620 KB compressed in all; 1.5 s of long
  tasks on the phone profile. The Writing script waited for DOMContentLoaded (so for every engine script), then
  fetched posts.json and the post in turn. Writing text: desktop 0.74 s, phone 4.1 s. Live site run: phone 5.1-5.4 s.
- After (same harness, branch dist): Writing text desktop 0.36 s, phone 1.29 s; 13 requests / 244 KB instead of
  25 / 620 KB; phone long tasks 1.5 s -> 0.3 s. A direct `#numbers/pie` link: desktop 1.02 -> 1.09 s, phone 5.59 -> 5.65 s.
- Trade-off measured: opening How we get our numbers after the Writing tab has loaded (hash change, no hover warm-up)
  takes desktop 0.05 -> 0.79 s, phone 0.14 -> 3.7 s, because the engine now loads then (the tab shows its
  "Working out the numbers" status meanwhile).
- `tests/test_learn_load_budget.py` (registry shard 1) passes on the branch and fails 3/3 against origin/main's dist.
- Existing suites run on the branch: test_build_root_pages, test_engine_data_preload, test_next_preview,
  test_build_swap_routes, test_jeg1393_r7_wording, test_learn_engine_parity, test_jeg1557_mobile_connect,
  test_jeg1595_mobile_menu, test_analytics_privacy, test_live_page_synthetic (RENDER_TESTS_REQUIRED=1): 105 OK,
  1 skipped (test_live_page_synthetic needs tests/rendered_gate's npm install, not present here).
- Smoke (Playwright): Writing index, manifesto, Numbers tab click (pie and health checks render), glossary deep
  link; no console errors; each engine data file fetched once, by its preload.
- Found and fixed while testing: the engine's dataset-health inline script waits for DOMContentLoaded, then reads
  TradeValueProductData; run before the engine scripts it threw "Source freshness is unavailable"
  (test_jeg1393_r7_wording caught it). boot() now runs each inline script after the scripts before it; passes 3/3.

### Claimed, not confirmed
- The live site gains about the same as the local runs (not deployed; Cloudflare serves br, the harness gzip).
- `tests/rendered_gate/gate.mjs`'s root-page error sweep stays clean (not run locally; the smoke saw no page errors).

## 2026-11-30 - JEG-1762 follow-up: engine loads in the background (Jeremy chose B)

Contract: Jeremy, 2026-11-30, option B: once the Writing text is showing, load the engine in the background on every
device so How we get our numbers opens at once, keeping the first-text gain.

### Verified (check named)
- `tools/perf/learn_load.py`, origin/main vs branch, medians of 3: Writing text desktop 724 -> 327 ms, phone
  4123 -> 1329 ms; engine ready with no tab interaction desktop 1016 -> 1114 ms, phone 5486 -> 5748 ms; opening
  `#numbers/pie` after that 29 -> 14 ms (desktop), 135 -> 59 ms (phone).
- `tests.test_learn_load_budget` (rewritten browser test): no engine file requested before the Writing text; the
  engine and numbers load on their own; the tab then opens without its loading status; each engine script and data
  file fetched once. With the 10 Learn and builder modules, RENDER_TESTS_REQUIRED=1: OK (1 skip, npm install).

### Claimed, not confirmed
- A reader who opens the tab before the background load finishes waits for the rest (same as the on-demand path).

## 2026-11-30 - JEG-1762 review fixes (#1632 REQUEST_CHANGES)

Contract: fix the review's two findings on the async render.js failure path and the unused preloads.

### Verified (check named)
- render.js blocked (Playwright route abort): the Writing error box shows; `test_render_js_failure_shows_the_error`
  fails on 0bd826086 and passes now (the window load event is the backstop when the error fired before the listener).
- The template's engine data preloads are now fetched by boot() through the fetch-share shim: throttled phone run
  (1.6 Mbps, 150 ms, 4x CPU) shows no console warning and each data file fetched once; the dataset health box fills
  ("9 curves"); the budget test now waits for it to fill and checks no preload link is left.
- test_learn_load_budget + the 10 Learn and builder modules, RENDER_TESTS_REQUIRED=1, python3.12: OK (1 skip).
