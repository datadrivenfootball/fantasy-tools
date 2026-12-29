# Pipeline Rules

Standing rules for the fantasy-tools pipeline. These live in the repo so the
process memory is not held by any LLM tool or chat thread. GitHub is the store
of record: if a rule is not written here, it does not exist.

See also: `docs/modular-pipeline.md` for the four-stage flow these rules guard.

## 1. Naming authority

- The Supabase `players` table is the naming authority: one table, one numeric
  `player_key`, one `full_name`.
- `data/fixtures/current/players.json` is a pinned export of that table. It is
  never hand-edited for identity fields.
- The pin is recorded in `data/fixtures/current/players.naming-manifest.json`:
  exported_at, source label, row count, and a SHA-256 hash of the identity
  projection (player_key, full_name, pos, team).
- Refresh contract: every rebuild of players.json from the naming table must
  re-pin the manifest atomically with the same exported_at, labeled
  `supabase:players` (or the exact export job id):

  ```bash
  python3 pipelines/pin_naming_manifest.py --source-label "supabase:players"
  ```

- `make validate` runs `pipelines/check_naming_drift.py` first. A players.json
  whose identity projection diverges from the manifest fails closed and blocks
  the build. No exceptions, no silent re-pins.
- Identity matching anywhere in the pipeline resolves through the fixture's
  canonical key space (never a recomputed slug, never a source spelling).
  Legacy slug quirks are preserved byte-for-byte by reading the fixture's own
  `player_keys` map, not by re-deriving names.

## 2. Identity matching is fail-closed

- Match by normalized name; use team/pos only to resolve duplicate names.
- Unmatched, ambiguous, or position-conflicting identities go to `review_rows`.
- Nothing is guessed. A guessed identity is a data-corruption bug, not a
  convenience.
- Conflicting duplicate values for the same `player_key` go to review; they
  are never silently merged (first-wins, last-wins, and averaging are all
  silent merges).

## 3. Candidate artifacts stay in output/

- The candidate bridge (`build_comparison_source_section.py`,
  `merge_comparison_candidate.py`) writes ONLY under `output/`.
- The reference-compute reindex stage (`reindex_comparison_section.py`,
  `isotonic.py`) also writes ONLY under `output/` (`output/comparison-reference/`);
  its `--out` refuses any path inside `data/`.
- The live fixture `data/fixtures/current/comparison-sources-data.json` is
  never replaced by candidate output.
- Promotion checklist (all required before a candidate touches the fixture):
  1. candidate section builder is tested,
  2. merge script is tested,
  3. the candidate artifact in `output/` is inspected,
  4. the current known-good fixture can be reproduced or compared
     (`comparison-candidate-report.json` covers the comparison),
  5. null-vs-zero behavior is protected (rule 4),
  6. `review_rows` are triaged, not ignored.
- The merge script refuses any `--output`/`--report` path inside `data/`.
- Candidate sections carry `reindex_status: "pending"`: fixed-pie reindexing is
  reference-compute math and must be reviewed before promotion. Native values
  are carried as scraped; they are never presented as finished chart values.
- Reindexed sections (`reindex_status: "complete"`) carry `reindexed`,
  `native`, `fit`, `n`, and per-position `index_total` mirroring the fixture
  shape. The reindex anchor is the fixture's ESPN leg -- NOT the retired
  Monday rail the existing fixture sections were baked against. Promotion
  review must surface that anchor change; legacy equality is not asserted.
- The isotonic fit is strictly per position (QB/RB/WR/TE) with at least 10
  anchor-matched pairs; fewer fails closed. Cross-position pooling is never
  allowed to happen silently.
- Promotion requires a `ready` verdict from `review_comparison_candidate.py`.
  The review never promotes and never writes under `data/`; the promotion
  itself is a separate, explicitly approved step. `review_rows` must be
  triaged (via `--triage`), not ignored.
- Promotion is the ONLY stage that may write under `data/`, and only via
  `promote_comparison_section.py` with `--approve "<name> <YYYY-MM-DD>
  <reason>"`. It refuses on: non-`ready` verdict, reindexed bytes changed
  since the review, fixture natives changed since the review, or a candidate
  slug outside the fixture's `player_keys`. Natives carry over byte-identical
  (vintage untouched); only the reindex anchor changes, recorded on the
  section. The replaced section is kept in the promotion record as a rollback
  record.

