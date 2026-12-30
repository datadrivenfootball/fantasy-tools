-- JEG-1603: prove that the draft pull ran (pg_cron draft-pull-daily and draft-pull-weekly).
--
-- Applied to iskiybsimubiujwuchsl 2026-12-29 (Jeremy, 2026-12-29: "A. Yes, apply it").
-- Rollback: supabase/rollbacks/draft_pull_check_20261226.sql.
-- pg_cron_sql_jobs in config/monitoring_coverage.json has, since it was applied:
--   {"jobname": "draft-pull-daily", "check_id": "draft_pull"},
--   {"jobname": "draft-pull-weekly", "check_id": "draft_pull"},
--   {"jobname": "draft-pull-check", "check_id": "draft_pull"}
-- After a rollback, remove them: the coverage audit fails on a check or job the database does not have.
--
-- Why a new check: both jobs only queue an HTTP call, so "succeeded" in cron.job_run_details does not
-- prove a pull, and tools/draft_pull_health.mjs runs by hand and records nothing.
--
-- What it adds (same shape as weekly-fantasypros-daily-check, jeg1195_weekly_fantasypros_20261029.sql):
--   monitoring.record_draft_pull_check()  finds the newest day a pull was due (June to December: today;
--     January to May: the latest Monday) and records ok only when that season's job started that day AND
--     all three sources have saved an ok pull since. error_code names what is missing.
--   check draft_pull                       daily, severity warn (yellow on the monitor, no alert issue)
--   pg_cron job draft-pull-check           11:45 UTC, 30 minutes after the pull; if it stops, the
--     evaluator marks the check missed.
-- It reads draft_pulls, draft_adp and pg_cron's history, and writes one observation a day.
begin;

-- p_now is for replays. Run it from 11:45 UTC on: before the day's pull, today reads as missing.
create or replace function monitoring.draft_pull_missing(p_now timestamptz default now())
returns text language sql stable set search_path = pg_catalog, pg_temp as $$
  with clock as (select (p_now at time zone 'UTC')::date as today),
  due as (
    select case when extract(month from today) between 6 and 12 then today
                else date_trunc('week', today::timestamp)::date end as day  -- date_trunc weeks start on Monday
    from clock
  ),
  job as (
    -- The first days of January look back to a Monday in December, which the daily job served.
    select day, case when extract(month from day) between 6 and 12 then 'draft-pull-daily'
                     else 'draft-pull-weekly' end as jobname
    from due
  )
  select string_agg(missing, ',' order by missing) from (
    select 'job:' || jobname as missing from job
     where not exists (
       select 1 from cron.job j join cron.job_run_details d on d.jobid = j.jobid
        where j.jobname = job.jobname and d.status = 'succeeded'
          and (d.start_time at time zone 'UTC')::date = job.day)
    union all
    select s from job, unnest(array['fantasypros_ecr', 'espn']) s
     where not exists (select 1 from public.draft_pulls p
                        where p.source = s and p.status = 'ok' and p.rows > 0 and p.pull_date >= job.day)
    union all
    select 'ffc_adp' from job
     where not exists (select 1 from public.draft_adp a where a.source = 'ffc_adp' and a.pull_date >= job.day)
  ) gaps
$$;

create or replace function monitoring.record_draft_pull_check()
returns void language plpgsql set search_path = pg_catalog, pg_temp as $$
declare
  v_missing text := monitoring.draft_pull_missing();
begin
  insert into monitoring.check_observations (check_id, run_at, ok, content_ok, error_code, source)
  values ('draft_pull', clock_timestamp(), v_missing is null, v_missing is null, 'NO_PULL:' || v_missing, 'pg_cron');
end;
$$;

revoke execute on function monitoring.draft_pull_missing(timestamptz) from public, anon, authenticated;
revoke execute on function monitoring.record_draft_pull_check() from public, anon, authenticated;

insert into monitoring.check_config
    (check_id, check_type, cadence_seconds, grace_override_seconds,
     scheduler_owner_type, scheduler_owner_id, alert_policy)
values
    ('draft_pull', 'http_status_and_content', 86400, 1800, 'pg_cron', 'draft-pull-check',
     '{"severity": "warn", "label": "Draft data pull", "pg_cron_job": "draft-pull-check", "what": "FantasyPros, ESPN and Fantasy Football Calculator draft data saved since the last due pull (daily 11:15 UTC June to December, Mondays January to May); checked daily 11:45 UTC"}')
on conflict (check_id) do nothing;

select cron.schedule('draft-pull-check', '45 11 * * *', $$select monitoring.record_draft_pull_check()$$);

commit;
