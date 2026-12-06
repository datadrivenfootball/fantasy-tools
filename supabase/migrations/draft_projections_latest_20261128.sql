-- JEG-1667 Phase 1: the draft tool page reads projections client side and
-- needs each row's player name. fp_season_projections has no name and
-- public.players is not public, so this view joins the two and exposes the
-- name and nothing else from players.
-- Applied 2026-11-28 via the Supabase MCP on Jeremy's yes (2026-11-28, "A to
-- all": "a public Supabase view with names, which needs a migration").
-- New object only; no table, policy or function is touched.
--
-- The view runs with its owner's rights (not security_invoker) on purpose:
-- anon cannot read public.players, and the view shows only full_name for
-- players who have a projection row. Projections themselves are already
-- public (anon_read_20261008). Latest snapshot per season. Idempotent.
begin;

create or replace view public.draft_projections_latest as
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
