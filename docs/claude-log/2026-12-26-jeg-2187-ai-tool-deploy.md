## 2026-12-26 - mcp deployed with the "this player" wording (JEG-2187)

Contract: Jeremy, 2026-12-26: "B" (write the AI tool's new wording and deploy it on its own). Code: PR 2855.

### Verified (check named)
- Before: the live v44 source, saved with `supabase functions download --use-api`, equals main c4a63fe19 in all 16 files.
  Against the merged code, 8 lines differ, in `tools.ts` and `public-text.ts`.
- Deploy at 15:36 CT with `supabase functions deploy mcp --no-verify-jwt --use-api` from main 406123533: `mcp` v45,
  ACTIVE, verify_jwt false. `get-values` stayed at v27.
- After: 24 live requests, sent before and after (every tool, Risers & fallers in 6 settings, 7 explain topics). Each
  reply is the same byte for byte once the old words are swapped for the new ones, and none says he, him or his.
- `tools/edge_drift_check.mjs`: OK, the same 11 tools and input fields as main.
- PR 2855: `preview` and `v2-render` passed on 01529ff38, which an independent Opus review approved.

### Claimed, not confirmed
- Two of the four changed `tools.ts` phrases came up live: "every trade chart has this player at 0" and "the team that has
  them". "No trade chart lists this player" and "N of M trade charts have this player at 0" did not come up this week.
- A rollback was not needed or tried. The saved v44 source is on the Mac in `~/ddf-function-rollback/2026-12-26`.
- `serverInfo.build` still says 3c2489986. It comes from the `DDF_BUILD_SHA` setting, which this deploy did not change,
  so the drift check prints "redeploy may be needed" although the live code is current.
- `mcp-public` is not deployed. Three of its recorded replies (`tests/fixtures/public_endpoint/mcp_explain_agreement.json`,
  `mcp_explain_methodology.json`, `mcp_initialize.json`) hold the old words until they are next recorded.
- The he/him/his check reads the AI tool's `.ts` files, not the site scripts it loads at run time (`movers.js` and five
  more). The review read those and found the words only in comments.
