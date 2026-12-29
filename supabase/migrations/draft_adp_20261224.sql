-- JEG-2156: average draft position for the draft tool's snake board.
-- New objects only, all prefixed draft_; no existing table, view, policy or
-- schedule is touched. The two existing pg_cron jobs already call draft-pull
-- with an empty body, which means every source.
--
-- draft_adp: Fantasy Football Calculator ADP, one row per pull date, format,
--   league size and player. adp = average overall pick; adp_sd = its spread in
--   picks; pick_high / pick_low = earliest / latest pick; drafts_from /
--   drafts_to = the dates of the drafts the source averaged.
-- draft_adp_latest: the newest pull. Each pull is one insert, so it is whole.
--
-- RLS is on. Anyone may read; only the service role (the edge function)
-- writes. Every row carries `credit`, which a page must show, as a link, with
-- its numbers (Jeremy, 2026-12-24).
-- Idempotent. Rollback: supabase/rollbacks/draft_adp_20261224.sql.
begin;

create table if not exists public.draft_adp (
  pull_date date not null,
  source text not null check (source in ('ffc_adp')),
  season integer not null,
  scoring text not null check (scoring in ('STD', 'HALF', 'PPR')),
  teams integer not null,
  source_player_id text not null,
  player_name text not null,
  pos text not null,
  team text,
  bye integer,
  adp numeric not null,
  adp_sd numeric,
  pick_high integer,
  pick_low integer,
  times_drafted integer,
  drafts_from date,
  drafts_to date,
  credit text not null default '',
  pulled_at timestamptz not null default now(),
  primary key (pull_date, source, scoring, teams, source_player_id)
);
comment on table public.draft_adp is
  'JEG-2156 draft tool: average draft position per pull date. adp = average overall pick, adp_sd = its spread in picks.';

alter table public.draft_adp enable row level security;
drop policy if exists draft_adp_read on public.draft_adp;
create policy draft_adp_read on public.draft_adp
  for select to anon, authenticated using (true);
revoke all on public.draft_adp from anon, authenticated;
grant select on public.draft_adp to anon, authenticated;

create or replace view public.draft_adp_latest
with (security_invoker = true) as
select a.*
from public.draft_adp a
join (select source, max(pull_date) as pull_date from public.draft_adp group by source) l
  on l.source = a.source and l.pull_date = a.pull_date;
revoke all on public.draft_adp_latest from anon, authenticated;
grant select on public.draft_adp_latest to anon, authenticated;
comment on view public.draft_adp_latest is
  'JEG-2156 draft tool: rows from the latest ADP pull; pull_date is on every row.';

commit;
