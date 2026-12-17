## 2026-12-17 - JEG-1766 Vegas lines must be decimal strings

Contract: `assemble` in `app/draft/draft-data.js` accepts only numbers and decimal strings for a Vegas line, and counts rejects.

### Verified (check named)
- Before the fix, `AssembleBundle.test_vegas_lines_must_be_decimal_strings` fails: "  " read as 0, "0x10" as 16, "1e3" as 1000 (ran with the fix reverted).
- After the fix it passes, and `tests.test_draft_core`, `test_draft_engine`, `test_draft_te_premium`, `test_draft_tendencies`, `test_draft_vegas_paste` and `node tests/test_draft_values_flow.js` pass.
- Cases: "  ", "0x10", "1e3" are rejected and counted in `dropped.vegasRejected`; "-3.5", "+7", "45" and the number 12.5 price; "" and null stay missing, not counted.
- Existing assertion in `test_draft_core` on `dropped` and the `draft_app_fixture` bundle gained the new key `vegasRejected: 0`. The rule did not change; the object has one more field.
- No open PR touched `app/draft/draft-data.js` (checked all open PRs' file lists).

### Claimed, not confirmed
- `tests.test_draft_app_render` skipped here (no browser run), so the render path is unchecked. Nothing in `app/draft` outside `draft-data.js` reads `dropped`.
- The Mac gate was not run.
