#!/usr/bin/env python3
"""Capture CBS and Razzball projections into source_projection_captures, nothing else (JEG-944).

The Sunday pre-kickoff copy (Jeremy 2026-10-23), and the only writer of it for these two
sources: the regular syncs skip Sundays (JEG-2270, Jeremy 2026-12-29). Reads the snapshots
the pull scripts wrote (pull_cbs_ros_projections.py -> snapshot.json + weekly_snapshot.json,
pull_razzball_ros.py -> snapshot.json) and runs the same capture step the savers run,
without upserting cbs_ros_projections or razzball_projections, so it cannot move a published
value or start a rebuild. Phase is derived from the clock (Sunday -> sunday); the first
capture of a phase in a content week wins. A fault is printed as a ::error annotation and the
exit code is 1, since this run does nothing else; check_projection_captures.py is the gate.

A source whose pull was refused left no snapshot.json (JEG-2137). It, or one whose snapshot
cannot be read, is named in a ::error, the other source is still captured, and the exit code is 1.

A dry run (JEG-1377) builds both sources' capture rows exactly as a write would, writes
nothing, and exits 1 when a horizon the source must hold comes in under its row floor
(pc.MIN_ROWS), so a dispatch on a branch proves the Sunday job end to end.

Usage: python3 pipelines/capture_projections_only.py --cbs DIR --razzball DIR [--dry-run]
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))
import projection_capture as pc  # noqa: E402
import save_cbsros_references as sc  # noqa: E402
import save_razzball_references as sr  # noqa: E402


def plan(cbs_snap: Path | None, clean: list[dict] | None, cbs_vintage, rz_vintage, registry, *, now=None) -> list[str]:
    """Build the capture rows as a write would and check each required horizon against its
    floor. A source given as None was not pulled and is left out. Writes nothing.
    -> problems (empty when every horizon clears)."""
    now = now or datetime.now(timezone.utc)
    common = dict(season=2026, source_week=0, capture_at=now.isoformat(),
                  phase=pc.capture_phase(now), batch_id="dry-run")
    planned = {}
    if cbs_snap is not None:
        snap = json.loads(cbs_snap.read_text(encoding="utf-8"))
        weekly_path = cbs_snap.with_name("weekly_snapshot.json")
        weekly = json.loads(weekly_path.read_text(encoding="utf-8")) if weekly_path.exists() else None
        planned["cbs"], rep = sc.capture_rows(snap.get("rows", []), weekly, registry, vintage=cbs_vintage, **common)
        print(f"[dry-run] phase {common['phase']}; cbs plan {json.dumps(rep, default=str)}")
    if clean is not None:
        planned["razzball"] = pc.razzball_capture_rows(clean, vintage=rz_vintage, **common)
    problems = []
    for source, rows in planned.items():
        for h in pc.REQUIRED_HORIZONS[source]:
            n, floor = sum(1 for r in rows if r["horizon"] == h), pc.MIN_ROWS[(source, h)]
            print(f"[dry-run] {source} {h}: {n} rows planned (floor {floor})")
            if n < floor:
                problems.append(f"{source} {h}: {n} rows planned, below the floor of {floor}")
    return problems


def _cbs_registry():
    # The save's own registry and resolver (sc.capture_rows), so the dry run resolves
    # names exactly as the write does (JEG-1386).
    return sc.build_registry(sc.fetch_players())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cbs", type=Path, required=True, help="dir holding snapshot.json and weekly_snapshot.json")
    ap.add_argument("--razzball", type=Path, required=True, help="dir holding snapshot.json")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    cbs_snap, rz_snap = a.cbs / "snapshot.json", a.razzball / "snapshot.json"
    clean = rz_vintage = cbs_vintage = None
    lost = []
    for name, snap in (("cbs", cbs_snap), ("razzball", rz_snap)):
        try:
            if not snap.exists():
                raise FileNotFoundError("no snapshot, its pull was refused or failed")
            if name == "cbs":
                cbs_vintage = json.loads(snap.read_text(encoding="utf-8")).get("vintage_date")
                print(f"cbs {cbs_vintage}")
            else:
                clean, review, rz_vintage = sr.build_razzball_rows(snap)
                print(f"razzball {rz_vintage}: {len(clean)} resolved rows ({len(review)} review)")
        except (Exception, SystemExit) as exc:  # noqa: BLE001 -- the other source is still captured
            lost.append(name)
            print(f"::error title=projection capture {name}::{type(exc).__name__}: {exc}; not captured this run")
    if "cbs" in lost:
        cbs_snap = None
    if a.dry_run:
        problems = plan(cbs_snap, clean, cbs_vintage, rz_vintage, None if cbs_snap is None else _cbs_registry())
        for p in problems:
            print(f"::error title=projection capture dry run::{p}")
        print("[dry-run] nothing written")
        return 1 if problems or lost else 0
    buf = io.StringIO()
    with redirect_stdout(buf):
        if cbs_snap is not None:
            sc.save_captures(cbs_snap, cbs_vintage, sunday_copy=True)
        if clean is not None:
            sr.save_captures(clean, rz_vintage, sunday_copy=True)
    out = buf.getvalue()
    print(out, end="")
    return 1 if lost or "::error" in out else 0


if __name__ == "__main__":
    sys.exit(main())
