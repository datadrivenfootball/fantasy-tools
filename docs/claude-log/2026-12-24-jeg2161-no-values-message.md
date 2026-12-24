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
- `tests.test_public_site_render`: 10 passed. The six new tests cover the message on all eight pages at 1280 and 375 px (text,
  link, no sideways scroll, no banned name), a priced league showing none, working then values, files that do not load, and
  Learn recovering. With main's page sources all six fail. Three single breakages (failed grid file not reported, Learn not
  reloading, empty parts not hidden) each fail the test meant for it.
- `tests.test_public_build`: 29 passed, 1 skipped. The skipped one, `test_private_output_unchanged_since_base`, passed in a
  second run with `PUBLIC_PRIVATE_BASE=$(git merge-base origin/main HEAD)`: each fenced file's private output equals main's.
- `pipelines/public_privacy.py dist-public`: TOTAL 0. `build_public_site.py --counts`: every count matches its pin.
- `test_public_engine_parity`, `test_public_data_schema`, `test_public_build_why`, `test_jeg2063_ddf_projection_fallback`,
  `test_jeg2098_missing_projection_text`, `test_jeg2102_basis_text`: pass.
- `test_public_copy_no_vorp`: one failure, "old pill back". Not from this change: the case patches `**/v2/`, but the shell
  it opens has been `/v2-app.html` since JEG-1539, so the patch is never served. It needs its own ticket.

### Claimed, not confirmed
- A screen reader reads the message: the element is `role="status"`, in the page and empty before the text arrives. No screen
  reader was run.
- The full-grid public build was not run on the Mac; GitHub's `preview` builds it.
- The `test_public_copy_no_vorp` failure was read from the code, not reproduced on a build of main.
