## 2026-12-23 - Public get-values endpoint and AI tool, code only (JEG-1906)

Contract: `get-values-public` and `mcp-public` answer from the same pipeline as the private functions but return only
the allowed public fields. PR #2664, merged as 93590ce9a. **Neither function is deployed**; that needs Jeremy's yes.

### Verified (check named)
- `tests/test_public_endpoint_privacy.py` (registry, shard 4): 45 recorded replies pass the privacy scan and an explicit
  field allowlist; seeded bad variants fail; three cells match the public grid.
- Private answers byte-identical to main at f5b506cef: 22 get-values requests, 14 AI tool calls, 67 HTTP requests. That
  comparison now runs on request (`PRIVATE_ENDPOINT_BASE=<ref>`).
- `preview` and `v2-render` green, independent review approved. Live site deploy 93590ce9a succeeded.

### Claimed, not confirmed
- The Deno runtime: the checks run the functions' code under Node.
- Before any deploy, confirm `DDF_PUBLIC_API_URL` points at `get-values-public`.
- `supabase/functions/mcp/public-text.ts` says several weekly value lists have stopped publishing. It must change
  together with `config/public_build/market_basis.json` when charts return.