### 3a. Promotion provenance (JEG-114)

- A review generated AFTER a fixture edit must NOT be able to rubber-stamp that edit.
- `review_comparison_candidate.py` records provenance at review creation time:
  - `fixture_native_before_sha256`: hash of fixture natives when review was created
  - `candidate_native_sha256`: hash of candidate's native values
  - `review_created_at`: ISO timestamp when review was generated
  - `native_change_classification`: `native_change` | `reindex_only` | `native_new_source`
- `promote_comparison_section.py` verifies the provenance chain:
  - Requires all provenance fields in the review (fail-closed for missing)
  - Verifies candidate natives haven't changed since review was generated
  - Detects native no-op: candidate natives identical to current fixture natives
  - Records `fixture_native_after_sha256` in promotion record
- Legacy reviews (pre-JEG-114) without provenance fields:
  - Native-changing updates: fails closed, requires re-running review
  - Reindex-only (natives identical): allowed with provenance_warning
- The promotion record captures the full provenance chain for audit.

## 4. Null, never zero

- A missing source value stays missing (null / absent key). It is never
  converted to zero.
- Zero is a real number: a source that publishes 0 means 0. The pipeline must
  never invent a 0 where the source had nothing.
- The merge step verifies this: every candidate native value must trace to a
  numeric source-reference row (`zero_fill_check` in the candidate report).

## 5. Freshness is content vintage, never pull time

- A source backs a claim only if its content is current. Re-downloading the
  same numbers resets nothing.
- Source vintage is immutable provenance. Match/reference/section/reindex
  artifacts carry `source_provenance.content_vintage` forward; `generated_at`,
  `fetched_at`, `built_at`, validation time, and `promoted_at` are processing
  or acquisition timestamps and must never advance source vintage.
- Week-designated sources must match the current NFL week ("current" feeds must
  be freshly pulled with genuinely new content).
- Stale sources are priors-only context, labeled as such, never the current read.
- Promotion for `espn`, `usatoday`, `fantasycalc`, `fantasypros`, and `cbs`
  must consult `trade-value-import-health-v1`: L1 status must be `ok` and its
  `content_vintage` must match the candidate's carried source provenance.
- Every source section records `fetched_at` and, where applicable,
  `week_designated`. The candidate report surfaces both.

## 6. Public copy rules

- Values are described as "value above waivers". Never use the term VORP in
  anything user-facing.
- The market side is always called "Vegas", never "the market".
- ECR is never called by the FantasyPros brand name in public copy or in
  conversation. Internally the ECR feed still supplies rank and expert point
  projections.

## 7. Scraped references are saved in Supabase; the repo imports from Supabase

- Every scraped reference backing the dashboard is piped via Supabase and
  saved, stamped with content vintage (when the source last changed its
  numbers, never pull time).
- The repo's import stage (`make supabase-import`) reads from Supabase into
  versioned snapshots under `data/raw/`; it never ingests ad-hoc files except
  the documented `--from-file` gap path (ESPN/CBS until their Supabase tables
  exist), which is stamped identically and flagged `save_gap` in the manifest.
- Dashboard sources only: espn, usatoday, fantasycalc, fantasypros, cbs. ECR,
  Vegas/prediction-markets, and Razzball are never imported as comparison
  sources.
