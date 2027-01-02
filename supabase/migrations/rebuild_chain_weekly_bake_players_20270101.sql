-- APPLIED 2027-01-01 by the DDF Site Master on Jeremy's yes in chat ("A (recommended): Yes, change both."), and read
-- back from cron.job. This file is the record. Re-running it is safe: it stops unless both jobs are as they were before.
-- JEG-2179: the two forced weekly chain runs (rebuild_chain_weekly_forced_20261108.sql) also re-bake players.json.
--
-- Why: rebuild-chain.yml keeps one waiting run, and a newer one replaces it. On Wednesdays the 12:00 UTC job could
-- replace the 11:45 UTC run that re-bakes the player list (job 30, bake_players=true), and the list was then not rebuilt
-- that day (2026-11-25, run 45607313027). With the same input on both, it no longer matters which one runs.
-- It takes effect next season: since the Week 17 cutoff the values are final and every run decides bake=false, also
-- with this input (pipelines/lib/final_week.py).
--
-- Changed: the command of jobs 51 and 52, nothing else. Their times stay as they are; see the 20261108 file for the
-- change to daylight saving time.
do $do$
begin
  if (select count(*) from cron.job where
        (jobid = 51 and jobname = 'rebuild-chain-weekly-tue-evening' and schedule = '0 2 * * 3' and active
         and command = $c$SELECT public.dispatch_gha_workflow('rebuild-chain.yml', '{"source": "pg_cron-weekly-tue-2000ct"}'::jsonb)$c$)
     or (jobid = 52 and jobname = 'rebuild-chain-weekly-wed-morning' and schedule = '0 12 * * 3' and active
         and command = $c$SELECT public.dispatch_gha_workflow('rebuild-chain.yml', '{"source": "pg_cron-weekly-wed-0600ct"}'::jsonb)$c$)) <> 2 then
    raise exception 'JEG-2179: job 51 or 52 is not as expected; nothing changed';
  end if;
  perform cron.alter_job(job_id := 51, command := $c$SELECT public.dispatch_gha_workflow('rebuild-chain.yml', '{"source": "pg_cron-weekly-tue-2000ct", "bake_players": "true"}'::jsonb)$c$);
  perform cron.alter_job(job_id := 52, command := $c$SELECT public.dispatch_gha_workflow('rebuild-chain.yml', '{"source": "pg_cron-weekly-wed-0600ct", "bake_players": "true"}'::jsonb)$c$);
end $do$;
--
-- VERIFY: select jobid, jobname, schedule, active, command from cron.job where jobid in (30, 51, 52) order by jobid;
-- ROLLBACK: cron.alter_job with the two commands the check above expects.
