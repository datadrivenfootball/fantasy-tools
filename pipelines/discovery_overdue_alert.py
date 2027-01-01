#!/usr/bin/env python3
"""Alert after 2 days of DISCOVERY_OVERDUE for a trade chart (JEG-1930).

Why: USA Today and FantasyPros stopped publishing after Week 12 of 2026. The
Mac ingest correctly ended every day in DISCOVERY_OVERDUE from early December,
and monitoring recorded it, but nothing reached Jeremy for over a week.
Jeremy, 2026-12-11 (JEG-1930, A): "... and add a Mac alert after 2 days of
missed articles."

    python3 pipelines/discovery_overdue_alert.py record --source cbs --ok false --code DISCOVERY_OVERDUE [--alert]
    python3 pipelines/discovery_overdue_alert.py check [--alert]

`record` runs after every trade-chart ingest (trade-chart-ingest.yml, all
three sources) and keeps a small streak file on the Mac, outside any run
checkout: ~/ddf-runner/state/discovery-overdue.json (DDF_DISCOVERY_STATE
overrides). A DISCOVERY_OVERDUE run starts or extends the source's streak. A
successful ingest clears it. Other failures (blocked, unavailable) leave it
as it is, since they say nothing about whether the article exists.

`check` (also run hourly from source-lateness.yml) alerts once per source and
week, when the streak is at least ALERT_AFTER (2 days) old. Two channels:

- a macOS notification (osascript), once per source-week;
- a comment on the season's Linear issue `[discovery-overdue:<season>]`
  (created on first use, team Jegabee, label `claude`), once per source-week.

It stays quiet for a source that config/source_season_end.json marks as
final for the season (docs/source-lateness.md). Without --alert, or without
LINEAR_API_KEY, it prints what it would send. It never fails the job.
"""
from __future__ import annotations

import argparse
import json
import os
import pwd
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "pipelines"))
import nfl_week  # noqa: E402
from lib.timestamps import parse_iso_timestamp  # noqa: E402
from week_state import season_end  # noqa: E402

SOURCES = ("cbs", "usatoday", "fantasypros")
OVERDUE = "DISCOVERY_OVERDUE"
ALERT_AFTER = timedelta(days=2)
LINEAR_API = "https://api.linear.app/graphql"
LINEAR_TEAM_KEY = "JEG"
LINEAR_LABEL = "claude"
LABELS = {"cbs": "CBS Sports", "usatoday": "USA Today", "fantasypros": "FantasyPros"}


CENTRAL = ZoneInfo("America/Chicago")


def state_path() -> Path:
    """The streak file. The real home directory (from the password database), so a
    runner that sets HOME to a scratch folder still reads the same file each run."""
    env = os.environ.get("DDF_DISCOVERY_STATE", "").strip()
    if env:
        return Path(env)
    return Path(pwd.getpwuid(os.getuid()).pw_dir) / "ddf-runner" / "state" / "discovery-overdue.json"


def load(path: Path) -> dict:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"schema": 1, "sources": {}}
    if not isinstance(doc, dict) or not isinstance(doc.get("sources"), dict):
        return {"schema": 1, "sources": {}}
    return doc


def save(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # A unique temp file per writer, so two matrix jobs never share one.
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, path)


