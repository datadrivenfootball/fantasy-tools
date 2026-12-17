# JEG-1987: how PR #2624 merged without a gate or review on its head

Written 2026-12-17 by a cloud Claude session (session_01Xsd4v9ZucJfdcaueZwPpx9).
This document covers the process. The content of #2624 was re-reviewed on 2026-12-17.

## Sources and limits

- **Git objects.** Read from the `origin` clone: merge commit `63fb7b4db`, PR head
  `refs/pull/2624/head` = `615089f8b`, and branch `dot/jeg-1882-register-jeg1569-red`.
- **Repo code.** `ci/local/merge-pr.sh`, `ci/local/pr-gate.sh`, `ci/local/triggers.py`,
  `runbooks/merging-prs.md`, `docs/local-runner.md`, `docs/agent-identities.md`.
- **GitHub REST, read by the coordinator session.** The pull, timeline, statuses and
  reviews for #2624, read on 2026-12-17 by the coordinator session
  (session_01Xsd4vBuHURGVm5gdptSwZf) and relayed here. This session could not attach the
  renamed repo.
- **No session log** in `docs/claude-log/` covers 2026-12-13 to 2026-12-17, and none
  mentions 2624.

## Timeline (UTC)

| Time | Event | Source |
| --- | --- | --- |
| 2026-12-12 16:48:58 | Commit `96fa78676` "Register jeg1569_charts_only_split as a known main red (JEG-1882)", author and committer `rv <r@x>` | git |
| 2026-12-12 16:49:02 | PR #2624 opened | REST |
| 2026-12-12 19:46:11 | Marked ready for review by JB-barrel-droid | REST timeline |
| 2026-12-12 19:47:56 | Codex bot review, COMMENTED, on `96fa78676` | REST reviews |
| 2026-12-12 20:00:46 to 21:42:45 | `local-gate` pending, then **failure** on `96fa78676` ("1 blocking step(s) failed: preview-shard: test-core"). Gate comment FAILED at 21:42:46. | REST statuses |
| 2026-12-14 16:58:16 | Commit `615089f8b` "Scope jeg1569 baseline red to the included-sources failure and add expiry", `rv <r@x>`. It changes 3 lines of `docs/baseline-reds/registry.json`. | git |
| 16:58:16 to 16:59:07 | `615089f8b` pushed to `dot/jeg-1882-register-jeg1569-red`. This is the final PR head. It has **no commit statuses at all**: no `local-gate` pending, pass or fail. | REST statuses, `refs/pull/2624/head` |
| 2026-12-14 16:59:07 | Squash merge `63fb7b4db` onto main (`merged_by` JB-barrel-droid). Author `JB-barrel-droid`, committer `GitHub` (web-flow), GitHub's default squash message. | git |
| 16:59:06 + ~1 min | The poller sees a human commit on main and deploys (`triggers.py` push_tick). | code, not checked in logs |
| 2026-12-17 18:54:49 | Post-merge review, COMMENTED with approve content, on `615089f8b` | REST reviews |

The commit was created, pushed and merged within about 50 seconds, so one actor most
likely did all three in sequence.

## Who: the `dot/` branch and the `rv <r@x>` identity

- **`dot/` branch prefix.** No rule names it. PSpice is "Jeremy's personal agent on the
  Dots platform" (`docs/agent-identities.md`). The sibling JEG-1882 branches are
  `pspice/jeg-1882-*`, `claude/…`, `be/…`, so `dot/` most likely means PSpice or another
  Dots-run agent.
- **`rv <r@x>` identity.** It is a placeholder. On main it appears only on 22 commits from
  2026-11-29: the JEG-1749 local-runner build, which created `merge-pr.sh` and `pr-gate.sh`.
  The same environment, with the same throwaway git config, wrote #2624's commits. That
  environment knew the runner well.
- **The merge actor.** GitHub records `JB-barrel-droid`, the one account every agent's
  token uses. So the merge commit cannot tell Claude, Codex, PSpice or Jeremy apart.

## Which path could merge it

