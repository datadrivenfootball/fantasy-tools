## 2026-12-24 - JEG-1980 / JEG-2127: opponent flags on the board; betaFromLink trailing-punctuation fix

### JEG-1980: Opponent flags on the board (behind `?beta=opponents`)

Each board row now shows the four opponent flags (Bid, Uncontested, Drain,
Scarcity) and the cheap-room price, using `DraftEngine.opponentBoard` wired
into `draft-app.js` behind the `opponents` feature flag.

- `recompute()` sets `app.opp` via `opponentBoardData()` when the flag is on;
  null otherwise.
- `opponentBoardData()` calls `E().opponentBoard(es, {tiers, tendencyFor})`
  where `tendencyFor = k => T.hookFor(app.heat, k)` when past auctions are
  loaded (JEG-1940). Without loaded auctions the output is unchanged.
- `rowsHtml()` and the `boardHtml()` thead add two `wide` columns (hidden on
  ≤700 px, so no sideways scroll at 375 px) when the flag is on. With the
  flag off, HTML output is byte-identical to before.
- CSS: `.opp-b`, `.opp-u`, `.opp-d`, `.opp-s` badge classes; `.opp-cheap`
  for the clearing price.
- Walk-away, buy limit and push floor rule B are unchanged.

### JEG-2127: `betaFromLink` strips trailing punctuation

When a preview link ends in `.` (e.g. pasted in a sentence), the fragment
`&beta=opponents,snake.` returned `opponents,snake.`; `fromQuery` then
ignored `snake.` as unknown. Fix: `.replace(/[^A-Za-z0-9_-]+$/, "")` on the
fragment-extracted value, matching `decodeLink`'s approach. No change to the
query-part path (`[^&#]*` already stops at non-alphanumerics).

### Verified

- `tests.test_draft_opponent_flags`: 14 OK (new suite).
- `tests.test_draft_flags`: all OK (no regression in betaFromLink).
- `tests.test_draft_opponent_model`, `tests.test_draft_tendencies`,
  `tests.test_draft_nominations`, `tests.test_draft_tendencies_render`: all OK.
- `test_board_numbers_do_not_use_heat`: still passes.

### Claimed, not confirmed

- Full local gate has not run; browser-rendered page not visually inspected.
- `tests.test_draft_app_render` (Chromium) and `test_draft_nominations_render`
  not run (require Playwright, not in this session).
