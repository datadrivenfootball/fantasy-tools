# Draft tool development process (JEG-1952)

How the draft tool is built, reviewed, merged and run without Jeremy, except
for product and method decisions. Decided by Jeremy over six rounds,
2026-12-12 to 2026-12-14; each answer is quoted on JEG-1952.

**This page wins over `AGENTS.md` for draft-tool work where they differ.**
Anything not covered here follows `AGENTS.md` and `docs/local-runner.md`.

## Goal and schedule

All planned phases ship by **2027-01-14** (Jeremy, 2026-12-13: "Finish in 1
month"). After that, the work until the August 2027 drafts is data refresh,
fixes and backtests.

| Milestone | Due | Scope |
| --- | --- | --- |
| W1 Process and unblock | 2026-12-21 | This page and the rulebook, the draft fast lane, the seasonal pull and health check, the scheduled lead wake, JEG-1838 and JEG-1745 landed |
| W2 Opponents and nominations | 2026-12-28 | Opponent model, nomination suggestions (JEG-1668, JEG-1676), simulator realism (JEG-1739), target and fade list (JEG-1678) |
| W3 Snake and tendencies | 2027-01-04 | Snake mode, league tendencies from past drafts (JEG-1677) |
| W4 News and polish | 2027-01-14 | Curated news (JEG-1675), polish, season-ready check, Jeremy's public-link decision |

## Who decides what

- **Claude runs the whole queue.** It claims, builds, reviews, merges and
  deploys. Jeremy approves no merges (2026-12-12).
- **Jeremy decides** product, copy and method questions. Every question is
  multiple choice, with the recommended option first. A question that blocks
  work goes on its ticket at once: add `needs-jeremy`, move the ticket to In
  Review, and take the next ticket. Every other question waits for the Sunday
  digest.
- **Jeremy's yes is still needed for:**
  - Supabase changes that aren't additive `draft_` changes (see Supabase).
  - Creating, rotating or upgrading any account or credential.
  - launchd and runner config.
  - Linking `/draft/` from the site's nav.

## Sessions and models

- **Draft Master** is the standing session where Jeremy asks and decides. It
  quotes each decision with its date on the ticket and adds a line on JEG-1667.
  The lead does the work and picks those decisions up from Linear (Jeremy,
  2027-01-01, JEG-2395). A quoted decision is never the yes for a change that
  needs Jeremy's specific yes every time (`AGENTS.md`): the session making
  that change gets it in its own chat.
- **One lead session** grooms Linear, starts builders, reviews, merges, checks
  pull health and writes the digest. A scheduled task on the Mac wakes the
  lead every 4 hours until 2027-01-14, then weekly until June 1, then daily
  (Jeremy, 2026-12-29). The lead rotates at about 200k context: first it writes
  a handoff on JEG-1667, the draft parent ticket (state, open PRs, next
  step, pending decisions), then it ends.
- **Up to three builders** run at once as cloud sessions, each owning one
  lane's files. A builder pushes a `claude/*` branch and opens a draft PR.
  The Mac is light on RAM, so local work is only gates, data builds, merges
  and work that needs local data (Jeremy, 2026-12-17: "Cloud codes and
  pushes"):

| Lane | Owns |
| --- | --- |
| A Engine and data | `app/draft/draft-engine.js`, `vegas-paste.js`, new opponent and nomination modules, `tools/draft_*.mjs`, `supabase/functions/draft-pull/`, `supabase/migrations/draft_*` |
| B Board and UI | `app/draft/index.html`, `draft.css`, `draft-app.js`, `draft-core.js` |
| C League and snake | `app/draft/draft-league.js`, `auction-paste.js`, `draft-data.js`, new snake modules |

- **Cross-lane files.** `draft-core.js` and `draft-app.js` belong to lane B.
  Another lane that needs a change there asks the lead, who sequences it.
  Never give two In Progress tickets the same file.
- **Models.** Opus (`deep-worker`) builds the opponent model, nominations,
  engine and simulator, and does every high-risk review. Sonnet (`worker`)
  builds UI, import, tests and docs. Set the model on every builder and
  review session. A Sonnet builder escalates to Opus after two failed gates.
- **Codex** gives only the independent high-risk review, through the local
  bridge (`job_type: review`, with `linear_issue` set). Claude builds
  everything. Standard and light reviews come from a separate cloud Claude
  session.
- **Disk** is tight. The lead keeps local worktrees only for gates and
  merges, and removes each one as soon as its PR merges.

## Git and pull requests

- One ticket, one branch `claude/JEG-xxxx-slug` off `origin/main`, one
  small PR. Merge within a day or two. No phase branches.
- Phase 2 and Phase 3 features (snake, opponents, nominations, news) are on by
  default (DEFAULT_ON in `draft-flags.js`, JEG-1960 2026-12-29; news added
  JEG-2342 2026-12-30). New
  experimental features start off by default; a milestone ticket moves them
  to DEFAULT_ON. `?beta=none` turns all DEFAULT_ON features off (kill-switch).
- Update a branch by merging `origin/main` into it. Never rebase or
  force-push a pushed branch.
- Run `bash ci/local/pr-overlap.sh` before starting and before asking for
  review.
- PR titles carry "(part of JEG-xxxx)". Only the ticket's last PR carries
  the bare ID.

## Gates

- **Draft-only PRs** touch only `app/draft/`, `docs/draft-tool/`,
  `tests/test_draft_*`, `tests/draft_*` and `tools/draft_*`. Once the fast
  lane lands (W1 ticket), such a PR merges on the draft gate (about 5
  minutes): the draft test suites, the `dist/draft/` build, and the page
  render test. Until then, draft PRs use the full local gate.
- **Any PR touching another file** takes the full local gate, as in
  `docs/local-runner.md`.
- After a draft-only merge, the next full gate on main still covers the
  draft tests.

## Review tiers

The lead sets the tier before review. The reviewer is never the author.

| Tier | Draft files | Reviewer |
| --- | --- | --- |
| High-risk | Engine pricing, the simulator, the Vegas parser, `draft-pull`, any migration, DDF draft value, the opponent model, nomination math | Codex, independent |
| Standard | `draft-core.js` board and roster logic, league import, snake logic | Separate Claude session (Sonnet) |
| Light | Docs, CSS, copy | Separate Claude session (Sonnet) |

## Merge and release

- Merge with `bash ~/ddf-runner/ci/local/merge-pr.sh <PR>` once two things
  hold at the exact head: the right gate is green, and the tier's review
  APPROVED. Never run `gh pr merge`.
- A merge is a deploy: it publishes the site. `/draft/` stays live but
  unlinked and noindex, so live doubles as staging.
- After the deploy, check `/draft/` live with a real league link.

## Supabase

Project `iskiybsimubiujwuchsl`. Never touch the `mcp` function or any object
outside `draft_`.

- **Claude may apply** additive `draft_` migrations (new tables, columns,
  views and schedules; public access read-only) and may deploy `draft-pull`.
  Both happen only after a high-risk review.
- **Jeremy's yes** is needed for drops, renames, type changes, wider access
  and any change outside `draft_`.
- **No test environment** (Jeremy, 2026-12-12): migrations go straight to
  production behind the `draft_` prefix. Every new migration
  `supabase/migrations/draft_<what>_<yyyymmdd>.sql` has a paired
  `supabase/rollbacks/draft_<what>_<yyyymmdd>.sql`.
- **Pull cadence:** weekly from January to May, daily from June to December.
- **Pull health:** before claiming a draft ticket, a session checks the
  newest pull of each source (today `fantasypros_ecr`, `espn` and `ffc_adp`)
  with `node tools/draft_pull_health.mjs`. If any source's newest pull is older than 8 days (January to May)
  or 36 hours (June to December), or failed, it files a Bug in Draft Tool.
- **User data:** signed out, all state lives in links and the browser. Signed
  in, a person's leagues are stored in `draft_leagues`, readable only by them
  (Jeremy, 2026-12-29: "the tool requires the ability to login, have multiple
  leagues"). This replaces the rule that nothing is stored server side through
  August 2027. See [saved-leagues.md](saved-leagues.md).
- `.claude/settings.json` asks before `apply_migration` and function
  deploys. An unattended session stops at that prompt. Only Jeremy changes
  that setting.

## Accounts

The inventory is [accounts.md](accounts.md). Claude uses existing keys at
runtime (Keychain, env, Supabase secrets) and keeps the inventory current. It
never writes a key's value anywhere. Creating, rotating or upgrading an
account goes to Jeremy as a `needs-jeremy` ticket with a short ask he can
forward.

## Linear

- Team Jegabee, project **Draft Tool**. Every ticket gets a priority and a
  milestone. The lead may move Backlog tickets in the current milestone to
  Todo. When a lane has nothing left in the current milestone, the lead may
  also move the next milestone's tickets for that lane. Jeremy can reorder or
  veto at any time.
- Labels follow `AGENTS.md`: one type label, the `claude` label on claim, a
  review-risk label once a PR is up, and `needs-jeremy` for his decisions.
  `needs-review` and `owner:*` are retired.
- To claim a ticket: set it In Progress and comment
  `taken by <session> · <UTC> · branch <name>`.
- Comment at every push, at least every 4 hours of work, and on handback.
- **Done** takes four things: merged, checked live on `/draft/` with a real
  league, docs updated (this folder's phase page, a new file in `learnings/`
  (never append to `learnings.md`, JEG-2020), and
  decisions), and a closing comment with the PR, the checks run and what's
  left. Follow-ups get their own tickets.

## Lead run checklist

The scheduled task `draft-lead` starts a fresh lead every 4 hours. Each run:

1. **Exit if another lead is running.** List sessions; if one titled
   `Draft Lead …` is working, end. Otherwise title this session
   `Draft Lead (auto): <what it is doing>`, in plain words.
2. **Read the handoff.** Read this page, then the latest handoff comment on
   JEG-1667, the draft parent ticket. Read the comments on every In
   Progress and In Review Draft Tool ticket, and on any other Draft Tool
   ticket updated since that handoff, for decisions Jeremy gave the Draft
   Master.
3. **Check pull health.** File a Bug if a pull is stale or failed.
4. **Merge what's ready.** For each open draft PR: if the right gate is
   green at its head and the tier's review approved that head, merge it with
   `merge-pr.sh`, check `/draft/` live, and close the ticket per Done. If a
   PR needs review, start the review: Codex for high-risk, a separate cloud
   Claude session for the rest.
5. **Fill the lanes.** For each lane with no In Progress ticket, take the
   highest-priority Todo ticket for it (grooming first if Todo is empty).
   Claim it and start a cloud builder session (repository
   `datadrivenfootball/fantasy-tools`) with the right model. The brief names the ticket, the lane's files, the gate and Done.
   Never start a ticket whose owner has heartbeated in the last 4 hours.
6. **Hand off.** Comment on JEG-1667: what merged,
   what's running, what's blocked, what's next, and each question waiting on
   Jeremy with its ticket, so the Draft Master can ask him. On Sundays, publish the
   digest first.

Builders never merge. They push a `claude/*` branch, open a draft PR,
comment on the ticket, and stop when the PR is ready for review. The lead
starts the gate on the Mac.

## Sunday digest

Every Sunday the lead publishes one private page: what shipped, what's next,
milestone status, and the decisions waiting as multiple choice. The link goes
on JEG-1667, the draft parent ticket.
