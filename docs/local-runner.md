# Local GitHub Actions Runner (DDF)

**Why it exists.** The datadrivenfootball GitHub org has an active flag that
disables GitHub Actions and GitHub Pages. While the flag is in place, Supabase
pg_cron jobs that dispatch workflows via `dispatch_gha_workflow()` would stall.
This local runner replaces that path: a launchd agent polls the cron dispatch
table and runs each workflow on this Mac using
[act](https://github.com/nektos/act) in host mode (no Docker).
Cloudflare Pages replaces GitHub Pages for the static site deploy.

**Status.** Active while the GitHub org flag is in place.
Revert with `ci/local/uninstall.sh` once Actions are restored.

**Owner.** JEG-1749. Last updated 2026-11-29.

---

## Running a workflow by hand

```sh
# Source: clone at ~/ddf-runner/repo (created on first run)
# Logs:   ~/Library/Logs/ddf-runner/<timestamp>-<workflow>.log

# Trigger any workflow_dispatch workflow
ci/local/run-workflow.sh loader-dry-run.yml

# With inputs JSON
ci/local/run-workflow.sh rebuild-chain.yml '{"source":"manual","bake_players":"false"}'

# Deploy the site (calls deploy-cloudflare.sh instead of act)
ci/local/run-workflow.sh pages.yml
```

`run-workflow.sh` sources secrets automatically from Keychain before each run.
Runs are serialized (one act run at a time). A dispatch identical to one
already queued or running (same workflow, same inputs) is skipped; the same
workflow with different inputs waits its turn. Unlike a GitHub concurrency
group, the runner keeps every waiting run rather than only the newest (JEG-1700: the source probe starts one `trade-chart-ingest` per source in the
same second, and a lock on the file name alone dropped all but the first).

## Where the logs are

| Path | What |
|---|---|
| `~/Library/Logs/ddf-runner/poller.log` | launchd poller output |
| `~/Library/Logs/ddf-runner/<ts>-<workflow>.log` | per-run act output |
| `~/ddf-runner/repo/` | runner clone (kept up-to-date before each run) |
| `~/ddf-runner/artifacts/` | act artifact uploads |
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

## Code merges while CI is down

Jeremy, 2026-11-29: "Local gate is enough." Until GitHub Actions is back, an
agent may merge its own PR with `gh pr merge --admin` when:

1. The branch has origin/main merged or rebased in recently. Runner data
   commits keep landing on main, so an exactly current base is not required
   (main's ruleset does not require it either), but code changes on main are.
2. `bash ci/local/pr-gate.sh` passes at the PR's head commit and prints
   `PR GATE PASSED <sha>`. The gate runs the same steps as the required checks
   `preview` (validate-base, data-gate, test-core, rendered gate) and
   `v2-render` (render tests), read from the workflow files by
   `ci/local/gate_steps.py`, in a clean worktree of that commit. A run takes
   about an hour; results land in `~/ddf-runner/gates/results/<sha>`.
3. The gate summary and log path are posted on the PR and the Linear ticket.

Merge one PR at a time. If another code PR lands first, update the branch and gate again.
`make validate` alone is not enough: it skips the data gate and render tests.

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

- `~/workspace/skills/supabase-football-signal/bin` is hard-coded first on the
  import path by several pipelines. A stale Python 3.9 `sbclient.pyc` there broke
  every Supabase read; it was renamed to `sbclient.pyc.stale-3.9` on
  2026-11-29 with Jeremy's yes. Do not put a compiled `sbclient` back there.
- Chained runs (`gh workflow run` inside a job) start from `$HOME` with a clean
  environment, so they do not inherit the parent's artifact server or
  `GITHUB_*` files.

## Reverting when the flag lifts

1. `ci/local/uninstall.sh` – unloads and removes the launchd plist.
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
