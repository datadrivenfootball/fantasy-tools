## 2026-11-28 - Draft tool: fifth Opus review of 5cc769c, low items (part of JEG-1667)

Contract: the fifth review approved 5cc769c and listed five low items; fix
each with a test and push. Draft PR only; nothing merges or deploys without
Jeremy's yes. No default changes (personal inflation is with Jeremy).

### Changes
1. Parser: a header number is a year only as "2026", "'26", or "26/27" /
   "26-27" beside season words ("Regular Season Receiving Yards 16" is
   refused).
2. Parser: page noise with a number inside a section ("NFL 2026", "Top 25",
   "Rk 12", "1.91", "Ja'Marr Chase 1375.5") is skipped and listed in
   `ignoredLines` (printed by the paste tool, kept in the meta file) instead
   of failing the paste. A non-ASCII or abbreviated side before a number, or
   a bare in-range number under a player, still fails closed. "Rookie" is a
   season word, and a known player may lead a header without a dash.
3. Outcome test: the common set takes any predictor's price above $1, so a
   player only ours or the platform priced who busted counts.
4. Engine: `num` reads only decimal strings ("0x10", "1e3", "Infinity" are
   missing).
5. engine.md: the factor basis and counts are printed by the backtest
   report, not "the audit page".

### Verified (check named)
- 167 draft tests pass (`tests.test_draft_*`). The 12 new or changed tests
  were run against 5cc769c's code: 8 fail there; the 4 that pass are guards
  (real year forms, noise clears the player, unknown name refused, decimal
  strings still read).
- Outcome test, one set, MAE $ ours / market / platform: keeper 9.18 /
  10.48 / 10.77 (188), half PPR 8.29 / 9.11 / 9.30 (199), ESPN PPR 7.67 /
  8.36 / 8.21 (182). Matches the reviewer's keeper row.
- Backtest output identical to 5cc769c (keeper room and ESPN reports).
- `make validate` exit 0 on the venv PATH (see the PR comment for the head).

### Claimed, not confirmed
- The prototype artifact still embeds 5cc769c's engine; `num` and the parser
  changes don't move any price there.
