#!/usr/bin/env python3
"""GitHub triggers the local runner has to fire itself (JEG-1754).

GitHub Actions is down for the flagged org (JEG-1749). poll-dispatches.sh runs
pg_cron dispatches; this script, called by the poller every minute, covers the
other triggers. Jeremy, 2026-11-30: "get more feature parity to GitHub".

- push: when a branch moves, start every workflow whose `on.push` branch and path
  filters match, using the workflow files at the pushed commit. Pushes by
  github-actions[bot] to branches other than main start nothing, as on GitHub,
  where a GITHUB_TOKEN push triggers no workflow. Main pushes always count (the
  main writer pushed with an App token, which does trigger workflows).
- coalescing: like a concurrency group, at most one run per workflow is running
  and one is pending; a pending run starts at the branch's newest commit. On main,
  pages.yml and v2-render-test.yml wait MIN_INTERVAL_MIN between runs while only
  runner (bot) commits arrived; a human commit (a merged PR) starts them at once.
- schedule: fire `on.schedule` crons of workflows that no active pg_cron job
  dispatches (the watchdogs that keep GitHub's scheduler on purpose).
- PR gate: start ci/local/pr-gate.sh on the oldest open, non-draft PR head that
  has no gate result and has been still for GATE_SETTLE_MIN. One gate at a time.
  Heads already open when automatic gating began are not gated (GitHub runs
  pull_request checks on open and push, not on old heads).
  Touch ~/ddf-runner/auto-gate.off to pause automatic gates.
- data jobs: with ~/ddf-runner/data-jobs.off present GitHub runs the data jobs
  (JEG-2083), so pushes start only MAC_KEEPS here and schedules MAC_KEEPS_SCHEDULED.

Usage: triggers.py tick [--pgcron a.yml,b.yml]
State: ~/Library/Application Support/ddf-runner/triggers.json
Log:   ~/Library/Logs/ddf-runner/triggers.log
"""
import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ghglob import branch_selected, paths_selected, workflow_triggers  # noqa: E402

HOME = Path.home()
RUNNER = HOME / "ddf-runner"
REPO = RUNNER / "repo"
LOCKS = RUNNER / "locks"
GATES = RUNNER / "gates"
SCRIPTS = Path(__file__).resolve().parent
STATE_FILE = HOME / "Library/Application Support/ddf-runner/triggers.json"
LOG_DIR = HOME / "Library/Logs/ddf-runner"
SLUG = "datadrivenfootball/fantasy-tools"

MIN_INTERVAL_MIN = {"pages.yml": 30, "v2-render-test.yml": 120}
GATE_SETTLE_MIN = 10
GATE_MIN_FREE_MB = 4096
SCHEDULE_CATCHUP_MIN = 15
# Same list as mac_keeps in data-jobs.sh: what this Mac runs while data jobs are off.
MAC_KEEPS = ("pages.yml", "fantasysharks-supabase-sync.yml")
# GitHub starts this hourly watchdog only every 5 to 6 hours (28 runs, Dec 18-24).
MAC_KEEPS_SCHEDULED = ("source-lateness.yml",)
BOT_EMAILS = ("41898282+github-actions[bot]@users.noreply.github.com", "github-actions[bot]@users.noreply.github.com")
CLEAN_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"


def log(msg):
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(LOG_DIR / "triggers.log", "a") as fh:
        fh.write(f"[{stamp}] {msg}\n")


def git(*args, check=True):
    out = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True)
    if check and out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {out.stderr.strip()[:300]}")
    return out.stdout


def pid_alive(path):
    try:
        pid = int(Path(path).read_text().strip())
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        return False


class DirLock:
    """mkdir lock shared with the shell scripts (clone.lock.d, triggers.lock.d)."""

    def __init__(self, path, wait_s):
        self.path, self.wait_s = Path(path), wait_s

    def __enter__(self):
        deadline = time.time() + self.wait_s
        while True:
            try:
                self.path.mkdir()
                (self.path / "pid").write_text(str(os.getpid()))
                return self
            except FileExistsError:
                if (self.path / "pid").exists() and not pid_alive(self.path / "pid"):
                    shutil.rmtree(self.path, ignore_errors=True)
                    continue
                if time.time() > deadline:
                    raise TimeoutError(str(self.path))
                time.sleep(1)

    def __exit__(self, *exc):
        shutil.rmtree(self.path, ignore_errors=True)


