-- Rollback for supabase/migrations/draft_injury_status_20261229.sql
-- JEG-1675: drops the draft_injury_status view if it exists.
begin;
drop view if exists public.draft_injury_status;
commit;
