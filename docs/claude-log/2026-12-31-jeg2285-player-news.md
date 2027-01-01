# JEG-2285: news posts on the draft board's player card

Date: 2026-12-31

- `app/draft/draft-posts.js` (new): asks Bluesky's public search, from the reader's browser, for the latest posts naming the player on the card from RotoWire, ProFootballTalk and Ian Rapoport. Nothing is stored. Shows one post, up to three on request, and a Google News search link that is always there.
- `app/draft/draft-app.js`: the section sits at the bottom of the auction and snake player cards, under the existing `news` flag. Display only: no price, bid or saved draft changes.
- `app/draft/draft.css`, `app/draft/index.html`, `pipelines/build_draft_page.py`: styles and loading.
- `tests/test_draft_posts.py` and its registry entry (shard 4).
