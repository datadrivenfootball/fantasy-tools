## 2026-12-24 - Values for leagues outside the grid, from the public endpoint (part of JEG-2161)

Contract: `get-values-public` answers `?op=cell` with one league's table in the `data/<cell>.json` shape, and the public
pages ask it for any lineup that has no file. The address (`addresses.values_url` in `config/public_build/manifest.json`)
is null, so today no request is made and PR A's message stays. **Merging deploys no function and turns nothing on.** Going
live takes a function deploy and then the address, both with Jeremy's yes.

- One function makes the table for both: `supabase/functions/get-values/public-cell.ts`, used by
  `pipelines/answer_tables.cjs` (the shipped files) and by `op=cell`.
- What is refused, week and basis rules, limits: `docs/public-endpoint.md`, "op=cell". What the page shows when:
  `docs/public-build.md`, "A league with no values".
- Not priced, because the pipeline does not take them: team counts other than 8, 10, 12 and 14, and leagues with no FLEX.
  `mapLeague` would price the nearest league it knows instead, so `op=cell` refuses them.
- Review points from PR A: a shared Learn link to a league with no values does not send readers to their own settings, and
  "Trace any number" returns to their league. The QB note says "The last starters are priced low" only with values.

Independent review of 3b59c89bb asked for four changes, all in the page (the server code is unchanged):
- **League settings could replace the reader's league.** `DDF.engine.ready` waits for the table, so the form held the
  built-in half PPR, 1 QB league for up to 15 s, and Continue saved it. A grid league's own file on a slow connection did
  the same (saved PPR became half PPR). Now the form fills from `leagueReady`, which does not wait for a table, and it is
  closed until then. `ready` keeps its meaning, so the pages that draw values are not drawn empty first.
- **No player suggestions during the wait** on Edit teams and Paste my league: same cause, same signal.
- **The late-answer guard had no test.** Now covered, for a late table and a late failure.
- **A K or DEF change during a request asked again.** The request in flight is kept.
- Found on the way: Team was blank during the wait (its content is hidden until the league is ready, the message with it);
  a change made before the site files arrived was saved onto the built-in league; names asked for too early stayed empty.

The re-review of b7eb758ee found one bug and one display point, both fixed:
- **With site storage blocked, no page with values worked.** The engine now reads the saved league while its script loads, and
  that read threw, so `DDF.engine` was never made. Reads take the store by name and are guarded, also in `ddf-league.js` and
  `site.js` (public site only). All 11 pages that load the engine now work with the standard league. League settings says
  "This browser is blocking site storage, so changes here will not carry over to other pages." If the engine script itself
  does not load, it says that the league did not load instead of staying on "Loading your league settings".
- **The locked settings form is dimmed** after the same 400 ms as its message.

### Verified (check named)
Site build tv-20261216-1951-ea030aadd with the current engine files, one-cell public build, headless Chromium.
- `tests/node/public_endpoint_check.mjs`: ok. `op=cell` equals the shipped file byte for byte at 4 grid leagues; 4 leagues
  outside the grid, 13 refusals, limits and missing files. 12 single breakages of the server code fail it. A 13th (DDF Value
  rounded to 1 decimal) does not, since both sides share the code; `public_engine_parity_check.cjs` catches that one.
- `answer_tables.cjs` before and after the move, 47 grid leagues, public and private profiles, charts and projections
  bases: byte-identical. 170 leagues sampled across the ranges on both bases: schema, fingerprint, linear-fit and
  source-name checks clean.
- `tests.test_public_endpoint_privacy` against main's merge base: 6 passed; private `get-values` and `mcp` replies unchanged.
- `tests.test_public_site_render`: 32 passed. 12 single breakages of the page code at 3b59c89bb each fail the test meant for
  it. Of the 9 tests added after the review, 8 fail on pages built from 3b59c89bb; `test_a_late_table_for_the_league_before`
  passes there (the guard existed) and fails with either half of the guard removed. Each of the other fixes was also removed
  on its own, and its test fails. In `test_value_pages_fill_in_after_a_late_answer` only Team fails on 3b59c89bb: the other
  seven pages, find and waivers included, already filled in late. The three tests added after the re-review fail on pages
  built from b7eb758ee, and with the league guard, the `site.js` guard or the dimming removed.
- `tests.test_public_build` at the committed head with `PUBLIC_PRIVATE_BASE` set: 32 passed, private pages equal main's.
- `tests.test_jeg1622_qb_pool_warning` with `PUBLIC_BUILD_REQUIRED=1`: 11 passed, normal and public site.
- `test_public_privacy`, `test_public_build_gate_bites`, `test_public_data_schema`: 103 passed. `public_privacy.py
  dist-public`: TOTAL 0. `deno check` on both functions: clean.
- QB note: 3 QB at 12 teams, PPR, projections basis: the last five of 36 starters at 22.8, 20.5, 14.5, 12.5 and 9.5; the
  first at 60.7.

- GitHub's shard 5 failed at `3bce97e29`: `test_edit_league` requires every storage key to be cleared or kept by Start fresh, and
  League settings' storage check writes and removes `ddf.v2.storage-check`. The test now lists it as a probe. `test_edit_league`: 9 passed.
- The rest of shard 5 passed on the Mac. `test_search_players_universe` passes on the gate's frozen data and fails on today's: with
  only projections current, an unlisted player counts 0 (JEG-2081), where the test expects none. Main does the same.

### Claimed, not confirmed
- With storage blocked, "clear my league" (`site.js` `wipe`) still throws on its click. It has nothing to clear then, and it
  is not on the load path, so it is unchanged. Read from the code.
- The private site's League settings page fills its form from the same `ready`, so a save before the engine loads may
  replace a league there too. Read from the code, not reproduced, and not changed here.
- Nothing was deployed, so response time, memory and cross-origin calls on Supabase were not measured. The page's 15 s
  limit is a judgement, not a measurement.
- The rate limits are per function instance (JEG-1061), so they are a soft guard against many new leagues at once.
- The full-grid public build was not run on the Mac; GitHub's `preview` builds it.
