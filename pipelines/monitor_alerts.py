#!/usr/bin/env python3
"""Alerts for real failures, delivered once per state change (GAP-ALERT-CHANNEL).

Runs in health-artifacts.yml after the monitor files are built. It reads the
files the monitor already publishes, decides which alert conditions hold now,
and reconciles that set with what is already open:

    rebuild-chain-failing   the comparison chain's latest run failed or did not
                            run, and nothing has published for over
                            REBUILD_STALE_HOURS (a failing chain holds the
                            fixture, so the site stops getting fresh numbers)
    source-stuck-<source>   no new data for a source has landed for more than
                            SOURCE_STUCK_DAYS (newest of: Supabase landing
                            time, content date)
    monitor-unreadable      the summary could not be read or the evaluator did
                            not run, so every other signal is unknown
    security-regression     public.monitoring_security_posture() reports a
                            table without RLS, an anon/authenticated write
                            grant, a public definer view, a mutable
                            search_path or an anon-executable definer function,
                            and config/security_approvals.json does not name it
                            (JEG-2234)
    identity-unmatched-<source>  more than identity_queue.OPEN_NAMES_ALERT
                            player names from one source seen in the last
                            week still resolve to no player (JEG-438)
    site-not-deployed       the live site serves an older data build than the
                            newest one main has had for SITE_BEHIND_HOURS
                            (JEG-1725; read by the fidelity pulse, so it runs
                            in fidelity-pulse.yml every 3 h, not here)

Everything else on the monitor (staleness, holds, yellow checks) stays a
warning on the page, per Jeremy's pre-launch direction. Nothing here can fail
or block a deploy: the script always exits 0 unless its own arguments are bad.

Delivery is channel-agnostic. The GitHub-issue channel is the default: one open
issue per alert key (label `ops-alert`, hidden key marker in the body), opened
when the condition starts and closed with a comment when it clears; while it
stays open the body is updated silently (no new notification). Issues opened
by the workflow mention the repository owner, so GitHub emails Jeremy with no
new account or secret. Set ALERT_WEBHOOK_URL (a Slack- or Discord-compatible
incoming webhook) to also post each open/close transition there.

If GitHub Issues are disabled for the repository (the API answers 410, or the
repo reports has_issues=false), the issue channel cannot deliver. That is never
silent: the step prints a warning annotation naming the cause, every alert that
holds is written to the job summary ($GITHUB_STEP_SUMMARY), and the webhook (if
set) gets every holding alert, since there is no issue to dedupe against.

    python3 pipelines/monitor_alerts.py --summary output/monitoring-summary.json \
        --import-health output/source-import-health.json [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import sys as _sys  # noqa: E402
from pathlib import Path as _Path  # noqa: E402
# `lib` lives in pipelines/; make it importable whatever the CWD, checkout path or
# import order (tests import this module as pipelines.X without pipelines/ on sys.path).
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from lib import security_approvals  # noqa: E402
from lib.timestamps import parse_iso_timestamp  # noqa: E402
from lib.repository import SITE_URL
from pathlib import Path

LABEL = "ops-alert"
SOURCE_STUCK_DAYS = 10      # weekly sources + 3 days of slack
REBUILD_STALE_HOURS = 12    # two missed 6-hourly chain runs
BAKE_STALE_HOURS = 24       # one missed daily ESPN scrape → alert
SITE_BEHIND_HOURS = 2       # a deploy takes 15 to 45 minutes
DATA_FILE = "data/fixtures/current/comparison-sources-data.json"  # the chain's data; the site serves it with the same built_at
KEY_MARKER = re.compile(r"<!--\s*ops-alert-key:\s*([a-z0-9_.-]+)\s*-->")


@dataclass(frozen=True)
class Alert:
    key: str
    title: str
    body: str


def parse_ts(value):
    if not isinstance(value, str) or not value.strip():
        return None
    v = value.strip().replace("Z", "+00:00")
    try:
        dt = parse_iso_timestamp(v)
    except ValueError:
        try:
            dt = datetime.strptime(v[:10], "%Y-%m-%d")
        except ValueError:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _fmt(dt):
    return dt.strftime("%Y-%m-%d %H:%M UTC") if dt else "never"


# ---------------------------------------------------------------- conditions

def rebuild_chain_alert(summary, now, stale_hours=REBUILD_STALE_HOURS):
    check = next((c for c in summary.get("checks") or [] if c.get("check_id") == "rebuild_chain"), None)
    if not check or check.get("state") not in ("error", "missed"):
        return None
    last_ok = parse_ts(check.get("last_ok_at"))
    if last_ok and now - last_ok <= timedelta(hours=stale_hours):
        return None  # one red run between green ones: the page shows it; no alert
    return Alert(
        "rebuild-chain-failing",
        "Rebuild chain is failing: the site is not getting fresh numbers",
        f"`rebuild-chain.yml` state: **{check.get('state')}** ({check.get('reason')}).\n"
        f"Last successful run: {_fmt(last_ok)} (alert threshold {stale_hours} h).\n\n"
        "A failing chain keeps the last published fixture, so values on the site stop updating. "
        "Open the latest rebuild-chain run's annotations for the failing step.")


def source_stuck_alerts(import_health, now, stuck_days=SOURCE_STUCK_DAYS):
    out = []
    for source, entry in sorted((import_health.get("sources") or {}).items()):
        entry = entry or {}
        times = [parse_ts(entry.get("db_latest_arrived_at")), parse_ts(entry.get("vintage_date"))]
        cv = entry.get("content_vintage")
        if isinstance(cv, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", cv):
            times.append(parse_ts(cv))
        newest = max((t for t in times if t), default=None)
        # JEG-2109: a source final for the season gets no new data on purpose. It is quiet only when it was
        # current at the cutoff (verify_import_health.py stops its age there); else it stays named.
        if entry["status"] == "ok" if entry.get("final_week") else (
                newest is not None and now - newest <= timedelta(days=stuck_days)):
            continue
        age = "unknown age" if newest is None else f"{(now - newest).days} days"
        out.append(Alert(
            f"source-stuck-{source}",
            f"{source}: no new data for {age}",
            f"No new `{source}` data has landed for **{age}** (alert threshold {stuck_days} days).\n"
            f"Newest landing or content date: {_fmt(newest)}; content vintage `{entry.get('content_vintage')}`; "
            f"import status `{entry.get('status')}`.\n\n"
            f"Reason recorded by the import-health check: {entry.get('failure_reason') or 'none'}"))
    return out


def stale_bake_fallback_alerts(summary, now, stale_hours=BAKE_STALE_HOURS):
    """JEG-1788: alert when a source has been baked from a stale committed
    anchor for more than BAKE_STALE_HOURS (24 h by default).

    The check rebuild_chain_bake_stale_fallback is recorded each chain run by
    pipelines/record_bake_stale_fallback.py.  This function fires a GitHub-
    issue alert once it has been failing continuously for over 24 h (i.e. the
    daily ESPN scrape did not produce a fresh CSV on two consecutive runs).

    CBS ROS and Razzball do not have a committed anchor CSV, so there is no
    comparable stale-fallback path for those sources.
    """
    CHECK = "rebuild_chain_bake_stale_fallback"
    check = next((c for c in (summary.get("checks") or [])
                  if c.get("check_id") == CHECK), None)
    # An unknown result is not recorded, so after a cadence without one the check reads "missed".
    # If the last recorded result was a failure, nothing says it has cleared (JEG-2148).
    unknown = check and check.get("state") == "missed" and check.get("obs_ok") is False
    if not check or not (check.get("state") == "error" or unknown):
        return []
    last_ok = parse_ts(check.get("last_ok_at"))
    if last_ok and now - last_ok <= timedelta(hours=stale_hours):
        return []
    age = "unknown" if last_ok is None else f"{int((now - last_ok).total_seconds() // 3600)} h"
    error_code = (check.get("obs_error_code") if unknown else check.get("reason") or check.get("error_code")) or ""
    # Pull anchor/latest from the error_code if present.
    # Formats:
    #   STALE_FALLBACK_ESPN:anchor=YYYY-MM-DD,latest=YYYY-MM-DD,days=N  (older date)
    #   STALE_FALLBACK_ESPN:anchor=YYYY-MM-DD,numbers_differ=true        (same date, different numbers)
    extra = ""
    if "anchor=" in error_code:
        extra = f"\nLast recorded: `{error_code}`"
    if unknown:
        extra += f"\nNo run since {_fmt(parse_ts(check.get('obs_run_at')))} could tell whether this has cleared."
    return [Alert(
        "stale-bake-fallback-espn",
        "ESPN bake has used a stale committed anchor for over 24 h",
        f"For **{age}**, `rebuild-chain.yml` has baked `players.json` from an ESPN CSV "
        f"that is not current — either older than Supabase's latest snapshot, or same-date "
        f"but with different numbers (alert threshold {stale_hours} h).\n\n"
        f"Last ok: {_fmt(last_ok)}.{extra}\n\n"
        "Causes seen: the chain could not find the newest scrape's CSV (JEG-1780: the "
        "local-runner artifact lookup), the scrape failed (`espn-supabase-sync.yml`), "
        "an ESPN hold re-baked on the committed anchor, or the run that baked the newest CSV "
        "did not publish it (it failed, was paused or was handed to another attempt). The next chain run that "
        "bakes a CSV matching Supabase's latest clears this.")]


def monitor_unreadable_alert(summary):
    reason = summary.get("read_error") or ("evaluator did not run" if summary.get("evaluator_stale") else None)
    if not reason:
        return None
    return Alert("monitor-unreadable", "Monitor could not be read: every status is unknown",
                 f"`public.monitoring_refresh_summary()` failed or the evaluator did not run: {reason}.")


def security_review(summary):
    """What the posture found, split into open and approved (JEG-2234); None when it is clean or was not read."""
    sec = summary.get("security")
    if not isinstance(sec, dict) or sec.get("read_error") or sec.get("ok") is not False:
        return None
    return security_approvals.review(sec)


def security_alert(summary):
    review = security_review(summary)
    if not review or review.only_approved:
        return None
    lines = "\n".join(f"- {kind}: {count}" for kind, (count, _) in review.open.items())
    names = {kind: names for kind, (_, names) in review.open.items()}
    notes = "".join(f"Approved, not counted: {', '.join(v)} ({k}).\n\n" for k, v in review.approved.items())
    if review.problem:
        notes += f"The list of approved findings was not used ({security_approvals.LIST}): {review.problem}.\n\n"
    return Alert("security-regression", "Supabase security regression: a public table or grant is open",
                 f"`public.monitoring_security_posture()` is not clean:\n{lines}\n\n"
                 f"Details: `{json.dumps(names, sort_keys=True)[:1500]}`\n\n{notes}"
                 "Fix pattern: supabase/migrations/20261008_security_lockdown.sql.")


def identity_unmatched_alerts(summary):
    """JEG-438: a source with more open player names (unmatched / review /
    provisional, seen in the window) than the summary's threshold. A failed
    identity read raises nothing here: the summary carries the read_error."""
    ident = summary.get("identity")
    if not isinstance(ident, dict) or ident.get("read_error"):
        return []
    threshold = ident.get("alert_threshold")
    if not isinstance(threshold, int):
        return []
    out = []
    for source, c in sorted((ident.get("open_by_source") or {}).items()):
        n = (c or {}).get("open") or 0
        if n <= threshold:
            continue
        names = ", ".join((c.get("names") or [])[:30])
        out.append(Alert(
            f"identity-unmatched-{re.sub(r'[^a-z0-9_.-]', '-', str(source).lower()) or 'unknown'}",
            f"{source}: {n} player names do not resolve to a player",
            f"`{source}` has **{n}** open player names (unmatched {c.get('unmatched')}, review "
            f"{c.get('review')}, provisional {c.get('provisional')}) seen in the last "
            f"{ident.get('window_days')} days; alert threshold {threshold}.\n\n"
            f"Names: {names}\n\n"
            "Their rows are left out of that source's saved values (never guessed). Check each in "
            "`public.player_name_aliases` and `pipelines/reconcile_player_identity.py`'s report; add a "
            "verified spelling to `data/inputs/player_aliases.json` when it is the same player."))
    return out


PULSE_PREFIX = "fidelity-"
STATUS_PAGE = SITE_URL + "modules/status.html#fidelity"


def pulse_alerts(pulse):
    """JEG-480: one alert per source the fidelity pulse marks red (wrong or
    missing numbers between the publisher, Supabase and the live chart).
    Amber (explained lag) stays a warning on the page. An unreadable pulse
    raises nothing here: the status page shows the pulse feed as missing."""
    if not isinstance(pulse, dict) or pulse.get("read_error"):
        return []
    out = []
    for r in pulse.get("sources") or []:
        if r.get("status") != "red":
            continue
        source = re.sub(r"[^a-z0-9_.-]", "-", str(r.get("source") or "unknown").lower())
        lines = []
        for name, s in (r.get("stages") or {}).items():
            if s.get("status") == "red":
                lines.append(f"- **{name}**: {s.get('summary', '')[:600]}")
        ex = r.get("worst_examples") or []
        table = ""
        if ex:
            table = ("\n\n| Stage | Column | Player | Publisher / stored | Stored / chart | Type |\n|---|---|---|---|---|---|\n"
                     + "\n".join(f"| {e.get('stage')} | {e.get('grain')} | {e.get('name')} | {e.get('left')} | "
                                 f"{e.get('right')} | {e.get('type')} |" for e in ex[:8]))
        out.append(Alert(
            f"{PULSE_PREFIX}red-{source}",
            f"{r.get('label') or source}: data fidelity check is red",
            f"The fidelity pulse ({pulse.get('checked_at')}) found wrong or missing numbers for "
            f"**{r.get('label') or source}** (stored week {r.get('stored_week')}, chart week {r.get('chart_week')}).\n\n"
            + "\n".join(lines) + table +
            f"\n\nDetail: {STATUS_PAGE} and `dist/modules/fidelity-pulse.json`. Rules: the file's `rules` block "
            "(pipelines/fidelity_pulse.py)."))
    return out


SITE_KEY = "site-not-deployed"
STOPPED_JOBS_KEY = "scheduled-jobs-stopped"  # owned by stopped_jobs_alert.py


class SiteUnknown(Exception):
    """The live build or main's data could not be read: neither up to date nor stalled."""


