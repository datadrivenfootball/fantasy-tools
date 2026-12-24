#!/usr/bin/env python3
"""Record a stale-bake-fallback health entry when ESPN baked from the
committed anchor and that anchor is older or has different numbers than
Supabase's latest snapshot.

Called from rebuild-chain.yml after the chain run, alongside record_chain_holds.py.
It records rebuild_chain_bake_stale_fallback in Supabase monitoring (the status
page reads it from there):
       ok=True   anchor date matches Supabase's latest ESPN snapshot date
                 AND the committed CSV's numbers match Supabase's rows for
                 that date (JEG-2146)
       ok=False  anchor is behind, or same-date but numbers differ (shows amber
                 on the status page immediately; monitor_alerts.py escalates to
                 a GitHub-issue alert after BAKE_STALE_HOURS = 24 h of
                 continuous failure)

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

# Reuse the pure-Python number-comparison from check_espn_bake_csv (no sbclient at import time).
from check_espn_bake_csv import content_problems, NUMBER_COLUMNS  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ESPN_CSV = ROOT / "data" / "inputs" / "espn_projections.csv"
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
    except (OSError, StopIteration, UnicodeDecodeError, csv.Error):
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


def _csv_rows(espn_csv: Path) -> Optional[list]:
    """Return all rows from the ESPN CSV, or None on any read error."""
    try:
        with espn_csv.open(newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    except (OSError, UnicodeDecodeError, csv.Error):
        return None


def _supabase_rows_for_date(vintage: str) -> Optional[list]:
    """Fetch Supabase ESPN rows for vintage, or None when unreachable."""
    try:
        import gh_sbclient as sbclient  # noqa: PLC0415
        return sbclient.get_all(
            "espn_season_projections",
            f"?select=player_norm,{','.join(NUMBER_COLUMNS)}&espn_snapshot_date=eq.{vintage}",
        )
    except Exception as exc:  # noqa: BLE001
        print(f"::warning title=bake-stale-fallback::could not read Supabase ESPN rows for "
              f"{vintage}: {exc}")
        return None


def _numbers_match(espn_csv: Path, vintage: str) -> Optional[bool]:
    """True if the committed CSV's numbers match Supabase's rows for vintage.

    Returns None when either read fails; the caller treats that as unknown
    (ok=True, no false alarm). Uses the same comparison as check_espn_bake_csv
    (JEG-2146).
    """
    rows = _csv_rows(espn_csv)
    if rows is None:
        return None
    saved = _supabase_rows_for_date(vintage)
    if saved is None:
        return None
    try:
        return len(content_problems(rows, saved)) == 0
    except Exception as exc:  # noqa: BLE001
        print(f"::warning title=bake-stale-fallback::could not compare numbers for "
              f"{vintage}: {exc}")
        return None


# ---------------------------------------------------------------- payload

def build_payload(anchor_date: Optional[str], latest_date: Optional[str], owner: str,
                  numbers_ok: Optional[bool] = None) -> dict:
    """Single Supabase monitoring RPC payload for one chain run.

    numbers_ok is only consulted when anchor_date == latest_date (same-date
    refusal case, JEG-2146):
      True  → numbers match; not stale
      False → numbers differ; stale even though the date is current
      None  → Supabase unreadable; treat as unknown (ok, no false alarm)
    """
    if not anchor_date or not latest_date:
        # Cannot compare: treat as ok (no false alarms when Supabase is unreachable)
        return {"p_check_id": CHECK_ID, "p_ok": True, "p_content_ok": True,
                "p_error_code": None, "p_scheduler_owner_id": owner}
    days = _days_stale(anchor_date, latest_date)
    if days > 0:
        ok = False
        error_code = f"STALE_FALLBACK_ESPN:anchor={anchor_date},latest={latest_date},days={days}"
    elif numbers_ok is False:
        ok = False
        error_code = f"STALE_FALLBACK_ESPN:anchor={anchor_date},numbers_differ=true"
    else:
        ok = True
        error_code = None
    return {"p_check_id": CHECK_ID, "p_ok": ok, "p_content_ok": ok,
            "p_error_code": error_code, "p_scheduler_owner_id": owner}


def stale_fallback_entry(anchor_date: Optional[str], latest_date: Optional[str],
                          numbers_ok: Optional[bool] = None) -> Optional[dict]:
    """stale_fallback.espn entry for the chain status JSON, or None when fresh.

    numbers_ok follows the same convention as build_payload (JEG-2146).
    """
    if not anchor_date or not latest_date:
        return None
    days = _days_stale(anchor_date, latest_date)
    if days > 0:
        return {"source": "espn", "anchor_date": anchor_date,
                "latest_date": latest_date, "days_stale": days}
    if numbers_ok is False:
        return {"source": "espn", "anchor_date": anchor_date,
                "latest_date": latest_date, "days_stale": 0, "numbers_differ": True}
    return None


# ---------------------------------------------------------------- main

def run(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--owner", required=True, help="workflow file, e.g. rebuild-chain.yml")
    ap.add_argument("--chain-outcome", required=True, help="steps.chain.outcome")
    ap.add_argument("--espn-csv", type=Path, default=DEFAULT_ESPN_CSV)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    if args.chain_outcome not in RAN_OUTCOMES:
        print(f"chain outcome {args.chain_outcome!r}: stale-fallback check not recorded")
        return 0

    anchor = _anchor_date(args.espn_csv)
    latest = _supabase_latest()

    # When anchor date and Supabase date match, also compare the committed CSV's
    # numbers against Supabase.  A same-date refusal (numbers differ) means the
    # committed CSV is out of date even though the date stamp is current (JEG-2146).
    numbers_ok: Optional[bool] = None
    if anchor and latest and anchor == latest:
        numbers_ok = _numbers_match(args.espn_csv, latest)

    entry = stale_fallback_entry(anchor, latest, numbers_ok=numbers_ok)
    payload = build_payload(anchor, latest, args.owner, numbers_ok=numbers_ok)

    if entry:
        if entry.get("numbers_differ"):
            print(f"::warning title=bake-stale-fallback::ESPN baked from committed anchor "
                  f"dated {anchor}; numbers differ from the latest data")
        else:
            print(f"::warning title=bake-stale-fallback::ESPN baked from "
                  f"data/inputs/espn_projections.csv dated {anchor}; Supabase's latest ESPN "
                  f"snapshot is {latest} ({entry['days_stale']} days newer)")
    else:
        print(f"ESPN bake input {anchor} vs Supabase latest {latest}: not stale")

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


def main(argv=None) -> int:
    """run(), but never fails the job: any error is a warning (record_chain_holds.py's contract)."""
    try:
        return run(argv)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"::warning title=bake-stale-fallback::check skipped: {type(exc).__name__}: {exc}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
