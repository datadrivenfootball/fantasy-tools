## 2026-12-26 - JEG-2219 content dates for ESPN and ADP

Replaces the "null is a schema constraint" rule for ESPN and ADP in
[JEG-2054](2026-12-25-jeg-2054-content-age.md).

- **ADP already had a date.** `draft_adp.drafts_to` is the last day of the drafts
  FFC averaged. No migration was needed.
- **ESPN has none, so compare prices.** `dollars`, `aav` and `adp` were identical in
  every pull from 2026-12-14 to 2026-12-25, while `aav` and `adp` still moved daily
  on 2026-11-27 to 2026-11-29.
- **Leave the player's team out of the comparison.** It changed on 2 to 4 rows a day
  while every price was frozen, so including it would have hidden the freeze.
- **`rank_overall` and `dollars` were the same in all 15 pulls read** (2026-11-27 to
  11-29 and 2026-12-14 to 12-25), so on their own they can't show that ESPN is live.
  `aav` and `adp` can.
- **Page the reads.** A pull is 1,200 rows and the API returns at most 1,000 a request.