def data_jobs_off():
    return (RUNNER / "data-jobs.off").exists()


def running(workflow):
    """Any live run of this workflow. run-workflow.sh locks per workflow and
    inputs (<file>.<inputs-hash>.lock, JEG-1700); <file>.lock is the old name."""
    return any(pid_alive(path) for path in [LOCKS / f"{workflow}.lock", *LOCKS.glob(f"{workflow}.*.lock")])


def clean_env(extra):
    env = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "TMPDIR", "LANG") if k in os.environ}
    env["PATH"] = CLEAN_PATH
    env.update(extra)
    return env


def launch(argv, log_name, extra_env, cwd=HOME):
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = open(LOG_DIR / f"{stamp}-{log_name}", "a")
    proc = subprocess.Popen(argv, cwd=str(cwd), env=clean_env(extra_env), stdout=out, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, start_new_session=True)
    return proc.pid


def start_workflow(workflow, extra_env, why):
    pid = launch([str(SCRIPTS / "run-workflow.sh"), workflow, "{}"], f"trigger-{workflow}.log", extra_env)
    log(f"started {workflow} ({why}) pid={pid} env={extra_env}")


# ---- workflow files ---------------------------------------------------------

_docs_cache = {}


def workflows_at(commit):
    """{file name: parsed workflow} as of a commit."""
    if commit not in _docs_cache:
        docs = {}
        for path in git("ls-tree", "--name-only", f"{commit}:.github/workflows").split():
            if path.endswith((".yml", ".yaml")):
                try:
                    docs[path] = yaml.safe_load(git("show", f"{commit}:.github/workflows/{path}"))
                except (yaml.YAMLError, RuntimeError) as err:
                    log(f"skip unreadable workflow {path}@{commit[:9]}: {err}")
        _docs_cache[commit] = docs
    return _docs_cache[commit]


def trigger_of(doc, event):
    triggers = workflow_triggers(doc or {})
    if event not in triggers:
        return None, False
    value = triggers[event]
    return (value if isinstance(value, (dict, list)) else None), True


# ---- push -------------------------------------------------------------------

def remote_heads():
    heads = {}
    for line in git("ls-remote", "--heads", "origin").splitlines():
        sha, ref = line.split("\t")
        heads[ref.removeprefix("refs/heads/")] = sha
    return heads


def is_ancestor(older, newer):
    return subprocess.run(["git", "-C", str(REPO), "merge-base", "--is-ancestor", older, newer],
                          capture_output=True).returncode == 0


def is_bot(commit):
    return git("log", "-1", "--format=%ae", commit).strip() in BOT_EMAILS


def has_human_commit(base, head):
    emails = git("log", "--format=%ae", f"{base}..{head}").split()
    return any(email not in BOT_EMAILS for email in emails)


def push_tick(state):
    heads = remote_heads()
    previous = state.get("heads")
    state["heads"] = heads
    if previous is None:
        log(f"push: first run, recorded {len(heads)} branch tips")
        return
    moved = {b: s for b, s in heads.items() if previous.get(b) != s}
    pending = state.setdefault("pending", {})
    if moved:
        with DirLock(LOCKS / "clone.lock.d", 300):
            git("fetch", "-q", "--prune", "origin")
    for branch, sha in moved.items():
        old = previous.get(branch)
        candidates = []
        for name, doc in workflows_at(sha).items():
            trigger, present = trigger_of(doc, "push")
            if present and branch_selected(trigger if isinstance(trigger, dict) else None, branch):
                candidates.append((name, trigger if isinstance(trigger, dict) else None))
        if not candidates:
            continue
        if branch != "main" and is_bot(sha):
            log(f"push: {branch}@{sha[:9]} is a github-actions[bot] commit; GitHub would start nothing")
            continue
        if old and is_ancestor(old, sha):
            base = old
        else:
            base = git("merge-base", "origin/main", sha, check=False).strip() or sha
        changed = git("diff", "--name-only", base, sha).split() if base != sha else []
        human = branch == "main" and has_human_commit(base, sha)
        for name, trigger in candidates:
            if not paths_selected(trigger, changed):
                continue
            if data_jobs_off() and name not in MAC_KEEPS:
                continue  # GitHub runs it
            key = f"{name}@{branch}"
            entry = pending.setdefault(key, {"workflow": name, "branch": branch, "before": old or ""})
            entry["urgent"] = entry.get("urgent", False) or human
            log(f"push: {branch} {(old or 'new')[:9]}..{sha[:9]} queues {name}" + (" (human commit)" if human else ""))
    run_pending(state, heads)


