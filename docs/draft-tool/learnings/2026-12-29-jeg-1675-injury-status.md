# JEG-1675 Injury status view — learnings (2026-12-29)

## Same-day ambiguity

The history is daily, so a row dated the same day as the pricing date is
ambiguous: was it captured before or after the pricing inputs were pulled?
Decision: treat same-day rows as "before" (part of the pricing snapshot). This
avoids false-positive change flags on the day of a data refresh.

## "Unknown" vs "new"

Season projections were pulled 2026-09-11, before the history starts
(2026-10-09). A pricing date before the player's first row returns `"unknown"`,
not `"new"` or `"changed"`. We cannot assert a change because we have no
baseline; we only know the history does not cover that window.

## Null injury_status means healthy, not missing

`null` is a valid, meaningful status value ("no injury listed"). The view
keeps null rows, and the JS preserves them. Missing data is expressed by the
absence of any row for a player, not by null.

## Duplicate sleeper_id -> player_key

Two Sleeper player IDs can map to the same `player_key`. The view resolves
this with `distinct on (player_key, snapshot_date) order by player_key,
snapshot_date, sleeper_id`, picking the smallest `sleeper_id` on ties.
The JS never sees `sleeper_id`; it only groups by `player_key`.

## Paging

The view returns all rows (not just current-season). With ~950 rows/day since
2026-10-09 (~80 days at time of writing = ~8k rows, compressed by the
first/change/latest filter to a fraction), a single page is likely enough for
the 2026 season, but the loader pages at 1000 rows like `draft-data.js` for
correctness in future seasons.
