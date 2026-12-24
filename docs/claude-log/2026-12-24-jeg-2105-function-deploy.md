## 2026-12-24 - get-values and mcp deployed (JEG-2105)

Contract: Jeremy, 2026-12-24: "A" (deploy both). The running `get-values` (v26, 2026-11-22) predated JEG-2081, so an
unlisted projection was skipped instead of counting 0, and 7 to 22 players per setting differed from the site.

### Verified (check named)
- Before: v26 and v43 sources, saved with `supabase functions download --use-api`, equal commits 3c2489986 and
  21052cb31. Live v26 against main's code on the site's data at 06:03 CT: 7 to 22 of 694 values differ in 6 settings.
- Deploy at 07:17 CT with `supabase functions deploy <name> --no-verify-jwt --use-api` from main a3fe9f552:
  `get-values` v27, then `mcp` v44. `supabase functions list`: both ACTIVE, verify_jwt false.
- `get-values` after: 0 differences from main's code in 11 requests, one of them a refused week. Its top 25 for PPR,
  12 teams equal the live Values page.
- `mcp` after: the same 11 tools. Calls to 9 of them equal main's code run locally under Deno 2.6.9, and `get_values`
  and `get_player_value` give the site's numbers.

### Claimed, not confirmed
- A rollback was not needed or tried. The saved sources are on the Mac in `~/ddf-function-rollback/2026-12-24`.
- `deno check` reports 4 type errors in `mcp`, the same 4 as in 21052cb31. They do not stop the deploy.
- `get-values-public` and `mcp-public` are not deployed.
