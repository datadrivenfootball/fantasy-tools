## 2026-12-24 - JEG-1980 / JEG-2127: opponent flags on the board; betaFromLink trailing-punctuation fix

### JEG-1980: Opponent flags on the board (behind `?beta=opponents`)

Each board row shows Bid, Uncontested, Drain, Scarcity badge chips (full words
on desktop, single letters on phone) and the room clearing price. `DraftEngine.
opponentBoard` is wired into `draft-app.js` behind the `opponents` feature flag.

- `recompute()` sets `app.opp` via `opponentBoardData()` when the flag is on.
- `opponentBoardData()` calls `E().opponentBoard(es, {tiers, tendencyFor})`;
  `tendencyFor = k => T.hookFor(app.heat, k)` when past auctions are loaded
  (JEG-1940). Without loaded auctions the output is unchanged.
- `oppFlagCells(key)`: two `wide` desktop columns — "Opp flags" (full-word
  badge chips with titles matching engine definitions) and "Room price"
  (row.clearing, with bold marker and tooltip when cheapRoom applies per
  JEG-1957: walk-away >= clearing + $2).
- `oppPhoneBadges(key)`: compact single-letter badges in the name cell,
  shown only at <=700 px via CSS (`display:none` on desktop keeps screen
  readers from hearing them twice; the wide desktop column is `display:none`
  at <=700 px for the same reason).
- With the flag off, HTML output is byte-identical to before.
- Walk-away, buy limit and push floor rule B are unchanged.
- `test_draft_nominations_render.test_flag_off_is_byte_identical`: removed
  `?beta=opponents` from the flag-off list (opponents now changes the board).

### JEG-2127: `betaFromLink` strips trailing punctuation

Fragment `&beta=opponents.` returned `opponents.`; `fromQuery` ignored the last
flag. Fix: `.replace(/[^A-Za-z0-9_-]+$/, "")` on the decoded value, matching
`decodeLink`. No change to the query-part path.

### Verified (checks named)

- `tests.test_draft_opponent_flags`: 14 OK.
- `tests.test_draft_opponent_flags_render`: 8 OK (new Chromium suite).
- `tests.test_draft_app_render`: 12 OK.
- `tests.test_draft_nominations_render`: 12 OK (fix: removed ?beta=opponents
  from flag-off list).
- `tests.test_draft_tendencies_render`: 4 OK.
- `tests.test_draft_flags`, `test_draft_core`, `test_draft_opponent_model`,
  `test_draft_tendencies`: all OK.
- Screenshots saved: opp-desktop.png (1600 px, table scrolled to Opp flags),
  opp-phone.png (375 px, compact badges visible in name cell).
- `test_board_numbers_do_not_use_heat`: passes (via test_draft_tendencies).

### Overlap noted

- pr-overlap.sh: PR #2473 (JEG-1912, open) also touches draft-app.js.

### Lead pass (2026-12-24)
- Pinned the name column while the flag is on: the two new columns make the
  table 254px wider than its box at 1280px (50px on main), so scrolling to the
  flags hid the player.
- Phone badges have accessible names; removed a ticket ID from a tooltip and a
  dead loop from a test.
- Checked against main, not just against another query on this branch: with the
  flag off, the board HTML hash is identical to origin/main at 1280, 1440 and
  375px, before and after a sale.
