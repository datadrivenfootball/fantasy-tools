-- JEG-1788 (2026-12-02): monitor the ESPN bake falling back to a stale committed anchor.
-- pipelines/record_bake_stale_fallback.py records rebuild_chain_bake_stale_fallback on
-- every rebuild-chain run (ok=false while the bake uses an anchor older than Supabase's
-- latest ESPN snapshot). monitor_alerts.py escalates after 24 hours of failure.
-- Additive: one check_config row, shaped like rebuild_chain_source_held.
insert into monitoring.check_config
  (check_id, enabled, check_type, cadence_seconds, scheduler_owner_type, scheduler_owner_id, alert_policy)
values
  ('rebuild_chain_bake_stale_fallback', true, 'http_status_and_content', 21600,
   'github_actions', 'rebuild-chain.yml',
   jsonb_build_object(
     'what', 'the players.json bake used the newest ESPN scrape; a stale committed anchor means ESPN values are older than Supabase''s latest ESPN snapshot',
     'label', 'Comparison chain: ESPN baked from a stale fallback',
     'severity', 'warn',
     'workflow', 'rebuild-chain.yml',
     'pg_cron_job', 'rebuild-chain-live'))
on conflict (check_id) do nothing;
