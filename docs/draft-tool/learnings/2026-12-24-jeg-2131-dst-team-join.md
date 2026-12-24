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
  Links with this key would lose the DST pick, so the app maps old keys (below).

**Implemented in JEG-2131:** `draft-app.js` now calls `migrateStateKeys(state, bundle.keyAliases)`
in `rebuild()` before `buildModel`. This maps old keys in `picks`, `overrides`,
`manualTargets`, and `manualFades` to their canonical equivalents. The function
is a pure function exported at `DraftApp.migrateStateKeys` and via
`module.exports` for Node.js unit testing.

**Collision rule:** if both old and new key are present in the same field, the
new key's value wins and the old-key entry is dropped. For picks: whichever
entry uses the new (canonical) key is kept. This prevents two sales of one
defense. The migration is a no-op when no old keys are present.

## Before/after comparison (real data, 2026-12-24)

Both versions of `assemble` ran on the same rows the live page loads, ESPN and
FantasyPros together:

| | origin/main | branch |
|---|---|---|
| Players | 1,037 | 1,005 |
| DST rows | 64 (each defense twice) | 32 |
| Non-DST rows | 973 | 973, all identical |
| keyAliases | 0 | 32 |

No non-DST player's ours, market or platform price changes.

## Tests added

### `tests/test_draft_core.py::DstTeamJoin` (from prior commit)

| Test | What it checks |
|------|----------------|
| `test_dst_joins_on_team_code_produces_one_entry` | ESPN + FP rows for BUF → 1 player with both datasets |
| `test_jac_jax_normalises_to_same_team` | JAC (FP) + JAX (ESPN) join correctly |
| `test_dst_with_no_team_code_still_appears_once` | Teamless DST gets its own entry; no merge |
| `test_old_espn_key_resolves_via_key_alias` | `keyAliases` maps fp:8030 → espn:-16002 |
| `test_non_dst_positions_unchanged` | RB/QB rows identical before and after |
| `test_normteam_exported` | `D.normTeam` is exported and aligns JAC with JAX |

### `tests/test_draft_core.py::MigrateStateKeys` (JEG-2131, this commit)

10 unit tests for `DraftApp.migrateStateKeys`: picks (with and without keeper flag),
collision rule in picks, overrides (migration and collision), manualTargets,
manualFades, non-alias keys unchanged, noop with empty aliases, noop with null.

### `tests/test_draft_app_render.py::DstKeyMigrationRender` (JEG-2131, this commit)

Chromium render test: opens a link made before the fix (defense under `fp:8030`),
verifies the defense shows sold exactly once under `espn:-16002`, its cost is
counted, it is absent from available, and no phantom `fp:8030` appears in sold.
