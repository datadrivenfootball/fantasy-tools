# Data Driven Football (fantasy-tools)

DDF publishes fantasy football trade and draft values at
ddf.galleryparkholdings.com. The goal is honest values, set before the games
and adjusted for risk, built from every source we trust. A value is never
shown as missing or stale without a label. Market = third-party average,
Fundamental = DDF, Portfolio = roster adjustments.

@AGENTS.md

`AGENTS.md` holds the shared repo rules. This file covers how Claude Code
works here. Where user-level rules differ, the repo rules in `AGENTS.md` win.

## Where to look
- Start: `SYSTEM_MAP.md` (doc owners, runtime shape), then `docs/README.md`
  (every durable doc). Read `HANDOFF.md` before taking over lead work.
- Front end: `app/v2/` holds the current site pages, components and styles
  (one .js and one .css per component). The older renderer is in
  `app/trade-value-chart/assets/`. Design notes: `docs/v2-design-notes.md` and
  `docs/design/`.
- Back end and pipeline:
  - `docs/modular-pipeline.md` (stages)
  - `docs/pipeline-rules.md` (standing rules)
  - `docs/architecture-current.md` (runtime inventory)
  - Code is in `pipelines/`, finished artifacts in `data/fixtures/current/`.
    `make sync` builds `dist/`.
- Value math: `docs/methodology.md`, then `pipelines/value_reference.py`. Read
  both by line range, never whole.
- Supabase: `supabase/functions/` and `supabase/migrations/`. Tables are in
  `docs/supabase-tables.md`, naming in `docs/supabase-naming-conventions.md`.
- Data sources:
  - `docs/supabase-source-mapping.md` (source to table)
  - `docs/source-lateness.md` (expected timing)
  - `docs/public-data.md`
  - There is no single doc listing every source yet.
- Unit tests:
  - Tests live in `tests/`. `tests/run_suite.py` runs make test targets
    outside make.
  - The shard layout is checked by `tests/test_validate_shards.py`. Targets
    are in the `Makefile`.
  - There is no testing guide yet.
- Gate: `ci/local/pr-gate.sh` and `ci/local/gate_steps.py`, which reads its
  step list from `.github/workflows/`. Known reds:
  `docs/baseline-reds/registry.json`.
- Runbooks: `runbooks/README.md`. Merging: `runbooks/merging-prs.md`.
- Agents and rule history: `docs/agent-identities.md`, `docs/rules-history.md`.
- Agent briefs: `docs/agent-brief-template.md`, `docs/delegation-workflow.md`.
- Risks and open questions: `docs/risk-register.md`.

## How work gets done
- Each section has a Master (Jeremy's questions and decisions) and, for Draft
  and DDF Site, a scheduled Lead (the work). `AGENTS.md`, "Master and Lead".
- DDF Site sessions read `docs/ddf-site-process.md` before working: the plan
  page, how it stays matched with Linear, and who updates what. Draft sessions
  read `app/draft/CLAUDE.md`.
- Linear is the queue and the record (team Jegabee). Claim the ticket, then
  comment at start, at merge and at done. Done means merged and checked on the
  live site.
- Checks run on GitHub and on the Mac mini, and either full gate on the exact
  head is enough (AGENTS.md, Review and merge):
  - GitHub: `preview` and `v2-render`, started by every push to a ready PR
  - Gate a PR on the Mac: `bash ~/ddf-runner/ci/local/pr-gate.sh --pr N <sha>`
  - Merge: `bash ~/ddf-runner/ci/local/merge-pr.sh N`
  - The receipt is the Mac gate log or the GitHub check runs on the exact head.
- Merges need no yes from Jeremy. A PR merges once the gate is green on its
  exact head and it has the review its risk tier requires; value math,
  published numbers and rules files need the independent high-risk review.
  A merge publishes the site.
- PR gates run on a pinned data copy, with the date pinned to match. A PR fails
  only for its own changes. Known reds on main show as INHERITED.

## Where work runs
- Cloud sessions: work that needs no local data and no push, such as reading,
  reviews, write-ups and drafts.
- Mac mini: anything that builds data, runs the gate, pushes, merges or
  touches launchd.
- Changes to the runner's launchd setup (running `install.sh`, editing plists)
  need Jeremy's yes.

## Clean up after yourself
- When a job finishes, it removes what it created: worktrees
  (`git worktree remove`), temp folders, caches and any logs it started. Keep
  branches and anything still under review.
- Never use `git stash`. The stash is shared across worktrees.

## Session habits
- Python: use `.venv` for pytest and `python3.12` for sync. Bare `python3` is
  3.9 and fails the build.
- Subagents: `deep-worker` (Opus) for value math, methodology and unknown root
  causes, `worker` (Sonnet) for everything else.
- Ask Jeremy one multiple-choice question at a time with AskUserQuestion,
  putting the recommendation first.
- At about 200k context, write the handoff on the Linear ticket, then rotate.
- Permissions are in `.claude/settings.json`. Force-push, `reset --hard`,
  `clean -fdx` and `supabase db reset` are denied. Migrations, function deploys
  and `gh pr close` ask first.
