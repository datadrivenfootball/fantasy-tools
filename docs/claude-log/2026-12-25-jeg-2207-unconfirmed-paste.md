## 2026-12-25 - JEG-2207: unconfirmed paste must not change my team in an auction

`readPaste()` in `app/draft/draft-app.js` had a guard that only blocked the
`res.me` write for snake drafts when `applyLeague` returned undefined (the user
had not confirmed yet). In an auction with sales recorded and a same-named
league pasted, `res.me` was written and `commit()` was called before the user
clicked confirm a second time. The fix is a one-word change: drop `&& isSnakeDraft()`
so both auction and snake early-return when `done` is falsy.

### Verified (checks named)
- `DraftPage.test_unconfirmed_paste_does_not_change_my_team_in_auction` FAILS
  without the fix (`me` changes to 0 before confirm) and PASSES with it.
- `test_draft_league.py`, `test_draft_auction_paste.py`: 181 passed, 0 failed.

### Claimed, not confirmed
- Full gate was not run; draft-only gate is the lane gate for this change.
