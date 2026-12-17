## 2026-12-17 - JEG-1961 lineup card header compare races the Sources dot

Contract: stop `test_trade_card_at_375_and_desktop` flaking on the header compare, without weakening it.

PR #1705 (JEG-1836) edits the same `header:` line of the test's READ script, but only to drop the bookmark tip. It does not touch the Sources dot, so it does not fix this race. This change edits other lines (`open()`, a helper, the assertion) so the two merge cleanly.

### Verified (check named)
- Two races, not one. Scratch test, two `mode=league` pages, random 0 or 1.5 s status fetch delay, unfixed header compare: failed 4 of 6 runs. Waiting for the dot alone still failed 4 of 6: both pages had the dot but at different places in the nav, because site.js paints the dot and `apply()` adds the nav links, each before `.morewrap`, in either order. Same-length headers, first difference at the `<nav>` start.
- With the wait plus the position-free dot compare: 20 of 20 passed in the same scratch test, both widths each run.
- The dot's markup is still compared whole, and the test now asserts the dot is present, so a missing or changed dot still fails.

### Claimed, not confirmed
- The real test cannot reach the header assertion in this cloud container: it fails earlier, on `them: totals vs the independent lineup` (None vs '0.0'), on unmodified `origin/main` too. Local data is likely the cause. The 20-run proof is the scratch harness above, not the real test.
- The nav order itself (dot first or after the links) is a site-side nondeterminism left alone.
