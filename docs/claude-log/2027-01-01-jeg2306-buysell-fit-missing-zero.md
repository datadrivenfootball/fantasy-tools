## 2027-01-01 - JEG-2306 item 2: Buy / Sell's natural-fit tag counts a missing chart price as 0

Jeremy, 2026-12-29 (JEG-2143): "A: Count 0 there too". Buy / Sell's tag still used the engine's estimate, so it could
disagree with Build a Trade's check. It now reads `DDF.league.fitRows`, the same rows as the other fit checks.

- Learn's "Missing" entry said this tag still used the estimate; corrected.
- What can change: the tag, which swaps are suggested and in what order, and the swap's Roster fit lines. The lists, gaps
  and values don't read these rows.
- No change for readers today: the tag needs three current trade charts and only FantasyCalc is current.
- The new test fails without the fix (tags differ from the run with plain 0s).
- FantasyCalc's estimate still counts here (item 4, Jeremy's choice).
- `test_jeg2109_final_week_render` failed on a build whose values are already final (live data since tonight; the pinned
  gate data is older). It now reads its "before" page as not final.
