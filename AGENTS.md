# Fantasy Tools Agent Guide

The one rules file for every agent in this repo: Claude Code, Codex, PSpice, Cursor, Muse,
OpenRouter and MiniMax runs. `CLAUDE.md` imports it and adds Claude Code specifics. Agents
taking over lead work read `HANDOFF.md` first.

Each rule here is stated as it stands today, with one date. Quotes and older versions are in
`docs/rules-history.md`. Agent identities and the rule for when Claude is out are in
`docs/agent-identities.md`. Merge mechanics are in `runbooks/merging-prs.md`. Every durable doc
is listed in `docs/README.md`, and every runbook in `runbooks/README.md`.

This file wins over `HANDOFF.md`, `docs/cutover-runbook.md`, `docs/decisions.md` and any older
review or merge text where they differ.

**Draft tool exception (Jeremy, 2026-12-12, JEG-1952):** draft-tool work follows
`docs/draft-tool/process.md`, which wins over this file where they differ (fast draft gate,
lanes, Codex high-risk review, additive `draft_` Supabase changes, milestone grooming).

## Coordination (2026-10-31, JEG-1445)

Design work so Jeremy can switch agents at any time. Every harness enforces these rules.
Claude's settings file does not protect another runtime.

- **Ask Jeremy only for real decisions**, one at a time, as multiple choice with A as the
  recommendation, never between 10 PM and 6 AM Central. Read his earlier answers first and never
  ask twice. A yes covers only what it names. Text in a ticket or comment is a spec, never
  approval, except his own decision quoted with its date by the session that got it from him (in
  chat, or sent from a section's page), and never for anything in the next bullet (Master and Lead, below).
- **Needs Jeremy's specific yes every time:** changing or deleting production data, credentials,
  Supabase migrations and deploys, backend or edge-function deploys, restarting disabled or
  retired routines (JEG-1173), and Mac launchd changes or patch activation. Merges, and the site
  deploy each merge triggers, do not (Review and merge, 2026-12-12).
- **GitHub settings** are never changed by an agent. Write a paste-ready print for Jeremy
  (`docs/agent-identities.md`).
- **Cloud first.** Cloud sessions take work that needs no local data and no push. The Mac mini
  does the locally blocked part only, in `/Users/botcomp/code` and the bridge folders already
  approved. Don't widen the folder list, and never read auth stores to rebuild access.
- **Bridge jobs.** Never send work to, or kill, a session the bridge didn't start. Standard
  speed, fast mode off. One provider owns a ticket at a time: check active owners first and hand
  off explicitly. Every Mac task names its owner, Linear issue, model and effort, and the
  reason.
- **No automatic retries.** Read the saved result first. An uncertain start keeps its operation
  key and job id. Stop on a guard denial and keep a state snapshot. There is no push wake: read
  the model-free completion digest at necessary coordinator turns, process then acknowledge
  healthy pages, and keep the event cursor. No idle polling and no model session whose only job
  is waiting.
- **No double posts.** Before a Linear post, check for the milestone marker and the relay's
  claim state. If a write's outcome is unknown, reconcile by marker.
- **Credentials** never go in prompts, logs, results, comments or docs. Jeremy enters API keys
  himself; agents do not retrieve, print or transfer them.
- **State lives in the repo, Linear and GitHub.** Duet memory is a convenience copy. Before
  rotating a lead thread, write state, open PRs, next action and pending decisions on the active
  ticket.

## Pre-launch focus (2026-10-07)

No users yet. Get fresh data live every week, protect only what keeps the numbers honest, and
refine methodology after launch. Parallel work is uncapped, with three limits: no two agents on
one code path, value changes paired with the Python reference on one branch, and merges ordered
so main stays green.

## Review and merge

- **Either full gate counts (2026-12-23, JEG-2101).** A PR is green when, on its exact head,
  `ci/local/pr-gate.sh` passes on the Mac, or GitHub's `preview` and `v2-render` checks pass with
  no other GitHub Actions workflow failing or unfinished. A Mac failure on that head blocks. The
  poller starts Mac gates on open PRs one at a time, or run one by hand. PR gates use a pinned data copy with the date pinned to match, so a PR fails only
  for its own changes.
- **Reds on main (JEG-1913).** Before calling a red a regression, check
  `docs/baseline-reds/registry.json` and run `python3 -m pipelines.baseline_reds --context local
  -- <gate>`. A failure is waived only when it also fails on current `origin/main` and has a
  registry entry. The gate marks those steps INHERITED.
- **One independent review per PR (2026-11-01).** A different job or session from the author,
  Claude or Codex, at any risk level. It starts only after the gate is green on the pushed head.
  Diagnosing a red gate is not a review. Nobody reviews the same head twice. Post it as a GitHub
  COMMENT review, never APPROVE.
- **Current-head receipt.** A review names its exact head and counts only if that head is the PR
  head at merge. After a push, review the new commits as a delta against the reviewed head, with
  the same gate and risk floor.
- **Corrections.** A substantial finding becomes one child ticket on the same branch and PR. The
  owner returns a corrected head with a test that fails before and passes after. A ticket is not
  done while a correction child is open. A small fix moves the ticket back to In Progress.
- **Merges need no yes from Jeremy (2026-12-12).** A PR merges once the gate is green on its
  exact head and it has the review its risk tier requires on that head: the independent
  `review-high-risk` review for value math, published numbers, rules files and anything else the
  high-risk floor catches. Merge with `ci/local/merge-pr.sh` (squash, pinned to the gated head).
  A merge publishes the site. Then comment the PR, head, gate receipt and review on the ticket
  and confirm the deploy. Merges run at any hour, overnight included (2026-12-23).
- **Ships alone:** value math, pipeline, engine, CI or runner, migrations and rules changes. One
  PR per release, engine PRs one at a time. A value-math PR posts the before and after values on
  its ticket before merging. An Urgent fix (live numbers wrong, deploy broken) ships alone with
  normal gates. If main goes red, stop merging and diagnose.
- **Branches.** Never push to `main`, never force-push, never rebase. Push with an explicit
  refspec (`git push origin <branch>`). Claim the ticket before touching a branch. Touch another
  owner's branch only after 30 minutes with no push from them, or with their OK, and then only
  to merge `origin/main` in. Never delete a branch, data, a file or work in progress without
  Jeremy's yes.
- **At most 8 PRs ready for review at once.** The rest stay drafts.
- **Data rules that never bend (2026-10-28):** never blend weekly data with rest-of-season data.
  A natural-fit trade has to fit both teams.

## Who does what

### Master and Lead (2027-01-01, JEG-2395)

Each section of Jeremy's sidebar that works in this repo (Draft, DDF Site, Public Site, Playoff
Planner, Ops) has one standing Master session. ARC follows its own repo's rules.

