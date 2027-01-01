-- Rollback for draft_leagues_20261229.sql (JEG-2283). Deletes every saved
-- league, so it needs Jeremy's yes. Turn the page's sign-in off first. Drafts
-- in links and in the browser are not affected.
begin;

drop table if exists public.draft_leagues;
drop function if exists public.draft_leagues_before_write();

commit;
