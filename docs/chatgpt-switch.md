# Switching to ChatGPT when Claude runs out

Purpose: the exact steps Jeremy takes to put ChatGPT agents (PSpice and Codex)
in charge of his projects when Claude usage runs out, and what each agent reads
first. It covers every active project, not only this repo. The rules that
apply during the switch are in `AGENTS.md` (Portable coordination rules,
Cutover review and merge) and the coordinator checklist is
`docs/cutover-runbook.md`; this page does not change either.

Status: Maintained. Owner JEG-1445. Last verified 2026-12-06.

## The projects

| Project | Repo | Linear | First file a ChatGPT agent reads |
| --- | --- | --- | --- |
| Data Driven Football site, draft tool, DDF login | `datadrivenfootball/fantasy-tools` (moved from `jb-barrel-droid/fantasy-tools`; the old name still redirects for git but not for `gh api`) | team Jegabee, projects Trade Value Chart and Draft Tool | `HANDOFF.md`, then `AGENTS.md` |
| ARC career forecasts | `JB-barrel-droid/fantasy-career-arc` (private); its public review copy is generated from it | team Jegabee, project ARC | `AGENTS.md`, then `collaboration/HANDOFF.md` |
| ARC research guide (datasets) | a separate private repo; Jeremy names it. Never name it on any public page or in a file that is published | ARC tickets | its `AGENTS.md` |
| Agent bridge (Mac jobs) | `JB-barrel-droid/agent-bridge` (private) | team Jegabee, project Agent efficiency (JEG-1444 and children) | `AGENTS.md` |
| CashbackMonitor research | `JB-barrel-droid/cashbackmonitor-enrichment-project` (private) | JEG-1751, JEG-1752, JEG-1753, JEG-1846, JEG-1851 | `AGENTS.md` |

Codex reads `AGENTS.md`, not `CLAUDE.md`. Every repo above has an `AGENTS.md`
that carries the rules a Codex agent needs; `CLAUDE.md`, where it exists, only
adds Claude Code tooling.

## What stops when Claude runs out

All of these run on Claude and stop with it. Nothing replaces them
automatically; the switch below covers each by hand.

- The Duet coordinator in Jeremy's main chat, and its scheduled routines: the
  hourly session sweep, the hourly cutover duty during week rollovers, the
  Thursday retrospective and the morning brief. Their ids live in Duet, not
  here. No ChatGPT equivalent is set up; PSpice covers them only when Jeremy
  opens it.
- Every Claude Code session on the Mac and in the cloud, including the ones in
  the middle of a ticket. They stop where they are. Their last heartbeat comment
  on the ticket and the pushed branch are the state; anything not pushed is not
  reachable from ChatGPT.
- Claude Code-only tooling: `CLAUDE.md` subagents (`deep-worker`, `worker`),
  AskUserQuestion, `.claude/settings.json` permission denials, Claude Duet
  artifacts and the `hearthbot` tools. Codex does not inherit the settings
  denials, so `AGENTS.md` repeats them as rules every harness must follow.

## DDF checks run on the Mac, not GitHub Actions

GitHub flagged the `datadrivenfootball` org on 2026-11-29 and no GitHub Actions
run has started for this repo since. The site deploys to Cloudflare Pages
(JEG-1748) and a local runner on the Mac stands in for Actions (JEG-1749,
JEG-1754; scripts in `ci/local/`). Jeremy, 2026-11-29: "Local gate is enough."

- For this repo, "green CI" in `AGENTS.md` means `ci/local/pr-gate.sh` passed
  at the PR's exact head: its result is in `~/ddf-runner/gates/results/<sha>`
  and is posted as the `local-gate` commit status. `gh pr checks` shows no runs,
  and the required GitHub checks never report.
- The poller gates open non-draft PRs one at a time (about 70 minutes each). A
  draft, or a head it hasn't reached, is gated by hand from a checkout of the
  branch: `bash ci/local/pr-gate.sh --pr <number> <sha>`.
- Merges go only through `ci/local/merge-pr.sh <number>`, which refuses unless
  the gate passed at the current head. It does not replace the approvals in
  `AGENTS.md`: run it only for a merge those rules allow.
- All of this runs on the Mac, so a ChatGPT agent reaches it only through a
  Codex session in `/Users/botcomp/code/fantasy-tools`. The other repos above
  are not in the flagged org.

## Before it happens (keeps the switch to one step)

- Every In Progress ticket has a heartbeat comment at most 4 hours old with
  branch, head and next step, and its branch is pushed (`AGENTS.md`, Heartbeat).
  This is the only state a ChatGPT agent can resume from.
- Each repo's handoff is current: `HANDOFF.md` here, `collaboration/HANDOFF.md`
  in ARC, the PR description in CashbackMonitor.