def site_deploy_alert(pulse, data_commit, hours=SITE_BEHIND_HOURS):
    """JEG-1725: the live site must serve at least the newest data commit main
    had `hours` before the pulse read the page. Comparing with that commit, not
    with main's newest, keeps the clock running while new data keeps landing.

    data_commit(before) returns {sha, committed_at, built_at} of the newest
    commit to DATA_FILE at `before`; a code-only commit is not one. Raises
    SiteUnknown when either side cannot be read."""
    site = pulse.get("site") or {}
    live, read_at = parse_ts(site.get("built_at")), parse_ts(pulse.get("checked_at"))
    if site.get("error") or not live or not read_at:
        raise SiteUnknown(f"live site not read: {site.get('error') or 'no build time or check time'}")
    try:
        due = data_commit(read_at - timedelta(hours=hours))
        built, committed = parse_ts(due["built_at"]), parse_ts(due["committed_at"])
    except Exception as exc:  # noqa: BLE001 - whatever cannot be compared is unknown
        raise SiteUnknown(f"main's data not read: {type(exc).__name__}: {str(exc)[:200]}") from exc
    if not built or not committed:
        raise SiteUnknown("main's data commit has no build time")
    if live >= built:
        return None
    return Alert(
        SITE_KEY, "The live site has not deployed main's newest data",
        f"The live site still serves the data built **{_fmt(live)}**. Main has had newer data since at least "
        f"{_fmt(committed)} (`{due['sha'][:9]}`, built {_fmt(built)}), more than {hours} h before this check, so "
        "readers see old numbers.\n\n"
        "The Mac publishes the site unless the repo variable DDF_DEPLOY_OWNER is `github`. Check that the Mac is awake "
        "and online, then read the newest `~/Library/Logs/ddf-runner/*-pages.yml.log` on it. If no new one has appeared, "
        "read `poller.log` in the same folder: the runner may have stopped. While the Mac publishes, "
        "GitHub's \"Deploy dashboard\" runs only check the build, so a green one does not mean the site moved."
        f"\n\nPage read {_fmt(read_at)}: {site.get('url')}")


