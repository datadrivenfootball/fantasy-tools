## 2026-12-02 - Draft tool: USO Season XVIII backtest (part of JEG-1667)

Contract: run the third backtest on Jeremy's pasted USO XVIII Yahoo draft
results with the existing paste parser and `tools/draft_backtest.mjs` at
USO's settings, and report error per player by position for ours, market and
platform, the bias, and the picks that didn't match. Commit the results doc
and the sales file on `claude/draft-uso-backtest`, cut from f47cb6739. No
engine, parser or value change.

### Changes
1. `docs/draft-tool/backtest.md`: the USO section now has the results, the
   breakdown by price band and by source, the parser gaps, and the inputs.
2. `tools/draft_leagues/uso-season-xviii-2026-sales.json`: 159 skill-player
   sales (name, price, keeper only).

### Verified (check named)
- `node tools/draft_auction_paste.mjs` read 180 picks: 159 skill, 21 K/DEF,
  $2,365. This needed two hand fixes: the nomination-order table was cut,
  and Tyreek Hill was added to the parser's player list.
- `node tools/draft_backtest.mjs ... --auction uso=...`: 158 players scored,
  1 unmatched (Tyreek Hill). All-player MAE: ours $4.65, market $3.27,
  platform $3.30. Bias: +0.21, +0.32, +0.31.
- The rebuilt FP and Vegas inputs reproduce the published source counts
  (25 / 88 / 286).

### Claimed, not confirmed
- USO's auction date isn't in the paste, so how far its look-ahead reaches
  is unknown.
- ESPN values were re-read on 2026-12-02, not at draft time.

## 2026-12-02 - Auction paste reads the raw Yahoo copy (part of JEG-1667)

Contract (coordinator request on the same branch): Jeremy's untouched Yahoo
copy must parse as pasted. The nomination-order block is budgets and order,
never sales. An unknown player is unread and doesn't refuse the paste. Odd
costs and garbled rows still fail closed.

### Changes
1. `app/draft/auction-paste.js`:
   - "Nomination Order" starts the team table. Each row becomes
     `teams: [{order, team, budget}]`.
   - A garbled row, or a row with a player position in the table, is an
     error.
2. Unknown players go to `unread: [{name, price, keeper}]` with their cost,
   the next cost line included. `total` counts them.
3. `tools/draft_auction_paste.mjs`: saves unread sales by their pasted name,
   prints them, and checks the total against the pasted starting budgets.
4. Raw paste fixture `tests/fixtures/draft_auction_paste/uso_xviii_2026_raw.txt`
   (byte-identical to the Desktop file), and `uso_players.json`: 399
   name/pos/team rows from the FP snapshot, with no Tyreek Hill.
5. The `test_unknown_player` assertion moved from "refused" to "unread, paste
   accepted", because this request changed the rule.

### Verified (check named)
- `tests.test_draft_auction_paste`: 16 pass. Run against f47cb6739's parser
  and tool: 8 of the new tests fail there. The one that passes is a guard
  (a sale in the nomination table fails closed).
- The tool on the raw paste gives the same 159 rows as the first run, as a
  set.

## 2026-12-02 - Preseason snapshot pin and "2026-27" headers (part of JEG-1667)

Contract: two items from the Opus review of f47cb6739. (1) Check which FP
and Vegas snapshot the backtest, outcome test and USO run used, pin them to
09-11 / 09-12, and re-run anything that changes. The live tool keeps
`draft_projections_latest`. (2) Accept "2026-27 Regular Season" headers in
the Vegas paste.

### Changes
1. `tools/draft_backtest.mjs`:
   - New `PRESEASON` dates and `checkSnapshot` / `readPreseason`.
   - Rows dated any other day are refused. Undated rows get a note on
     stderr.
   - The pinned export queries are in the header comment.
2. `tools/draft_outcome.mjs` reads through `readPreseason`.
3. `app/draft/vegas-paste.js`: in a season header, "2026-27", "2026/2027"
   and "2026 – 27" count as years. "2026-29" is still refused.

### Verified (check named)
- This session's transcript: every FP export filtered
  `f.snapshot_date='2026-09-11'`, and the view was never queried. The
  rebuilt inputs reproduce the source counts (25 / 88 / 286).
- `tests.test_draft_outcome` (4 new) and `tests.test_draft_vegas_paste`
  (2 new) pass. `test_four_digit_season_span_reads` fails on the previous
  parser.
- Re-run with dated inputs: USO MAE is unchanged (4.65 / 3.27 / 3.30).
  Outcome is 9.21 / 10.47 / 10.77, 8.36 / 9.16 / 9.35 and
  7.69 / 8.36 / 8.21, within $0.07 of the published figures. The same
  figures come from the 2026-11-28 actuals file.

### Claimed, not confirmed
- That the $0.07 outcome shift comes from the 2026-12-02 ESPN and ECR
  re-read. The 2026-11-27 ESPN file no longer exists to compare against.

## 2026-12-04: Opus review of aa52d6dc6, should-fix 1 and 2 (PR #1819)

### Changes
1. `app/draft/auction-paste.js`:
   - A name that fits two players (the matcher's "ambiguous" result) is an
     error again. It is no longer listed as unread.
   - The same unread name sold twice is "sold twice".
   - New `warnings`: a nomination budget over the league budget, and a
     repeated or missing order number.
2. `tools/draft_auction_paste.mjs` saves unread sales with `unread: true`
   and prints the parser's warnings as "Check:" lines.
3. `tools/draft_backtest.mjs`: new `saleKey`. An unread sale is never
   looked up by name, so it is always unmatched.
4. `tools/draft_leagues/uso-season-xviii-2026-sales.json`: Tyreek Hill's row
   gains `"unread": true`. No other row changes.

### Verified (check named)
- New tests: `FailsClosed.test_name_that_fits_two_players_is_an_error_not_unread`,
  `FailsClosed.test_unread_player_sold_twice`, two `NominationWarnings`
  cases, `UnreadSales.test_unread_flag_skips_the_name_lookup`, and the Tool
  test's `unread` flag. All six fail on aa52d6dc6's sources and pass now.
- All six draft test modules pass.
- Regenerated the USO sales file from the raw fixture: 159 rows, identical
  to the committed file apart from Tyreek Hill's `unread` flag.
- Re-ran the USO backtest with dated inputs: the report is identical to the
  previous run. It shows 158 scored, Tyreek Hill unmatched, and an overall
  MAE of 4.65 / 3.27 / 3.30.

### Claimed, not confirmed
- None.

## 2026-12-04: delta review of 90f7d95f2, must-fix (PR #1819)

### Changes
- `app/draft/auction-paste.js`: the "ambiguous" error now fires only on a
  line that carries its own team and position. A bare name line (the
  multi-line Yahoo layout, or a manager line) is left for the next line's
  "Pit - WR" to decide, as at aa52d6dc6.

### Verified (check named)
- New `FailsClosed.test_multi_line_sale_team_line_picks_between_two_players`
  and `FailsClosed.test_manager_line_named_like_two_players_is_not_a_sale`
  fail on 90f7d95f2's parser and pass now.
- All six draft test modules pass.
- USO sales file regenerated from the raw fixture is byte-identical (`cmp`)
  to the committed file.

### Claimed, not confirmed
- None.