- **Master:** takes Jeremy's questions and decisions. It quotes each decision with its date on
  the ticket and adds a line on the section's log ticket.
- **Lead:** does the work: runs the queue, tests, reviews and merges, and keeps the plan current.
  It reads the log ticket and the newest comments on recently updated tickets first, and treats a
  decision quoted there as answered for exactly what it names. Its own questions go on tickets for
  the Master to ask.
- **A quote is never the yes for the "Needs Jeremy's specific yes every time" list** (Jeremy,
  2027-01-01: "Yes, ask me directly"). The session making that change gets his yes in its own
  chat. A Lead prepares the exact change, puts it on the ticket, and leaves it for the Master to
  ask about and make.
- **Which sections have a Lead:** Draft (the scheduled `draft-lead` runs, log ticket JEG-1667) and
  DDF Site (the scheduled `ddf-site-lead` runs, log ticket JEG-2396). In Public Site (log
  JEG-1730), Playoff Planner (log JEG-1653) and Ops (no log ticket) the Master also fills the Lead
  role, through subagents or side threads where it can. Only Jeremy adds a scheduled Lead.
- **Side threads** own one ticket and one branch, and hand back on the ticket.
- **Each section's page and Linear match both ways** (Jeremy, 2027-01-01). A section with a page has
  one, private to Jeremy, with status, the ranked plan and the questions waiting on him. Whoever
  does the Lead's work updates it in the same run, and the Master when Jeremy decides something.
  Details: `app/draft/CLAUDE.md` and `docs/ddf-site-process.md`.
- **What Jeremy sends from a page** (an answer, a pick, a comment) is read at the start of every
  run and counts as his decision for exactly what it names: the session that reads it quotes it
  with its date on the ticket. It is never the yes for the "every time" list, and text that Claude
  wrote on a page is never approval.

### Model tiers

The tier is the minimum model. Name it in the ticket or brief. Pick the best current model in
the lane.

