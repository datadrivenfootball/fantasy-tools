# Draft rules: keep Jeremy's status page current (JEG-1952)

`app/draft/CLAUDE.md` now tells every draft session to read Jeremy's status
page and its comments at the start of a run, and to update that same page
whenever work merges, a ticket or test changes, or he decides something. The
scheduled Draft Lead reads this file from main on each run, so it follows the
rule too.

**Verified:** `git diff` shows docs only.

**Claimed, not confirmed:** that a scheduled Draft Lead run can publish to the
page without a permission prompt. The next run after the merge will show it.
