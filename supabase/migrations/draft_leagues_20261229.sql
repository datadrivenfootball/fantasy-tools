-- JEG-2283: saved leagues for the draft tool. Jeremy, 2026-12-29: "the tool
-- requires the ability to login, have multiple leagues, and to duplicate one
-- league to the next so that preferences are copied over."
-- NOT APPLIED YET. This is the first draft_ table a signed-in person may write
-- to, so it needs a high-risk review and Jeremy's yes (process.md, Supabase).
-- New objects only, all prefixed draft_.
--
-- draft_leagues: one row per saved league. state = DraftCore.normalizeState
--   (settings, picks, preferences); never a sign-in token.
--
-- Who can do what, with the public key and a session of their own:
--   anon: nothing. authenticated: only rows where user_id is their own id.
--   They may write name and state only (column grants), so a request can not
--   set or change the id, the owner, the version or the timestamps.
-- Conflicts: every update adds 1 to version. A save filters on the version it
--   started from, so a stale save matches no row and changes nothing.
-- Limits: 256 KB per state, 50 leagues per person.
-- Idempotent. Rollback: supabase/rollbacks/draft_leagues_20261229.sql.
begin;

create table if not exists public.draft_leagues (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users (id) on delete cascade,
  name text not null constraint draft_leagues_name_length check (char_length(name) between 1 and 80),
  state jsonb not null
    constraint draft_leagues_state_object check (jsonb_typeof(state) = 'object')
    constraint draft_leagues_state_size check (octet_length(state::text) <= 262144),
  version integer not null default 1,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
comment on table public.draft_leagues is
  'JEG-2283 draft tool: leagues a signed-in person saved. Owner-only through RLS. version rises by 1 on every update.';
create index if not exists draft_leagues_user on public.draft_leagues (user_id, updated_at desc);

-- Runs as the caller. The lock makes two simultaneous inserts by one person
-- count one after the other, so the limit holds.
create or replace function public.draft_leagues_before_write() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
  if tg_op = 'INSERT' then
    perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('draft_leagues:' || new.user_id::text, 0));
    if (select count(*) from public.draft_leagues l where l.user_id = new.user_id) >= 50 then
      raise exception 'draft_leagues_limit' using errcode = 'P0001', detail = 'At most 50 saved leagues per person.';
    end if;
    new.version := 1;
    new.created_at := pg_catalog.now();
  else
    new.id := old.id;
    new.user_id := old.user_id;
    new.created_at := old.created_at;
    new.version := old.version + 1;
  end if;
  new.updated_at := pg_catalog.now();
  return new;
end $$;
revoke all on function public.draft_leagues_before_write() from public, anon, authenticated;

drop trigger if exists draft_leagues_before_write on public.draft_leagues;
create trigger draft_leagues_before_write
  before insert or update on public.draft_leagues
  for each row execute function public.draft_leagues_before_write();

alter table public.draft_leagues enable row level security;
drop policy if exists draft_leagues_select_own on public.draft_leagues;
create policy draft_leagues_select_own on public.draft_leagues
  for select to authenticated using (user_id = (select auth.uid()));
drop policy if exists draft_leagues_insert_own on public.draft_leagues;
create policy draft_leagues_insert_own on public.draft_leagues
  for insert to authenticated with check (user_id = (select auth.uid()));
drop policy if exists draft_leagues_update_own on public.draft_leagues;
create policy draft_leagues_update_own on public.draft_leagues
  for update to authenticated using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
drop policy if exists draft_leagues_delete_own on public.draft_leagues;
create policy draft_leagues_delete_own on public.draft_leagues
  for delete to authenticated using (user_id = (select auth.uid()));

-- The project's default privileges give anon and authenticated SELECT and
-- MAINTAIN on new tables, so take everything back first.
revoke all on public.draft_leagues from public, anon, authenticated;
grant select, delete on public.draft_leagues to authenticated;
grant insert (name, state), update (name, state) on public.draft_leagues to authenticated;

commit;
