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

### Verified (check named)
Site build tv-20261216-1951-ea030aadd with the current engine files, one-cell public build, headless Chromium.
- `tests/node/public_endpoint_check.mjs`: ok. `op=cell` equals the shipped file byte for byte at 4 grid leagues; 4 leagues
  outside the grid, 13 refusals, limits and missing files. 12 single breakages of the server code fail it. A 13th (DDF Value
  rounded to 1 decimal) does not, since both sides share the code; `public_engine_parity_check.cjs` catches that one.
- `answer_tables.cjs` before and after the move, 47 grid leagues, public and private profiles, charts and projections
  bases: byte-identical. 170 leagues sampled across the ranges on both bases: schema, fingerprint, linear-fit and
  source-name checks clean.
- `tests.test_public_endpoint_privacy` against main's merge base: 6 passed; private `get-values` and `mcp` replies unchanged.
- `tests.test_public_site_render`: 20 passed. 12 single breakages of the page code each fail the test meant for it.
- `tests.test_public_build` at the committed head with `PUBLIC_PRIVATE_BASE` set: 32 passed, private pages equal main's.
- `tests.test_jeg1622_qb_pool_warning` with `PUBLIC_BUILD_REQUIRED=1`: 11 passed, normal and public site.
- `test_public_privacy`, `test_public_build_gate_bites`, `test_public_data_schema`: 103 passed. `public_privacy.py
  dist-public`: TOTAL 0. `deno check` on both functions: clean.
- QB note: 3 QB at 12 teams, PPR, projections basis: the last five of 36 starters at 22.8, 20.5, 14.5, 12.5 and 9.5; the
  first at 60.7.

### Claimed, not confirmed
- Nothing was deployed, so response time, memory and cross-origin calls on Supabase were not measured. The page's 15 s
  limit is a judgement, not a measurement.
- The rate limits are per function instance (JEG-1061), so they are a soft guard against many new leagues at once.
- The full-grid public build was not run on the Mac; GitHub's `preview` builds it.