def _ts(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _parse(ts) -> datetime | None:
    try:
        dt = parse_iso_timestamp(str(ts))
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def record(doc: dict, source: str, ok: bool, code: str | None, now: datetime, week: int) -> str:
    """Update one source's streak from one ingest outcome. Returns what changed."""
    sources = doc.setdefault("sources", {})
    entry = sources.get(source) if isinstance(sources.get(source), dict) else {}
    if ok:
        sources[source] = {"last_ok": _ts(now)}
        return f"{source}: ok, streak cleared" if entry.get("since") else f"{source}: ok"
    if code != OVERDUE:
        return f"{source}: {code or 'failed'} (not {OVERDUE}), streak unchanged"
    if not entry.get("since"):
        entry = {"since": _ts(now), "alerted": {}, "last_ok": entry.get("last_ok")}
    entry["last_overdue"] = _ts(now)
    entry["week"] = week
    sources[source] = entry
    return f"{source}: {OVERDUE} week {week}, overdue since {entry['since']}"


def due(doc: dict, now: datetime, final_weeks: dict) -> list[dict]:
    """[{source, week, since, last, quiet}] for streaks at least ALERT_AFTER old.
    quiet: the source is final for the season and the missing week is after its
    final week (no alert)."""
    out = []
    for source, entry in sorted((doc.get("sources") or {}).items()):
        if not isinstance(entry, dict) or not entry.get("since"):
            continue
        since = _parse(entry["since"])
        if since is None or now - since < ALERT_AFTER:
            continue
        week = entry.get("week")
        final = final_weeks.get(source)
        quiet = final is not None and (not isinstance(week, int) or week > final)
        out.append({"source": source, "week": week, "since": entry["since"],
                    "last": entry.get("last_overdue"), "quiet": quiet})
    return out


def message(item: dict, now: datetime) -> str:
    name = LABELS.get(item["source"], item["source"])
    days = (now - _parse(item["since"])).total_seconds() / 86400
    return (f"**{name}: no Week {item['week']} trade chart found, {OVERDUE} for {days:.1f} days** "
            f"(since {item['since']}, last {item['last']}).\n\n"
            f"The site leaves {name} out of Week {item['week']} values (no stale sources) until a chart is saved. "
            "Check the publisher: if the chart is out, discovery is missing it (fix the ingest or dispatch "
            "trade-chart-ingest.yml with its url). If the publisher has stopped for the season, add the source "
            "to config/source_season_end.json with the evidence (docs/source-lateness.md), which also silences this alert.")


def notify(title: str, text: str, run=None) -> str:
    """A macOS notification. Not on a Mac (or no osascript): reported, not raised."""
    if sys.platform != "darwin" or not shutil.which("osascript"):
        return "notify: skipped (no osascript)"
    script = f"display notification {json.dumps(text)} with title {json.dumps(title)} sound name \"Basso\""
    proc = (run or subprocess.run)(["osascript", "-e", script], capture_output=True, text=True, timeout=30)
    if proc.returncode != 0:
        raise RuntimeError(f"osascript rc={proc.returncode}: {(proc.stderr or '').strip()[:200]}")
    return "notify: sent"


def _linear(token: str, query: str, variables: dict) -> dict:
    req = urllib.request.Request(LINEAR_API, data=json.dumps({"query": query, "variables": variables}).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": token})
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    if payload.get("errors"):
        raise RuntimeError(f"Linear API error: {payload['errors']}")
    return payload["data"]


def linear_key(season: int) -> str:
    return f"discovery-overdue:{season}"


def linear_comment(season: int, body: str, gql) -> str:
    """Comment on the season's open alert issue, found by its key; open a new one
    when there is none (first use, or the last one was closed)."""
    key = f"[{linear_key(season)}]"
    found = gql("""query($k:String!){issues(first:5, filter:{title:{contains:$k}, state:{type:{nin:["completed","canceled"]}}}){nodes{id identifier}}}""",
                {"k": key})["issues"]["nodes"]
    if found:
        issue = found[0]
    else:
        team = gql("""query($k:String!){teams(filter:{key:{eq:$k}}){nodes{id}}}""",
                   {"k": LINEAR_TEAM_KEY})["teams"]["nodes"][0]
        labels = gql("""query($n:String!){issueLabels(filter:{name:{eq:$n}}){nodes{id}}}""",
                     {"n": LINEAR_LABEL})["issueLabels"]["nodes"]
        inp = {"teamId": team["id"], "priority": 2, "title": f"Trade chart article discovery overdue {key}",
               "description": ("A trade chart's ingest has reported DISCOVERY_OVERDUE for 2 days or more "
                               "(pipelines/discovery_overdue_alert.py, JEG-1930). Each comment names the source and "
                               "week. Runbook: docs/source-lateness.md.")}
        if labels:
            inp["labelIds"] = [labels[0]["id"]]
        issue = gql("""mutation($i:IssueCreateInput!){issueCreate(input:$i){success issue{id identifier}}}""",
                    {"i": inp})["issueCreate"]["issue"]
    gql("""mutation($i:CommentCreateInput!){commentCreate(input:$i){success}}""",
        {"i": {"issueId": issue["id"], "body": body}})
    return f"linear: commented on {issue['identifier']}"


def deliver(doc: dict, now: datetime, final_weeks: dict, alert: bool, token: str | None,
            gql=None, notifier=None) -> list[str]:
    """Alert every due, not-quiet source once per week and channel. Marks a channel
    only when it was delivered, so a failed one is retried on the next run."""
    lines = []
    notifier = notifier or notify  # resolved per call, so a patched notify is used
    season = nfl_week.SEASON
    for item in due(doc, now, final_weeks):
        source, week = item["source"], item["week"]
        if item["quiet"]:
            lines.append(f"{source}: overdue since {item['since']}, quiet (final for the season)")
            continue
        sent = doc["sources"][source].setdefault("alerted", {}).setdefault(str(week), {})
        text = message(item, now)
        if not alert:
            lines.append(f"{source}: would alert for week {week} (dry run): {text.splitlines()[0]}")
            continue
        if "notify" not in sent:
            try:
                result = notifier(f"DDF: {LABELS.get(source, source)} chart overdue",
                                  f"No Week {week} chart for 2+ days. See Linear [{linear_key(season)}].")
                if result == "notify: sent":
                    sent["notify"] = _ts(now)
                lines.append(f"{source}: {result}")
            except Exception as exc:  # noqa: BLE001 - report, never fail the job
                lines.append(f"{source}: notify NOT DELIVERED ({type(exc).__name__}: {exc})")
        if "linear" not in sent:
            if not token:
                lines.append(f"{source}: linear dry run (no LINEAR_API_KEY): would comment on [{linear_key(season)}]")
            else:
                try:
                    lines.append(f"{source}: " + linear_comment(season, text, gql or (lambda q, v: _linear(token, q, v))))
                    sent["linear"] = _ts(now)
                except Exception as exc:  # noqa: BLE001
                    lines.append(f"{source}: linear NOT DELIVERED ({type(exc).__name__}: {exc})")
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    rec = sub.add_parser("record", help="record one ingest outcome, then check")
    rec.add_argument("--source", required=True, choices=SOURCES)
    rec.add_argument("--ok", required=True, choices=("true", "false"))
    rec.add_argument("--code", default="")
    rec.add_argument("--week", default="", help="the run's week input; a backfill of another week is ignored")
    rec.add_argument("--alert", action="store_true")
    chk = sub.add_parser("check", help="alert for streaks 2 days old")
    chk.add_argument("--alert", action="store_true")
    args = ap.parse_args(argv)
    now = nfl_week.now_utc()
    path = state_path()
    try:
        doc = load(path)
        if args.cmd == "record":
            # The ingest labels weeks on Central dates (ops/watchdog/_common.content_week).
            week = nfl_week.content_week(now.astimezone(CENTRAL).date())
            backfill = args.week.strip()
            if backfill and backfill != str(week):
                print(f"discovery-overdue: {args.source}: backfill of week {backfill}, streak unchanged")
            else:
                print("discovery-overdue: " + record(doc, args.source, args.ok == "true",
                                                     args.code.strip() or None, now, week))
        token = os.environ.get("LINEAR_API_KEY", "").strip() or None
        for line in deliver(doc, now, season_end(), args.alert, token) or ["nothing due"]:
            print("discovery-overdue: " + line)
        save(path, doc)
    except Exception as exc:  # noqa: BLE001 - a monitoring helper never fails the ingest
        print(f"::warning::discovery-overdue alert did not run: {type(exc).__name__}: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
