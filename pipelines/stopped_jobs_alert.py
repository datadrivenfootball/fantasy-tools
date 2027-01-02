#!/usr/bin/env python3
"""Alert when no workflow_dispatch run of source-vintage-check.yml has started in 3+ hours.

source-vintage-check.yml is dispatched by Supabase pg_cron every hour at :00.
When the dispatch token saved in Supabase Vault as `github_dispatch_token` expires,
every pg_cron-dispatched job stops silently: the dispatch call returns 401 and
the job that would read the error uses the same broken token.

This check is scheduled by source-lateness.yml, which has its own `schedule:` on
GitHub (independent of pg_cron), so it keeps running when pg_cron stops.

Issue key: scheduled-jobs-stopped
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.timestamps import parse_iso_timestamp  # noqa: E402
from monitor_alerts import (  # noqa: E402
    STOPPED_JOBS_KEY, Alert, GitHubIssues, in_stopped_jobs_scope, reconcile)

WATCHED_WORKFLOW = "source-vintage-check.yml"
DISPATCH_STALE_HOURS = 3


def newest_dispatch_run_at(repo: str, token: str) -> datetime | None:
    """Return the created_at of the newest workflow_dispatch run of WATCHED_WORKFLOW on main.

    Returns None when the response cannot be read or is empty/malformed; callers
    print a warning and leave any open issue untouched.
    """
    url = (
        f"https://api.github.com/repos/{repo}/actions/workflows/{WATCHED_WORKFLOW}"
        f"/runs?event=workflow_dispatch&branch=main&per_page=1"
    )
    req = urllib.request.Request(url)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read())
    except Exception as exc:  # noqa: BLE001
        print(f"::warning title=stopped-jobs-alert::could not read workflow runs: {exc}")
        return None

    runs = data.get("workflow_runs") if isinstance(data, dict) else None
    if not runs:
        print("::warning title=stopped-jobs-alert::workflow runs list is empty or malformed")
        return None

    raw = (runs[0] or {}).get("created_at")
    if not raw or not isinstance(raw, str):
        print("::warning title=stopped-jobs-alert::newest run has no created_at")
        return None

    try:
        dt = parse_iso_timestamp(raw)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        print(f"::warning title=stopped-jobs-alert::cannot parse created_at: {raw!r}")
        return None


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M UTC") if dt else "never"


def stopped_jobs_alert(newest_at: datetime | None, now: datetime,
                       stale_hours: float = DISPATCH_STALE_HOURS) -> Alert | None:
    """Return an Alert when newest_at is more than stale_hours before now.

    Returns None when newest_at is None (unreadable) so callers can leave any
    open issue untouched.
    """
    if newest_at is None:
        return None
    age_hours = (now - newest_at).total_seconds() / 3600
    if age_hours <= stale_hours:
        return None
    since = _fmt(newest_at)
    return Alert(
        STOPPED_JOBS_KEY,
        "Scheduled data jobs have stopped",
        f"The database starts our data jobs on GitHub. The hourly one (`{WATCHED_WORKFLOW}`) last started "
        f"**{since}**, more than {stale_hours:g} h before this check, so the others have probably stopped too.\n\n"
        "The site keeps its last data but gets no updates. The checks for wrong numbers and for a site that is "
        "behind start the same way, so they are probably off as well.\n\n"
        "**What to check, in order:**\n"
        "1. The GitHub token saved in Supabase Vault as `github_dispatch_token`. If it has expired, GitHub answers "
        "`401 Bad credentials`: read `status_code` in `net._http_response`. Only Jeremy replaces the token, and it "
        "never goes in an issue, a log or a chat.\n"
        "2. Whether pg_cron still runs the jobs: read the newest `start_time` in `cron.job_run_details`. It says "
        "`succeeded` even when GitHub refuses the call.\n"
        "3. Whether GitHub Actions is down or switched off for the repo.",
    )


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true",
                    help="print the plan; touch no issue")
    ap.add_argument("--stale-hours", type=float, default=DISPATCH_STALE_HOURS)
    args = ap.parse_args(argv)

    now = datetime.now(timezone.utc)
    repo = os.environ.get("GITHUB_REPOSITORY")
    token = os.environ.get("GITHUB_TOKEN")

    if not (repo and token):
        print("GITHUB_REPOSITORY/GITHUB_TOKEN not set: printing only")
        print("dry run (no credentials): no issues touched")
        return 0

    newest_at = newest_dispatch_run_at(repo, token)

    alert = stopped_jobs_alert(newest_at, now, args.stale_hours)
    alerts = [alert] if alert else []

    if newest_at is None:
        print("::warning title=stopped-jobs-alert::"
              "cannot read workflow runs; leaving any open issue as-is")

    for a in alerts:
        print(f"::warning title=stopped-jobs {a.key}::{a.title}")
    print(f"stopped-jobs check: {len(alerts)} alert(s): "
          f"{', '.join(a.key for a in alerts) or 'none'}")

    if args.dry_run:
        print("dry run: no issues touched")
        return 0

    # newest_at is None: do not open a new issue, but leave any open one open.
    if newest_at is None:
        return 0

    try:
        reconcile(
            alerts,
            GitHubIssues(repo, token),
            now,
            mention=os.environ.get("ALERT_MENTION") or os.environ.get("GITHUB_REPOSITORY_OWNER"),
            scope=in_stopped_jobs_scope,
            source="source-lateness.yml",
        )
    except Exception as exc:  # noqa: BLE001 - red step; continue-on-error keeps the job green
        print(f"::warning title=stopped-jobs-alert::delivery failed: {type(exc).__name__}: {exc!s:.200}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
