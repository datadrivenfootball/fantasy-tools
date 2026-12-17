## 2026-12-09 - JEG-1886 DDF Value projections cutover (draft, off by default)

Contract: Jeremy, 2026-12-09 06:02 CT: "If the publishers stopped publishing, we should cutover ddf to run off of
the projections sources and put an announcement on the page so folks know that". Check whether the publishers
stopped, then build the cutover behind a switch that stays off until Jeremy says yes.

### Verified (check named)
- Publishers' own public listings, read 2026-12-09 about 12:05 UTC (curl of each publisher's sitemap or listing pages):
  - FantasyPros: newest trade value chart is Week 12 (`/2026/09/fantasy-football-trade-value-chart-week-12-2026/`,
    published 2026-11-24 16:01). The Week 13 and Week 14 slugs return 404, and the articles sitemap lists no chart while
    it does list Week 14 rest-of-season rankings and a Week 14 trade advice article. Two weekly charts missed.
  - USA Today: newest chart is Week 12 (2026-11-25, `fantasy-football-trade-charts-week-12-rest-of-season-rankings`).
    The December sitemap lists Week 13 and Week 14 rankings articles (Dec 1 to Dec 8) but no trade chart. Two missed.
  - CBS (Dave Richard): newest chart is Week 13, published 2026-12-01 19:43 UTC. No Week 14 chart in the author page,
    hub or fantasy news sitemap (latest entry 2026-12-09 08:40 UTC), while other Week 14 CBS articles are listed.
    One week late; Week 11 came on a Thursday (2026-11-20), so CBS has not clearly stopped.
- Live Week 14 view today (value_reference on the 2026-12-09 11:49 UTC fixture and data/history, PPR 12 teams): the
  included set is FantasyCalc, ESPN, CBS rest of season and Razzball; USA Today, FantasyPros and CBS are left out as
  not yet published for Week 14. So DDF Value is FantasyCalc alone at the moment.
- `tests/test_ddf_basis_cutover.py` (7 tests): with the switch on, blended = projections version in value-model.js,
  value_reference.py and the spec reference, and they agree on the worked example; off or absent, blended = charts;
  shipped config is off; the announcement goes only on engine pages and comes off again. The engine test fails on
  origin/main's value-model.js (checked by pointing the test at that file).
- `tests.test_value_reference_worked_example`, `tests.test_value_pipeline_engine` (45 tests, 3189 numbers, 0
  mismatches), `tests.test_basis_overrides`, `tests.test_value_check`, `tests.test_registry_runner`: pass.
- `tests.test_spec_reference_value_pipeline.LiveDump.test_ppr12_and_superflex` fails (bench share 0.0197 < 0.02) on
  unchanged origin/main too: it reads today's live data, not this change.

### Claimed, not confirmed
- The announcement renders as intended on the built pages: `make sync` and render tests were not run (the local runner
  held the rebuild lock; one heavy job at a time).
- The values explainer narrative needs `make values-explainer MARK_REVIEWED=1` after Jeremy's yes; not run.
