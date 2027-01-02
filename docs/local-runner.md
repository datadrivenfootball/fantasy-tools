# Local GitHub Actions Runner (DDF)

**Why it exists.** On 2026-11-29 a flag on the datadrivenfootball GitHub org
disabled GitHub Actions and GitHub Pages. While Actions was off, Supabase
pg_cron jobs that dispatch workflows via `dispatch_gha_workflow()` would stall.
This local runner replaces that path: a launchd agent polls the cron dispatch
table and runs each workflow on this Mac using
[act](https://github.com/nektos/act) in host mode (no Docker).
Cloudflare Pages replaces GitHub Pages for the static site deploy.

**Status.** Actions has worked again since about 2026-12-12. GitHub runs the
data jobs; this Mac runs PR gates, merges and the live-site deploy, and stands by
to take the data jobs back (see "Who runs the data jobs").

**Owner.** JEG-1749 (triggers and merge flow: JEG-1754). Last updated 2026-12-01.

---

## Running a workflow by hand

```sh
# Source: clone at ~/ddf-runner/repo (created on first run)
# Logs:   ~/Library/Logs/ddf-runner/<timestamp>-<pid>-<workflow>.log

# Trigger any workflow_dispatch workflow
ci/local/run-workflow.sh loader-dry-run.yml

# With inputs JSON
ci/local/run-workflow.sh rebuild-chain.yml '{"source":"manual","bake_players":"false"}'

# Deploy the site (calls deploy-cloudflare.sh instead of act)
ci/local/run-workflow.sh pages.yml
```

`run-workflow.sh` sources secrets automatically from Keychain before each run.
Runs are serialized (one act run at a time) and start in the order they
arrived (see "Run lock and queue"). A dispatch identical to one
already queued or running (same workflow, same inputs) is skipped; the same
workflow with different inputs waits its turn. Unlike a GitHub concurrency
group, the runner keeps every waiting run rather than only the newest (JEG-1700: the source probe starts one `trade-chart-ingest` per source in the
same second, and a lock on the file name alone dropped all but the first).
`pages.yml` is the exception: it locks on the file name alone, so a second
deploy (with or without inputs such as `retry_of`) is skipped while one runs.

## Where the logs are

| Path | What |
|---|---|
| `~/Library/Logs/ddf-runner/poller.log` | launchd poller output |
| `~/Library/Logs/ddf-runner/<ts>-<pid>-<workflow>.log` | per-run output (the pid keeps same-second dispatches apart; `ls *-<workflow>.log` still works) |
| `~/Library/Logs/ddf-runner/<ts>-trigger-<workflow>.log` | stdout of a run started by `triggers.py` |
| `~/ddf-runner/locks/run-queue.d/` | runs waiting for the run lock, oldest first |
| `~/ddf-runner/repo/` | runner clone (kept up-to-date before each run) |
| `~/ddf-runner/artifacts/` | act artifact uploads (`<ts>-<workflow>/<run>/<name>/<name>.zip`) |

GitHub's artifact API (`gh api .../actions/artifacts`, `gh run download`) never
sees these uploads; it still returns the last GitHub-hosted run's. A workflow
that reads another run's artifact must look here first
(`ci/local/latest_artifact.py`). JEG-1780: rebuild-chain's bake decision read
the 2026-11-28 GitHub-hosted ESPN scrape for days, so ESPN stayed on Week 12.
| `~/Library/Application Support/ddf-runner/last_runid` | last-seen cron row id |

## Adding secrets to Keychain

Each secret is stored under the service name `ddf-runner/<NAME>`:

```sh
security add-generic-password -a "$USER" -s "ddf-runner/SUPABASE_URL" -w
# (macOS prompts for the value; nothing appears as you type)
```

Repeat for each name: `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`,
`ANTHROPIC_API_KEY`, `FIRECRAWL_API_KEY`, `LINEAR_API_KEY`,
`ALERT_WEBHOOK_URL`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`.

The Postgres DB URL uses a different service key:
```sh
security add-generic-password -a "$USER" -s "fantasy-tools-supabase-db-url" -w
```

`GITHUB_TOKEN` comes from `gh auth token`; no Keychain entry needed.

Check presence (never prints values):
```sh
ci/local/check-secrets.sh
```

## Managing the launchd poller

The poller runs every 60 seconds and dispatches any new `dispatch_gha_workflow`
or `dispatch_vintage_check` rows in `cron.job_run_details`.

One-time prerequisite: `sudo mkdir -p /Users/runner && sudo chown "$USER" /Users/runner`.
`install.sh` seeds `/Users/runner/hostedtoolcache/Python/<3.12.x>/arm64` with a
Homebrew Python 3.12 venv. Without it, `actions/setup-python` in host mode runs
`sudo installer -pkg` and hangs on a password prompt. It also copies the scripts
to `~/ddf-runner/ci/local`, so the poller doesn't depend on a git worktree.
Re-run `install.sh` after changing anything in `ci/local/`.

```sh
# Install (seeds the Python cache, copies scripts, writes plist; does NOT load it)
ci/local/install.sh

# Load (Jeremy runs this – launchd changes require his explicit yes per AGENTS.md)
launchctl load ~/Library/LaunchAgents/com.ddf.runner.poll.plist

# Check it is running
launchctl list com.ddf.runner.poll

# Dry-run the poller once to see what it would dispatch (no side effects)
ci/local/poll-dispatches.sh --dry-run
```

## Main writes: temporary bypass

While the org is flagged, GitHub answers every `fantasy-tools-main-writer` App
token with 403 "The owner of this application has been marked as spammy". The
token mints but cannot read or push. Jeremy chose a temporary bypass on
2026-11-29 (JEG-1749):

- Main's ruleset `main-requires-pull-request` (id 26296400) lists the
  repository admin role (`RepositoryRole` 5) as a bypass actor next to the App.
- `run-workflow.sh` passes `--local-repository` to act, replacing
  `actions/create-github-app-token` with `ci/local/app-token-override/`. That
  action returns the gh token act gets as `GITHUB_TOKEN`, so main publications
  push as Jeremy. Set `DDF_USE_APP_TOKEN=1` to use the real App instead.

## Code merges

Since 2026-12-23 (JEG-2101) either full gate on the exact head clears a PR: this
Mac gate, or GitHub's `preview` and `v2-render` (AGENTS.md, Review and merge).
A Mac failure on that head blocks. A Mac gate that is still running does not.

1. Push your branch and open a PR (not a draft) against main, as usual.
2. The poller gates it automatically: `ci/local/triggers.py` starts
   `ci/local/pr-gate.sh` on the oldest open PR head that has no result and
   has not moved for 10 minutes, one gate at a time (about 70 minutes each).
   The PR gets a `local-gate` commit status (pending, then success or failure)
   and a comment with every step's result. To gate by hand instead:
   `bash ci/local/pr-gate.sh --pr <n> <head-sha>`. It queues behind earlier
   gates in arrival order (draft-only gates go first), and exits 3 if a gate for the same PR and sha is
   already waiting or running (see "Gate lock and queue").
3. Merge with `bash ci/local/merge-pr.sh <n>`. It refuses unless the PR is
   open, not a draft, mergeable, and either gate passed at its current head
   with no Mac failure there; when GitHub skipped the build and tests as
   docs-only, every file must be docs. Then it squash-merges with `--admin`, pinned to that commit, one merge at a time.
   Do not call `gh pr merge` directly.
4. Post the gate result on the Linear ticket.

What the gate runs, read from the workflow files by `ci/local/gate_steps.py` in
a clean worktree of the commit: the required checks `preview` (validate-base,
data-gate, test-core, rendered gate) and `v2-render` (render tests), plus
`waivers-mutation-offline`, and `main-writer-checks`, `jeg1140-settings-render`
and `jeg1265-values-fieldnotes` when the PR touches their `paths:`. Results land
in `~/ddf-runner/gates/results/<sha>`. `make validate` alone is not enough.

The test-core step runs `python3 tests/run_suite.py test-core`, not `make
test-core`: it runs every test-core line and the registry runner keeps going
too, so the log lists every failure (`run_suite: failed: ...` at the end).
`make test-core` stops at the first failure, which hid about 40 failing tests
behind one known red (JEG-1791, 2026-12-02).

Like main's ruleset (strict status checks off), a pass stays valid when main
moves on. Re-gating happens only when your head changes, for example after you
merge origin/main to resolve a conflict. The statuses we post cannot satisfy
the required checks (they are pinned to the GitHub Actions app), so merges keep
using `--admin`. Touch `~/ddf-runner/auto-gate.off` to pause automatic gates.

**Inherited failures (JEG-1913):** When a blocking step fails, `pr-gate.sh`
checks whether every failure also appears in `docs/baseline-reds/registry.json`
(with a `local` context entry) **and** also fails on the current `origin/main`
head. If both conditions hold the step is marked INHERITED, not FAIL, and the
gate still passes. The result file starts `passed; N inherited from main …` and
`merge-pr.sh` accepts it. A failure that passes on main, or that lacks a
registry ticket, still blocks. The registry and `pipelines/baseline_reds.py`
are read from a checkout of `origin/main`, never from the PR, so a PR cannot
excuse its own failure by adding a registry entry. The main checkout is built
the way the PR was: the PR's pinned data snapshot (`tests/use_data_snapshot.py
--apply`, JEG-1923), then `make sync`, then the failing tests. So "fails on
main" means main's code fails on the same data. Per-test main results are cached
in `~/ddf-runner/gates/results/main-<main sha>-<snapshot tree>-tests.json`.
The rule takes effect for PR gates once this change is merged and installed in
`~/ddf-runner/ci/local/`.

**Chromium launch abort is INFRA (JEG-2005; Jeremy, 2026-12-22, option A):**
On 2026-12-17 gates started together failed 24 PR heads because headless
Chromium aborted at launch (`FATAL:mach_port_rendezvous.cc` /
`bootstrap_check_in`). When a **blocking** step fails and its own log contains
`mach_port_rendezvous` or `bootstrap_check_in`, `pr-gate.sh` prints `INFRA`,
waits `DDF_GATE_INFRA_RETRY_DELAY_S` seconds (default 30) and runs that step
once more. If the retry passes, the gate goes on as normal. If it fails without
the abort, that is an ordinary `FAIL`. If it aborts again, the step is INFRA:
when no step really failed, the gate writes a result file starting `infra <sha>`,
posts the `local-gate` status as `error`, comments `INFRA` on the PR and exits 4.
A real failure in any step still wins, and the result is `failed`. Result file
words are now `passed`, `failed` and `infra`; `merge-pr.sh` merges only on
`passed` and refuses `infra` with a re-gate command. The poller
(`triggers.py`) gates an `infra` head automatically **once more** (state key
`gate_infra_retried`); after that it needs a manual re-gate or a new push.
Non-blocking steps are never retried. Tests:
`tests/test_local_gate_infra_retry.py` (real `pr-gate.sh` and `merge-pr.sh`
with a temp HOME, fake `gh` and a fake gate venv python; no browser). Takes
effect once `pr-gate.sh`, `merge-pr.sh` and `triggers.py` are installed in
`~/ddf-runner/ci/local/` (copy then rename).

## Draft fast gate (JEG-1955)

A PR that touches **only** draft-lane paths runs a 5-minute draft gate instead
of the full 80-minute gate. The gate posts the same `local-gate` commit status
and a PR comment, but with a `draft-lane` result.

**Draft-lane paths** (the PR must change at least one):

| Pattern | Examples |
|---|---|
| `app/draft/**` | `app/draft/index.html`, `app/draft/draft-core.js` |
| `docs/draft-tool/**` | `docs/draft-tool/process.md` |
| `tests/test_draft_*` | `tests/test_draft_core.py` |
| `tests/draft_*` | `tests/draft_app_fixture.py` |
| `tools/draft_*` | `tools/draft_values.mjs` |

**Support paths**, accepted only next to a draft-lane path (Jeremy, 2026-12-23):
`docs/claude-log/**` and `tests/registry/draft_*`. A PR with only support paths
takes the full gate.

Any path outside these patterns falls back to the full gate automatically.

**What the draft gate runs** (in order):

1. Registry check: every `tests/registry/*.txt` entry parses and none repeats a
   Makefile command. A bad entry would stop every shard on main.
2. All draft test suites from `tests/registry/draft_*.txt` (except the render test).
3. `python3 pipelines/build_draft_page.py` — builds `dist/draft/` in the gate worktree.
4. Page render test (`tests/registry/draft_publish.txt`).

The draft gate result file starts `passed draft-lane …`. `merge-pr.sh` accepts
it only after re-checking that the PR's current file list is still draft-only.
If a force-push added non-draft paths since the gate ran, `merge-pr.sh` refuses
and prints the command to run a full gate.

The path rule is pinned in `tests/registry/draft_fast_gate_paths.txt`.

## Avoiding merge conflicts

Measured on main, 30 days to 2026-11-30: the Makefile took 77 human commits,
almost all from PRs appending their new test to the end of `test-core` and of
`test-core-shard-1`. Any two such PRs conflicted. The runner's data commits
almost never collide with PRs (one shared file in 14 days). The rules:

- **New tests go in `tests/registry/`** (one file per test, with its shard),
  never appended to the Makefile lists (JEG-1755; see AGENTS.md).
- **Check overlap before you start and before you merge:**
  `bash ci/local/pr-overlap.sh` lists open PRs that touch your files. If one
  does, sequence the tickets in Linear (blocked-by) instead of racing.
- **Merge, don't rebase.** Bring origin/main into your branch with
  `git merge origin/main` (no force push needed), at least daily and whenever
  `merge-pr.sh` says the PR is not mergeable.
- **Keep PRs small and merge them soon after the gate passes.** A branch that
  sits for days collects conflicts and needs another gate.
- **Leave runner-owned files out of PRs** unless changing them is the point:
  `dist/modules/`, `output/*.json`, `data/ddf-two-tier/`, `data/history/`,
  `data/fixtures/current/`, `data/inputs/`. Runner jobs rewrite them many times
  a day; check `git diff --stat origin/main...` before pushing.
- **Merge only through `merge-pr.sh`.** It takes merges one at a time, so two
  agents cannot both merge against the same main.

## GitHub triggers on this Mac

`ci/local/triggers.py` runs at the end of every poll (each minute) and fires the
triggers GitHub used to (JEG-1754; Jeremy, 2026-11-30: "get more feature parity
to GitHub"). Log: `~/Library/Logs/ddf-runner/triggers.log`; state:
`~/Library/Application Support/ddf-runner/triggers.json`.

| GitHub trigger | Local behavior |
|---|---|
| `push` (any branch) | When a branch tip moves, every workflow whose `on.push` branch and path filters match runs at that commit (`DDF_EVENT=push`, act gets the branch as `github.ref`). Workflow files are read from the pushed commit. A github-actions[bot] commit on a branch other than main starts nothing, as GitHub ignores GITHUB_TOKEN pushes. |
| `push` to main | `pages.yml` deploys the site and `v2-render-test.yml` runs on data paths. Coalesced like a concurrency group (one running, one pending, at the newest commit). While only runner commits arrive they wait at least 30 and 120 minutes between runs; a merged PR starts them at once. |
| `pull_request` | The automatic PR gate (see "Code merges while CI is down"). |
| `schedule` | Crons of workflows that no active pg_cron job dispatches: `source-lateness` (hourly), `full-suite` and `edge-drift-check` (daily). These keep their own scheduler on purpose, as watchdogs of pg_cron; locally they share the poller, so a dead poller stops both. Skipped in a minute when the pg_cron list cannot be read, so nothing runs twice. |
| `workflow_dispatch` | pg_cron rows (poll-dispatches.sh) and `gh workflow run` inside jobs (gh shim). |
| `workflow_run` | See "Follow-on workflow chains". |

Offline checks for the cron and filter matching:
`~/ddf-runner/gates/venv/bin/python ci/local/test_local_runner.py`.

`pages.yml` deploys do not take the global run lock: they use no shared `/tmp`
paths or act workspace, so the site can deploy while a job runs.

## Run lock and queue

Workflows hard-code shared `/tmp` paths, so act runs hold
`~/ddf-runner/locks/run.lock.d` (with a `pid` file) one at a time. The logic
lives in `ci/local/run-lock.sh`, sourced by `run-workflow.sh`.

- **Arrival order (JEG-1771).** Waiters used to loop on `mkdir run.lock.d`, so
  whichever polled first won: on 2026-11-30 ESPN's 12:40 UTC weekly-store run
  started at 14:23, behind a warehouse run queued 50 minutes later. Each waiter
  now writes a ticket `run-queue.d/<arrival-ns>.<pid>` holding its process
  start time, and only the oldest live ticket may take the lock. See the queue
  with `ls ~/ddf-runner/locks/run-queue.d`.
- **Dead waiters are skipped.** A ticket whose pid is gone, or whose pid now
  belongs to a different process (start time differs, as after a reboot), is
  deleted by the head waiter. A run's EXIT trap removes its own ticket. The
  head waiter also removes stale `.new.<pid>` temp files left by SIGKILLed
  waiters (JEG-2036); live pids' temp files are never touched.
- **Stale lock.** The head waiter clears `run.lock.d` when its `pid` is dead, or
  when it has had no `pid` for 2 minutes. The head can change while it does this
  (JEG-2142), so the check and the removal are one step under a kernel lock on
  `run.lock.d.recover`, which rechecks the owner (`gate.lock.d.recover` for gates).
- **Release checks the owner.** A run removes `run.lock.d` only while its
  `pid` file holds the run's own pid. On 2026-12-01 a second release on the
  rebuild-chain follow-on path deleted a lock another run had just taken,
  and four act runs then ran at once (the warehouse run lost its CBS import).
- Polls every 5 s (`DDF_RUN_LOCK_POLL_S`). `pages.yml` never joins the queue.
- Tests: `tests/test_local_runner_run_queue.py` (real processes, temp lock
  dir), `tests/test_local_runner_lock.py`, `tests/test_local_runner_triggers_running.py`.
- Runs already waiting under the old script keep the old first-to-poll loop
  until they finish, so for a short while after an install one of them can
  still start out of order.

## Gate lock and queue (JEG-2017)

PR gates run one at a time under `~/ddf-runner/gates/gate.lock.d` (with a `pid`
file), separate from the run lock above.

- **Arrival order.** Waiters used to poll `mkdir gate.lock.d` every 15 s, so
  whichever polled first won: on 2026-12-20/21 gates queued for 7 hours were
  passed again and again by gates queued minutes earlier. `pr-gate.sh` now
  sources `run-lock.sh` and points it at its own queue, `gates/gate-queue.d`,
  so the run-lock rules above (oldest live ticket wins, dead tickets skipped,
  only the head clears a stale holder, release checks the owner) apply to
  gates too. See the queue with `ls ~/ddf-runner/gates/gate-queue.d`. Polls
  every 15 s (`DDF_GATE_LOCK_POLL_S`).
- **Draft-only gates go first (JEG-2142).** Jeremy, 2026-12-24: "A". A gate on a
  PR that qualifies for the draft lane (about 2 minutes) queues ahead of every
  waiting full gate (over an hour). It never interrupts the gate that is
  running, and arrival order holds within each group. Its ticket key is the
  arrival time minus 10^18, so `ls` shows it first, starting with `00`. If the
  check fails, the gate queues in arrival order. Install this only while no gate
  is waiting: a waiter from the older script clears a dead holder without the
  recheck above, and could delete a draft gate's new lock. The cost: each draft gate
  delays the waiting full gates by about 2 minutes.
- **One gate per PR and sha.** A gate claims `gates/gate-claims.d/pr<N>-<sha>`
  (owner pid and start time) before it queues. A second submission for the
  same PR and sha, while the first is waiting or running, prints the owner's
  pid and exits 3 without queueing. A claim whose owner is gone is taken over.
  The same sha under another PR number, or with no `--pr`, is a separate gate.
- **Installing a new `pr-gate.sh`.** Copy then rename (as `install.sh` does),
  never edit in place: a waiting gate is a bash process reading the old file.
  Waiters from an older `pr-gate.sh` still loop on `mkdir gate.lock.d`. They
  share the lock, so the same `mkdir` excludes them, but they hold no ticket
  and can still jump the queue until each has run. One narrow race remains
  while they exist: if a holder dies and an old waiter and the new head clear
  its stale lock at the same moment, one can delete the lock the other just
  took, and two gates run at once. Avoid it by re-queueing the old waiters
  (kill and resubmit oldest first) or letting them drain before relying on
  the new order.
- Tests: `tests/test_local_runner_gate_queue.py` (real `pr-gate.sh`, temp HOME
  and repo, fake `gh` and python).

## GitHub token for runner jobs

act jobs get a fine-grained token limited to `fantasy-tools` (Contents, Issues
and Actions read/write), stored in Keychain as `ddf-runner/RUNNER_GITHUB_TOKEN`
(Jeremy, 2026-11-29 "Tighten both"). It expires after 90 days. `secrets.sh`
fails closed: without it, jobs get no token. `DDF_ALLOW_GH_TOKEN=1` falls back
to the broad gh CLI token for a one-off run.

## Disk space

Jeremy, 2026-11-29: keep computer space clear while these processes run.
`ci/local/cleanup.sh` runs at the end of every workflow run, while that run
still holds the run lock:

- deletes act's per-run workspaces in `~/.cache/act` (300-600 MB each; act never
  removes them) and keeps the small action caches;
- removes abandoned run worktrees (over 2 h old) and PR-gate worktrees (over 6 h);
- deletes artifacts after 14 days and logs after 14 days. Under 5 GB free it
  switches to 2 days and 3 days;
- trims `poller.log` and `cleanup.log` over 5 MB, and clears runner scratch older than a day.

Before each run, if under 2 GB is free, it cleans aggressively; if still under
2 GB, the run is refused (logged as an error). Results go to
`~/Library/Logs/ddf-runner/cleanup.log`. First run: 6.4 GB -> 8.7 GB free.

## Known local-only traps

- Never edit or `cp` over an installed script while runs are waiting: bash reads
  a running script as it goes, so a waiting run resumes at a stale offset and
  dies. On 2026-11-30 this left an empty `run.lock.d` (no `pid`) that stalled
  13 runs for 90 minutes. `install.sh` now replaces each file with a rename, and
  the run, gate and merge locks clear a lock directory that has had no `pid`
  for 2 minutes. Reinstall only with `bash ci/local/install.sh`.

- `~/workspace/skills/supabase-football-signal/bin` is hard-coded first on the
  import path by several pipelines. A stale Python 3.9 `sbclient.pyc` there broke
  every Supabase read; it was renamed to `sbclient.pyc.stale-3.9` on
  2026-11-29 with Jeremy's yes. Do not put a compiled `sbclient` back there.
- Chained runs (`gh workflow run` inside a job) start from `$HOME` with a clean
  environment, so they do not inherit the parent's artifact server or
  `GITHUB_*` files.

## Who runs the data jobs

GitHub does (JEG-2083; Jeremy, 2026-12-24, option A). Before that, every scheduled
job ran on both machines. The switch is a file on this Mac, read on every poll:

```sh
touch ~/ddf-runner/data-jobs.off   # GitHub runs them (normal)
rm ~/ddf-runner/data-jobs.off      # this Mac runs them as well (Actions is down)
```

While the file is present:

| Trigger | This Mac |
|---|---|
| pg_cron dispatch | Runs `pages.yml` and the Fantasy Sharks probe. Logs `Left to GitHub: ...` for the rest and marks the row seen, so removing the file replays nothing. |
| `push` | Starts `pages.yml` and `fantasysharks-supabase-sync.yml` only. |
| `schedule` | Starts `source-lateness.yml` only. |
| `gh workflow run` inside a job | Starts on GitHub, except the workflows this Mac keeps. |
| PR gates, `merge-pr.sh`, `run-workflow.sh` by hand | Unchanged. |

**Fantasy Sharks stays here.** The source answers GitHub's servers with 403, and
its sync workflow has been disabled on GitHub since 2026-10-30. `source-probe.yml`
skips it on GitHub (`--skip fantasysharks`), and this Mac probes only it. If this
Mac is off, Fantasy Sharks stops updating.

Nothing checks the stored Fantasy Sharks numbers against the publisher while the
file is present: `fidelity-pulse.yml` does that, and on GitHub it gets the same 403.

**The hourly lateness check stays here too.** GitHub started `source-lateness.yml`
only 28 times from 2026-12-18 to 12-24, a median of 5.7 hours apart, so late-source
alerts would come hours late. GitHub's own runs carry on as a backup.

Runs already queued when the file appears still finish here. The list of kept
workflows is in `ci/local/data-jobs.sh` and `MAC_KEEPS` in `triggers.py`; a test
keeps them equal. Tests: `tests/test_local_runner_data_jobs_switch.py`.

## Who publishes the site

GitHub Pages is retired (JEG-1748, Jeremy 2026-12-23). The only published copy is
https://ddf.galleryparkholdings.com, on the Cloudflare Pages project `ddf`.

The repo variable `DDF_DEPLOY_OWNER` says which machine publishes:

- unset or `mac`: this Mac publishes (`deploy-cloudflare.sh`). `pages.yml` on
  GitHub still builds and checks every commit, but publishes nothing.
- `github`: `pages.yml` publishes. Stop the Mac's own deploys in the same change;
  this variable does not stop them. GitHub needs the repo secrets
  `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` first.

## Reverting when the flag lifts

1. `ci/local/uninstall.sh` – unloads and removes the launchd plist. This also
   stops the local push, schedule and PR-gate triggers. Merges go back to
   normal required checks; stop using `merge-pr.sh`.
2. Remove the admin bypass from main's ruleset, keeping only the App:
   `gh api -X PUT repos/datadrivenfootball/fantasy-tools/rulesets/26296400 --input -`
   with body `{"bypass_actors":[{"actor_id":5555063,"actor_type":"Integration","bypass_mode":"always"}]}`.
3. Re-enable GitHub Actions in the org/repo settings (Jeremy).
4. The Supabase pg_cron jobs continue dispatching to GitHub Actions automatically.

The runner clone (`~/ddf-runner/repo`) and logs can be deleted manually after
confirming that GitHub Actions are healthy.

## Follow-on workflow chains

The local runner replicates GitHub `workflow_run` chaining:

| Trigger | Follow-on |
|---|---|
| `rebuild-chain.yml` succeeds | `fidelity-pulse.yml` launched in background |
| `pages.yml` succeeds or fails | `record_monitor_check.py` called directly with conclusion |
| `chain-run-feedback.yml` | **Skipped.** Requires real GitHub Actions run IDs (`github.event.workflow_run.id`) which are unavailable without a live GHA run. It only records latency metrics and does not affect correctness. |

## Retired standalone launchd jobs

### com.ddf.fantasysharks-daily (retired 2026-11-30, JEG-1769)

**What it did.** Ran `.worktrees/JEG-621-mac-schedule/ops/mac/run_fantasysharks_daily.sh`
at 6:15 AM CT daily: scraped Fantasy Sharks then called
`pipelines/save_fantasysharks_references.py` to write rows to Supabase.

**Why it was retired.** The local runner's `fantasysharks-supabase-sync.yml`
(dispatched by `source-probe.yml` on new content or max age 20 h) covers the
same pull, save, and identity-miss recording with full Supabase credentials.
Running both double-wrote rows and double-scraped the source. The script
also ran from an old feature worktree and had no SUPABASE_URL in scope, so
every run logged:

```
identity queue fantasysharks: WARNING could not record misses (SupabaseError: SUPABASE_URL not set)
```

**Retirement.** Plist moved to `~/Library/LaunchAgents/disabled/`; job booted
out with `launchctl bootout gui/$(id -u)/com.ddf.fantasysharks-daily`.

**JEG-621-mac-schedule worktree.** No longer referenced by any active job or
plist. Remove with:
```sh
git -C ~/code/fantasy-tools worktree remove .worktrees/JEG-621-mac-schedule
```
once confirmed nothing else depends on it.

## The PR gate's data snapshot (JEG-1914, JEG-1923)

The runner commits live data to main many times a day. So that a source hold or
a week rollover does not fail every PR (JEG-1882), the PR checks build and test
the PR's code on a pinned copy of the data:

- `tests/data-snapshot/fixtures/current/` stands in for `data/fixtures/current/`
- `tests/data-snapshot/history/` stands in for `data/history/`
- `tests/data-snapshot/inputs/` stands in for `data/inputs/` (the ESPN anchor CSV and
  other bake inputs move with the fixtures, so they must stay on one vintage)
- `tests/data-snapshot/ddf-two-tier/` holds each projection source's newest legs, which the
  fixtures' ESPN, CBS Sports and Razzball sections are built from (JEG-1882). They replace
  the same legs in `data/ddf-two-tier/`, newer live legs are removed, and older ones stay
- `tests/data-snapshot/SNAPSHOT.json` names the main commit it came from

The step `python3 tests/use_data_snapshot.py --apply` runs first in
`preview.yml` (preview-build, before `make sync`, and each preview shard),
`v2-render-test.yml` and `jeg1140-settings-render.yml`, so the local gate and
GitHub run the same way. It copies the snapshot over the live data in the gate's
throwaway checkout. Files the PR itself changes in those folders keep the
PR's version, so a data PR is still tested on its own data. It writes
`data/.pr-gate-snapshot`; `deploy-cloudflare.sh` refuses to deploy a checkout
that has that file. In `pages.yml` only the `validate-shard` code tests apply it
(JEG-1882); they publish nothing. Its build job, the rebuild chain and the data
jobs never do, so production builds and checks live data as before
(`tests/test_preview_workflow_matches_pages.py` fails if any other `pages.yml` job
applies it). `full-suite.yml` runs test-core on live data each night, as a signal
that blocks nothing.

To run the same thing by hand in a scratch checkout:
`python3 tests/use_data_snapshot.py --apply --force` (it overwrites live data).

Refresh the snapshot on purpose, in its own PR, when the gate should move to
newer data (for example after a data-shape change that code now depends on):

1. `make update-snapshot` (or `make update-snapshot FROM=<commit>`)
2. Run the local gate on the branch; it must pass on the new data.
3. Commit `tests/data-snapshot/` alone and open a PR.
