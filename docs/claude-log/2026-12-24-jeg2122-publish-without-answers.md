# JEG-2122: a slow answer-table build no longer stops the live deploy

Jeremy, 2026-12-24: publish the site without `/answers/` when its tables take too long.

- `write_tables` turned a timeout into an uncaught `TimeoutExpired`, which stopped the whole sync (two live deploys on
  2026-12-23). It now raises `AnswersTimeout`, an `AnswersBuildError`, so the sync drops `/answers/` as for any other failure.
- One deploy syncs more than once. A timeout is remembered for that build for 2 hours, so the deploy waits 40 minutes
  once, not once per sync. GitHub's 60-minute build job could not fit two waits.
- The ticket expected `tests/test_answers_site.py` to need loosening for the deploy. The deploy does not run it, so it stays
  strict everywhere it does run.
- While `/answers/` is missing, the freshness page cannot say that DDF Value is using projections only: it reads that
  from `answers/data/grid.json`. It then says nothing.
