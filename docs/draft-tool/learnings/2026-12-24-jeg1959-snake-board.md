## 2026-12-24 - Snake board (JEG-1959)

- $0 picks through the auction engine leave all the money in the room, so its
  live "ours" rises with every pick. A snake screen reads `model.prices.ours`.
- `draft-app.js` redraws with `innerHTML`, so focus and scroll are lost and a
  second click or a held key lands on whatever moved there. Give controls an id
  and restore focus; ignore `e.detail > 1` and `e.repeat` on anything that
  records or clears. A `<select>` that redraws on change breaks typing a name
  into it, so the order also has arrow buttons.
- `onInput` redraws `#rows` and `drawBlock()` redraws `#block`. Another board
  must branch inside `rowsHtml()` and `blockHtml()`, or a search brings the
  auction table back.
- A new file in `app/draft/` must also go in `PAGE_FILES`
  (`pipelines/build_draft_page.py`). `test_draft_publish` catches a missing one;
  run it, since the page works from source without it.
- Test Setup by clicking. The first version read `act` above its `var`, so the
  type buttons did nothing, and no test that starts from a ready state saw it.
- `encodeState` and `decodeLink` are async; await them in tests.
