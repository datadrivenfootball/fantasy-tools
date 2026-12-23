-- JEG-1956: seasonal pull cadence. Replaces the flat daily job
-- (draft-pull-daily, 15 11 * * *) with two jobs:
--   draft-pull-weekly  15 11 * 1-5 1   Mondays 11:15 UTC, January-May
--   draft-pull-daily   15 11 * 6-12 *  Daily 11:15 UTC, June-December
-- Both call the same edge function; the function already deduplicates
-- by pull_date, so a repeat call in the same period is free.
-- Idempotent: unschedule-if-exists guards before each schedule call.
-- Applied 2026-12-17 (JEG-1956).
begin;

-- Remove the old flat daily job and any stale copies of the two new jobs.
select cron.unschedule('draft-pull-daily')
  where exists (select 1 from cron.job where jobname = 'draft-pull-daily');

select cron.unschedule('draft-pull-weekly')
  where exists (select 1 from cron.job where jobname = 'draft-pull-weekly');

-- Weekly job: Mondays 11:15 UTC, January through May (off-season; sources
-- update at most a few times a week so a daily pull is wasteful).
select cron.schedule('draft-pull-weekly', '15 11 * 1-5 1', $$
  select net.http_post(
    url := 'https://iskiybsimubiujwuchsl.supabase.co/functions/v1/draft-pull',
    headers := jsonb_build_object(
      'Authorization', 'Bearer sb_publishable_pzHxlyPf-jZFpStnejUUsQ_OaYuj4j7',
      'Content-Type', 'application/json'),
    body := '{}'::jsonb,
    timeout_milliseconds := 60000)
$$);

-- Daily job: 11:15 UTC, June through December (pre-season through post-season;
-- rankings and auction values move daily through the summer).
select cron.schedule('draft-pull-daily', '15 11 * 6-12 *', $$
  select net.http_post(
    url := 'https://iskiybsimubiujwuchsl.supabase.co/functions/v1/draft-pull',
    headers := jsonb_build_object(
      'Authorization', 'Bearer sb_publishable_pzHxlyPf-jZFpStnejUUsQ_OaYuj4j7',
      'Content-Type', 'application/json'),
    body := '{}'::jsonb,
    timeout_milliseconds := 60000)
$$);

commit;
