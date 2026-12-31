# Sign-in and saved leagues on the page (JEG-2283, second pass)

Jeremy, 2026-12-29: "I'm ok for you to go live with sign-in and build as drawn." How it works: `docs/draft-tool/saved-leagues.md`.

**Choices the design did not settle.** No switcher in the header (no room, not drawn): a line under it names the open league.
The copy not chosen in a conflict is kept in the browser. Changes made while signed out are asked about. An import into a
saved league asks first. Delete can be undone until the next action.

**Verified.** `tests.test_draft_leagues` (headless Chromium, fake account server) and `tests.test_draft_account`; the layout
test also with `--sans` set to Verdana. Each guard was removed in turn to see its test fail: the token match, the version check
on load, the signed-out question, the account switch, the kept copy, full storage, the late import, the link, the import question.

**Claimed, not confirmed.** The real Auth and table answers match the fake ones. No email was sent and no real session was used.
