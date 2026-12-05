## 2026-12-04 - Desktop menu render guard: listen backlog 128 (part of JEG-1852)

Contract: find why `tests.test_v2_desktop_menu_render.test_guard_fails_on_broken_builds` timed out on random
mutations (main red in test-core), fix the cause, and keep every mutation failing the checks.

Root cause: the module serves the page through `_served()` in `tests/test_v2_phone_weight_render.py`, a
`ThreadingTCPServer` with Python's default listen backlog of 5. The guard serves each mutated v2.js / v2.css through
`page.route`, and Playwright turns Chromium's cache off whenever a route is registered
(`Network.setCacheDisabled`, `crNetworkManager.js`). So each of the 22 deep-link reloads per mutation refetches
~50 files at once. On a busy machine the server resets some of those connections; when the reset file is v2.js or a
script the engine needs, `window.TradeValueV2` is never set and the 40 s wait at line 199 times out. Which mutation
it hits is random. The clean run (`test_desktop_menu`, no route) keeps its cache and was not affected. Same cause as
JEG-1840; this is the narrow fix for the servers this module uses (JEG-1841 covers the rest).

Fix: `_served()` uses `_Server` (`request_queue_size = 128`, the macOS cap). New `test_server_listen_backlog`
records the backlog `_served()` passes to `listen()`.

### Verified (check named)
- Repro on origin/main f1ad5b6ae, solo: 1 error ("menu wider than the screen", a CSS-only mutation), line 199,
  `Page.wait_for_function: Timeout 40000ms`.
- Instrumented probe (requestfailed listener), CSS mutation, 6 runs at backlog 5: connection resets in 4 runs
  (up to 37 scripts in one reload, v2.js among them); 1 timeout, page stuck on "Pricing every source".
- Interleaved A/B, 12 runs: backlog 5 gave 11 resets and 1 timeout in 6 runs; backlog 128 gave 0 and 0 in 6 runs.
- Playwright driver source: `_updateProtocolRequestInterceptionForSession` sends `Network.setCacheDisabled`
  with `cacheDisabled: enabled`.
- `test_server_listen_backlog` fails without the fix ("listen backlog [5], want >= 128") and passes with it.
- Module passed 2 runs in a row on the branch (3 tests OK, 271 s and 269 s) at load averages 14-20.
- Runner logs: the module passed in PR gates at 05:15Z, 09:30Z, 16:05Z and 17:45Z on 2026-12-04 and errored at
  11:12Z and 13:39Z, so this is load-dependent flakiness, not a commit that broke it.

### Claimed, not confirmed
- The other four modules that import `_served` (phone tap targets, hamburger nav, topbar notice, phone source
  links) only gain the larger backlog; their own results are in the PR gate run.
