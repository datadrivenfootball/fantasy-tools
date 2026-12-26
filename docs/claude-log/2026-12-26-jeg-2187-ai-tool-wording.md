# JEG-2187: the AI tool says "this player"

**Date:** 2026-12-26

The AI tool still called a generic player "him" or "his" in seven places. They now follow Jeremy's 2026-10-29 rule (a
generic player is "this player" or "they"). Jeremy, 2026-12-26, on when to ship it: "B" (write it and deploy it on its own).

- `supabase/functions/mcp/tools.ts`: the three reasons for a drop to 0 ("no trade chart lists this player this week"),
  the `risers_fallers` description, and one comment.
- `supabase/functions/mcp/public-text.ts`: two explanations and the instructions of the public AI tool, which isn't
  deployed.
- `tests/test_jeg1130_settings_copy.py`: every server file of the AI tool is now checked for he/him/his, with a proof
  that each of the seven old wordings fails the check.

- `tests/node/mcp_answer_format_check.mjs`: six assertions follow the new sentence. One checks that the sentence is
  absent, so it would have passed on anything if it still looked for the old words.

Words only: no number, tool name, input or reply shape changes. No other file the deployed `mcp` bundles has changed
since its last deploy (v44, main a3fe9f552).

**Not done in this PR:** the deploy. It follows the merge, `mcp` only.

**Failing on main too, same errors with and without this change:** `test_connector_analyses` (3 failures, 13 errors) and
`test_mcp_week.test_get_values_week`. They expect USA Today, or 4 sources on Week 16, and fewer charts publish now.
