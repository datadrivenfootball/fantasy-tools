## 2026-12-25 - JEG-2203 The pickup rules' broken-build checks test something again

`tests/test_waivers_views.py` breaks `app/v2/waivers.js` on purpose, 14 ways, and expects its checks to notice. Since `waivers.js`
started to require `player-status-rule.js` (#1520, 2026-11-22), the copies it broke lacked that file, so every one crashed and the test
counted the crash as a catch.

- The copies now hold every `app/v2/*.js`, an unchanged copy must pass, and a crash is an error instead of a catch.
- The view-id check runs first and stops there: with wrong ids, every later check reads the wrong column.

### Verified (check named)
- `python3.12 -m unittest tests.test_waivers_views`: 3 pass, and each of the 14 broken builds is caught by a check that names its own fault.
- With every break swapped for no change, the test complains 14 of 14 times. The same swap on `test_waivers_math`, `test_trade_bands`,
  `test_v2_deal_read`, `test_v2_deal_read_split`, `test_v2_disagree`, `test_v2_group_weight` and `test_v2_targets` (121 breaks): all complain.
