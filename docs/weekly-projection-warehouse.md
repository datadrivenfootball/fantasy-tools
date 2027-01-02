# Weekly projection warehouse (JEG-1641)

Jeremy, 2026-11-14: "Run a process to warehouse everything that projects out
weeks." His decision the same day (A): daily full copies, no deletion; revisit
retention in the offseason. For these tables, that replaces the 2026-10-23 choice
of two copies a week. Source survey: JEG-1640 (`06-audit/weekly-projection-sources-2026-11-14.md`
in the handoff folder).

Storage only. No value, page, view or API reads these tables. The pure module `app/next/weekly-team-projection.js` takes these rows as input (JEG-1658,
`docs/weekly-team-projection.md`); the browser has no read path to them yet. Nothing is blended
with ROS (Jeremy 2026-10-29), and a missing number is null, never 0.
Migration: `supabase/migrations/jeg1641_weekly_projection_warehouse_20261114.sql`
(project `iskiybsimubiujwuchsl`). All four tables are append-only: triggers
reject UPDATE, DELETE and TRUNCATE, RLS is on, and only the service role can
access them. One consequence: a duplicate-player merge (JEG-1351) cannot repoint
`player_key` in these tables, because of the foreign key to `players` plus the
trigger. Such a merge has to disable the trigger inside its own reviewed
migration, with Jeremy's yes. A run whose insert fails partway leaves rows with
no `source_projection_runs` row. Treat those as incomplete: every query below
reads through the run log.

## What is stored

| Table | Grain | Written by |
|---|---|---|
| `source_weekly_projections` | run x source x player x target week | ESPN: `save_espn_weekly.py` (espn-weekly-store.yml). Sleeper, CBS: `save_projection_warehouse.py` (weekly-projection-warehouse.yml) |
| `source_projection_runs` | run x source: `as_of`, content week, target weeks, rows written, detail (unresolved count, CBS weeks not offered, byes) | the same savers, after that source's rows |
| `nflverse_schedule_snapshots` | run x game: the season's nflverse `games.csv` rows (week, gameday, teams, scores, spread, total) | `save_projection_warehouse.py` |
| `nflverse_injury_snapshots` | run x player: the latest week of nflverse's official injury report, QB/RB/WR/TE | `save_projection_warehouse.py` |
| `player_status_history` (existing, JEG-521) | day x Sleeper player: Sleeper `status`, `injury_status`, depth chart | `save_player_status_history.py` (unchanged) |

Per source in `source_weekly_projections`:

| Source | `coverage` | Target weeks | Points | Stat line (`stats`) |
|---|---|---|---|---|
| espn | every_week | content week to 18 | `points_*` = ESPN's projected stat line rescored with the `v_player_game_actuals` formula; `source_points` = ESPN `appliedTotal` (leaguedefaults/3 scoring). 0 for a bye or out (MR-20, as ESPN gives it); `stats._has_projection` tells padding from a real 0 (JEG-1683, below) | 9 mapped stat keys (passing/rushing/receiving yards and TDs, interceptions, receptions, targets) |
| sleeper | every_week | content week to 18 (Sleeper offers no skill-position weeks 19+) | `pts_std / pts_half_ppr / pts_ppr` as given (RotoWire) | Sleeper's full stat dict as given (about 56 keys), plus `_company` |
| cbs | current_week | the weeks CBS really serves (current and sometimes next) | non-PPR page total; half/PPR = plus 0.5/1 per reception (the existing puller) | none |

`scoring_basis` on every row says the same thing. Identity: `source_player_id`
is always the source's own id: ESPN id, Sleeper id, or for CBS
(no id on the page) `normalized name|position|team`. `player_key` comes from `PlayerIndex` (ids first, names last)
and is null when unresolved; the row is still kept. `sleeper_id` is filled where
an id crosswalk gives exactly one.

Limits found on 2026-11-14 (not fixed here):
- CBS: a page whose title cannot be read counts as "week not offered", so a
  CBS layout change shows as 0-row runs (check `rows_written`), not a failure.
- Sleeper status (`player_status_history`): the Sunday 16:30 UTC run overwrites
  that day's morning row (upsert on date and player), so the morning status of
  a Sunday is not kept.
- nflverse injuries list only the latest report week. A future week's status is
  unknown until that week's report.

### ESPN zero rows: `has_projection` (JEG-1683)

ESPN sends a weekly projection block for every player it lists and every week,
and pads bye, out and no-role weeks. In weeks 15 and 18 of the 2026-11-16 runs
(JEG-1654), about half the ESPN rows had 0 points (for example, 84 of 131 TEs
were above 0). Sleeper writes no such rows. `points_*` is never null for ESPN,
so a 0 alone does not say whether ESPN projected the week.

