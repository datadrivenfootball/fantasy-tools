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

Loaded in `app/draft/index.html` (added in JEG-1675 part 2, 2026-12-30).
Also listed in `pipelines/build_draft_page.py` PAGE_FILES before `draft-flags.js`.

### `loadInjuryStatus({fetch})`

Fetches all rows from the view with parallel paging (JEG-2347). Page 0 is
requested with `Prefer: count=exact`; the `Content-Range` response header
(`0-999/4725`) gives the total. Remaining pages are fetched simultaneously with
`Promise.all`. If `Content-Range` is missing or unparseable, or if the row count
after all pages does not match the total, the loader falls back to the original
one-after-another paging. Any HTTP error rejects. Returns a `Map<player_key,
entry>` where each entry has `{key, rows}` and rows are sorted ascending by
`snapshotDate`.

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

**History starts 2026-10-09.** Today's inputs are older: projections 2026-10-05, Vegas lines 2026-09-12.
Any pricing date before a player's first row returns `"unknown"` — the history
does not cover the pricing window, so a change cannot be asserted.

## Security approval

The view runs with its owner's rights, so `monitoring_security_posture()` lists
it. `config/security_approvals.json` names it as approved by Jeremy, with a hash
of the migration and the rollback. Editing either file voids the whole list
until the view is reviewed again and the entry updated.

## Pricing date per player (part 2)

`pricingDateFor(key)` in `draft-app.js` resolves the pricing date from the
model's source field for each player key:

| `prices.source[key]` | pricing date used |
|----------------------|-------------------|
| `"vegas"` | `bundle.asOf.vegas` |
| `"vegas+proj"` | the older of the Vegas and projections dates; `null` if either is missing |
| `"proj"` | `bundle.asOf.projections` |
| `"market"` | `bundle.asOf.pullDate` |
| anything else / null | `null` → `"unknown"` |

Non-numeric player keys (e.g. `fp:xxx`, `espn:xxx`) are skipped because the
injury DB uses bigint. Players priced from `"market"` have those keys today, so
they never show a flag.

## Flag display (part 2)

On by default since 2026-12-30 (JEG-2342). `?beta=none` turns it off with the
other panels. It shows nothing for a player priced before 2026-10-09, when the
history starts, so it appears once those inputs are refreshed.

`injuryFlagHtml(key)` returns a `<span class="tag warn inj-flag">` only when
`checkInjuryChange` returns `result: "changed"`.

- **Changed status** (e.g. healthy → Out): label = `"<after> since <date>"`
- **Recovery** (Out → null): label = `"No longer <before> since <date>"`. Most
  recoveries were Questionable or Out, not IR.
- **Unknown or unchanged**: returns `""` (no DOM element added)

The flag is placed inline after the player name in every rendering surface
(board row, nomination list, snake row, snake recommendations, auction card,
values table). It follows the page's current flags, so a saved link can turn it
on or off; the history loads once per page. Load is non-blocking: `board` is usable before data arrives;
a failed or slow load leaves the board working with no flags and no uncaught
error. When the data arrives the flags are filled in where each name already
is, with no redraw, so typed text, focus and scroll stay as they are. A long
label wraps, so it never pushes the bid columns off a phone.

## Tests

`tests/test_draft_news.py` (no network).
Registry: `tests/registry/draft_news.txt`, shard 3.
Run: `python3 -m unittest tests.test_draft_news`

`tests/test_draft_injury_flag_render.py` (headless browser, Playwright).
Registry: `tests/registry/draft_injury_flag_render.txt`, shard 5.
Run: `python3 -m unittest tests.test_draft_injury_flag_render`

Covers: flag off (no request, no flags shown), changed + recovery flags,
unknown/unchanged → no flag, HTTP 500 → board still works, XSS escaping,
prices unchanged with flag on/off, flags filled in place (focus and scroll
preserved), no horizontal overflow at 320 px.
