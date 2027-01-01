## 2026-12-29 - JEG-2277: the freshness page no longer says an unpublished week "arrived"

- A hold on the week already shown (a fidelity hold, which has no chain stage) made a source that was a week behind read "Week 17 arrived but is held back".
- `summarize()` in `app/next/site.js` now uses `newWeekHeld` (JEG-2139) for that sentence, so such a source says "Not yet published for Week 17."