- Exception for rankings (JEG-1198, Jeremy 2026-10-29, option C: "get the
  fantasy pros ranking ... piped through supabase"): expert-consensus and
  analyst rest-of-season rankings may be scraped and saved in
  `public.ros_rankings` (`pipelines/pull_ros_rankings.py`,
  `pipelines/save_ros_rankings.py`) for research and review. They are
  rankings, never values: no value-building stage, fixture, edge function or
  page reads that table, and the trade-value importer keeps its ECR hard
  exclusion (`tests/test_ros_rankings.py` pins both). Any use of them in DDF
  Value or DDF Projections is a separate decision for Jeremy. Section 6 still
  applies to anything shown publicly.
- Rest-of-season only (Jeremy 2026-10-29: "do not blend weekly data with ROS
  data, ever"): `public.ros_rankings` holds rest-of-season lists only. A
  weekly ranking never goes in it, and no study or stage averages a weekly
  list with a ROS list. The expert-list parser refuses any page whose title
  is not a rest-of-season list.
- Double count: the expert consensus (`fantasypros_ros_ecr`) averages a
  subset of the experts' own lists (`fantasypros_expert_ros`). Use one or the
  other, never both averaged together, and never stack the consensus's
  positional pages on its overall pages (they are the same consensus).

### 7a. Week versioning: multiple immutable bakes per week (Jeremy 2026-10-02)

- A week may hold multiple bakes. Every ingest writes an immutable version
  (`bake_id` in the upsert grain); prior bakes are retained, never
  overwritten. Rows are never deleted -- old bakes are the audit trail.
- Same-week re-ingest rules (USA Today; the pattern for all versioned
  writers): byte-identical content skips quietly ("unchanged"); changed
  content writes a new versioned bake; a pull missing >5% of the existing
  week's keys fails closed as a probable truncated pull (a missed table
  parse would blow past 5%; legitimate revisions sit far below it).
- Read rule: exactly one bake per week, never blended. The import selects
  the latest week, then the latest bake within it (greatest max(created_at),
  tie-broken by greatest bake_id; fail-closed when no created_at exists).
  `import_supabase_references._select_latest_bake` is the single choke
  point; every reader of a versioned table goes through it.
- A FantasyCalc save takes three requests, and one that dies halfway leaves
  its rows behind (2 of 306 saves in 2026, JEG-2258). Its `bake_id` ends in
  its 1-QB row count (`..._v1_n565`; superflex rows are posted first), and
  the import, import health, the fidelity pulse and week history skip a save
  with fewer rows (`lib/trade_value_reads.is_unfinished`). An id without a
  count is trusted as before: USA Today and FantasyPros also save in two
  requests and do not carry one yet; CBS fits in one.
- Post-write verification counts are scoped to the new bake_id, never the
  whole week grain (which now legitimately holds multiple versions).
- Unique index: `source_trade_values_bake_version_uidx` on
  (source, variant, scoring, league_teams, qb_slots, season, week,
  player_key, bake_id) -- see sql/migrations/004. The 8-column grain index
  was retired (sql/migrations/006) after all three as-published savers
  (usatoday, fantasypros, fantasycalc) moved to the versioned grain; the
  legacy player_norm grain was made bake-aware (sql/migrations/005).
- Reads of `source_trade_values` (JEG-2047): `order=week.desc&limit=1` reads
  the source's whole range, and `order=id` for one week or a small source
  walks the primary key past every other row. Both can reach the 8 s REST
  limit. Use `pipelines/lib/trade_value_reads.py`, which orders by scoring
  first so `source_trade_values_lookup_idx` (source, scoring, season, week,
  variant) answers. The `[sbclient-retry]` log line names the request.
- PostgREST reuses one plan for every value, and a plain `qb_slots=eq.1` or
  `bake_id=eq.X` makes that plan use `source_trade_values_bake_version_uidx`,
  which walks the source's whole season per page (21,337 pages against 1,359;
  the hourly vintage check timed out on it). Ask with `ONE_QB`, and for the
  newest save with `newest_save_rows`: it looks the save up, reads only its
  rows, and goes on to the one before while a save is unfinished. The importer
  and the vintage check use it. The fidelity pulse and week history need the
  older saves too and read them all. To judge a read, EXPLAIN the reused plan
  (`explain (generic_plan)`), not only the one for fixed values.

## 8. Import health gates fixture updates

- `make import-health NFL_WEEK=<n>` verifies every active source's snapshot:
  bytes match the manifest, Supabase counts/vintage agree, week-designated
  charts match the NFL week.
- Missing, stale, or failed imports fail closed: no match, reference, section,
  reindex, review, or promote step runs on a red gate. The gate exits non-zero
  with a loud signal.
- Per-source health is written to `output/source-import-health.json`
  (schema: `docs/import-health-schema.md`); it is the pull watchdog's input.
  The watchdog reads; it never writes this file.

## 9. Adjusted curves render live; the fixture carries raw sections only

- No `*_adjusted` section is baked into the fixture going forward. Adjusted
  curves are derived live in the browser from fixture raw refs plus the
  versioned adjustment-inputs asset (`trade-value-adjustment-inputs-v1`).
  (The three legacy baked `*_adjusted` sections from the old workspace fit
  predate this rule; their removal is Jeremy's transition decision —
  see `docs/fixture-transition-proposal.md`.)
