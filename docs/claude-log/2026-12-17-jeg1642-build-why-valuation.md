# JEG-1642: Build a Trade Why follows the Their valuation select (2026-12-17)

Cloud session, branch `claude/jeg-1642-natural-fit`. Draft PR only; no gate run (the gate runs on the Mac mini).

## Change
`app/next/build-trade.js` `sharedInputs()` now passes the two valuation selects (`ourKey`, `marketKey`, `senderKey`,
`partnerKey`) to DDFWhy and DDFOpportunity, the same keys `tradeFit()` uses. Before, it pinned `ddf_value` / `chart_avg`.
Not a hot file. Private build only; the public build already passes `perceived`.

## Verified (check named)
- `tests/test_jeg1642_build_why_valuation.py` (new, `tests/registry/jeg1642_build_why_valuation.txt`, shard 4): 16 seeded
  pairs x 6 Their valuation options. Fails with the old script served (`JEG1642_OLD_WHY=1`), passes with the fix.
  It compares the starter change for you and them in the Why numbers with `DDFBuild.state().fit`.
- Before the fix on the built page, trade 2227 for 3247: the checks' their-lines flipped with Their valuation while the
  Why verdict stayed "Force fit".

## Claimed, not confirmed
- Item 2 of the ticket (a check line for the Natural test): `checksHTML()` already draws its rows from
  `naturalChecks` (Natural fit 2, 2026-11-19), with your/their total, starters, reason and projections lines. Not
  re-tested beyond reading the code.
- The seeded league has no Natural trade in any option, so a pass-badge versus "clearly worse" case was not reproduced.
- The full `make test-core`, the gate and the high-risk review were not run.
- Python Playwright came from a scratch venv with `CHROMIUM_PATH` and `--no-sandbox` for this root container only.
