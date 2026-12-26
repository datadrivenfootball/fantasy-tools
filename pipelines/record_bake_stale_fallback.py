#!/usr/bin/env python3
"""Record a stale-bake-fallback health entry when ESPN baked from the
committed anchor and that anchor is stale relative to Supabase's latest
snapshot.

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
       (not recorded) any read fails or the comparison is indeterminate:
                 no RPC is made so the previous status stands (JEG-2146).
                 Recording ok=True after a failed read would reset last_ok_at
                 and restart the 24 h clock, potentially clearing a real amber.
                 The check runs every 6 h, so one skipped observation is safe.

An anchor date newer than Supabase's latest is recorded as ok: the CSV was
freshly baked and is ahead of the sync; that is not a stale-fallback state.

CBS ROS and Razzball do not have a committed anchor CSV; they use
latest_snapshot() (Supabase-sourced) and fail the chain if that is missing.
There is no comparable stale-fallback path to monitor for those sources.

Never fails the job (same contract as record_chain_holds.py).
"""
from __future__ import annotations

import argparse
import csv
import sys
from datetime import date
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Reuse the pure-Python comparison from check_espn_bake_csv so the two checks
# can't drift apart.  supabase_rows uses sbclient (env-shimmed to gh_sbclient.py
# in rebuild-chain.yml) so there is no extra import at module load time.
from check_espn_bake_csv import content_problems, supabase_rows  # noqa: E402
from lib import final_week  # noqa: E402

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


def _numbers_match(espn_csv: Path, vintage: str) -> Optional[bool]:
    """True if the committed CSV's numbers match Supabase's rows for vintage.

    Returns None when any read or comparison fails; the caller treats that as
    unknown and skips the RPC (the previous status stands).  Uses supabase_rows()
    from check_espn_bake_csv so the comparison cannot drift from the bake check
    (JEG-2146).

    An empty row list from Supabase is also unknown (save may still be running).
    """
    rows = _csv_rows(espn_csv)
    if rows is None:
        return None
    # JEG-2109: in the season's last counted week the players of a team past its kickoff stay on their last
    # number from before it (lib/final_week.py), on purpose; only the others must equal the newest save.
    kept = {r["player_norm"] for r in rows if r.get(final_week.KEPT)}
    locked = kept and final_week.FinalWeek()
    try:
        saved = supabase_rows(vintage)
    except Exception as exc:  # noqa: BLE001
        print(f"::warning title=bake-stale-fallback::could not read Supabase ESPN rows for "
              f"{vintage}: {exc}")
        return None
    if not saved:
        # Empty result: the save for this date may still be running.
        print(f"::warning title=bake-stale-fallback::Supabase returned no ESPN rows for "
              f"{vintage}; skipping numbers comparison")
        return None
    if kept:
        rows = [r for r in rows if r["player_norm"] not in kept and not locked.locked(r.get("team"))]
        names = {r["player_norm"] for r in rows}
        saved = [r for r in saved if r["player_norm"] in names]
    try:
        return len(content_problems(rows, saved)) == 0
    except Exception as exc:  # noqa: BLE001
        print(f"::warning title=bake-stale-fallback::could not compare numbers for "
              f"{vintage}: {exc}")
        return None


# ---------------------------------------------------------------- payload

def build_payload(anchor_date: Optional[str], latest_date: Optional[str], owner: str,
                  numbers_ok: Optional[bool] = None) -> Optional[dict]:
    """Single Supabase monitoring RPC payload for one chain run, or None when unknown.

    Returns None when the state cannot be determined; run() must skip the RPC in
    that case so the previous status stands (JEG-2146).

    numbers_ok is only consulted when anchor_date == latest_date (same-date
    refusal case):
      True  → numbers match; not stale
      False → numbers differ; stale even though the date is current
      None  → rows unavailable; unknown (return None, do not record)

    An anchor date newer than latest_date is recorded as ok (freshly baked, ahead
    of the sync; not a stale-fallback state).
    """
    if not anchor_date or not latest_date:
        return None  # unknown: CSV or Supabase date unreadable
    days = _days_stale(anchor_date, latest_date)
    if days > 0:
        error_code = f"STALE_FALLBACK_ESPN:anchor={anchor_date},latest={latest_date},days={days}"
        return {"p_check_id": CHECK_ID, "p_ok": False, "p_content_ok": False,
                "p_error_code": error_code, "p_scheduler_owner_id": owner}
    # days == 0: anchor is current (same date) or newer than Supabase
    if anchor_date == latest_date:
        if numbers_ok is None:
            return None  # unknown: row comparison unavailable
        if not numbers_ok:
            error_code = f"STALE_FALLBACK_ESPN:anchor={anchor_date},numbers_differ=true"
            return {"p_check_id": CHECK_ID, "p_ok": False, "p_content_ok": False,
                    "p_error_code": error_code, "p_scheduler_owner_id": owner}
    return {"p_check_id": CHECK_ID, "p_ok": True, "p_content_ok": True,
            "p_error_code": None, "p_scheduler_owner_id": owner}


def stale_fallback_entry(anchor_date: Optional[str], latest_date: Optional[str],
                          numbers_ok: Optional[bool] = None) -> Optional[dict]:
    """stale_fallback.espn entry for the chain status JSON, or None when fresh or unknown.

    numbers_ok follows the same convention as build_payload (JEG-2146).
    """
    if not anchor_date or not latest_date:
        return None
    days = _days_stale(anchor_date, latest_date)
    if days > 0:
        return {"source": "espn", "anchor_date": anchor_date,
                "latest_date": latest_date, "days_stale": days}
    if anchor_date == latest_date and numbers_ok is False:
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
    if final_week.is_final():
        # JEG-2109: from the season's cutoff on the committed CSV is the input on purpose, so a later save is no
        # reason to call it stale. One that was already behind at the cutoff stays named, by its date.
        latest = latest and min(latest, final_week.last_day().isoformat())
        numbers_ok = True
    elif anchor and latest and anchor == latest:
        numbers_ok = _numbers_match(args.espn_csv, latest)

    payload = build_payload(anchor, latest, args.owner, numbers_ok=numbers_ok)
    entry = stale_fallback_entry(anchor, latest, numbers_ok=numbers_ok)

    if payload is None:
        print("::warning title=bake-stale-fallback::check skipped: "
              "could not determine whether the ESPN anchor is current; "
              "previous status stands")
        return 0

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
