-- Rollback for draft_pull_cadence_20261217.sql (JEG-1956).
-- Removes the two seasonal jobs and restores the original flat daily job
-- exactly as draft_pull_schedule_20261127.sql applied it.
begin;

select cron.unschedule('draft-pull-weekly')
  where exists (select 1 from cron.job where jobname = 'draft-pull-weekly');

select cron.unschedule('draft-pull-daily')
  where exists (select 1 from cron.job where jobname = 'draft-pull-daily');

-- Restore the original schedule (from draft_pull_schedule_20261127.sql).
select cron.schedule('draft-pull-daily', '15 11 * * *', $$
  select net.http_post(
    url := 'https://iskiybsimubiujwuchsl.supabase.co/functions/v1/draft-pull',
    headers := jsonb_build_object(
      'Authorization', 'Bearer sb_publishable_pzHxlyPf-jZFpStnejUUsQ_OaYuj4j7',
      'Content-Type', 'application/json'),
    body := '{}'::jsonb,
    timeout_milliseconds := 60000)
$$);

commit;
