## 2026-12-26 - A search test read Build's count before the page filled it (JEG-2240)

`test_one_entered_on_waivers_reaches_build_a_trade` failed now and then with an empty `#wv-count`. Tests only; no page change.

- Cause: the test waited for Build's waivers panel, then read the count at once. The panel is on the page from the start; the count
  comes when the values are in (`init()` in `build-trade.js`), about 200 ms later. On a fast run the browser is busy with the values
  and answers after them, so the test nearly always passed.
- Fix: wait for `build-live`, which Build sets once it has drawn with the values (other Build tests wait for it too), then read.
- To make a gap like this show every time, make the engine look for its values every 1500 ms instead of every 60 (`wait` in
  `ddf-engine.js`), or slow the processor 6 times. Holding the data files does not work: they hold back the whole page.
- During the gap a reader sees no count at all, not a wrong one.

### Verified (check named)
- Main's test, engine 1.5 s late: fails 5 of 5 with the message seen on 2026-12-26. The other 17 tests in the file pass, and only this
  one fails with the processor slowed 6 times, so no other test there has the mistake.
- The fixed test: 20 of 20 in a row, 5 of 5 with the engine late, 3 of 3 with the slow processor. The whole file: 18 of 18, also with
  the engine late.
- It still fails when the entered list is gone as Build opens, at normal speed and with the engine late.
- The two tests in `test_public_site_render.py` that use this file's helpers pass on a public build with the engine late.
- `tests/test_validate_shards.py` passes.
### Claimed, not confirmed
- The full gate, GitHub's checks and the pinned data were not run.
