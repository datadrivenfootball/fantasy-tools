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

The fix is in the `if (pending)` guard of the `p.kdef` branch in the main loop.
The rule: **only a bare team/position line (nothing but an optional pick number
before the team code) whose position and team both match the pending player's may
confirm that player.**

Changes to `auction-paste.js`:
1. `playerOn()` now returns `team` from the matched player object.
2. `pending` stores the player's listed `team`.
3. The kdef guard checks four conditions before accepting the team-hint line:
   - `kdefBefore` is empty (bare line; "Cam Little (Jax - K)" has a name and is refused)
   - the line's position (D/ST and DST read as DEF) equals `pending.pos`
   - `RP.normTeam(kdefTp[1])` equals `RP.normTeam(pending.team)` (team match)
   - Both teams normalize to non-null (refuses if either is unknown)
4. When the guard accepts the line, it also applies the keeper flag and cost from
   that line before returning, so "Dal - K $2" and "Dal - K Keeper" work correctly.

```javascript
if (p.kdef && pending.key && (pending.pos === "K" || pending.pos === "DEF")) {
    var kdefTp = t.match(TEAM_POS);
    var kdefBefore = kdefTp ? t.slice(0, kdefTp.index).replace(/^\s*\d{1,3}[.)]?\s*/, "").trim() : "";
    var pendingTeam = pending.team ? RP.normTeam(String(pending.team)) : null;
    var hintTeam = kdefTp ? RP.normTeam(kdefTp[1]) : null;
    var hintPos = kdefTp ? kdefTp[2].replace(/D\/ST|DST/, "DEF") : null;
    if (!kdefBefore && hintPos === pending.pos && pendingTeam && hintTeam && pendingTeam === hintTeam) {
        if (keeper) pending.keeper = true;
        pending.kdef = true;
        if (costs.length) close(i, costs[costs.length - 1], t, keeper);
        return;
    }
}
```

## Edge cases

| Case | Behavior |
|---|---|
| Listed K, multi-line, sold | kdef, ok, price/total right, not in sales ✓ |
| Listed DEF, multi-line, sold | Same ✓ |
| Listed K, Keeper on team line ("Dal - K Keeper" or "Dal - K K") | kdef with keeper=true ✓ |
| Listed K, cost on team line ("Dal - K $2") | kdef at $2 ✓ |
| Listed K, name line + cost only (no team line) | Goes to `sales` (pre-existing; no team hint to trigger the fix) |
| Skill player no cost, then listed K multi-line | Errors on the skill player; K parsed after error ✓ |
| Unlisted K/DEF | Unchanged: `prev` holds name, team line sets pending.kdef, cost closes to kdef ✓ |
| Team mismatch (changed teams or wrong player): "Jax - K" for a DAL K | Refused; pending K errors; Jax-K becomes new kdef pending ✓ |
| Same team, other position: "Detroit Lions" with no cost, then "Jake Bates" / "Det - K" / "$2" | Refused; the defense errors. Codex found this on `fde35f644`, where the $2 went to the defense with no error ✓ |
| Inline line naming another player ("Cam Little (Jax - K) $1") | Not bare → not accepted; pending K errors; Cam Little's sale recorded in kdef ✓ |
| Multi-line unlisted player between name and team hint ("Cam Little" then "Jax - K") | Cam Little is a manager line (pending set → prev not updated); "Jax - K" is bare but team is Jax≠Dal → refused; pending K errors ✓ |

**Skill player keeper on team line (e.g., "Atl - RB Keeper") is silently dropped—
pre-existing behavior, not changed in this PR.** The team line returns null from
`playerOn` (empty namePart when prev is null), so the keeper flag is never applied.

**A listed K player without a team line in the paste ("Brandon Aubrey\n$2") goes
to `sales` with the player's key and pos="K". This is pre-existing behavior.**

## Real league check (2026-12-25)

The USO XVIII page rewritten one item per line, read with the live player list:
11 blocked lines before, 1 after (159 sales, 21 K/DEF, $2,365, all right). The
last one is Harrison Mevis, listed as a free agent, so no team can match. The
page is still refused until JEG-2220 handles that.

## Callers

`auction-paste.js` is used by:
- `app/draft/draft-tendencies.js` — `readPast` for league tendencies
- `app/draft/index.html` — live draft paste UI (Lane B owns the HTML)
- `tools/draft_auction_paste.mjs` — CLI backtest importer
- `tools/draft_nom_calibrate.mjs` — nomination calibration
- `tools/draft_noise_calibrate.mjs` — noise calibration

None of these change with this fix; `auction-paste.js` is the only file touched.

## Tests added

### `tests/test_draft_auction_paste.py::ListedKDefMultiLine` (13 tests)

| Test | Fails on a930631a8? | What it checks |
|---|---|---|
| `test_listed_kicker_multi_line_ok_in_kdef` | Yes | Listed K in multi-line → ok, kdef, price/total right |
| `test_listed_def_multi_line_ok_in_kdef` | Yes | Listed DEF in multi-line → same |
| `test_listed_kicker_multi_line_kept` | Yes | Keeper mark on separate line → kdef keeper=True |
| `test_listed_kicker_name_only_no_team_line` | No | K name + cost (no team line) → sales (documents existing) |
| `test_skill_no_cost_then_kicker_still_errors` | No | Skill missing cost before listed K → errors on skill |
| `test_all_three_in_full_paste_total_right` | Yes | RB + listed K + listed DEF total=65 |
| `test_cost_on_team_line` | Yes | "Dal - K $2" applies $2, not dropped |
| `test_keeper_on_team_line` | Yes | "Dal - K Keeper" and "Dal - K K" → keeper=True |
| `test_team_mismatch_refuses_and_records_other_sale` | Yes | Jax≠Dal → error; Jax-K recorded in kdef |
| `test_other_player_inline_before_kdef_line_errors_and_records_sale` | Yes | Inline "Cam Little (Jax - K) $1" → error on BA, kdef has Cam Little |
| `test_multiline_wrong_player_then_kdef_line_errors_and_records_sale` | Yes | Multi-line "Cam Little / Jax - K" → error on BA, kdef has Jax-K |
| `test_same_team_other_position_still_errors` | No (fails on fde35f644) | Same team, other position → error, not a merged sale |
| `test_dst_team_line_confirms_listed_def` | Yes | "Det - D/ST" and "Det - DST" confirm a listed DEF |

### `tests/test_draft_tendencies.py::KeptKickersAndDefenses::test_listed_kicker_multi_line_loads_in_readpast`

Calls `T.readPast` with a listed K player in multi-line format. Verifies ok=True,
errors=[], kdef=1, keepers=0.
