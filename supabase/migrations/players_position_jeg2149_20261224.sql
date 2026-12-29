-- JEG-2149: one public.players row has an out-of-date position. Qadir Ismail
-- (player_key 1721) was loaded as a WR (Baltimore) and nothing refreshed the
-- column. ESPN and Razzball list him at TE, so his row was refused with
-- position_conflict and both sources got an amber hold.
--
-- Checked 2026-12-24, tied by gsis_id 00-0039843:
--   NFL roster (nflverse roster_2026.csv)  CHI TE, active, sleeper_id 12267
--   Sleeper 12267                          CHI TE, depth chart TE 4
--   ESPN roster 4379769                    CHI TE, active
-- DDF Value: he goes from no value to 0; nobody else moves.
--
-- Data only (no schema change), one row.
-- Not applied. Right after applying it, run razzball-supabase-sync with
-- mode=write, or the next pulse puts a red hold on Razzball.
-- Needs Jeremy's yes for this exact SQL.
-- Test: tests/test_jeg2149_player_positions.py.

BEGIN;

DO $$
BEGIN
  IF (SELECT count(*) FROM public.players
       WHERE player_key = 1721 AND full_name = 'Qadir Ismail' AND position = 'WR'
         AND metadata->>'gsis_id' = '00-0039843') <> 1 THEN
    RAISE EXCEPTION 'expected Qadir Ismail (1721) at WR; review before applying';
  END IF;
END $$;

UPDATE public.players
   SET position = 'TE',
       metadata = coalesce(metadata, '{}'::jsonb)
                  || jsonb_build_object('position_corrected', jsonb_build_object(
                       'from', 'WR', 'to', 'TE', 'on', '2026-12-24',
                       'ticket', 'JEG-2149', 'evidence', 'NFL roster + Sleeper + ESPN, by gsis_id'))
 WHERE player_key = 1721 AND position = 'WR';

COMMIT;

-- Verify (expect one row, TE):
--   SELECT player_key, full_name, position FROM public.players WHERE player_key = 1721;
-- Undo:
--   UPDATE public.players SET position = 'WR', metadata = metadata - 'position_corrected' WHERE player_key = 1721;
