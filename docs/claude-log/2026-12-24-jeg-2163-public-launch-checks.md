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

Steps 5 and 6 also stopped promising an Agreement band on a trade: the public `compare_trade` does not return one.
`get_player_value` gives a player's Agreement, and the prompts now say so.

`tests/test_public_tool_names.py` (`tests/registry/public_tool_names.txt`, shard 2) allows only the names in
`PUBLIC_TOOL_NAMES`. Any other snake_case word in a prompt fails, and so does any tool the private connector has and the
public one lacks. `tests/test_public_site_render.py` (`PublicToolNamesInBuiltPages`) applies the same rule to the prompt
blocks and all visible text of every built public page; preview.yml runs it after the public build.

**Fix 2: launch mode for unset addresses / bracket placeholders**
Added `--launch` flag to `pipelines/public_privacy.py`. Running `python3 pipelines/public_privacy.py dist-public --launch`
now fails (exit 1) if any of `site_url`, `tool_url`, `skill_url`, `values_url` is null in
`config/public_build/manifest.json`, or if any built file contains one of the manifest's `placeholders` texts, such as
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

### Verified (check named)
- `tests.test_public_site_render` 35 OK, `tests.test_public_privacy` and `tests.test_public_tool_names` 102 OK together
  (builder, round 2); `public_privacy.py dist-public` TOTAL 0.
- `public_privacy.py dist-public --launch` exits 1 while the addresses are unset, as it should on a PR build.
- Each of these made a test fail: a tool dropped from the public list; an unknown name in the long prompt; `find_trades`
  added to the built `ai-instructions.html` or `connect.html`; `dist-public/` missing with `PUBLIC_BUILD_REQUIRED=1`.

### Claimed, not confirmed
- The launch check with real addresses: no public address exists yet.