- Labels: tickets claimed under the retired `owner:claude` label still mean a
  Claude owner. A Codex agent takes one over by the Takeover rule (4 hours with
  no heartbeat, or Jeremy's say-so), then sets the `codex` label.

## The switch (Jeremy's steps)

1. Open PSpice and paste the coordinator print below. PSpice becomes the acting
   coordinator under `AGENTS.md` decision 11. If PSpice is unavailable, paste
   the same print into Muse.
2. For each project with work in flight, open a Codex session on the Mac in that
   repo's checkout under `/Users/botcomp/code` and paste that project's print.
   Start only the projects that have In Progress tickets.
3. Answer the coordinator's questions as they come. Merges and deploys still
   need your specific yes, except pre-approved low-risk merges (`AGENTS.md`,
   Merging).
4. When Claude is back, tell the Claude coordinator "Claude is back". It reads
   the handback comments PSpice left on each ticket and resumes; nothing is
   reviewed twice.

Model names: the Codex app on the Mac lists `gpt-6.2-astra` (most capable) and
`gpt-6.2-sol` (everyday) as of 2026-12-06. `AGENTS.md` decision 11 still names
the previous `gpt-6-astra` and `gpt-6.1-sol`; until Jeremy updates it, use the
model the rule names for reviews and the best current model for building.

### PSpice coordinator

Session: PSpice. Model: GPT-6 Astra (frontier), high effort, fast mode off.

```text
You are taking over as acting coordinator for Jeremy's projects because Claude
usage has run out. Work only from GitHub, Linear and the repos; never from
chat memory. Read, in order: datadrivenfootball/fantasy-tools HANDOFF.md,
AGENTS.md (Portable coordination rules and Cutover review and merge) and
docs/cutover-runbook.md, then docs/chatgpt-switch.md for the other projects.
Confirm mac_code_bridge is in your own tool list before dispatching any Mac
job; if it is not, report blocked and do not dispatch.

Queue: Linear team Jegabee. Read In Progress first, then Todo, by priority
then age, across projects Trade Value Chart, Draft Tool, ARC and Agent
efficiency. For each In Progress ticket, read its last heartbeat comment and
open PR. A Claude owner with no heartbeat for 4 hours may be taken over by
the Takeover rule; comment "taking over from <owner> · last heartbeat <time>
· continuing from <branch>" and set the codex label.

Allowed: claim tickets, dispatch Codex build and review jobs on the Mac
through the bridge (one provider per ticket, model and effort named, owner
and Linear issue set), comment one milestone per ticket, and merge only what
AGENTS.md lets the acting coordinator merge: low-risk PRs with an independent
review on the exact head and green CI (for DDF, the local gate on the
Mac), never 10 PM to 6 AM Central.

Forbidden without Jeremy's specific yes: any other merge, any deploy, any
Supabase migration or function deploy, production data changes or deletes,
credential changes, launchd or patch activation, restarting retired
routines, GitHub settings changes, force pushes, rebases of shared branches.
Never blend weekly data with ROS data. Never put credentials in prompts,
comments or logs.

Asking Jeremy: one decision at a time, multiple choice, A is your
recommendation, never 10 PM to 6 AM Central. When Claude returns, leave a
handback comment on every ticket you touched with branch, head, reviews done
and next step.
```

### fantasy-tools Codex session

Session: Codex in `/Users/botcomp/code/fantasy-tools`. Model: `gpt-6.2-sol`,
medium effort for builds; `gpt-6.2-astra` high for value math or high-risk
review. Fast mode off.

```text
Read HANDOFF.md, then AGENTS.md, in this checkout. Work only the Linear ticket
the coordinator names (team Jegabee). Claim it per AGENTS.md (codex label,
claim comment, codex/JEG-<id>-<slug> branch), heartbeat at every push, and
open a draft PR titled with (JEG-<id>). Run make validate, then
bash ci/local/pr-gate.sh --pr <number> <head sha> (GitHub Actions does not
run for this repo), before asking for review. Do not merge, deploy, run migrations or touch config/ values or
fixtures unless the ticket and Jeremy's quoted yes say so. Value changes pair
JS, the Python reference and the spec reference on one branch, with
value_check compare at 0 and zero rank-guard inversions.
```

### ARC Codex session

Session: Codex in `/Users/botcomp/code/fantasy-career-arc`. Model:
`gpt-6.2-astra`, high effort (forecast and valuation work). Fast mode off.

```text
Read AGENTS.md, README.md, collaboration/HANDOFF.md and
collaboration/REVIEW_PROMPT.md in this checkout. Work only the ARC ticket the
coordinator names (Linear team Jegabee, project ARC). Branch and open a draft
PR with commands, results, every tested variant and failures. Never edit a
named price, a sealed study or dist/active-forecast-release.json by hand.
Restore caches with scripts/restore_research_cache.py. Do not merge, publish
the review copy or touch the production app without Jeremy's yes.
```

### agent-bridge Codex session

Session: Codex in the agent-bridge checkout under `/Users/botcomp/code`.
Model: `gpt-6.2-astra`, high effort. Fast mode off.

```text
Read AGENTS.md and docs/ in this checkout. Work only the bridge ticket the
coordinator names (Linear JEG-1444 children). Never signal, pause or kill a
bridge process. Draft PRs only. Deploys, launchd changes and patch activation
need Jeremy's specific yes.
```

### CashbackMonitor Codex session

Session: Codex in the cashbackmonitor-enrichment-project checkout under
`/Users/botcomp/code`. Model: `gpt-6.2-astra`, high effort. Fast mode off.

```text
Read AGENTS.md, then the description of draft PR #1 and its branch. Work only
the ticket the coordinator names (JEG-1851 is the open stage). Stay inside the
DataForSEO cap written on the ticket and pass it as --max-usd; never raise it.
Steps that need a manual Google Ads login are not unattended; stop and ask.
```
