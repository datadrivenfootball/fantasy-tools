# 2027-01-02: FantasyCalc credit on the AI guide page (JEG-1544)

DDF Site Lead, continuing PR 2682. Its full Mac gate failed one test on `2ba0c1b49`: `ai-instructions.html` shows DDF Value
without the credit. The build writes that page, so the January 1 scan of the page sources could not see it.

- `write_ai_guide` adds a small "Sources: FantasyCalc" footer. The public build calls `ai_guide_html` without it.
- A new test covers that page without needing a build.
- Merged `origin/main`.

## Verified (check named)

- After a full `make sync`: `tests.test_fantasycalc_attribution` (4, including every built page), `tests.test_muse_ai_guide`
  (11), `tests.test_public_privacy` (106) and `tests.test_public_build` (34, 1 skipped) pass.

## Claimed, not confirmed

- Full gate on this head, and the live site.
