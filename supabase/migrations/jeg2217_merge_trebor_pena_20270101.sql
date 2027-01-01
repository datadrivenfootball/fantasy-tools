-- JEG-2217: merge the duplicate Trebor Peña (4704) into the original row (3224).
--
-- APPLIED 2027-01-01, about 1:20 PM Central, on production (iskiybsimubiujwuchsl).
-- Jeremy, 2027-01-01, on this exact SQL: "Yes, merge them". A record of what ran:
-- do not run it again (the first check would stop it). Data only, no DDL.
--
-- Read back the same day: one row is left, 3224 "Trebor Pena", WR, with
-- metadata.gsis_id 00-0041216, sleeper_id "13356" and merged_from 4704. It has 81
-- player_status_history rows (37 of its own, 2026-10-09 to 2026-11-16, and 44 from
-- 4704, 2026-11-17 to 2026-12-31). 4704 is gone.
--
-- Why these are one person: every status row on both carried Sleeper id 13356, and
-- the two rows agreed on name (apart from the accent), position and club.
-- sleeper-identity-refresh (JEG-502) inserted 4704 because the name match kept
-- accents; tests/test_jeg2217_accent_names.py covers the fix.
--
-- The begin/set local/commit around the block is part of what ran. The first try,
-- the block alone, hit the connection's 15 s statement timeout and rolled back: the
-- block's own "set local" comes too late to change the limit it is running under.
--
-- The site's players.json is sealed with the final Week 17 values, so it keeps both
-- rows until next season's first bake.
--
-- Undo: supabase/rollbacks/jeg2217_merge_trebor_pena_20270101.sql (not run or tested).

begin;
set local statement_timeout = '120s';
do $$
declare n int;
begin
  set local statement_timeout = '120s';
  perform 1 from public.players where player_key in (3224, 4704) for update;
  if (select count(*) from public.players o join public.players d on d.player_key = 4704
      where o.player_key = 3224 and o.full_name = 'Trebor Pena' and d.full_name = 'Trebor Peña'
        and o.position = 'WR' and d.position = 'WR' and o.team_id = d.team_id
        and o.metadata->>'gsis_id' = '00-0041216' and not o.metadata ? 'sleeper_id'
        and d.metadata->>'sleeper_id' = '13356' and not d.metadata ? 'gsis_id') <> 1 then
    raise exception 'JEG-2217: the two rows changed; nothing done';
  end if;
  if exists (select 1 from public.player_status_history where player_key in (3224, 4704) and sleeper_id::text is distinct from '13356') then
    raise exception 'JEG-2217: the status history names another Sleeper id; nothing done';
  end if;
  select (select count(*) from public.player_game_stats where player_id = d.id)
       + (select count(*) from public.ranker_rankings where player_id = d.id)
       + (select count(*) from public.player_value_notes where player_id = d.id)
    into n from public.players d where d.player_key = 4704;
  if n > 0 then
    raise exception 'JEG-2217: % rows would be deleted or blanked with the duplicate; nothing done', n;
  end if;
  update public.player_status_history set player_key = 3224 where player_key = 4704;
  update public.players
     set metadata = metadata || jsonb_build_object('sleeper_id', '13356', 'merged_from', 4704)
   where player_key = 3224;
  delete from public.players where player_key = 4704;
end $$;
commit;
