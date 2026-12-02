#!/usr/bin/env python3
"""Record a stale-bake-fallback health entry when ESPN baked from the
committed anchor and that anchor is older than Supabase's latest snapshot.

Called from rebuild-chain.yml after the chain run, alongside record_chain_holds.py.
Two effects per run:

  1. Patches a `stale_fallback` section into output/comparison-chain-status.json
     and dist/modules/comparison-chain-status.json so the status page can show
     the anchor date and the gap.

  2. Records rebuild_chain_bake_stale_fallback in Supabase monitoring:
       ok=True   anchor date matches Supabase's latest ESPN snapshot date
       ok=False  anchor is behind (shows amber on the status page immediately;
                 monitor_alerts.py escalates to a GitHub-issue alert after
                 BAKE_STALE_HOURS = 24 h of continuous failure)

CBS ROS and Razzball do not have a committed anchor CSV; they use
latest_snapshot() (Supabase-sourced) and fail the chain if that is missing.
There is no comparable stale-fallback path to monitor for those sources.

Never fails the job (same contract as record_chain_holds.py).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ESPN_CSV = ROOT / "data" / "inputs" / "espn_projections.csv"
DEFAULT_STATUS = ROOT / "output" / "comparison-chain-status.json"
STATUS_COPIES = (
    ROOT / "output" / "comparison-chain-status.json",
    ROOT / "dist" / "modules" / "comparison-chain-status.json",
)
CHECK_ID = "rebuild_chain_bake_stale_fallback"
RAN_OUTCOMES = ("success", "failure")


# ---------------------------------------------------------------- helpers

def _anchor_date(espn_csv: Path) -> Optional[str]:
    """Return the unanimous espn_snapshot_date from the committed ESPN CSV,
    or None when the file is missing, unreadable, or has mixed dates."""
    try:
        with espn_csv.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            dates = {(r.get("espn_snapshot_date") or "").strip() for r in reader
                     if (r.get("espn_snapshot_date") or "").strip()}
        return next(iter(dates)) if len(dates) == 1 else None
    except (OSError, StopIteration):
        return None


def _supabase_latest() -> Optional[str]:
    """Latest espn_snapshot_date in Supabase's espn_season_projections table."""
    try:
        import sbclient  # noqa: PLC0415 - env-shimmed client
        rows = sbclient.get_all(
            "espn_season_projections",
            "?select=espn_snapshot_date&order=espn_snapshot_date.desc&limit=1",
        )
        return str(rows[0]["espn_snapshot_date"]) if rows else None
    except Exception as exc:  # noqa: BLE001
        print(f"::warning title=bake-stale-fallback::could not read Supabase latest ESPN date: {exc}")
        return None


def _days_stale(anchor: str, latest: str) -> int:
    """Days by which anchor trails latest (0 when equal or anchor is newer)."""
    try:
        a = date.fromisoformat(anchor)
        b = date.fromisoformat(latest)
        return max(0, (b - a).days)
    except ValueError:
        return 0


# ---------------------------------------------------------------- payload

def build_payload(anchor_date: Optional[str], latest_date: Optional[str], owner: str) -> dict:
    """Single Supabase monitoring RPC payload for one chain run."""
    if not anchor_date or not latest_date:
        # Cannot compare: treat as ok (no false alarms when Supabase is unreachable)
        return {"p_check_id": CHECK_ID, "p_ok": True, "p_content_ok": True,
                "p_error_code": None, "p_scheduler_owner_id": owner}
    days = _days_stale(anchor_date, latest_date)
    ok = days == 0
    error_code = (None if ok else
                  f"STALE_FALLBACK_ESPN:anchor={anchor_date},latest={latest_date},days={days}")
    return {"p_check_id": CHECK_ID, "p_ok": ok, "p_content_ok": ok,
            "p_error_code": error_code, "p_scheduler_owner_id": owner}


def stale_fallback_entry(anchor_date: Optional[str], latest_date: Optional[str]) -> Optional[dict]:
    """stale_fallback.espn entry for the chain status JSON, or None when fresh."""
    if not anchor_date or not latest_date:
        return None
    days = _days_stale(anchor_date, latest_date)
    if days == 0:
        return None
    return {"source": "espn", "anchor_date": anchor_date,
            "latest_date": latest_date, "days_stale": days}


# ---------------------------------------------------------------- chain status patch

def patch_chain_status(entry: dict | None) -> None:
    """Write the stale_fallback section into both copies of the chain status JSON.

    If entry is None (no stale fallback this run), the stale_fallback key is
    removed so an earlier run's entry does not carry forward.
    """
    for path in STATUS_COPIES:
        try:
            status = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        except (OSError, ValueError):
            status = {}
        if entry is None:
            status.pop("stale_fallback", None)
        else:
            status["stale_fallback"] = {"espn": entry}
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(status, indent=2), encoding="utf-8")
        except OSError as exc:
            print(f"::warning title=bake-stale-fallback::could not patch {path}: {exc}")


# ---------------------------------------------------------------- main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--owner", required=True, help="workflow file, e.g. rebuild-chain.yml")
    ap.add_argument("--chain-outcome", required=True, help="steps.chain.outcome")
    ap.add_argument("--espn-csv", type=Path, default=DEFAULT_ESPN_CSV)
    ap.add_argument("--status", type=Path, default=DEFAULT_STATUS)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    if args.chain_outcome not in RAN_OUTCOMES:
        print(f"chain outcome {args.chain_outcome!r}: stale-fallback check not recorded")
        return 0

    anchor = _anchor_date(args.espn_csv)
    latest = _supabase_latest()
    entry = stale_fallback_entry(anchor, latest)
    payload = build_payload(anchor, latest, args.owner)

    if entry:
        print(f"ESPN bake used committed anchor {anchor}; "
              f"Supabase latest is {latest} ({entry['days_stale']} days stale)")
    else:
        print(f"ESPN bake: anchor {anchor} matches Supabase latest {latest} (fresh)")

    patch_chain_status(entry)

    line = (f"{CHECK_ID}: ok={payload['p_ok']} "
            f"{payload['p_error_code'] or ''}").rstrip()
    if args.dry_run:
        print("would record " + line)
        return 0

    try:
        import gh_sbclient as sbclient  # noqa: PLC0415
        sbclient.rpc("monitoring_record_observation", payload)
    except Exception as exc:  # noqa: BLE001
        print(f"::warning title=bake-stale-fallback::could not record {CHECK_ID}: {exc}")
        return 0
    print("recorded " + line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
