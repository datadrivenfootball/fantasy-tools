# Public values endpoint and AI tool (JEG-1906)

The public twins of `get-values` and `mcp`. Spec: `docs/public-build-spec.md` section 6 (Jeremy's picks 4A and 5A,
2026-11-27). Their replies never name an input: no source keys, names, counts, families or reasons, in a field or in
any message. The private functions answer exactly as before.

**Deployed 2027-01-01** (JEG-2401, Jeremy: "A. Yes, set it up"). Each later deploy still needs his yes. `supabase/config.toml`
lists both with `verify_jwt = false` (like `get-values` and `mcp`), so a deploy needs no flag. Readers reach them as
https://public.galleryparkholdings.com/api/values and `/mcp` (`docs/public-build.md`, "Publishing"). The function setting
`DDF_PUBLIC_SITE_URL` holds the site's address for links and attribution.

Measured live 2027-01-01: a league outside the grid takes 0.7 to 1.2 s alone and up to 1.8 s with three at once. Five at
the same moment stopped the worker (HTTP 546), so the site's proxy asks again, twice at most.

## Layout

| Path | What |
|---|---|
| `supabase/functions/get-values/handler.ts` | The shared core (was `index.ts`): `createHandler(profile)`. Each call keeps its own bundle cache, rate buckets and answer cache, as one import of the old `index.ts` did, so tests that import `index.ts?copy=N` still get a fresh instance. |
| `supabase/functions/get-values/index.ts` | `Deno.serve(createHandler("private"))`. |
| `supabase/functions/get-values-public/index.ts` | `Deno.serve(createHandler("public"))`. |
| `supabase/functions/get-values/public-profile.ts` | The public field projection, refusals and error text, and the Agreement and Market Consensus rules the grid uses too. |
| `supabase/functions/get-values/public-cell.ts` | One public table (the grid's files and `op=cell`) and the `op=cell` request reader. |
| `supabase/functions/mcp/server.ts` | The shared MCP server (was `index.ts`): `createMcpHandler(profile)`. |
| `supabase/functions/mcp/index.ts`, `supabase/functions/mcp-public/index.ts` | The two entries. |
| `supabase/functions/mcp/public-text.ts` | The public tool names, explain topics and server instructions. |
| `supabase/functions/mcp/public.ts` | The public `tools/list`: the private schemas, copied, with input and platform names rewritten. |

The public profile is a field projection of the private answer: the same bundle, league mapping, week plan and
pipeline run, then `publicBody()` keeps only listed fields. A field the private answer gains later stays out of the
public one until someone adds it to `publicBody()` and to the test's allowlist.

## get-values-public

Reply (success), every key: `attribution`, `as_of`, `setting{scoring, teams, superflex}`, `league_custom`, `week`,
`default_week`, `weeks`, `value_context{overrides, overrides_applied, overrides_not_priced}`, `ddf_basis`,
`ddf_basis_note`, `players[]`,
`bench_share{QB, RB, WR, TE, overall}`, and with `include=prior` `prior_week`, with `include=series`
`series{ddf_value{<player_key>: value}}`.

Per player: `player_key`, `name`, `pos`, `value` (DDF Value, 1 dp), `tier`, `override` and `pipeline_value` (when the
caller overrides him), `injury{status, label, level, body}`, `agreement` (`high`, `medium`, `low`),
`market_consensus` (1 dp, null with fewer than 2 current projection inputs), and with `include=prior` `prior`
(last week's DDF Value, 1 dp, or null).

- `ddf_basis` is `charts` or `projections`, as in the public `grid.json` (JEG-2063). On projections, `ddf_basis_note` is the
  public site's own sentence (or, for a week asked for that is not the default, one about that week) and the AI tool prints it under the settings line; otherwise it is null. The private
  `ddf_sources` never ships.
- `attribution` is "Data Driven Football values", plus the public site's address once `DDF_PUBLIC_SITE_URL` is set.
- Agreement and Market Consensus are the public grid's own functions (`public-profile.ts`, which `answer_tables.cjs`
  imports; `docs/public-data.md`). The node check holds the endpoint equal to `publicTable` at three cells:
  DDF Value, tier, Agreement, Market Consensus, prior and bench share, player for player.
- `bench_share` is a percent at 1 dp, as the grid ships it (`docs/public-data.md`, call 3), not the private share.
- Refused (400) before anything loads: `basis`, `split`, and any `include` but `series` and `prior`. `league.split`
  and `league.basis` get the same 400 as the top-level fields (review of #2664: `mapLeague` reads `league.split` as
  `setting.ddf_split`, so it picked inputs; nothing reads `league.basis` today). The other league fields (scoring,
  teams, roster, bso, shares, weeks, inj, conf) are the caller's league, not a choice of inputs. Error texts name
  no input: a week with no values lists the weeks there are, an unreadable `ov` says what `ov` takes, and a failure
  inside the function is `{"error": "internal error"}` with no message.
- CORS is `*` with no credentials. Rate limits and the answer cache are the private ones; log events are
  `get_values_public.compute` and `get_values_public.rate_limited`.
- `op=cell` is a separate answer: next section.
- Data path: it reads the private site (`DDF_SITE_ORIGIN`) like `get-values`, never the public site. Q6 A (a private
  storage bucket) replaces this for both functions later.

## op=cell: one league outside the grid (JEG-2161)

`GET ?op=cell&scoring=ppr&teams=12&qb=3&rb=2&wr=2&te=1&flex=1&superflex=0&bench=7[&week=15][&ddf_basis=charts]`

The reply is the public site's `data/<cell>.json` document (`docs/public-data.md`), same keys, fields and rounding.
`supabase/functions/get-values/public-cell.ts` makes it, and `pipelines/answer_tables.cjs` writes the grid's files with the
same function, so for a league inside the grid the reply is the shipped file byte for byte. `cell` is the grid id; with RB
or TE spots other than 2 and 1 it names them (`ppr-12-sf0-q1r3w2t2f1-b7`), so it is never a grid id.

| Status | `code` | When | The page |
|---|---|---|---|
| 200 | | the table; `Cache-Control: public, max-age=300` | its values |
| 400 | `invalid_request` | a parameter is missing, repeated, unknown, or out of range | no values for this league |
| 422 | `league_not_priced` | the pipeline threw, gave an odd table, or priced nobody above 0 | no values for this league |
| 409 | `week_differs`, `basis_differs` | the endpoint is on another week or DDF Value basis than the page's `grid.json` | did not load |
| 429 | | over 30 requests, or 10 new leagues, a minute | did not load |
| 503 | `not_ready` | a site file the values depend on did not load | did not load |

- **Ranges are the pipeline's own** (`league.ts`: 8, 10, 12 or 14 teams; QB, RB, WR, TE and FLEX 1 to 5; SUPERFLEX 0 to 2;
  BENCH 0 to 14). `mapLeague` moves anything else to the nearest league it knows (16 teams to 12, no FLEX to 1), which would
  be another league's values under this one's name, so it is refused before anything loads.
