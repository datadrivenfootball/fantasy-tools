## 2026-12-24 - Snake board behind ?beta=snake (JEG-1959)

Contract: a working snake draft board (Setup, picks, suggestions, grid, roster) behind the flag, with the auction page
unchanged. This replaces a first version whose Setup buttons did nothing and whose published page missed
`draft-snake.js`. Rules and design: `docs/draft-tool/snake.md`, "The board".

### Verified (check named)
- Setup, picks across turns with and without reversal, suggestions equal to a direct `DraftSnake.recompute` call,
  confirms, league changes, flag-off link, clashing link, finished draft, keys, 375 px, under 200 ms a pick:
  `tests.test_draft_snake_board_render` (25 tests).
- Dropping `slots` or `bench` from the call, letting Enter through on a focused button, or dropping the file from
  `PAGE_FILES` each fails a test: tried by hand, one at a time.
- Auction page identical to origin/main e2c4b46d8 with the flag off: a one-time script served main's `index.html`,
  `draft.css`, `draft-app.js` and `draft-core.js` beside this branch's and compared all four screens, header, help, title, link and
  state at 72 points (sales, undo, refusal, clear warning, team count; three flag sets; with and without league history).
- Built page (`build_draft_page.build` to a temp folder) driven through Setup, 180 picks, undo, reload and back to
  Auction with no page error and no failed request; screenshots at 1280 and 375 px looked at.
- All draft suites: 717 Python tests and the four `tests/test_draft_*.js` files.

### Claimed, not confirmed
- Real 2026 data and a real league were not tried; every check uses the synthetic bundle.
- Safari, Firefox and a real phone were not tried.
