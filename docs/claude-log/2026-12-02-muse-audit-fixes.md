## 2026-12-02 - Muse site audit fixes (part of JEG-1796: JEG-1802, JEG-1806, JEG-1807)

Contract: review Muse's audit findings on ddf.galleryparkholdings.com (Jeremy, 2026-12-02 voice call: "review those
tickets as they come in determine if they're valid, and then stage them into the site accordingly") and build the
valid ones for staging only. Nothing merged or deployed.

### Verified (check named)
- JEG-1806: one typed team on /connect counted as a kept league in `DDF.leagueMeta.info()`, while setup.html needs
  two teams. `info()` now needs two teams too. `tests/test_muse_audit_fixes.py` (node harness on site.js): 2 fail
  before the fix, 4 pass after. Two typed teams reached /setup on the live site (browser, 2026-12-02).
- JEG-1807: Inspect on Puka Nacua (rank 345) opened nothing on the live site (browser, 2026-12-02). The handler now
  switches the chart to All when the player is outside the range.
- JEG-1802: `check.html` and `trade.html` stubs exist in app/next but were never published (live /check.html is 404).
  They are now in ROOT_FILES; `tests/test_muse_audit_fixes.py` fails before, passes after. A local `make sync` wrote
  dist/check.html and dist/trade.html.

### Claimed, not confirmed
- `tests/test_values_inspect_outside_range_render.py` was skipped here (no Playwright in the cloud session); it must
  pass in CI with Chromium.
- Full `make validate` was not run in this session.
- The 404 page's "main page" link still points at /fantasy-tools/ (broken on the new host); not changed.

### Addendum: JEG-1810 freshness wording
- Jeremy chose A on 2026-12-02 (12:47 UTC): the Source freshness lede now reads "DDF Value averages four trade charts.
  This page shows which of the seven sources have posted this week's data." Verified by
  `tests.test_muse_audit_fixes.FreshnessSaysFourCharts` (fails on the old lede).
- Not changed: the page's meta description ("seven sources behind DDF Value"); it was outside the approved wording.

### Addendum: JEG-1805 Values methodology wording (2026-12-10)
- Jeremy answered "Whatever you recommend" (Dec 10, 6:45 AM CT); the recommendation was both fixes.
- Values "Sources & methodology" panel: the FantasyCalc line now reads "the live market: what people actually pay in trades"
  (was "the live market: live market activity, what people actually pay in trades"), and the 0.0 vs dash rule is a
  two-item legend instead of the tail of one long sentence.
- Verified: `tests.test_muse_audit_fixes.ValuesMethodologyWording` (2 tests fail on the old page, pass on the new);
  `tests.test_launch_qa_surfaces` still passes.
- Not changed: the FantasyCalc series tooltip still says "live market activity"; it is outside the panel he approved.
  The new `vlegend-zero` list uses default list styling; not checked in a browser.