def in_pulse_scope(key):
    """The keys fidelity-pulse.yml owns: its sources, and the live build it reads."""
    return bool(key) and (key.startswith(PULSE_PREFIX) or key == SITE_KEY)


def in_stopped_jobs_scope(key):
    """The key stopped_jobs_alert.py owns (JEG-2414)."""
    return key == STOPPED_JOBS_KEY


def evaluate(summary, import_health, now, stuck_days=SOURCE_STUCK_DAYS, stale_hours=REBUILD_STALE_HOURS,
             bake_stale_hours=BAKE_STALE_HOURS):
    """All alert conditions that hold now (list of Alert, unique keys)."""
    summary = summary or {}
    alerts = [monitor_unreadable_alert(summary), security_alert(summary)]
    if not summary.get("read_error"):
        alerts.append(rebuild_chain_alert(summary, now, stale_hours))
        alerts.extend(stale_bake_fallback_alerts(summary, now, bake_stale_hours))
    alerts.extend(identity_unmatched_alerts(summary))
    alerts.extend(source_stuck_alerts(import_health or {}, now, stuck_days))
    return [a for a in alerts if a]


# ------------------------------------------------------------- reconciliation

def issue_key(issue):
    m = KEY_MARKER.search(issue.get("body") or "")
    return m.group(1) if m else None


