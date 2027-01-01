-- Rollback for draft_adp_20261224.sql (JEG-2156). Deletes the saved ADP
-- history, so it needs Jeremy's yes. Redeploy draft-pull without ffc_adp
-- first; otherwise that source reports failed on every run (the other two
-- sources are not affected).
begin;

drop view if exists public.draft_adp_latest;
drop table if exists public.draft_adp;

commit;
