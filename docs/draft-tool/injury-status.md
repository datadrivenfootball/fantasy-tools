# Draft tool: injury status view and change check (JEG-1675)

Part 1 of 2 for the curated news feed. The data layer: a Supabase view and a
JS module that detects when a player's injury status changed after the date his
price inputs were pulled. It never changes prices; the flag is display-only.

## Supabase view: `public.draft_injury_status`

Migration: `supabase/migrations/draft_injury_status_20261229.sql`
Rollback:  `supabase/rollbacks/draft_injury_status_20261229.sql`

Three columns: `player_key` (bigint), `snapshot_date` (date),
`injury_status` (text, nullable).

Grants: `anon` and `authenticated` SELECT only. Owner's rights (not
security_invoker) because anon cannot read `public.player_status_history`.

**What it returns.** To keep downloads small, the view returns only:
- each player's first row,
- rows where `injury_status` differs from the previous row,
- each player's latest row.

Rows with null `player_key` are excluded.

**Tie-breaking.** Two `sleeper_id` values may share a `player_key`. The view
picks the smallest `sleeper_id` on ties so the selection is deterministic.

## JS module: `app/draft/draft-news.js`

Not wired to the page yet (part 2 wires it in).

### `loadInjuryStatus({fetch})`

Fetches all rows from the view with auto-paging (1000 rows per page, same
pattern as `draft-data.js` `getAll`). Returns a `Map<player_key, entry>` where
each entry has `{key, rows}` and rows are sorted ascending by `snapshotDate`.

### `checkInjuryChange(rows, pricingDate)`

Pure; no network. `rows` is an entry's `.rows` array (or `null` / `[]`).
`pricingDate` is `"YYYY-MM-DD"`.

Returns `{result, before, after, changeDate, asOf}`; `asOf` is the date of his
latest row, or null with no rows:

| result      | meaning |
|-------------|---------|
| `changed`   | His latest status differs from his status on `pricingDate`; `after` is the latest status and `changeDate` the day it began |
| `unchanged` | His latest status is the one he had on `pricingDate`, even if it moved and came back |
| `unknown`   | No rows for this player, `pricingDate` is earlier than the player's first row, or his latest row is older than `pricingDate` (stalled job, or he left the feed) |

**Same-day policy.** A row dated the same day as `pricingDate` is treated as
"before" (part of the pricing snapshot, not after it).

**Recovery counts as a change.** `Out -> null` is "changed"; `null` means
"healthy / not listed", not "no data".

**History starts 2026-10-09.** The season projections were pulled 2026-09-11.
Any pricing date before a player's first row returns `"unknown"` — the history
does not cover the pricing window, so a change cannot be asserted.

## Security approval

The view runs with its owner's rights, so `monitoring_security_posture()` lists
it. `config/security_approvals.json` names it as approved by Jeremy, with a hash
of the migration and the rollback. Editing either file voids the whole list
until the view is reviewed again and the entry updated.

## Notes for part 2

- Pass `pricingDate` as a Chicago calendar date.
- Catch a rejected `loadInjuryStatus()` and show no flag.
- Escape `injury_status` before it goes into HTML.

## Tests

`tests/test_draft_news.py` (no network).
Registry: `tests/registry/draft_news.txt`, shard 3.

Run: `python3 -m unittest tests.test_draft_news`
