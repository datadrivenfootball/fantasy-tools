## 2026-12-24 - JEG-2163 Public launch checks: tool names, unset addresses, bare private address

Ticket JEG-2163, branch `claude/jeg-2163-launch-checks`, base `origin/main` f76d025bf (PR #2777 merged today).

### Four fixes

**Fix 1: prompt tool names**
`config/public_build/prompts/ai-prompt.txt` and `ai-prompt-short.txt` referenced `find_trades`,
`find_trades_league`, `risers_fallers`, and `audit_values` — none of which exist in the public MCP server
(`PUBLIC_TOOL_NAMES` in `supabase/functions/mcp/public-text.ts`). Rewrote Step 0 checklist, Step 5 (Trade
Recommendations: use `trade_targets` + `compare_trade` + `get_values` instead of `find_trades`), and Step 7
(Values: dropped `risers_fallers`) to use only the seven public tools. The private `app/next/*.html` pages
(which carry the full private prompt behind `<private>…</private>` fences) are unchanged.

New test `tests/test_public_tool_names.py`: reads `PUBLIC_TOOL_NAMES` from the TypeScript source, checks both
source prompt files and the built `dist-public/ai.html` and `dist-public/connect.html` for private tool names.
Registered in `tests/registry/public_tool_names.txt` (shard 2).

**Fix 2: launch mode for unset addresses / bracket placeholders**
Added `--launch` flag to `pipelines/public_privacy.py`. Running `python3 pipelines/public_privacy.py dist-public --launch`
now fails (exit 1) if any of `site_url`, `tool_url`, `skill_url`, `values_url` is null in
`config/public_build/manifest.json`, or if any built file contains a bracket placeholder like
`[public DDF tool address]`. Normal PR builds (no `--launch`) keep passing with addresses unset.
Documented as step 4 (pre-launch required step) in `docs/public-build-spec.md`.

New tests in `tests/test_public_privacy.py` class `PublicPrivacyLaunchMode`: bracket placeholder fails,
unset `site_url` fails, clean dir with all addresses set passes, CLI `--launch` flag gives non-zero exit.

**Fix 3: no-tools step uses site_url placeholder**
In both prompt files, the NO-TOOLS MODE "send me to connect.html" line now reads
`{{public.site_url}}/connect.html`. When `site_url` is unset the placeholder renders as
`[public site address]/connect.html` — sensible (the user knows what to fill in). When set, it
renders as the full URL. The `--launch` check catches any remaining placeholder before deploy.

**Fix 4: bare private domain flagged**
Added `r"ddf\.galleryparkholdings\.com"` to `BANNED_PATTERNS` in `pipelines/public_privacy.py`.
The `https://` form was already caught by `url_findings` (host not in `ALLOWED_HOSTS`); the new entry
catches plain-text occurrences (no protocol prefix) and uppercase variants.

New tests in `tests/test_public_privacy.py` class `PublicPrivacyPrivateDomain`: bare domain fails,
uppercase fails, https URL form fails, clean text passes.

### Checks run
- `python3 pipelines/build_public_site.py --dist ~/code/fantasy-tools/dist --cells ppr-12-sf0-q1w2f1-b7` — OK
- `PUBLIC_BUILD_REQUIRED=1 python3 -m unittest tests.test_public_site_render` — 34 tests OK
- `python3 pipelines/public_privacy.py dist-public` — TOTAL 0
- `python3 pipelines/public_privacy.py dist-public --launch` — exit 1, 60 findings (all bracket placeholders; addresses unset in manifest, correct for a PR build)
- `python3 -m unittest tests.test_public_privacy` — 99 tests OK
- `python3 -m unittest tests.test_public_tool_names` — 4 tests OK
