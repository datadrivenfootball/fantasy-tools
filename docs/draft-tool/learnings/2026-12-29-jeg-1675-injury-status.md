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

## Compare with the status now, not the first change

The first version returned the first change after pricing, so a player who went
Out and came back still read as Out. The check now compares his latest status
with his status on the pricing date.

## Paging

Run read-only on production data 2026-12-29, the view's query returns 4,712
rows for 919 players (the full history is about 75,000), so the loader needs
five pages. No `player_key` had two `sleeper_id` values that day.
