# Draft tool accounts and credentials (JEG-1952)

Every account the draft tool depends on, who owns it, and where its key
lives. **Names only, never values.** Claude uses these and keeps this page
current. It never creates, rotates or upgrades an account: that goes to
Jeremy as a `needs-jeremy` ticket (Jeremy, 2026-12-12). Last checked
2026-12-14.

| Service | What the draft tool uses | Owner | Where the credential lives |
| --- | --- | --- | --- |
| GitHub `datadrivenfootball/fantasy-tools` | Code, PRs. The org is flagged, so Actions and Pages are off and the local runner is permanent (2026-12-12) | Jeremy | `gh` auth on the Mac; runner token in Keychain `ddf-runner/RUNNER_GITHUB_TOKEN` |
| Supabase `iskiybsimubiujwuchsl` | `draft_` tables, the `draft-pull` function, pg_cron `draft-pull-daily` | Jeremy | The page uses the publishable key in `app/draft/draft-data.js`, which is public by design and read-only through RLS. The function uses the built-in `SUPABASE_SERVICE_ROLE_KEY`. Claude works through the Supabase connector. DB URL is in Keychain `fantasy-tools-supabase-db-url` |
| Cloudflare Pages, project `ddf` | Serves `ddf.galleryparkholdings.com/draft/` | Jeremy | `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` via `ci/local/secrets.sh` (Keychain `ddf-runner/*`). The `ddf-draft` project and `DRAFT_ORIGIN` were removed 2026-12-09 |
| Local runner `~/ddf-runner` | Gates, merges, deploys | Jeremy | launchd jobs. Changes need Jeremy's yes |
| Linear, team Jegabee | Draft Tool project and tickets | Jeremy | Linear connector |
| Codex bridge (local) | Independent high-risk reviews | Jeremy | Local bridge connector |
| Yahoo developer app | Future Yahoo sign-in; paste-only until then | Jeremy | Request submitted by Jeremy (status: awaiting Yahoo). No key yet. When granted, Jeremy creates the Supabase secrets |
| Sleeper public API | League import, past drafts | none | No key |
| ESPN public endpoints | League import, platform values in the pull | none | No key |
| FantasyPros public pages | Market values and projections in the pull | none | No key. Source terms are judged for private use (`docs/decisions.md`, 2026-10-31) |
| Vegas season props | Ours price input | none | Paste only (`vegas-paste.js`). A licensed odds feed is undecided |