| Candidate | Possible? | Why |
| --- | --- | --- |
| `merge-pr.sh` used as written | **Very unlikely** | It reads the head (`615089f8b`) and needs `~/ddf-runner/gates/results/615089f8b…` to start with `passed`. The only gate (on `96fa78676`) failed. A real gate takes about 70 min, and the auto-gate waits `GATE_SETTLE_MIN` before it starts. Merging 51 s after the push leaves no room for a gate. The REST API shows no status at all on the head. `pr-gate.sh` posts a `local-gate` pending status when it starts, so no gate ever started on `615089f8b`. |
| `merge-pr.sh` with a forged or copied result file | Possible, less likely | Any process on the Mac can write `gates/results/<sha>`. Before this fix the script checked only the file's name and first word, not that its line named the same commit. It also never checked for a review. |
| Head pin race in `merge-pr.sh` | **No** | It merges with `--match-head-commit <sha>`, the same sha whose gate file it checked. A stale head read would have found `96fa78676`'s FAILED result and refused. |
| **Direct `gh pr merge --admin` or the REST merge endpoint, outside the script** | **Most likely** | The account is a repo admin, and the required checks are pinned to the GitHub Actions app, so `--admin` is how every merge happens. GitHub therefore enforces nothing: no gate, no review. `ci/local/pr-gate.sh`'s header still said "an agent may `gh pr merge --admin` once this gate passes", which reads as permission to call it directly. A committer of `GitHub` and the default squash message fit both this path and the script, so neither rules this out. |
| The GitHub web UI by Jeremy | Possible, unlikely | Same commit shape. Nothing in the repo says Jeremy merged by hand, and the commit-push-merge in 50 s pattern fits an agent better. |
| The bridge (`server-v2.mjs`, `bridge-gateway.mjs`) | Unknown | The bridge code is not in this repo. If a bridge job ran `gh pr merge`, it is the same path as the direct-merge row. |

**Most likely path (confidence: medium-high).** An agent on the Dots/PSpice side pushed
`615089f8b` under `rv <r@x>` and then merged directly with `gh pr merge --admin` or the
REST merge call. `merge-pr.sh` was skipped. The repo has no technical barrier to that
path. `--admin` overrides every GitHub-side check, and the only guard (`merge-pr.sh`) is
voluntary.

## What can't be confirmed from the cloud

The Mac or Jeremy should confirm these items:

1. Whether `~/ddf-runner/gates/results/615089f8b*` exists, and what it says. If it exists
   and starts with `passed`, the script path with a forged file is back in play.
2. Whether `~/Library/Logs/ddf-runner/*-pr-gate-615089f8b*.log` and
   `auto-gate-615089f8b.out` are absent. Absent logs confirm no gate ran.
3. The poller log around 2026-12-14 16:58–17:00 UTC (`gate: started PR 2624 …`), and
   the deploy log `*-trigger-pages.yml.log` for `63fb7b4db`.
4. Any shell history, Dots/PSpice transcript or bridge job log that ran `gh pr merge 2624`
   or `merge-pr.sh 2624` near 16:59 UTC.
5. **GitHub org audit log** (Jeremy, in the browser): the `pull_request.merge` event for
   #2624, and any `protected_branch.policy_override` event at 16:59:06. These show the
   actor, token type and user agent: `gh` CLI, REST client or browser.
6. Done: the coordinator read the REST timeline and statuses. The head has no statuses.

## Fix in this branch (Part 2)

`ci/local/merge-pr.sh` now also refuses when:

- the gate result line does not name the exact head commit; or
- no `COMMENTED` or `APPROVED` review exists with `commit_id` equal to that head. All
  pages of `pulls/<n>/reviews` are read, and a review of an older head does not count.

The `pr-gate.sh` header no longer says agents may call `gh pr merge --admin` directly.

Test: `tests/test_merge_pr_guard.py`, registered in `tests/registry/merge_pr_guard.txt`
(shard 1). It runs the real script with a stub `gh`. Four cases fail on the old script and
all nine pass on the new one.

## What the fix does not close

This fix does not stop a direct `gh pr merge --admin`, a REST merge or a UI merge. That
needs a GitHub-side change, and only Jeremy makes those (`docs/agent-identities.md`).
Options for him to consider:

- **A.** Merge through a separate bot account that alone has bypass rights. Agents' tokens
  lose admin, so only the runner (which calls `merge-pr.sh`) can merge.
- **B.** Remove admin bypass from the main ruleset, and have the runner post a status from
  an app the ruleset trusts.
- **C.** A detective control: a poller check that flags any main merge commit whose PR head
  has no `passed` result file and no review on that head, then opens an Urgent ticket.
