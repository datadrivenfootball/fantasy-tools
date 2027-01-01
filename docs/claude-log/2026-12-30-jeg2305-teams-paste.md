# Teams and managers from a paste (JEG-2305, part 1)

Jeremy, 2026-12-29: "I can just paste a page like the managers page." Setup now reads it, each team can have a manager, and
"Show teams as" picks how teams are named everywhere. How it works: `docs/draft-tool/phase1.md`, "Teams and managers".

**Choices the brief did not settle.** Team name only stays the default. One team left over is matched by elimination. Two
teams that would read the same show both names.

**Verified.** `tests.test_draft_teams_paste` (auction and snake at 390, 1366 and 1920 px); every `tests/test_draft_*.py` and
`.js`. With no managers, the HTML of every screen matches the branch base in 9 states at 390 and 1366 px, apart from Setup's
new parts (one-off comparison, not kept as a test).

**Claimed, not confirmed.** That real Sleeper, ESPN Members and Yahoo Managers pages look like the ones in the tests. None has
been seen.