def run_pending(state, heads):
    pending = state.get("pending", {})
    last = state.setdefault("last_start", {})
    now = time.time()
    for key, entry in list(pending.items()):
        workflow, branch = entry["workflow"], entry["branch"]
        if data_jobs_off() and workflow not in MAC_KEEPS:
            log(f"push: {workflow} on {branch} was queued before data jobs went off; left to GitHub")
            del pending[key]
            continue
        sha = heads.get(branch)
        if not sha:
            log(f"push: {branch} was deleted; dropping pending {workflow}")
            del pending[key]
            continue
        if running(workflow):
            continue  # one running, one pending (a concurrency group)
        wait = MIN_INTERVAL_MIN.get(workflow, 0) * 60 if branch == "main" and not entry.get("urgent") else 0
        if now - last.get(key, 0) < wait:
            continue
        start_workflow(workflow, {"DDF_EVENT": "push", "DDF_REF": branch, "DDF_SHA": sha,
                                  "DDF_BEFORE": entry.get("before", "")}, f"push to {branch}")
        last[key] = now
        del pending[key]


# ---- schedule ---------------------------------------------------------------

def _field_matches(field, value, low, high):
    for part in field.split(","):
        step = 1
        if "/" in part:
            part, step_text = part.split("/")
            step = int(step_text)
        if part == "*":
            start, end = low, high
        elif "-" in part:
            start, end = (int(x) for x in part.split("-"))
        else:
            start = int(part)
            end = high if step > 1 else start
        if start <= value <= end and (value - start) % step == 0:
            return True
    return False


def cron_matches(expr, when):
    minute, hour, dom, month, dow = expr.split()
    weekday = (when.weekday() + 1) % 7  # cron: Sunday is 0
    dow_ok = _field_matches(dow.replace("7", "0"), weekday, 0, 6)
    dom_ok = _field_matches(dom, when.day, 1, 31)
    if dom != "*" and dow != "*":
        day_ok = dom_ok or dow_ok
    else:
        day_ok = dom_ok and dow_ok
    return (_field_matches(minute, when.minute, 0, 59) and _field_matches(hour, when.hour, 0, 23)
            and _field_matches(month, when.month, 1, 12) and day_ok)


def schedule_tick(state, pgcron):
    now = dt.datetime.now(dt.timezone.utc).replace(second=0, microsecond=0)
    last_text = state.get("schedule_last")
    state["schedule_last"] = now.isoformat()
    if pgcron is None:
        log("schedule: pg_cron list unavailable; skipping schedules this minute")
        return
    if last_text is None:
        return
    last = dt.datetime.fromisoformat(last_text)
    start = max(last + dt.timedelta(minutes=1), now - dt.timedelta(minutes=SCHEDULE_CATCHUP_MIN))
    minutes = []
    while start <= now:
        minutes.append(start)
        start += dt.timedelta(minutes=1)
    if not minutes:
        return
    for name, doc in workflows_at("origin/main").items():
        crons, present = trigger_of(doc, "schedule")
        if not present or name in pgcron or not isinstance(crons, list):
            continue
        if data_jobs_off() and name not in MAC_KEEPS_SCHEDULED:
            continue  # GitHub's own scheduler runs it
        for item in crons:
            expr = str(item.get("cron", "")) if isinstance(item, dict) else ""
            if expr and any(cron_matches(expr, m) for m in minutes):
                if running(name):
                    log(f"schedule: {name} ({expr}) is still running; skipped this slot")
                else:
                    start_workflow(name, {"DDF_EVENT": "schedule", "DDF_CRON": expr}, f"schedule {expr}")
                break


# ---- automatic PR gate ------------------------------------------------------

def free_mb():
    usage = shutil.disk_usage(HOME)
    return usage.free // (1024 * 1024)


