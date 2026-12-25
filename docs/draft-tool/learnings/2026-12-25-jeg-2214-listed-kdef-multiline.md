# JEG-2214: listed K/DEF player in multi-line paste format

**Branch:** `claude/JEG-2214-kicker-line` · **Date:** 2026-12-25

## Root cause

`AuctionPaste.parse` in `app/draft/auction-paste.js` reads two paste layouts:
- **Single-line:** `Brandon Aubrey Dal - K  Team One  $2`
- **Multi-line:** `Brandon Aubrey\nDal - K\nTeam One\n$2`

For skill positions (RB, WR, QB, TE), the multi-line team-hint line (`Det - RB`)
is handled in `playerOn()`: when `before` is empty and `prev` is set, the name
from the previous line is used to look up the player. This always creates a fresh
player result, never conflicting with an already-set `pending`.

For K and DEF, `playerOn()` returns `{kdef: true}` immediately, before checking
`prev`. This is intentional for unlisted K/DEF players: `prev` holds their name,
but we don't need to match it—`{kdef:true}` is enough.

The conflict arises when a K or DEF player **is on the player list**:
1. The name line (`Brandon Aubrey`) matches by name in the index → `pending` is set.
2. The team-hint line (`Dal - K`) returns `{kdef: true}` from `playerOn()`.
3. The main loop sees `p.kdef` and `pending` is set → "no cost before the next player".

For unlisted K/DEF players, step 1 produces no match (no pending set), so step 3
never fires. The bug only triggered for listed players.

Note: for the multi-line skill-player case, `prev` is not updated when a name
matches (the loop returns early), so `playerOn(teamLine, prev)` for Bijan Robinson
uses the stale `prev`, not "Bijan Robinson". The team-hint line returns `null`
(empty namePart) and is silently skipped. That is why listed skill players in
multi-line format work: the team hint does nothing, and the cost closes the pending
player directly.

## Fix

In the main loop, before the existing "no cost before the next player" error,
add a guard: when `p.kdef` is true and `pending` is a listed K or DEF player
(`pending.key` is set and `pending.pos` is "K" or "DEF"), treat the team-hint
line as belonging to the pending player—not as a new player. Mark
`pending.kdef = true` so `close()` routes it to `kdef` (not `sales`), then
return without error.

```javascript
if (p.kdef && pending.key && (pending.pos === "K" || pending.pos === "DEF")) {
    pending.kdef = true;
    return;
}
```

This is 4 lines added to the `if (pending)` block, touching no other path.

## Edge cases

| Case | Behavior |
|---|---|
| Listed K, multi-line, sold | Goes to `kdef`, not `sales`. ✓ |
| Listed DEF, multi-line, sold | Goes to `kdef`, not `sales`. ✓ |
| Listed K, multi-line, Keeper mark | Goes to `kdef` with `keeper: true`. ✓ |
| Listed K, name line + cost only (no team line) | Goes to `sales` (pre-existing behavior; no team hint to trigger the fix). |
| Skill player no cost, then listed K multi-line | Errors on the skill player ("no cost before the next player"). K is correctly parsed after the error is recorded. ✓ |
| Unlisted K/DEF (not on player list) | Unchanged: `prev` is set by the name line; team line sets `pending.kdef`; cost closes it into `kdef`. ✓ |

## Callers

`auction-paste.js` is used by:
- `app/draft/draft-tendencies.js` — `readPast` for league tendencies
- `app/draft/index.html` — live draft paste UI (Lane B owns the HTML)
- `tools/draft_auction_paste.mjs` — CLI backtest importer
- `tools/draft_nom_calibrate.mjs` — nomination calibration
- `tools/draft_noise_calibrate.mjs` — noise calibration

None of these change with this fix; `auction-paste.js` is the only file touched.

## Tests added

### `tests/test_draft_auction_paste.py::ListedKDefMultiLine` (6 tests)

| Test | What it checks |
|---|---|
| `test_listed_kicker_multi_line_ok_in_kdef` | Listed K in multi-line → ok, in kdef, price right, total right, not in sales |
| `test_listed_def_multi_line_ok_in_kdef` | Listed DEF in multi-line → same |
| `test_listed_kicker_multi_line_kept` | Keeper mark on listed K → kdef with keeper=True |
| `test_listed_kicker_name_only_no_team_line` | K name + cost (no team line) → sales (documents existing behavior) |
| `test_skill_no_cost_then_kicker_still_errors` | Skill player missing cost followed by listed K → errors on the skill player |
| `test_all_three_in_full_paste_total_right` | Full paste with RB, listed K and listed DEF → total=65, 2 kdef, 1 sales |

### `tests/test_draft_tendencies.py::KeptKickersAndDefenses::test_listed_kicker_multi_line_loads_in_readpast`

Calls `T.readPast` with a listed K player in multi-line format. Verifies ok=True,
errors=[], kdef=1, keepers=0.
