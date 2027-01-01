-- JEG-2045: backup of the source_projection_captures rows that
-- tools/jeg2045_redate_captures.py re-files or removes.
--
-- Jeremy 2026-12-22, decision "B": rewrite the Monday-night rows under their
-- correct (New York) week instead of recording them as capture exceptions.
-- Before JEG-2044 the CBS and Razzball savers filed a capture by the UTC day,
-- so a Monday-night pull (Tuesday in UTC) took the next week's midweek slot.
--
-- Every row the rewrite touches is copied here first, unchanged, with its
-- original id, in the same transaction as the rewrite. Restore a batch with:
--   insert into public.source_projection_captures overriding system value
--     select id, source, season, source_week, capture_at, capture_phase, horizon,
--            target_week, player_key, scoring_format, points, ppg, games, basis, batch_id
--     from public.source_projection_captures_jeg2045_backup where batch_id = '<uuid>';
-- (after deleting the re-filed copy, with the append-only trigger disabled).
-- Read by nothing. Service role only.

create table if not exists public.source_projection_captures_jeg2045_backup (
    id             bigint      primary key,
    source         text        not null,
    season         smallint    not null,
    source_week    smallint    not null,
    capture_at     timestamptz not null,
    capture_phase  text        not null,
    horizon        text        not null,
    target_week    smallint    not null,
    player_key     bigint      not null,
    scoring_format text        not null,
    points         numeric(8,2),
    ppg            numeric(8,3),
    games          numeric(5,2),
    basis          text        not null,
    batch_id       uuid,
    -- what the rewrite did: 'move' (source_week set to new_source_week) or
    -- 'drop' (the correct slot already held an earlier, correctly dated capture)
    jeg2045_action      text        not null check (jeg2045_action in ('move', 'drop')),
    jeg2045_new_week    smallint,
    backed_up_at        timestamptz not null default now(),
    constraint source_projection_captures_jeg2045_backup_move_week check (
        (jeg2045_action = 'move' and jeg2045_new_week between 1 and 18)
        or (jeg2045_action = 'drop' and jeg2045_new_week is null))
);

comment on table public.source_projection_captures_jeg2045_backup is
    'JEG-2045: original rows of source_projection_captures re-filed under their New York week or removed as superseded (2026-12-22). Unchanged copies with original ids. Read by nothing. Service role only.';

create index if not exists source_projection_captures_jeg2045_backup_batch_idx
    on public.source_projection_captures_jeg2045_backup (batch_id);

alter table public.source_projection_captures_jeg2045_backup enable row level security;
revoke all on public.source_projection_captures_jeg2045_backup from anon, authenticated;