def render_body(alert, now, mention, by="health-artifacts.yml"):
    return (f"<!-- ops-alert-key: {alert.key} -->\n{alert.body}\n\n---\n"
            f"Checked {_fmt(now)} by {by}. This issue closes itself when the condition clears."
            + (f"\n\ncc @{mention}" if mention else ""))


def _default_scope(key):
    """Keys health-artifacts.yml owns: everything except fidelity-pulse and stopped-jobs scopes."""
    return not in_pulse_scope(key) and not in_stopped_jobs_scope(key)


def plan(alerts, open_issues, scope=_default_scope):
    """Return (to_open, to_update, to_close). Pure; one open issue per key.

    `scope` names the keys this run owns: health-artifacts.yml owns every key
    except the fidelity pulse's (in_pulse_scope) and stopped_jobs_alert.py's
    (in_stopped_jobs_scope), so no run closes another's issues."""
    by_key = {}
    for issue in open_issues:
        k = issue_key(issue)
        if k and k not in by_key and scope(k):
            by_key[k] = issue
    active = {a.key: a for a in alerts}
    to_open = [a for k, a in active.items() if k not in by_key]
    to_update = [(by_key[k], a) for k, a in active.items() if k in by_key]
    to_close = [i for k, i in by_key.items() if k not in active]
    return to_open, to_update, to_close


