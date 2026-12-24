# JEG-2131: DST join on team code

**Branch:** `claude/JEG-2131-dst-join` · **Date:** 2026-12-24

## Root cause

`assemble()` in `app/draft/draft-data.js` joins market rows on
`normName(player_name) + "|" + pos`. ESPN names a defense "Bills D/ST";
FantasyPros names it "Buffalo Bills". The normalized names differ, so both
rows created separate orphan entries: one `espn:-16002` with only ESPN prices,
one `fp:8030` with only the FP rank. All 32 defenses appeared twice on the
board (the builder found 31 of 32 duplicated; the 32nd would join by name only
if both sources happened to use the same name).

## Fix (JEG-2131)

Added `normTeam(t)` to canonicalize team codes. The only difference between
the two 2026 sources is Jacksonville: FantasyPros uses `JAC`, ESPN uses `JAX`
(verified by SELECT on `draft_market_latest`). All other 31 codes match.

In the market-row loop, when a DST row fails the name lookup, `assemble` now
tries `byTeam[normTeam(team) + "|DST"]`. If found, the second source's data
merges onto the first entry instead of creating a new player. A DST with no
team code still creates its own entry.

The canonical key is whichever source is processed first. The Supabase query
uses `ORDER BY source, scoring, source_player_id`, so "espn" < "fantasypros_ecr"
and ESPN rows always come first. After the fix every defense has key
`espn:<id>` and `keyAliases` maps the FantasyPros key to the ESPN key.

`boardBundle` in `tools/draft_backtest.mjs` calls `DATA.assemble()`, so it
benefits automatically with no additional change.

## Backward compatibility of saved links

A saved link stores player keys in `state.picks`. Before this fix:
- ESPN duplicate: key `espn:-16002` → still canonical after fix. **Links with
  this key still work.**
- FP duplicate: key `fp:8030` → no longer in `bundle.players` after fix.
  **Links with this key lose the DST pick** unless `draft-core.js` reads
  `bundle.keyAliases` during `normalizeState`.

Practical risk: the tool has not been used for real drafts (data is 2026
pre-season; the tool went live November 2026 for 2027 prep). The bundle now
exposes `keyAliases` so a future `draft-core.js` change can resolve old keys.
If Jeremy has a link with an FP DST key, the defense will silently reappear as
unsold. Fix would be: in `normalizeState`, map `state.picks` through
`bundle.keyAliases` before normalization. That change is left for a follow-up
ticket if needed (requires editing `draft-core.js`, outside this lane).

## Tests added (`tests/test_draft_core.py::DstTeamJoin`)

| Test | What it checks |
|------|----------------|
| `test_dst_joins_on_team_code_produces_one_entry` | ESPN + FP rows for BUF → 1 player with both datasets |
| `test_jac_jax_normalises_to_same_team` | JAC (FP) + JAX (ESPN) join correctly |
| `test_dst_with_no_team_code_still_appears_once` | Teamless DST gets its own entry; no merge |
| `test_old_espn_key_resolves_via_key_alias` | `keyAliases` maps fp:8030 → espn:-16002 |
| `test_non_dst_positions_unchanged` | RB/QB rows identical before and after |
| `test_normteam_exported` | `D.normTeam` is exported and aligns JAC with JAX |
