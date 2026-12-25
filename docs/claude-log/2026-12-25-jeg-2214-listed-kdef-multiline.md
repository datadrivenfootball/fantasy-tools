## 2026-12-25 - JEG-2214: listed K/DEF player in multi-line paste format

### Root cause

`AuctionPaste.parse` returns `{kdef:true}` immediately for K and DEF team-hint
lines (`Dal - K`, `Det - DEF`) without checking whether the previous name line
already set a pending player. When a K or DEF player is on the player list, the
name line sets `pending` by name match; the subsequent team-hint line is then
treated as a new player and fires "no cost before the next player", blocking the
whole paste. Unlisted K/DEF players are unaffected because their name line
produces no match and sets `prev` instead.

### Fix

Four lines in the `if (pending)` guard of the `p.kdef` branch in `auction-paste.js`:
when `p.kdef` is true and `pending` is a listed K/DEF player (`pending.key` set,
`pending.pos === "K"` or `"DEF"`), mark `pending.kdef = true` and return—treating
the team-hint line as a position confirmation, not a new player. `close()` then
routes the player to `kdef` (not `sales`).

### Behavior documented

- Listed K/DEF in multi-line format: `kdef`, not `sales`.
- Listed K name + cost with no team line: `sales` (pre-existing, unchanged).
- Skill player missing cost followed by listed K: errors on the skill player.

### Files changed

- `app/draft/auction-paste.js`: 4 lines added.
- `tests/test_draft_auction_paste.py`: 6 new tests in `ListedKDefMultiLine`.
- `tests/test_draft_tendencies.py`: 1 new test in `KeptKickersAndDefenses`.
- `docs/draft-tool/learnings/2026-12-25-jeg-2214-listed-kdef-multiline.md`: this change.
- `docs/claude-log/2026-12-25-jeg-2214-listed-kdef-multiline.md`: this file.