class IssuesDisabled(RuntimeError):
    """The repository has GitHub Issues turned off (HTTP 410 / has_issues=false)."""


class GitHubIssues:
    """Minimal REST client (GITHUB_TOKEN with issues: write)."""

    def __init__(self, repo, token, api="https://api.github.com"):
        self.api, self.repo, self.base, self.token = api, repo, f"{api}/repos/{repo}", token

    def _call(self, method, path, body=None, accept="application/vnd.github+json", base=None):
        req = urllib.request.Request((base or self.base) + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None)
        req.add_header("Authorization", f"Bearer {self.token}")
        req.add_header("Accept", accept)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            if e.code == 410:  # "Issues has been disabled in this repository."
                raise IssuesDisabled(f"{method} {path or '/'}: HTTP 410") from e
            raise
        return json.loads(raw) if raw else None

    def ensure_label(self):
        # With Issues off, GET /issues still answers 200 [] and only the create
        # fails (410), so check the repo flag first: no partial reconcile.
        if (self._call("GET", "") or {}).get("has_issues") is False:
            raise IssuesDisabled("repository has_issues=false")
        try:
            self._call("POST", "/labels", {"name": LABEL, "color": "d73a4a",
                                           "description": "Automated monitoring alert (health-artifacts.yml)"})
        except urllib.error.HTTPError as e:
            if e.code != 422:  # 422 = already exists
                raise

    def data_commit(self, before):
        """The newest commit on main to DATA_FILE at `before` (read only)."""
        until = before.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        commit = self._call("GET", f"/commits?sha=main&path={DATA_FILE}&until={until}&per_page=1")[0]
        doc = self._call("GET", f"/contents/{DATA_FILE}?ref={commit['sha']}", accept="application/vnd.github.raw+json")
        return {"sha": commit["sha"], "committed_at": commit["commit"]["committer"]["date"],
                "built_at": doc["built_at"]}

    @staticmethod
    def _pages(fetch, max_pages):
        """The rows of every page. A read that ends early keeps what it has: newest first, so only old issues are missing."""
        rows, why = [], f"there are more than {max_pages * 100}"
        for page in range(1, max_pages + 1):
            try:
                batch = fetch(f"&per_page=100&page={page}") or []
            except Exception as exc:  # noqa: BLE001 - from page 2 on, part of the list beats no alerts at all
                if page == 1:
                    raise
                why = f"page {page} failed ({type(exc).__name__})"
                break
            rows += batch
            if len(batch) < 100:
                return rows
        print(f"::warning title=ops-alert::only the newest {len(rows)} open issues were read: {why}. "
              "An alert with an older issue may open again")
        return rows

    def _search(self, page):
        query = urllib.parse.quote(f"repo:{self.repo} is:issue is:open label:{LABEL}")
        found = self._call("GET", f"/search/issues?q={query}&sort=created&order=desc{page}", base=self.api)
        if found.get("incomplete_results"):
            print("::warning title=ops-alert::GitHub's search was incomplete: an alert that is already open may open again")
        return found["items"]

    def open_issues(self):
        """Every open alert issue, newest first. An empty list is checked with the search: from 2026-11-29 to 12-11
        the list answered [] while hundreds were open, and each run opened its alerts again (JEG-1772, JEG-2234)."""
        found = self._pages(lambda page: self._call(
            "GET", f"/issues?state=open&labels={LABEL}&sort=created&direction=desc{page}"), 50)
        if not found:
            try:
                found = self._pages(self._search, 10)   # GitHub's search ends at 1,000 results
            except Exception as exc:  # noqa: BLE001 - a copy is better than an alert nobody gets
                print(f"::warning title=ops-alert::the issue list is empty and the search failed ({type(exc).__name__}): "
                      "an alert that is already open may open again")
            if found:
                print(f"::warning title=ops-alert::GitHub's issue list is empty but the search finds {len(found)}; using those")
        return [i for i in found if "pull_request" not in i]

    def create(self, title, body):
        return self._call("POST", "/issues", {"title": f"[{LABEL}] {title}", "body": body, "labels": [LABEL]})

    def update(self, number, body):
        return self._call("PATCH", f"/issues/{number}", {"body": body})

    def close(self, number, comment):
        self._call("POST", f"/issues/{number}/comments", {"body": comment})
        return self._call("PATCH", f"/issues/{number}", {"state": "closed", "state_reason": "completed"})


