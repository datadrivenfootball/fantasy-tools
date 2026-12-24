# Merging a PR

How a PR gets from green to merged. The rules themselves are in `AGENTS.md`
(Review and merge). This file covers the mechanics. Rewritten on 2026-12-12
(JEG-1949) for the local runner. Since 2026-12-23 (JEG-2101) either the
Mac gate or GitHub's own checks can clear a PR. Hot files and heavy suites: `heavy-suites-and-hot-files.md`. The
first version (JEG-874) is in git history.

## Before merging

1. **Gate green on the exact head.** Either GitHub's `preview` and `v2-render`
   checks (`gh pr checks <n>`; every push to a ready PR starts them, about 30
   minutes) or the Mac gate. A Mac failure on that head blocks. The poller starts a gate on open PRs by
   itself (`ci/local/triggers.py`). To start one by hand, run this from a
   checkout of the repo:
   `bash ~/ddf-runner/ci/local/pr-gate.sh --pr <n> <head sha>`
   It posts a `local-gate` commit status and a PR comment, and its last line
   is `PR GATE PASSED <sha>`. The log is in
   `~/Library/Logs/ddf-runner/*-pr-gate-<short sha>.log`. A pass on an older
   head proves nothing about the commit you merge
   (`gh pr view <n> --json headRefOid`).
2. **Reds inherited from main.** The gate marks a step INHERITED, not FAIL, only
   when every failure also fails on current `origin/main` and has an entry in
   `docs/baseline-reds/registry.json`. Anything else blocks.
3. **The gate runs on a pinned data copy** (`data/.pr-gate-snapshot`), and the
   date is pinned to that copy (`DDF_NOW`, set by the Makefile and
   `tests/run_suite.py`). A PR fails only for its own changes. Never deploy a
   checkout that still holds the snapshot: `deploy-cloudflare.sh` refuses.
4. **One independent review** on that head, at the risk tier the coordinator
   set (`AGENTS.md`). Discard reviews of older heads.
5. **Mergeable.** `gh pr view <n> --json mergeable` shows no conflicts with
   `main`. If it shows conflicts, the owner merges `origin/main` in (never a
   rebase), and the new head gets a new gate and a delta review.
6. **No generated churn.** `gh pr view <n> --json files --jq '.files[].path'`
   lists only the files the PR claims. Regenerated `dist/`,
   `data/fixtures/current/`, `app/trade-value-chart/assets/*.json` or
   `players.json` in a front-end or docs PR means `git add -A` ran after
   `make sync`. Drop them unless the PR is a data refresh.
7. **Stacked PRs merge in order**, and the stacked PR's gate must run on a head
   that includes the merged base.
8. **Nav tab count.** A PR that adds or removes a top-level tab updates every
   test that pins the tab list in the same PR: `tests/test_v2_nav_render.py`,
   `test_v2_contract_render.py`, `test_v2_states_render.py`, the phone
   nav-width guards, `V2_TABS` in `tests/rendered_gate/live.mjs` and
   `test_live_page_synthetic.py`. The phone nav must still fit one row at
   390 px (GL-13).
9. **No yes from Jeremy is needed** (2026-12-12). A value-math PR posts its
   before and after values on the ticket first. The merge publishes the site.

## Merge

- Mark the PR ready (`gh pr ready <n>`), then run
  `bash ~/ddf-runner/ci/local/merge-pr.sh <n>`. It refuses drafts, PRs
  that don't merge cleanly, and heads without a passing gate. It squash-merges
  pinned to the gated commit, one merge at a time.
- Engine PRs merge one at a time. Order across lanes: back-end engine, then
  the front end that depends on it, then copy.
- Title: the final PR of a ticket carries the bare id ("JEG-850 ..."). Earlier
  PRs say "(part of JEG-850)".

## After merging

- The poller deploys the site in about 5 to 6 minutes when the runner is idle,
  longer when it is busy (runs on 2026-12-14 took 5 to 36 minutes). Confirm
  `deploy-cloudflare.sh succeeded` and `run-workflow.sh done: pages.yml rc=0` in the newest
  `~/Library/Logs/ddf-runner/*-trigger-pages.yml.log`,
  then check the live site (`runbooks/verify-live.md`) when published output
  changed.
- Comment on the ticket: PR number, merged sha, the gate receipt and what is
  not yet verified.
- If main goes red, stop merging and diagnose. A revert goes through the same
  gate.
