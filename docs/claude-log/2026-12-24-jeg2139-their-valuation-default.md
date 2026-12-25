## 2026-12-24 - What "Their valuation" starts on without the analyst charts (JEG-2139, PR #2790)

Contract: option A on the ticket (Jeremy, 2026-12-24). With fewer than two analyst charts current, "Their valuation" on Trade
& Waiver Recommendations and Build a Trade starts on Live market (FantasyCalc), says so, and goes back by itself. The reader's
own choice is kept.

- The choice is kept in the page's history entry (Back, reload) and goes with an offer as `tv=`. The automatic start is never
  saved or carried as a choice.
- A picked single source with no current values judges nothing and is named. It is read from the values, not the hold flag, so
  a source on hold that still carries values is judged as before.
- A Natural fit needs two public trade charts. While FantasyCalc is the only one, none can be listed; the page now says so.

### Verified (check named)
- `tests.test_jeg2139_their_valuation_default` on the pinned snapshot: both pages at 0 to 3 charts, and Find to Build and Back.
- `tests.test_find_held_chart` now runs on the snapshot (it skipped every case there before); its guard test passes.
- An independent review of `5f84d9dc6` found the lost and wrongly saved choices fixed here.

### Claimed, not confirmed
- The behavior on the published site: not merged yet.
