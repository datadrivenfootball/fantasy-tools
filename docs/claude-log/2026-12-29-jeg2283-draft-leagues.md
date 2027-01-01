## 2026-12-29 - JEG-2283: draft tool accounts and saved leagues, foundation

Contract: the migration, the client logic and their tests. No page wiring, and nothing applied to Supabase.

### Verified (check named)
- Client logic, duplicate fields, conflicts, expired sessions, malformed rows, token leaks: `tests.test_draft_account` under Node, against a fake server.
- Policies, column grants, limits, simultaneous inserts, rollback: the same module on a throwaway local Postgres 17 with production's default privileges.
- Production default privileges, the open sign-up setting and what signed-in users can read: read-only queries and `/auth/v1/settings`, 2026-12-29.

### Claimed, not confirmed
- The real Auth endpoints and PostgREST accept these exact requests (written from the docs; no email sent, table not applied).
- Local note: with no locale set, Homebrew Postgres stops at startup ("postmaster became multithreaded"), which also fails `tests.test_jeg1367_api_invoker_migration` in such a shell. Set `LC_ALL=en_US.UTF-8`.
