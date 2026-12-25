## 2026-12-25 - Nightly red: search test expected null where the rule is now 0

Contract: find why `test_search_players_universe` fails on live data, and fix the cause.

Cause: the assertion was wrong, not the page. With fewer than two current trade charts DDF Value runs on the projections
(JEG-2063), and a projection that prices the position but does not list a player counts 0 (JEG-2081, Jeremy, 2026-12-22,
"Count it as 0"). The test still expected null there. It now expects 0 on the projections and null on the charts, and
reads which applies from the count of current charts, not from the player's own row.

### Verified (check named)
- `tests.test_search_players_universe` passes on live data (1 current chart, main e50ca006c) and on the pinned snapshot
  (2 current charts).
- With the projections rule removed from `curve-widget.js` it fails on live data ("0 != None"); with the rule applied in
  chart weeks too it fails on the snapshot ("0 is not None").

### Claimed, not confirmed
- The full gate was not run.
