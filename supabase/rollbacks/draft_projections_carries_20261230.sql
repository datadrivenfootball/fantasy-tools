-- Rollback for supabase/migrations/draft_projections_carries_20261230.sql
-- JEG-2305: puts back the view of draft_projections_latest_20261128.sql.
-- create or replace cannot take a column away, so it is dropped and made again
-- in one transaction. The draft page works either way.
begin;

drop view if exists public.draft_projections_latest;

create view public.draft_projections_latest as
select f.season, f.snapshot_date, f.player_key, n.full_name as player_name, f.position, f.team,
       f.passing_yards, f.passing_tds, f.interceptions, f.rushing_yards, f.rushing_tds,
       f.receptions, f.receiving_yards, f.receiving_tds, f.fumbles_lost
from public.fp_season_projections f
join (select season, max(snapshot_date) as snapshot_date
      from public.fp_season_projections group by season) l
  on l.season = f.season and l.snapshot_date = f.snapshot_date
left join (select distinct on (player_key) player_key, full_name
           from public.players where player_key is not null
           order by player_key, active desc nulls last, id) n
  on n.player_key = f.player_key;

grant select on public.draft_projections_latest to anon, authenticated;
comment on view public.draft_projections_latest is
  'JEG-1667 draft tool: the latest FantasyPros season projection snapshot per season, with player names.';

commit;
