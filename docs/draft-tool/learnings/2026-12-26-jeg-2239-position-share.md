# JEG-2239: position money share in league tendencies

## What was added

`positionShare(pr, drafts)` in `draft-tendencies.js` computes how the room and market split skill-player money (QB/RB/WR/TE) by position from a `prior()` result. Per-draft shares are included when two or more drafts are loaded (empty array for one). Zero totals return null, never 0.

`heat()` now also returns `posShare` as the same result.

`tendHtml()` renders a compact `#tend-share` table: Position / Room / Market / Gap in percentage points, with per-draft room shares in small muted style when two or more drafts are present.

## Design decisions

- Uses `prior().byPos[p].paid / total` and `byPos[p].market / total` — the same totals `prior()` already accumulates (budget-scaled, keepers' slots skipped, prices past the market list excluded), so this agrees with `#tend-table`.
- Per-draft: sums `bands[p][b].per[j].paid` across all bands for each (position, draft j) pair, then divides by that draft's total across all positions.
- Single draft: `per` is an empty array (no per-draft columns rendered). Two or more: `per.length === drafts.length`.
- Display only: `hookFor`, `at()`, `prior`, `heat`, board numbers, `normalizeDraft` and the save-link format are unchanged.
- Gap is an integer in percentage points (rounded shares subtracted), shown with sign.

## Testing notes

- New tests fail on `origin/main` confirmed by temporarily swapping in main's files.
- `test_hand_computed_no_keepers` verifies shares against Python-recomputed `byPos` totals, not against the fixture numbers, so it stays independent of the market curve values.
