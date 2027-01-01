-- JEG-1675 Draft tool: injury status view for the curated news feed.
-- Exposes a read-only public view of player injury status changes so the
-- draft page can flag players whose status changed after their pricing date.
-- Jeremy approved it 2026-12-29: "Yes read a small public view of injury
-- history." config/security_approvals.json holds this file's hash, so any edit
-- here, even to a comment, ends that approval until the entry is updated.
-- New object only; no table, policy or function is touched.
--
-- The view runs with its owner's rights (not security_invoker) on purpose:
-- anon cannot read public.player_status_history, and this view shows only
-- three columns (player_key, snapshot_date, injury_status) for players with
-- a non-null player_key. Idempotent.
--
-- Design decisions (JEG-1675, 2026-12-29):
--   - Returns only the first row per player, rows where status changed from
--     the previous row, and the latest row, to keep downloads small.
--   - Two sleeper_ids may share a player_key; we pick deterministically by
--     taking the row whose sleeper_id sorts first as text.
--   - null injury_status means "no injury listed" (healthy/not restricted);
--     it is kept and treated as a valid status value, not filtered out.
--   - Rows with null player_key are excluded entirely.
begin;

create or replace view public.draft_injury_status as
with
-- Canonical player-key rows: one row per (player_key, snapshot_date),
-- using the smallest sleeper_id to break ties deterministically.
canonical as (
  select distinct on (player_key, snapshot_date)
    player_key,
    snapshot_date,
    injury_status
  from public.player_status_history
  where player_key is not null
  order by player_key, snapshot_date, sleeper_id  -- smallest sleeper_id wins ties
),
-- Lag the injury_status to detect changes.
lagged as (
  select
    player_key,
    snapshot_date,
    injury_status,
    lag(injury_status) over (partition by player_key order by snapshot_date) as prev_status,
    row_number() over (partition by player_key order by snapshot_date)       as rn_asc,
    row_number() over (partition by player_key order by snapshot_date desc)  as rn_desc
  from canonical
)
select player_key, snapshot_date, injury_status
from lagged
where
  rn_asc  = 1                           -- first row for this player
  or rn_desc = 1                        -- latest row for this player
  or injury_status is distinct from prev_status  -- status changed from previous row
order by player_key, snapshot_date;

-- Of the public roles, anon and authenticated may read and nothing more.
-- service_role keeps its own access.
-- Supabase's default privileges give new objects more than select, so clear
-- the two public roles by name first.
revoke all on public.draft_injury_status from public, anon, authenticated;
grant select on public.draft_injury_status to anon, authenticated;

comment on view public.draft_injury_status is
  'JEG-1675 draft tool: compact injury status history per player (first row, '
  'change rows, latest row). Three columns only: player_key, snapshot_date, '
  'injury_status. Read-only; anon and authenticated.';

commit;
