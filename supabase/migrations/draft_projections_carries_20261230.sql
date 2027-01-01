-- JEG-2305: adds projected carries (rush_att) to the draft tool's projections
-- view, for leagues that score points per carry.
-- NOT APPLIED. The view is on the list of findings Jeremy approved
-- (config/security_approvals.json); a new definition needs his yes, then this
-- file and its rollback in that entry's files, with defined_in pointing here.
-- The page works the same before and after: it reads every column the view has.
--
-- Same view as draft_projections_latest_20261128.sql with one column added last
-- (create or replace can only add columns at the end), the same owner's rights
-- and the same grants. rush_att is already readable by anyone in
-- fp_season_projections (anon_read_20261008). Tight ends have none: null, not 0.
-- Rollback: supabase/rollbacks/draft_projections_carries_20261230.sql
begin;

create or replace view public.draft_projections_latest as
select f.season, f.snapshot_date, f.player_key, n.full_name as player_name, f.position, f.team,
       f.passing_yards, f.passing_tds, f.interceptions, f.rushing_yards, f.rushing_tds,
       f.receptions, f.receiving_yards, f.receiving_tds, f.fumbles_lost,
       f.rush_att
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
  'JEG-1667 draft tool: the latest FantasyPros season projection snapshot per season, with player names. rush_att added by JEG-2305.';

commit;
