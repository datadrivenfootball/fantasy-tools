# JEG-1959 snake board (2026-12-24)

## Implementation notes

- `encodeState`/`decodeLink` are **async** (return Promises, use `CompressionStream`). Tests must `await` them.
- `draft-snake.js` exports `DraftSnake` via `module.exports = DraftSnake` (not `{ DraftSnake }`), so `require('./draft-snake.js')` gives the object directly.
- The existing `test_not_loaded_by_a_page_yet` isolation test was a placeholder; it asserted the script tag was absent as a reminder to update it in the board PR.
- `snakeRounds()` counts all slots (starters + bench) so the total round count matches the roster size; this is what `DraftSnake.recompute` expects for `order.rounds`.
- `benchCounts(team)` reads from `team.roster` using `r.slot === "BN"` and `app.model.pos[r.key]`.
- The pick grid uses a precomputed `teamRoundPick[teamIndex][round]` lookup built from `sc._order` to avoid an inner loop.
- ECR rank is on `model.players[k].ecr[fmt].rank` where `fmt = model.formats.ecr`; it is NOT on board rows.
- `app.model.formats.ecr` may be undefined on a plain bundle without ECR data; guard with optional chaining.
- State field order in `normalizeState`: the `snake` block uses `league.teams.length` to validate `draftOrder`, so `league` must be normalized first (it already is — `var league = normalizeLeague(...)` runs at the top).
- Keyboard: snake mode captures `Enter` (record) and `U` (undo) and returns early so auction shortcuts (bid digits, +/-) are not triggered.
- Link round-trip: the `snake` field survives because `normalizeState` is called on decode, which re-adds it. Auction states decode to exactly no `snake` field.

## What to revisit

- ADP column (player table): blocked on PR 2778 adding ADP data to the bundle.
- Sleeper/ESPN draft order import: separate ticket.
- `confirmed()` for type-switch dialog: the `confirmed` helper (if it exists) is not tested here; fallback to `window.confirm`-style prompt.
