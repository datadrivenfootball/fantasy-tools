# Rules history: dated decisions behind AGENTS.md

`AGENTS.md` states each rule as it stands today, with one date. This file holds
the quotes and the older versions behind those rules. On 2026-12-12 (JEG-1949)
AGENTS.md was cut from 630 lines to its current rules. The full earlier text is
`git show 2e0834fd3:AGENTS.md`.

The queue of open, time-boxed decisions is a separate file,
`docs/decisions.md`. A rule that changes is added here, newest first within
each topic.

## Merging

- 2026-12-23: "Yes, either one counts (Recommended)" (Jeremy, multiple
  choice, JEG-2101; answers JEG-2056). Either full gate clears a PR. GitHub
  Actions works again and runs the same checks in parallel, while the Mac gates
  one PR at a time. `merge-pr.sh` accepts GitHub's `preview` and `v2-render` on
  the exact head when the Mac has no result there. This replaces the
  2026-11-29 "Local gate is enough" setup as the only path.
- 2026-12-23: "I don't want merges stopping overnight, fix whatever process is
  causing that. I want merges to be able to flow without an artificial
  bottleneck" (Jeremy, site-ticket session, JEG-2101). The overnight merge ban
  is retired. The rule against asking Jeremy questions from 10 PM to 6 AM
  Central is separate and still holds.
- 2026-12-12: "I don't want to approve any merges" (Jeremy, Claude Duet chat,
  JEG-1949). **This is the current rule.** A PR merges once its gate is
  green on its exact head (either gate since 2026-12-23, JEG-2101) and it has the review its risk tier requires, with
  no yes from Jeremy. This replaces the 2026-12-05 rule below.
- 2026-12-12, retired 2026-12-23: the overnight merge ban (no merges from 10 PM to 6 AM Central) was
  kept when merge approval was dropped. `AGENTS.md` stated it, dated
  2026-11-16. The 2026-11-16 entry below is marked retired 2026-12-05 because
  its auto-merge ended then; its overnight ban was not retired until 2026-12-23.
- 2026-12-11: a merge is a deploy. Any push to `main` makes the local runner
  publish `dist/` to Cloudflare (ddf.galleryparkholdings.com). This still holds; the
  merge-yes part was replaced on 2026-12-12.