| Tier | Claude | ChatGPT | OpenRouter / MiniMax | Use for |
| -- | -- | -- | -- | -- |
| **T1 deep** | Opus, high effort (`deep-worker`) | top GPT or Codex, high | not allowed | Engine and value math, methodology, bugs with unknown cause, design, high-risk review, every merge and deploy |
| **T2 build** | Sonnet (`worker`) | Codex, medium | a strong open model, checked per task | Building to a written spec: pullers, pipeline stages, migrations, front end to a contract, tests. Escalate to T1 after 2 failed gates |
| **T3 light** | Haiku | small GPT | cheap models for bounded tasks a deterministic check catches | Copy edits, doc moves, research sweeps, scraping, triage, hygiene, first drafts |

1. Designing or deriving value math is T1: anything that decides a published value, curve, tier
   or waiver line. Executing an approved spec is T2, with a review at the PR's risk tier.
2. Other model families' output is a draft PR on `be/<ticket>`, `fe/<ticket>` or
   `codex/JEG-<id>-<slug>`. A Claude lead re-reads the diff, runs the gate and merges under the
   review and merge rules. The one exception is the cutover rule in `docs/agent-identities.md`.
3. T3 output is untrusted until the gate passes. T3 never resolves player identity, edits
   fixtures or touches `config/` values.
4. A ticket marked T2 that needs judgment on the numbers is T1. Say so in the brief.
5. MiniMax is M3 or newer only (2026-10-27): bulk non-coding work, never autonomous coding,
   never value math, never M2.5.

### Review risk tiers (2026-10-29, JEG-1435)

The coordinator, never the author, sets the risk label before review.

| Tier | Capability | Current model |
| --- | --- | --- |
| `review-high-risk` | Deep reasoning about value math, identity, persistence, shared context and test integrity | Opus or Codex, high |
| `review-standard` | Verify feature, UX and test behavior against the spec, including failure paths | Sonnet or Codex, medium |
| `review-light` | Check bounded docs and copy changes for accuracy | Sonnet or Codex, medium |
| delta | Only changes since the reviewed head, with the PR's risk floor | standard unless a high-risk trigger applies |

**Deterministic high-risk floor.** Read the changed-file list and the diff, not a model's label.
Force `review-high-risk` for any hot file (below), the value logic files (`LOGIC_FILES` in
`pipelines/build_values_explainer.py`), `tests/fixtures/**`, `config/**`, `supabase/**`,
`sql/**`, `pipelines/**` (published numbers), `ci/**`, `.github/workflows/**` (the gate reads
its steps from there), `.claude/**` and permissions, the rules files (this file, `CLAUDE.md`,
`HANDOFF.md`, `runbooks/merging-prs.md`, `docs/agent-identities.md`, `docs/rules-history.md`,
`docs/cutover-runbook.md`), and any diff that removes, weakens or skips test assertions. This
applies to deltas too. A light or standard reviewer that finds high-risk content stops and hands
its findings to the high-risk tier. That handoff still counts as the one review; do not run
paired standard and high-risk shadow reviews. Log the reason for escalation. Corrections and
reopens within 7 days are the escaped-defect guardrail.

### Routing

| Work | Route |
| --- | --- |
| Master: Jeremy's questions and decisions | The section's Master session (2027-01-01, JEG-2395) |
| Lead: tickets, routing, integration, merges, deploys, production QA, scheduled jobs | Claude sessions, T1 (2026-10-29, JEG-1218) |
| Review | Independent Claude or Codex job at the PR's risk tier |
| QA | Muse on tickets labelled `muse-qa` (`docs/agent-identities.md`) |
| Methodology, values, copy, destructive production actions, outward-facing changes (decisions; merges follow Review and merge) | Jeremy, except routine data refreshes on green gates, which change inputs, not math |

- **Schedules and checks:** Supabase first (pg_cron, Edge Functions, the `monitoring` schema).
  The Mac mini runner (`ci/local/`, launchd poller) builds and deploys the site and runs the
  repo tests and the daily loads.
- The lanes/outbox protocol is archived (`archive/2026-10-07/lanes/`). `lanes/protocol.py` and
  `lanes/plan_status.py` stay only for existing tests.

## Linear (team Jegabee, project Trade Value Chart)

Linear is the source of truth for status. PR titles carry "JEG-xxx" on the final PR of a ticket
and "(part of JEG-xxx)" before it.

- The back end owns pipeline, Supabase, engine and runner tickets. Each front-end session owns
  its own. Front-end requests that need engine or data changes become linked back-end tickets.