def post_webhook(url, text):
    req = urllib.request.Request(url, method="POST", data=json.dumps({"text": text, "content": text}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15):
        pass


def reconcile(alerts, client, now, mention=None, webhook=None, log=print,
              scope=_default_scope, source="health-artifacts.yml"):
    client.ensure_label()
    to_open, to_update, to_close = plan(alerts, client.open_issues(), scope)
    for a in to_open:
        issue = client.create(a.title, render_body(a, now, mention, source))
        log(f"opened #{(issue or {}).get('number')}: {a.key}")
        if webhook:
            post_webhook(webhook, f"ALERT {a.title} ({(issue or {}).get('html_url', '')})")
    for issue, a in to_update:
        client.update(issue["number"], render_body(a, now, None, source))
        log(f"still open #{issue['number']}: {a.key}")
    for issue in to_close:
        client.close(issue["number"], f"Cleared at {_fmt(now)}: the condition no longer holds.")
        log(f"closed #{issue['number']}: {issue_key(issue)}")
        if webhook:
            post_webhook(webhook, f"CLEARED {issue.get('title')}")
    return to_open, to_update, to_close


def write_step_summary(alerts, note=None, path=None):
    """Append the alerts that hold to the job summary, so a run whose delivery
    channel is down still shows them. No-op outside Actions."""
    path = path or os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return False
    lines = ["## Ops alerts", ""]
    if note:
        lines += [f"> **{note}**", ""]
    if alerts:
        for a in alerts:
            lines += [f"### {a.title}", f"`{a.key}`", "", a.body, ""]
    else:
        lines.append("No alert condition holds.")
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return True


def _load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - a missing file is itself a signal
        return {"read_error": f"{path}: {type(exc).__name__}"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--summary")
    ap.add_argument("--import-health")
    ap.add_argument("--pulse", help="fidelity-pulse.json: reconcile only the fidelity-* and site-not-deployed alerts "
                                    "(fidelity-pulse.yml)")
    ap.add_argument("--stuck-days", type=float, default=float(os.environ.get("ALERT_SOURCE_STUCK_DAYS", SOURCE_STUCK_DAYS)))
    ap.add_argument("--stale-hours", type=float, default=float(os.environ.get("ALERT_REBUILD_STALE_HOURS", REBUILD_STALE_HOURS)))
    ap.add_argument("--dry-run", action="store_true", help="print the plan; touch no issue")
    args = ap.parse_args(argv)

    now = datetime.now(timezone.utc)
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if args.pulse:
        pulse = _load(args.pulse)
        if pulse.get("read_error"):
            # Unknown is not "cleared": leave the open fidelity issues as they are.
            print(f"::warning title=ops-alert::fidelity pulse unreadable ({pulse['read_error']}); issues untouched")
            return 0
        alerts, scope, by = pulse_alerts(pulse), in_pulse_scope, "fidelity-pulse.yml"
        try:
            if not (repo and token):
                raise SiteUnknown("GITHUB_REPOSITORY/GITHUB_TOKEN not set")
            behind = site_deploy_alert(pulse, GitHubIssues(repo, token).data_commit)
            alerts += [behind] if behind else []
        except SiteUnknown as exc:
            # Same rule as an unreadable pulse: an open issue stays open, none is opened.
            print(f"::warning title=ops-alert::live site deploy unknown ({exc}); its issue is untouched")
            scope = lambda key: in_pulse_scope(key) and key != SITE_KEY  # noqa: E731
    else:
        if not (args.summary and args.import_health):
            ap.error("--summary and --import-health are required without --pulse")
        health = _load(args.import_health)
        summary = _load(args.summary)
        alerts = evaluate(summary, {} if health.get("read_error") else health, now, args.stuck_days, args.stale_hours)
        review = security_review(summary)
        for kind, names in (review.approved if review else {}).items():
            print(f"security: approved, no alert: {kind} {', '.join(names)}")
        scope, by = _default_scope, "health-artifacts.yml"
    for a in alerts:
        print(f"::warning title=ops-alert {a.key}::{a.title}")
    print(f"{len(alerts)} alert condition(s) hold: {', '.join(a.key for a in alerts) or 'none'}")
    if args.dry_run or not (repo and token):
        print("dry run: no issues touched" if args.dry_run else "GITHUB_REPOSITORY/GITHUB_TOKEN not set: no issues touched")
        return 0
    webhook = os.environ.get("ALERT_WEBHOOK_URL") or None
    note = None
    try:
        reconcile(alerts, GitHubIssues(repo, token), now,
                  mention=os.environ.get("ALERT_MENTION") or os.environ.get("GITHUB_REPOSITORY_OWNER"),
                  webhook=webhook, scope=scope, source=by)
    except IssuesDisabled as exc:
        note = (f"GitHub Issues are disabled for {repo} ({exc}): {len(alerts)} alert(s) were NOT "
                "delivered as ops-alert issues; they are listed in this job summary. "
                "Enable Issues or set ALERT_WEBHOOK_URL to restore delivery.")
        print(f"::warning title=ops-alert channel down::{note}")
        if webhook:
            for a in alerts:
                try:
                    post_webhook(webhook, f"ALERT {a.title}")
                except Exception as wexc:  # noqa: BLE001
                    print(f"::warning title=ops-alert::webhook failed: {type(wexc).__name__}")
    except Exception as exc:  # noqa: BLE001 - alert delivery never fails the run
        note = f"Alert delivery failed: {type(exc).__name__}: {str(exc)[:300]}"
        print(f"::warning title=ops-alert::{note}")
    write_step_summary(alerts, note)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