- **Extreme lineups inside the ranges are priced.** More starters than priced players at a position is not an error: the
  grid already has it (14 teams, 2 QB, 2 superflex). 170 leagues across the ranges passed the schema, fingerprint and
  linear-fit checks on both bases (2026-12-24).
- **Week and basis.** The site is rebuilt on its own schedule, so it can be on another build than the endpoint. The same
  week on another build is accepted: the values are for the right week and at most a build newer. Another week, or the other
  basis (the page's notice would be wrong), is refused; the page also compares the reply's `week` itself.
- **Missing files.** Lineup parameters, the week history, or a saved week the run reads: without one the values would come
  out different and look fine, so the answer is 503.
- GET only, no request body. A priced league is kept 5 minutes (6 per instance), a failed one too, so repeats cost no run.
- The page's side is in `docs/public-build.md`, "A league with no values".

## mcp-public

- Tools: `get_values`, `get_player_value`, `trade_targets`, `compare_trade`, `read_state`, `make_state`, `explain`.
  Any other name is "unknown tool".
- It prices through `get-values-public` (`DDF_PUBLIC_API_URL`, default `SUPABASE_URL/functions/v1/get-values-public`).
  It reads the state codec and paste reader from `DDF_SITE_ORIGIN`, and loads no finder or page modules.
- `get_values` and `get_player_value` show Agreement and Market Consensus. `compare_trade` refuses `by_source`. Results
  carry `week`, `default_week` and `weeks` only (no `sources_included` or `missing_sources`).
- Result links go to `DDF_PUBLIC_SITE_URL`; until it is set they start with the `[public site address]` placeholder,
  as the public pages do before launch.
- `explain` topics: `methodology`, `value_scale`, `scoring_formats`, `superflex`, `tiers`, `agreement`,
  `market_consensus`, `how_to_trade`. Methodology uses Learn's public glossary wording (`learn.gl.ddf-value`,
  `learn.gl.value-above-waivers`).

### Not yet public

These read per-input numbers and need a public version first. Each is a follow-up:

- `find_trades`, `find_trades_league`: the public finder judges the other team on Market Consensus (`finder.js`
  public fences, `MARKET_KEY = "perceived"`), and the trade Agreement band needs `op=agreement`.
- `op=agreement` (trade Agreement labels), spec section 6 (JEG-1993).
- `risers_fallers` (DDF Value series only, no disagreements) and `audit_values` (stays private).

The public AI prompts (`config/public_build/prompts/`) name only the tools in `PUBLIC_TOOL_NAMES`
(`tests/test_public_tool_names.py`, JEG-2163). Put a tool's name back when it ships here.

## Checks

- `tests/test_public_endpoint_privacy.py` (registry `tests/registry/public_endpoint.txt`):
  - the recorded replies in `tests/fixtures/public_endpoint/` (one per request and per tool, players trimmed to 40)
    pass `pipelines/public_privacy.py check_dir` and an explicit field allowlist (any key not on it fails, at any
    depth; `tools/list` must be exactly the public tools with only the public argument names);
  - with a built `dist/` (or `DDF_DIST`), `tests/node/public_endpoint_check.mjs` answers the same requests again,
    untrimmed, checks grid parity and the public address, and the fresh replies pass both checks;
  - `tests/node/private_endpoint_unchanged_check.mjs` runs `get-values` and `mcp` as they were at a commit you name and
    as they are now, on the same requests, and compares every byte. It is for a PR that must leave the private answers
    alone, so the gate does not run it: `PRIVATE_ENDPOINT_BASE=$(git merge-base origin/main HEAD)`.
  - seeded bad variants (an extra key, a source name, a private host, a platform next to a value) each fail.
- Refresh the fixtures: `node --experimental-strip-types --no-warnings tests/node/public_endpoint_check.mjs dist --out
  tests/fixtures/public_endpoint --trim 40`.
