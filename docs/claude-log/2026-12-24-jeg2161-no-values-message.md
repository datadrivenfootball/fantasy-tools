## 2026-12-24 - A league with no values says so on the public build (part of JEG-2161)

Contract: the public build ships values for 1,728 league setups. For any other lineup (3 QB, say) the engine was
`unavailable` with no message, and every page that shows values was empty or untrue: Values "No players", Team "0.0",
Partners "No position lines up" for all 11 teams, Trade & Waiver Recommendations "Other teams' rosters are not populated",
Explore "Add your league first". Now all eight pages that show values (Values, Trade & Waiver Recommendations, Build a
Trade, Team, Explore, Partners, Waivers, Learn's numbers) say "We do not have player values for this league setup: 12 teams,
3 QB, ... 7 bench." with a link to League settings, and those parts are hidden. How it works: `docs/public-build.md`,
"A league with no values". The server that prices these leagues (`op=cell`) is the ticket's second PR.

Also fixed on the way, public build only: a data file that failed to load left the engine `working` for good; it now says the
values did not load. Learn kept its error on screen after going back to settings that have values.

### Verified (check named)
One-cell public build (ppr-12-sf0-q1w2f1-b7) of site build tv-20261216-1951-ea030aadd, headless Chromium.
- `tests.test_public_site_render`: 12 passed. The eight new tests cover the message on all eight pages at 1280 and 375 px (text,
  link, no sideways scroll, no banned name), a priced league showing none, working then values, files that do not load, and
  Learn recovering, changing QB on Values and back, and one announcement per message. With main's page sources the first
  six fail; the other two came with the review fixes below. Three single breakages (failed grid file not reported, Learn not
  reloading, empty parts not hidden) each fail the test meant for it.
- `tests.test_public_build`: 29 passed, 1 skipped. The skipped one, `test_private_output_unchanged_since_base`, passed in a
  second run with `PUBLIC_PRIVATE_BASE=$(git merge-base origin/main HEAD)`: each private file's output equals main's. At the
  first head (30bbb8502) it failed on `ddf-engine-public.js`, a file the private site never ships; the test now skips that file.
- `pipelines/public_privacy.py dist-public`: TOTAL 0. `build_public_site.py --counts`: every count matches its pin.
- `test_public_engine_parity`, `test_public_data_schema`, `test_public_build_why`, `test_jeg2063_ddf_projection_fallback`,
  `test_jeg2098_missing_projection_text`, `test_jeg2102_basis_text`: pass.
- `test_public_copy_no_vorp`: one failure, "old pill back". Not from this change: the case patches `**/v2/`, but the shell
  it opens has been `/v2-app.html` since JEG-1539, so the patch is never served. It needs its own ticket.

- Independent review (Opus agent) of 30bbb8502 asked for changes. Fixed, and the new checks fail without the fixes: Values said
  "Every value on this page is recomputed" with no values on the page; Learn's head line still named the earlier league;
  "Working out the numbers" was announced twice on a slow load; one test could fail on a slow load; the claim above.
- Second review (of 38f57ee45): the message hid the QB pool note, which JEG-1622 requires on the public Values page at 3 QB.
  The note and the three Values tabs now stay, and the message sits below Find a player so that page order is unchanged.
  `tests.test_jeg1622_qb_pool_warning`: 11 passed (12 failures at 38f57ee45). The hidden "ready" line is no longer rewritten.

### Claimed, not confirmed
- Two review points wait for the ticket's second PR, which gives these leagues values: a shared Learn link to such a league
  points the reader at their own League settings, and League settings says the last QB starters "are priced low".
- A screen reader reads the message: the element is `role="status"`, in the page and empty before the text arrives. No screen
  reader was run.
- The full-grid public build was not run on the Mac; GitHub's `preview` builds it.
- The `test_public_copy_no_vorp` failure was read from the code, not reproduced on a build of main.
