# JEG-1959 snake board (2026-12-24)

## What was built

Snake draft board behind `?beta=snake` in `app/draft/draft-app.js`.

- **State**: `normalizeState` extended with optional `snake` field (`{draftType, draftOrder, thirdRoundReversal}`). Auction states byte-identical (field absent). Picks use `[key, teamIndex, 0]` — price=0, team from pick order.
- **Setup**: Draft type toggle (Auction/Snake), slot selector, third-round reversal toggle.
- **Board**: Pick status bar (pick N of total, round R, picks until ours), top suggestions from `DraftSnake.recompute`, player table (ours value, ECR rank, tier, P-gone badge, Pick button), draft grid (teams × rounds), our roster open slots.
- **Flag off**: Snake state renders a plain message; never shown as $0 auction sales.
- **Keyboard**: Enter records pick for selected player, U undoes.

## Files changed

- `app/draft/draft-core.js` — `normalizeState` snake field
- `app/draft/draft-app.js` — all board/setup/event wiring
- `app/draft/index.html` — `<script src="draft-snake.js">` added
- `app/draft/draft.css` — snake CSS classes
- `tests/test_draft_snake.py` — updated isolation test placeholder
- `tests/test_draft_snake_board.py` — 13 unit tests (new)
- `tests/test_draft_snake_board_render.py` — 7 Chromium render tests (new)
- `tests/registry/draft_snake_board.txt` — registry entry (new)
- `tests/registry/draft_snake_board_render.txt` — registry entry (new)
- `docs/draft-tool/snake.md` — wiring section added
- `docs/draft-tool/learnings/2026-12-24-jeg1959-snake-board.md` — learnings (new)

## Tests run

- `tests/test_draft_snake_board`: 13/13 OK
- `tests/test_draft_snake_board_render`: 7/7 OK
- `tests/test_draft_snake`: 27/27 OK
- `tests/test_draft_core`: 41/41 OK
- `tests/test_draft_flags`: 25/25 OK

## Out of scope (open)

- ADP column: blocked on PR 2778
- Sleeper/ESPN draft order import
- `confirmed()` helper for type-switch warning (uses plain `window.confirm`)