The payload does say. Every TE weekly projection block from the public
`leaguedefaults/3` endpoint on 2026-12-17 showed the pattern (2,318 blocks,
weeks 1 to 18). The 856 padded blocks had an empty `stats` object and
`appliedTotal` 0. Of those, 509 were for players ESPN listed ACTIVE, so injury
status cannot be used instead. The 1,462 real blocks each carried ESPN's stat
dict and a non-zero `appliedTotal`. The saver now stores that difference in the
existing `stats` jsonb as `_has_projection` (`true` or `false`), the same way
Sleeper rows carry `_company`. No column or migration is needed, and every row
is still stored.

**Read rule.** For an ESPN row:

- `stats._has_projection = true`: ESPN projected the week. A 0 is a real 0.
- `stats._has_projection = false`: padding (bye, out or no role). Treat it as
  **no projection**. Skip it in best-lineup, agreement and accuracy reads. Never
  count it as 0 points.
- Key absent (rows written before JEG-1683): use `source_points` (ESPN
  `appliedTotal`). Non-zero means projected; 0 or null means padding.

Sleeper and CBS rows do not use the rule: their rows are projections as given.
The same rule in Python is `projection_warehouse.espn_has_projection(row)`.

```sql
case when p.source <> 'espn' then true
     when p.stats ? '_has_projection' then (p.stats->>'_has_projection')::boolean
     else coalesce(p.source_points, 0) <> 0
end as has_projection
```

Not changed here: `projection_snapshots` (the per-game ESPN store in
`save_espn_weekly.py`) keeps 0 for out weeks as before (MR-20), and the
JEG-1658 module on PR #1474 still reads "ESPN above 0". It can switch to this
rule after both merge.

### Considered and dropped: FantasyPros

FantasyPros was in the first version of this PR and was removed before merge.
Jeremy, 2026-11-14: "We don't need 10 rows per day of anything." Without a
login, its weekly projection page embeds only about the top 10 players per
position, so it gave about 40 rows a day, and its pages for later weeks show
last season's data. The Muse signed-in feed (`weekly_fantasypros_*`, JEG-1195)
is separate and has no rows. The applied migration still allows
`source = 'fantasypros'` in its check constraints, and nothing writes it. That
is harmless, and the migration was not changed because it is already applied.

## Schedule

All times are UTC, set by pg_cron through `public.dispatch_gha_workflow`.

| Job | When | Writes |
|---|---|---|
| `espn-weekly-store-live` / `-sunday` (existing) | 12:40 daily, 16:20 Sunday | espn rows |
| `weekly-projection-warehouse-daily` | 13:30 daily | sleeper, cbs, nflverse_schedule, nflverse_injuries |
| `weekly-projection-warehouse-sunday` | 16:40 Sunday (before the 12:00 CT kickoffs) | the same |

A run is about 36 Sleeper requests (0.5 s apart), up to 12 CBS pages
and 2 nflverse release files. No login. A failed source writes no run row
and does not stop the other sources. The run then exits 1, and
`record_monitor_check` marks `weekly_projection_warehouse` not ok.

## Freshness and size

`pipelines/check_projection_warehouse.py` reads the newest `as_of` per source
from `source_projection_runs`:

- A source is **stale** when its newest run is more than 26 h old, or when it has
  never run. Every source alerts. Nothing is due from 2027-01-12, the Tuesday after Week 18 (offseason).
- It runs as a step in weekly-projection-warehouse.yml (`--warehouse-run`),
  where a stale Sleeper, CBS, nflverse schedule or nflverse injuries run fails
  the run. That step does not judge ESPN, which espn-weekly-store writes
  (JEG-1768; Jeremy 2026-11-30: "Drop ESPN (Recommended)"). All five sources,
  ESPN included, are checked hourly in source-lateness.yml (`--alert`), which
  has its own schedule. There it opens, updates and closes one GitHub issue,
  "Weekly projection warehouse is stale" (label `warehouse-stale`), the same way
  the source-late issue works.
- Size alert: the same check flags a problem when the **database passes 6 GiB**
  (75% of the Pro plan's 8 GB included disk; the database was 1,150 MB on
  2026-11-14) or when **the four warehouse tables pass 1 GiB** (the point to
  revisit retention). It reads sizes through `public.source_weekly_warehouse_size()`.