- 2026-12-05: "Merges and deploys still need Jeremy's explicit yes" (Jeremy to
  the bug-lane session, adopted for #1684, JEG-1730). Replaced on
  2026-12-12. It had ended the low-risk auto-merge below.
- 2026-11-29: "Local gate is enough" (JEG-1749). GitHub Actions is down for the
  org, so `ci/local/pr-gate.sh` stands in for the required checks, and
  `ci/local/merge-pr.sh` merges with `--admin` once the gate passed at the
  PR's head.
- 2026-11-16, retired 2026-12-05: "You manage merges yourself". A pre-approved
  low-risk merge and its automatic deploy needed no separate yes, but there
  were no merges overnight (10 PM to 6 AM Central). This retired the two daily
  merge windows (6 AM and 4 PM Central), the batch cap of 7 and the per-batch
  deploy yes.
- 2026-11-15, retired 2026-12-05: "Pre-approved low-risk auto-merge" (chosen by
  multiple choice). The low-risk class meant: no high-risk floor, no backend or
  Supabase code, no value math, pipeline, CI, migration or rules change,
  tests-only changes that leave fixtures and assertions alone, and internal
  copy only.
- 2026-10-29 21:08 UTC, narrowed 2026-11-16 and ended 2026-12-05: "merge
  anything you recommend once it is green".
- 2026-10-26: bring a branch up to date by merging `origin/main` in. Never
  rebase, never force-push.

## Review

- 2026-11-01 10:02 PM CT (JEG-1444): "They don't have to be opus reviewed, they
  can just be codex reviewed". An independent Claude or Codex review counts at
  any risk level, with no condition about usage.
- 2026-10-29 (JEG-1435, charter JEG-1444 decision 9): review risk tiers, set by
  the coordinator, never the author. Deterministic high-risk floor.
- 2026-10-28: one independent review per PR, never the author, never the same
  head twice. Post reviews as a GitHub COMMENT review, never APPROVE.
- Until 2026-11-29 the review waited for green GitHub CI on the exact head
  (`gh pr checks`). Since 2026-11-29 the local gate receipt plays that part.

## Coordination and providers

- 2027-01-01: "apply this logic to all projects rules, not just arc :The
  Master, for direction: it's where you ask questions and make decisions. Lead
  does the work, running the tests, merging and updating the build map, and it
  picks up your decisions from Linear." (Jeremy, Ops Master session, JEG-2395).
  `AGENTS.md` had put questions to Jeremy on the lead and said ticket text is
  never approval. A decision of his quoted with its date now counts as answered
  for what it names, with the limit in the next entry.
- 2027-01-01: "Yes, ask me directly" (Jeremy, multiple choice in the DDF Site
  Master session, JEG-2395), to "Should database changes and deploys still need
  your yes directly in the chat making the change?" All ticket comments post
  under Jeremy's account, so a later session can't check who wrote a quote, and
  one change was listed as approved that day before he had answered. A quote
  therefore never covers the "Needs Jeremy's specific yes every time" list.
- 2027-01-01: "set up a scheduled DDF Site Lead" (Jeremy, Ops Master session).
  The `ddf-site-lead` runs work the site queue; the log ticket is JEG-2396.
- 2027-01-01 (Jeremy, DDF Site Master session, JEG-2396): "build artifact for
  managing and displaying project using the concepts in the draft and arc
  artifacts"; "Ensure linear is consistent with the artifact and vice versa.
  Wipe out outdated linear tickets"; "ensure the claude.md file keeps the
  relationship between lead & master established, updating the artifact as
  established, and other aspects of how we got organized today." The rules are
  in `AGENTS.md`, "Master and Lead", and `docs/ddf-site-process.md`.
- 2026-10-31 12:39 UTC (JEG-1445): "Muse should also be able to take over".
  PSpice is the default successor coordinator and Muse the second. Details are
  in `docs/agent-identities.md`.
- 2026-10-31 12:42 UTC: Jeremy answered "A" on who reviews and merges if Claude
  is out (JEG-1444 decision 11). See `docs/agent-identities.md`, Cutover.
- 2026-10-27 (JEG-1173): "open router and my minimax subscription"; "M3, or the
  more recent one Minimax added to the subscription". The hosted managed agent
  (`session:cma`) was retired.
- 2026-10-09: "I only want to use M3 if we use it. 2.5 stinks." Never MiniMax
  M2.5.
- 2026-10-09: parallel work is uncapped, limited by no two agents on one code
  path, value changes paired with the Python reference, and merges ordered so
  main stays green.
- 2026-10-07: pre-launch, no users yet. Get fresh data live every week, protect
  only what keeps the numbers honest. The multi-agent policing from late
  September was retired, and the lanes/outbox dispatch protocol was archived
  (`archive/2026-10-07/lanes/`).
- 2026-10-06 (ops-ownership-001): Claude sessions own integration, merge, push,
  deploy, production QA and scheduled jobs.
- Ba-Nana (Grok Bot) was the first PM seat. PSpice, then Muse, replaced it
  (`HANDOFF.md`).

## Linear

- 2026-10-29: "be sure to mark what you are picking up". The claim comment
  names the session, time and branch.
- 2026-10-28 (JEG-1211): the `Session`, `Model tier`, `BE priority` and
  `needs-review` label groups were retired. So were `session:be`,
  `session:fe-pc`, `session:fe-mac`, `session:fe-cloud`, `session:cma`,
  `muse` and `owner:*`.
- 2026-10-22 (JEG-850): product, copy and method choices go to Jeremy as
  options with a recommendation. Agents do not pick defaults.
- 2026-10-10: the Linear document "Board operating conventions" was folded
  into AGENTS.md.

## Data and site

- 2026-11-30 (JEG-1755): new deploy-gate tests go in `tests/registry/`, not
  the Makefile.
- 2026-11-07 (JEG-1567): the site is noindex while permissions for the source
  data settle. Under GitHub Pages a robots.txt could not do this, because
  crawlers read only `datadrivenfootball.github.io/robots.txt`. The site has
  since moved to ddf.galleryparkholdings.com.
- 2026-11-02 (JEG-1476): never signal bridge processes. On 2026-11-01 a Codex
  chat sent SIGSTOP to the bridge's Codex app-server and two Claude workers,
  and Codex froze for 23 minutes.
- 2026-10-28: "do not blend weekly data with ROS data, ever." "Natural means
  both sides, not just 1 side."
- 2026-10-25 (JEG-1086, JEG-1107): the values explainer moved from a claude.ai
  artifact into the dashboard: "ensure this is part of the main dashboard, not
  some seperate dashboard". Since JEG-1536 (2026-11-06) its route redirects
  to Learn, `learn.html#numbers/logic`.
- 2026-10-23 (JEG-975, "1 - A"): every session that changes anything writes a
  `docs/claude-log/` entry.
- 2026-10-16: "When lists get longer or shorter we need to follow the
  conventions we've set, filling in where needed from other charts to get to
  full rosters in leagues."
- 2026-10-09 (JEG-482): Indexed is one order-preserving factor per chart and
  league setting. No correction per position, no cap at 70.
- 2026-10-08 (GAP-026): `sourceScaleAgreement` was retired, because
  disagreement in publisher shape is the product.
