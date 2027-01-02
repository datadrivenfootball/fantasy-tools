-- Rollback for jeg2217_merge_trebor_pena_20270101.sql: put the duplicate Trebor Peña
-- (4704) back as it was read on 2027-01-01.
--
-- NOT RUN AND NOT TESTED. Production write: needs Jeremy's yes. The begin/set local/
-- commit is added around the block as written, because the merge needed it.
--
-- Only for use after supabase/migrations/jeg2217_merge_trebor_pena_20270101.sql. It stops unless the merge is in place as that file left it.
-- Before the merge every status row from 2026-11-17 on was on 4704 and every earlier one on 3224 (37 rows), so the date
-- splits them exactly. Rows saved after the merge go to 4704 too, where they would have gone without it.

begin;
set local statement_timeout = '120s';
do $$
begin
  set local statement_timeout = '120s';
  perform 1 from public.players where player_key = 3224 for update;
  if (select count(*) from public.players
      where player_key = 3224 and full_name = 'Trebor Pena' and metadata->>'gsis_id' = '00-0041216'
        and metadata->>'sleeper_id' = '13356' and metadata->'merged_from' = '4704'::jsonb) <> 1
     or exists (select 1 from public.players where player_key = 4704 or id = '87b242d9-cfc4-470a-b198-cdcf97b9215e') then
    raise exception 'JEG-2217 undo: the merge is not in place as expected; nothing done';
  end if;
  if (select count(*) from public.player_status_history where player_key = 3224 and snapshot_date < date '2026-11-17') <> 37
     or exists (select 1 from public.player_status_history where player_key = 3224 and sleeper_id is distinct from '13356') then
    raise exception 'JEG-2217 undo: the status history is not as expected; nothing done';
  end if;
  -- player_key is GENERATED ALWAYS, so the old key needs OVERRIDING SYSTEM VALUE.
  insert into public.players (id, league_id, team_id, full_name, position, active, metadata, player_key)
  overriding system value
  values ('87b242d9-cfc4-470a-b198-cdcf97b9215e', null, 'e1877c42-cfb7-4351-bdb3-25b79e16306e', 'Trebor Peña', 'WR', true,
          '{"team": "JAX", "source": "sleeper-identity-refresh (JEG-502)", "sleeper_id": "13356", "roster_status": "practice_squad"}'::jsonb,
          4704);
  update public.player_status_history set player_key = 4704
   where player_key = 3224 and sleeper_id = '13356' and snapshot_date >= date '2026-11-17';
  update public.players set metadata = metadata - 'sleeper_id' - 'merged_from' where player_key = 3224;
end $$;
commit;

-- VERIFY: select player_key, count(*), min(snapshot_date), max(snapshot_date) from public.player_status_history
--         where sleeper_id = '13356' group by 1;   -- 3224: 37, 2026-10-09 to 2026-11-16; 4704: 44 or more, from 2026-11-17