- Adjustment cells are fit against the DDF two-tier leg (stage 2); the asset
  is versioned and the fit recipe is documented in-asset.
- Bench share is a UI parameter (default 0.15, per position; bounded slider
  with feasibility-derived bounds, recommended tick at 0.15). Calibration is
  parametric in (league config × bench share) and re-solves live; fail closed
  per position when starter rate ≤ bench rate.

## Operating notes

- LLMs (Muse, ChatGPT, Codex, Claude Code MCP, or any other) may collect raw
  source data and may improve this repo's code, but they are not runtime
  infrastructure: no LLM is the only way to refresh data, the only way to
  deploy, or the holder of process memory. Raw scraper output enters through
  the documented import path and is treated as untrusted input until it passes
  matching, review, and validation.
- ChatGPT/Codex is the project hub and final integrator. Claude Code MCP should
  be used for long-running reasoning, architecture/design exploration, code
  review, debugging investigations, and other token-intensive work when
  available. Muse.ai/Muse should be used where it creates concrete value
  without process overhead, especially scraping, reference-dashboard comparison,
  research, and visual/design exploration. See `AGENTS.md` and
  `docs/delegation-workflow.md`.
- GitHub must stay current enough that switching between ChatGPT/Codex, Claude,
  Muse, or another harness costs no more than about 10-20 minutes. Durable
  project rules belong in this repo, not only in chat transcripts.
- Move one source at a time (see `docs/modular-pipeline.md`, "Next Migration
  Rule"). Each source gets: raw snapshot format, parser/normalizer,
  fail-closed identity matching, reference artifact update, and a test proving
  nulls, zeros, and player keys behave correctly.
- Post-rebuild validation (`make validate-data` in rebuild-chain.yml) runs the
  unit tests against the freshly rebuilt candidate fixture, not the committed
  one. A test that builds rows from `data/fixtures/current/` must pick the
  players it needs by value (for example the anchor's top N per position),
  never by key order: dict order is alphabetical, and a new snapshot can make
  the first N names all worthless. JEG-2026 (2026-12-21): ESPN's Dec 21
  snapshot priced none of the 12 alphabetical full_12 TEs, the USA Today
  reindex test fed an all-zero TE pie, the reindex failed closed as designed,
  and no rebuild published from 00:24 UTC that day. To replay a failed chain's
  candidate, extract `data/fixtures/current/*.json` from the tarball in
  `~/ddf-runner/artifacts/<run>/1/candidate-evidence/candidate-evidence.zip`.
- Snapshot vintages are New York calendar days (`nfl_week.today_ny`), the same
  calendar as the content week (Tuesday flip). Never pass `date -u +%F` as a
  vintage: from 00:00 UTC Tuesday to midnight ET Monday that is already the
  next week. JEG-2044 (2026-12-22): a CBS ROS pull at 03:26 UTC Monday night
  was filed as Week 16, matched the Week 15 capture, and post-rebuild
  validation (`test_week_history` "prior week identical to the served
  values") correctly refused to publish.
  Capture weeks (`capture_calendar` in the CBS ROS and Razzball savers) use
  the same New York day, and so do `projection_capture.capture_phase`
  (Sunday = the New York Sunday) and `required_cells` (the current week is
  `capture_week(now)`). The due times stay UTC clock times on the week's
  dates, because the schedules they follow (pg_cron) run in GMT (JEG-1377).
  JEG-2045 (2026-12-22): before JEG-2044 eight CBS and four Razzball
  Monday-night pulls held the next week's midweek slot. Weeks 13-16 were
  re-filed or removed (stage 1 of `tools/jeg2045_redate_captures.py`, backup
  in `source_projection_captures_jeg2045_backup`); the seven batches of
  weeks 7-12 (stage 2) follow once the dated `EXCEPTED_GAPS` for the slots
  they empty (cbs week 12, razzball weeks 8 and 10: captures lost to the UTC
  bug) are on main (Jeremy 2026-12-22, "A"). Saturday-night pulls (Sunday in UTC)
  still hold some `sunday` slots; see the follow-up on JEG-2045.