def gate_result(sha):
    """First line of the head's gate result file, or "" when it has none."""
    try:
        return (GATES / "results" / sha).read_text().strip()
    except OSError:
        return ""


def gate_tick(state):
    # REST, not `gh pr list`: GitHub search hides the flagged org's PRs, so gh pr list returns [].
    out = subprocess.run(["gh", "api", "--paginate", f"repos/{SLUG}/pulls?state=open&base=main&per_page=100",
                          "--jq", ".[] | {number, sha: .head.sha, ref: .head.ref, draft, repo: .head.repo.full_name}"],
                         capture_output=True, text=True, env=clean_env({}))
    if out.returncode != 0:
        log(f"gate: listing open PRs failed: {out.stderr.strip()[:200]}")
        return
    prs = [json.loads(line) for line in out.stdout.splitlines() if line.strip()]
    prs = [p for p in prs if not p["draft"] and p["repo"] == SLUG]
    # Like GitHub's pull_request trigger, gate heads that are pushed or opened from now
    # on. PR heads open when automatic gating began are recorded once and left alone.
    if "gate_baseline" not in state:
        state["gate_baseline"] = sorted(p["sha"] for p in prs)
        log(f"gate: first run, left {len(prs)} existing PR heads ungated (push a commit or gate by hand)")
        return
    baseline = set(state["gate_baseline"])
    prs = [p for p in prs if p["sha"] not in baseline]
    seen = state.setdefault("gate_seen", {})
    tried = state.setdefault("gate_tried", {})  # one automatic attempt per head; reruns are manual
    # JEG-2005: a head whose gate ended `infra` (Chromium launch abort twice) gets
    # one more automatic gate; this table records it so it is never a loop.
    infra_retried = state.setdefault("gate_infra_retried", {})
    now = time.time()
    heads = {p["sha"] for p in prs}
    for table in (seen, tried, infra_retried):
        for sha in list(table):
            if sha not in heads:
                del table[sha]
    ready = []
    for pr in prs:
        sha = pr["sha"]
        seen.setdefault(sha, now)
        if gate_result(sha).startswith("infra") and sha not in infra_retried:
            ready.append((seen[sha], pr))
            continue
        if sha in tried or (GATES / "results" / sha).exists() or now - seen[sha] < GATE_SETTLE_MIN * 60:
            continue
        ready.append((seen[sha], pr))
    if not ready or (RUNNER / "auto-gate.off").exists() or pid_alive(GATES / "gate.lock.d" / "pid"):
        return
    # A gate started from an older pr-gate.sh (before the gate lock) holds no lock.
    if subprocess.run(["pgrep", "-f", "pr-gate.sh"], capture_output=True).returncode == 0:
        return
    if free_mb() < GATE_MIN_FREE_MB:
        log(f"gate: only {free_mb()} MB free; not starting a gate")
        return
    _, pr = min(ready, key=lambda item: item[0])
    with DirLock(LOCKS / "clone.lock.d", 300):
        git("fetch", "-q", "origin", pr["ref"])
    sha = pr["sha"]
    pid = launch(["bash", str(SCRIPTS / "pr-gate.sh"), "--pr", str(pr["number"]), sha],
                 f"auto-gate-{sha[:9]}.out", {}, cwd=REPO)
    if gate_result(sha).startswith("infra"):
        infra_retried[sha] = now
    tried[sha] = now
    log(f"gate: started PR {pr['number']} at {sha[:9]} pid={pid}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["tick"])
    parser.add_argument("--pgcron", help="comma-separated workflow files that active pg_cron jobs dispatch")
    args = parser.parse_args()
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    LOCKS.mkdir(parents=True, exist_ok=True)
    pgcron = None if args.pgcron is None else {w for w in args.pgcron.split(",") if w}
    try:
        with DirLock(LOCKS / "triggers.lock.d", 0):
            state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
            for name, step in (("push", lambda: push_tick(state)),
                               ("schedule", lambda: schedule_tick(state, pgcron)),
                               ("gate", lambda: gate_tick(state))):
                try:
                    step()
                except Exception as err:  # one failing trigger must not stop the others
                    log(f"{name}: error: {err}")
            STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, indent=1, sort_keys=True))
            tmp.replace(STATE_FILE)
    except TimeoutError:
        log("tick: previous tick still running; skipped")


if __name__ == "__main__":
    main()
