## 2026-12-24 - QB pool note on the Values page (JEG-1622, PR #2773)

Contract: when QB slots x teams is above 32, the Values page readers see shows the same short note Settings shows (Jeremy,
2026-11-11: show a warning, keep values as computed). No value or engine change.

### What went wrong first
The first version (heads `29d28d0cc` to `6b3836689`) put the note in the retired v2 shell (`app/v2/shell.html`, `v2.js`,
`v2.css`). That shell is built only to `build/v2/index.html`, which tests open as `/v2-app.html`; no published page loads
`v2.js`. The test and the screenshots the lead approved were of that shell, so both passed while the live page had no note.
The independent review caught it. **The Values page readers see is `app/next/values.html`** (`ROOT_PAGES` in
`pipelines/build_root_pages.py`). A test of a page must open its published address, not `V2_URL`.

### Now
- The v2 shell files and the script injection in `build_v2_page.py` are back as on main.
- `app/next/values.html`: one line under the league settings chips and Customize, above Find a player, so it shows on all
  three tabs. It uses the page's `.notice` style, like the projections notice. While empty it has no height or margin.
- The text comes from `app/v2/qb-pool-note.js`, which Settings also uses. It ships with both sites (the copy list in
  `build_v2_page.py`, `v2_files` in `config/public_build/manifest.json`).
- It reads `DDF.engine.settings()` after `DDF.league.ready` and on every engine change, so it follows a saved, edited,
  linked or imported league. Waiting for the link means a saved league's note is never read out before a link's league.
- On a phone, the open Customize panel covers the note, as it covers everything below it; the note shows when it closes.

### Verified (check named)
- `tests.test_jeg1622_qb_pool_warning` (11 tests, OK). It opens `/values.html` as published, on the normal site and on a public
  site it builds itself, at 1280, 768 and 375 px. 3 QB at 12 and 14 teams show the note: on the first screen, painted and not
  covered. 2 QB and 1 QB at 12 teams show nothing. Every other element keeps its size and order; those below the note move
  down by one amount. No sideways scroll, page error or 404. Also: an edit in Customize, a shared link, an imported league.
- The same module against the sources of `main` and of `6b3836689`: 24 failures on each, all "the page has no note element",
  in both builds. The checks also catch a gap left by the empty note, a covered note and a note off the first screen.
- `make sync-public`, then `pipelines/public_privacy.py dist-public`: 0 findings. With `PUBLIC_BUILD_REQUIRED=1`:
  `tests.test_public_site_render` 2 OK; `tests.test_public_build`, `test_public_build_why` and `test_public_privacy` 119 OK, 1
  skipped (`test_private_output_unchanged_since_base` needs `PUBLIC_PRIVATE_BASE`).
- 13 neighbouring modules, 131 tests: 4 fail, and the same 4 fail on `main` with today's data (no player has a CBS number this
  week): 3 in `test_values_chart_fullscreen_render`, 1 in `test_values_page_engine_parity`.
- In the public class a public build that fails to build is a skip, not a failure, unless `PUBLIC_BUILD_REQUIRED=1`: the
  registry also runs before a live deploy of the normal site. The gate's own public step fails on it.
- Found on the way: a Sleeper league cannot load on the public site (JEG-2157, also on main), so the public import check uses
  a pasted league.

### Claimed, not confirmed
- The full gate on the pushed head. Nothing is merged, so the live site does not show the note yet.
- A real screen reader. The test checks that the `role=status` text changes once per change of message.
