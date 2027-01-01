# More league settings (JEG-2305, part 2)

Jeremy, 2026-12-29: "there should be more fields for additional common league settings." Setup has the fields of mockup 17:
RB/WR and WR/TE flex, IR, points per carry, first downs, yardage games and 2-point plays. How each works:
`docs/draft-tool/phase1.md`, "More league settings"; the flex math: `docs/draft-tool/engine.md`.

**Choices the brief did not settle.** RB/TE flex (Sleeper) counts as FLEX with a note. A 2-point play is one field, and
platforms that score its three kinds differently have them listed instead. ESPN managers show first and last name when the
league gives them. Carries are held to 10 points either way, the unpriced settings to 100.

**Needs Jeremy.** The migration changes a view he approved by its exact definition. It is not applied, and
`tests/test_security_approvals.py` fails with it in the tree until he approves it.

**Verified.** `tests.test_draft_league_settings`; every `tests/test_draft_*.py` (1,263 tests), `.js` and `.mjs`; the screen
tests again with the page font set to Verdana. No change for leagues without the new settings: 600 random drafts in 6 league
shapes gave the same prices, bids, rosters, snake numbers and links as the branch base, twice (with and without carries in the
data; one-off comparison, not kept as a test). The migration and its rollback ran on an empty local Postgres.

**Claimed, not confirmed.** The importer codes in the "Not seen in one" column.