When the issue opens: check the newest runs of the two workflows. A source with
an `error` or `problems` entry in the run log failed its pull or its row floor,
and a 403 means the site turned the pull away. A source with no run at all
means the pg_cron job did not dispatch (`select jobname, active from cron.job`).
Pausing or editing a job is a production change, so ask Jeremy.

Reading the timestamps (JEG-1768, 2026-11-30):

- `as_of` is when the run saved its rows. The stamp in a local-runner log name
  (`~/Library/Logs/ddf-runner/<stamp>-<workflow>.log`) is the dispatch time.
  Use the log's `Acquired run lock` line for when it actually ran.
- The ESPN row is written by espn-weekly-store, not by this workflow, and the
  local runner's lock does not run jobs in dispatch order. On 2026-11-30 the
  ESPN job (dispatched 12:40) ran at 14:23:32, after the warehouse step at
  14:23:20. No source had run on 2026-11-29 because Actions was off before
  the runner took over, so ESPN really was 49.7 h old, and the warehouse run
  went red for a job it does not run. That is why the warehouse step now skips
  ESPN and leaves it to the hourly alert, which had already opened its issue
  at 13:56.

Size projection (estimate made 2026-11-14 from measured row counts, not yet a
measured size): one daily run is about 5,500 ESPN rows, 3,700 Sleeper rows, 700
CBS rows, 272 schedule rows and about 110 injury rows,
roughly 4 to 5 MB with indexes. The count shrinks as weeks pass, because fewer
future weeks remain. That comes to about 150 MB through week 18 of 2026, and
about 1 GB for a full season captured daily from August. Replace this with
measured numbers after a week of runs:

```sql
select relation, pg_size_pretty(bytes) from public.source_weekly_warehouse_size();
```

## Example queries

A player's latest projection for next week, one row per source:

```sql
with latest as (
  select distinct on (source) source, run_id
    from public.source_projection_runs
   where source in ('espn', 'sleeper', 'cbs')
   order by source, as_of desc)
select p.source, p.as_of, p.target_week, p.points_std, p.points_half_ppr, p.points_ppr,
       p.source_points, p.scoring_basis, p.stats
  from public.source_weekly_projections p
  join latest l using (source, run_id)
 where p.player_key = :player_key
   and p.target_week = public.nfl_content_week((now() at time zone 'America/New_York')::date) + 1;
```

All future weeks for a player from the latest ESPN and Sleeper runs, with bye
weeks from the latest schedule:

```sql
with latest as (
  select distinct on (source) source, run_id
    from public.source_projection_runs
   where source in ('espn', 'sleeper')
   order by source, as_of desc),
sched as (
  select s.* from public.nflverse_schedule_snapshots s
   where s.run_id = (select run_id from public.source_projection_runs
                      where source = 'nflverse_schedule' order by as_of desc limit 1))
select p.target_week, p.source, p.team, p.points_half_ppr,
       not exists (select 1 from sched g where g.week = p.target_week
                     and p.team in (g.home_team, g.away_team)) as team_has_no_game
  from public.source_weekly_projections p
  join latest l using (source, run_id)
 where p.player_key = :player_key
 order by p.target_week, p.source;
```

The same projection as it stood on an earlier date (point in time), and its history:

```sql
-- as of a moment: the newest run at or before it
select p.* from public.source_weekly_projections p
 where p.run_id = (select run_id from public.source_projection_runs
                    where source = 'sleeper' and as_of <= :as_of_ts order by as_of desc limit 1)
   and p.source = 'sleeper' and p.player_key = :player_key;

-- how one week's projection moved, run by run (complete runs only)
select p.as_of, p.source, p.points_half_ppr
  from public.source_weekly_projections p
  join public.source_projection_runs r using (run_id, source)
 where p.player_key = :player_key and p.target_week = :week
 order by p.source, p.as_of;
```

Latest injury and status inputs for a player:

```sql
select * from public.nflverse_injury_snapshots
 where player_key = :player_key order by as_of desc limit 1;
select * from public.player_status_history
 where player_key = :player_key order by snapshot_date desc limit 1;
```

Row counts per source and week for one run (the run check):

```sql
select p.source, p.target_week, count(*)
  from public.source_weekly_projections p
  join public.source_projection_runs r using (run_id, source)
 where r.as_of > now() - interval '1 day' group by 1, 2 order by 1, 2;
```

## Relation to JEG-944

`source_projection_captures` (two copies a week, first one wins, three rows per
player for the three formats) is unchanged. Its gate (`check_projection_captures.py`)
and the JEG-945 scoring read it. The warehouse covers the same ESPN and CBS
weeks every day. Retiring the JEG-944 ESPN and CBS rows is a later decision, for
the offseason retention review.
