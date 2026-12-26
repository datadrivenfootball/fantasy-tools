-- Rollback for draft_pull_check_20261226.sql (JEG-1603): removes the check, its job and its functions.
-- The draft pull itself and its data are untouched. First take the three draft-pull lines out of
-- config/monitoring_coverage.json, if they were added.
begin;

select cron.unschedule('draft-pull-check')
  where exists (select 1 from cron.job where jobname = 'draft-pull-check');

delete from monitoring.check_observations where check_id = 'draft_pull';
delete from monitoring.check_heartbeats where check_id = 'draft_pull';
delete from monitoring.check_config where check_id = 'draft_pull';

drop function if exists monitoring.record_draft_pull_check();
drop function if exists monitoring.draft_pull_missing(timestamptz);

commit;
