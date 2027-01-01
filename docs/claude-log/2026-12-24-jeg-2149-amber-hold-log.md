## 2026-12-24 - An amber hold's log line no longer says values were stripped (JEG-2149)

Contract: `fidelity_hold.py` printed "held, values stripped (no computation on old data)" for every hold, although an
amber hold keeps the values (Jeremy, 2026-10-19). PR #2765. Log text only.

An amber hold now prints "labelled, values kept (amber)". A red hold's text is unchanged.

The PR's first version also held the reviewed exceptions for Connor Heyward and Max Bredeson, a check for out-of-date
positions, and a database fix for Qadir Ismail. The review of `0e9f0ad7a` asked for changes to those, so they moved to
their own draft PRs. The projections keep their amber holds until those are settled.

### Verified (check named)
- `tests.test_jeg2149_amber_hold_log`: 2 tests pass. With main's `fidelity_hold.py` the amber test fails and the red
  one passes.
- Nothing in the repo or the runner's scripts reads the text (searched; the independent review found the same).

### Claimed, not confirmed
- The line in a real data update.
