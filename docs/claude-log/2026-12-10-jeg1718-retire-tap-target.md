## 2026-12-10 - JEG-1718: retire old v2 tap-target test

Jeremy chose A (retire) on 2026-12-10: the test fails for the wrong reasons
because it no longer matches how the page is built. Newer layout tests already
check tap size.

### Verified (check named)
- Removed `PhoneTapTargetsTest` (class with three methods: `test_phone_controls_fit_and_reach_44px`,
  `test_guard_fails_on_old_css`, and `test_guard_fails_without_jeg1048_fixes`) from
  `tests/test_v2_phone_tap_targets_render.py`
- File deleted entirely (no other tests in the file)
- No registry entry found for this file

### Claimed, not confirmed
- Newer layout tests cover tap-size; not independently verified in this PR.
