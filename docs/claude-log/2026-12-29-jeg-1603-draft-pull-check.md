# 2026-12-29: draft pull check applied, two projection rows corrected (JEG-1603, JEG-2112)

Jeremy answered the Dec 27 draft digest on 2026-12-29.

- **Question 10, "A" (JEG-1603):** `supabase/migrations/draft_pull_check_20261226.sql` applied to production. After it,
  `monitoring.draft_pull_missing()` returned null (nothing missing), the `draft-pull-check` job is active at 11:45 UTC,
  and `anon` and `authenticated` cannot run either function. The coverage manifest now maps the three draft jobs. The
  first scheduled run is 2026-12-30.
- **Question 9, "A" (JEG-2112):** in `public.fp_season_projections`, snapshot 2026-09-11, two rows had a defender's
  `player_key` and `player_id`. Justin Jefferson, WR MIN: 2814 to 3892. DeVonta Smith, WR PHI: 2925 to 764. Both match the
  2026-09-16 snapshot. One other row in that snapshot disagrees on position: key 914, Connor Heyward, stored as TE and
  listed as RB in `players`. He is the same person, so it was left alone.
- **Question 11, "A" (JEG-1952):** the scheduled lead runs weekly after 2027-01-14 and daily from June 1.
- **Question 2, "C" (JEG-1960):** no link from the site is planned, so the note about linking the page publicly is gone
  from `maintenance.md`.

**To undo:** run `supabase/rollbacks/draft_pull_check_20261226.sql` and remove the three manifest rows.