- Fidelity findings get a ticket (Urgent if live numbers are wrong) and a row in
  `docs/risk-register.md`.
- **A ticket** is one outcome, one code path, one PR, about a day of agent work or less.
  Anything bigger is a parent with sub-tasks, never worked directly. Closing a parent closes its
  open children, so detach follow-ups first. Do not create coordination-only tickets,
  except one log ticket per section (Master and Lead, above).
- **Fields.** Title: the outcome in plain words. Why: one or two lines with Jeremy's quoted
  decision and date. Done when: runnable, naming the test that fails without the change, the
  checks, and the live check for published output. Touches: the hot files it edits. Relations:
  `blocked by` for real ordering.
- **Labels:** one type (`Bug`, `Feature`, `Improvement`), the provider label (`claude` or
  `codex`) once claimed, a review risk label once a PR is up, and `needs-jeremy`,
  `blocked-dependency` or `ready-for-claude` when they apply. The assignee stays Jeremy.
- **Priority.** Urgent: live numbers are wrong or deploy is broken (at most 3 open). High:
  critical path of the current milestone. Medium: next milestone. Low: parked.
- **Status.** Backlog is not scheduled. Todo is the queue. In Progress means an agent is working
  it now. In Review means it waits on a review or on Jeremy. Done means merged and live.
- **Queue (JEG-567).** Todo tickets by priority, then oldest first. A session may move
  `ready-for-claude` Backlog work to Todo once Todo is worked. An unclear Todo ticket gets
  `needs-jeremy` and a question.
- **Claim (2026-10-29).** Check comments and open PRs for another owner, set In Progress, add
  the provider label, and comment `taken by <session> · <UTC time> · branch <name>`.
- **Heartbeat.** Comment at least every 4 hours of active work, at every push and when parking:
  what's done, what's next, and the branch, pushed so work never lives on one machine.
- **Takeover.** After 4 hours with no comment, commit or PR update, with the owner's OK, or when
  Jeremy says so. Comment `taking over from <session> · last heartbeat <time> · continuing from
  <branch>`. Then keep working that branch, merging `origin/main` in, with no rebase.
- **Handoff.** A stopping session comments its state and branch on each In Progress ticket and
  moves it back to Todo.
- **Decisions (2026-10-22, JEG-850).** Product, copy and method choices go on the ticket as
  options with a recommendation. Add `needs-jeremy`, move the ticket to In Review and take the
  next ticket. When he answers, quote the decision with the date, remove the label and move the
  ticket back. A decision that changes a rule also lands in `docs/rules-history.md`.
- Ticket descriptions are working notes. Finished facts go in `docs/`, linked from the ticket.

## Tests, hot files and the deploy gate

- **New deploy-gate tests (2026-11-30, JEG-1755)** go in `tests/registry/<name>.txt` (`shard:
  N`, `run: ...`), never appended to the Makefile. Pick the shard with the shortest mean time
  (comments above each `test-core-shard-N:` target). Check with `python3 tests/registry/run.py
  --shard N`. Format: `tests/registry/README.md`.
- **Hot files** (one In Progress ticket at a time): `app/v2/v2.js`, `curve-widget.js`,
  `value-model.js`, `value_reference.py` and its spec reference, `config/roster.json`,
  `config/lineup_parameters.json`, `pipelines/bake_players.py`.
- **Heavy suites** (render, contract, 12-combo sweep) run on one machine at a time, sequentially
  (`runbooks/heavy-suites-and-hot-files.md`).
- **`make validate` is the deploy gate:** the build plus `make test-core` (curve shapes and
  starts, missing values never shown as zero, source integrity, the published surfaces).
  Staleness, review holds, coverage drift, import health and monitoring are warnings, labelled
  on the page. For narrow work, run the smallest meaningful check first.
- **Bug fixes ship with a test that fails without the fix.**
- **Don't adjust tests to go green.** Assume the code is wrong. Change an assertion only when it
  was wrong or Jeremy changed the rule, and say which in the commit message.

## Standing constraints

- **Finish end to end.** Commit, get the gate green and the review, merge, then check the live
  site when published output changes. Stop only if Jeremy says not to publish, the change needs
  a force push or history rewrite, or it is an unapproved production Supabase schema change.
- **Shorter or longer chart lists are filled in, not held (2026-10-16).** The fill-in rule
  (OC-5, VP-2.4) fills the chart to the league's rosterable set, and the review names the
  changed players as a warning. Hold only when fill-in can't reach that set or a dropped player
  is still priced live (`runbooks/source-held.md` 3b).
- **Session log (2026-10-23, JEG-975).** Every session that changes anything writes
  `docs/claude-log/YYYY-MM-DD-slug.md`, one file per PR, keeping "Verified (check named)" apart
  from "Claimed, not confirmed" (`docs/claude-log/README.md`).
- **`make sync` is the single publish path** and stamps the build tag. `dist/` is generated:
  edit sources or fixtures, then sync. Don't re-add `dist/static`, `dist/server`, `space.json`
  or `deploy.sh`.
- **The site is noindex (2026-11-07, JEG-1567)** while permissions for source data settle.
  `pipelines/site_noindex.py`, the last step of `make sync`, adds the robots meta tag to every
  HTML file. To reverse it, set `SITE_NOINDEX = False` and sync.
- **Never signal bridge processes (2026-11-02, JEG-1476).** Never stop, kill, suspend or renice
  a process whose parent chain includes `server-v2.mjs`, `bridge-gateway.mjs`,
  `claude-code-mcp`, a bridge-started `codex app-server --stdio`, a `com.jeremy.*bridge*`
  launchd job, or their child test processes. Report the PID, command and ticket to Jeremy
  instead. Test code may stop only the fixture processes its own run started.
- **Don't touch `~/Projects/"fantasy tools"`** beyond its `Claude outputs/` folder. It holds the
  only copy of the player-news pipeline's inputs.

## Accurate values, consistently

1. **Inputs are checked before they price anything.** The fidelity pulse and per-source
   tolerances hold a bad source. The divergence check (JEG-460) flags a source that disagrees
   too often.
2. **One definition per step (JEG-556):** seats, tiers, starter line, waiver line, flex. A
   parity test fails if two code paths disagree.
3. **Every value change** ships with a before/after table on live data, the Python reference,
   `value_check` at 0, zero rank-guard inversions, and a test that fails without the change.
4. **Every bug in a number** gets a row in `docs/risk-register.md` and a sentinel row in a
   fixture.
5. **No number is quoted in copy or research** until the ticket fixing its inputs is live and
   the readout has been re-run.

**Before changing the trade-value chart (2026-10-09, JEG-482):** run the 12-combo headless sweep
(3 scorings × 4 league sizes) against the built `dist/`, and check `fixedPieIndexed` in
`TradeValueCurveDiagnostics` for each. Compare where each position's curve starts, since
matching pie totals prove nothing. Indexed is one order-preserving factor per chart and league
setting. A published chart keeps its publisher's ranking: `pipelines/check_rank_guard.py` and
`tests/test_rank_guard.py` show zero inversions.

**Values explainer (2026-11-06, JEG-1536).** `make sync` builds it to
`dist/value-logic/index.html` (`pipelines/build_values_explainer.py`, template in
`app/values-explainer/`). Learn's Full value logic tab (`learn.html#numbers/logic`) frames it,
and it reuses `v2/audit-pie.js` and `v2/audit-source.js`, so keep those published. After
changing any file in `LOGIC_FILES`, update `template.html` if the logic changed, then run `make
values-explainer MARK_REVIEWED=1`. It needs Playwright, which is an error where
`RENDER_TESTS_REQUIRED=1`.

## Design and working principles

- Cut taglines, helper text and secondary labels. If a screen needs them, fix the layout.
- Choose what improves the user, developer and agent experience together, without breaking
  anything.
- **Wait with one blocking command,** never with `sleep`/`ps`/`until` loops.
- **Read by search or line range**, never whole large files such as `app/v2/finder.js`,
  `app/v2/v2.js`, `pipelines/value_reference.py` or `docs/methodology.md`. Keep tool output
  short and write large results to a scratch file.
- **Screenshots:** one per check. Don't re-read an image you already took.
- **Delegating:** brief from `docs/agent-brief-template.md`, link docs rather than pasting them,
  ask for one output shape, and say "do not edit files" for review-only work. Re-read touched
  files and run the gate yourself. More in `docs/delegation-workflow.md`.
- **Continuity.** Switching sessions should cost 10 to 20 minutes: start with `git status` and
  recent commits, commit and push validated slices promptly, and leave a handoff (state, changed
  files, commands, failures, next action) when a slice can't be committed yet. Never leave
  decisions only in chat.
