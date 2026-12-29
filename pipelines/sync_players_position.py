#!/usr/bin/env python3
"""JEG-2149: find public.players rows whose position is out of date, and correct them.

Nothing refreshed players.position: sync_sleeper_players.py only inserts and
sync_players_active.py only sets `active`. Qadir Ismail was loaded as a WR
(Baltimore) and now plays TE for Chicago, so every source that lists him at TE
was refused with position_conflict and held amber.

Sleeper alone is not enough to change a position: on 2026-12-24 it had Velus
Jones Jr. at WR while the NFL roster, ESPN and Razzball had him at RB, as we
do. So a row changes only when two independent sources agree, tied by id and
never by name:

  - the NFL roster (nflverse roster_<season>.csv) has the row's own gsis_id at
    another skill position, and its sleeper_id is a player on an NFL team in
    the active universe (pipelines/lib/nfl_universe.py);
  - the Sleeper identity base has that sleeper_id at the same new position.

Skipped and listed: a gsis_id on two rows, and a change that would give two
active rows the same name and position (names would become ambiguous). More
than MAX_CHANGES differences look like a broken pull: it warns and writes none.
Each write matches on the old position and records it in
metadata.position_corrected, as JEG-539 did.

Runs in sleeper-identity-refresh.yml as a dry run that warns. It writes only
while the repository variable PLAYERS_POSITION_SYNC is "write" (Jeremy's call:
a production data change).

Usage: python3 pipelines/sync_players_position.py [--write] [--base P] [--roster P]
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))
import nfl_universe  # noqa: E402
from canonical_players import norm_player_name  # noqa: E402

BASE = ROOT / "data" / "inputs" / "sleeper_identity_base.json"
ROSTER_URL = "https://github.com/nflverse/nflverse-data/releases/download/rosters/roster_{season}.csv"
SKILL = set(nfl_universe.UNIVERSE_POSITIONS)
MAX_CHANGES = 10


def season_of(day: date) -> int:
    return day.year if day.month >= 8 else day.year - 1


def plan(base: dict, roster: list[dict], players: list[dict]) -> dict:
    """{"change": [{player_key, full_name, from, to, team, metadata}], "skipped": [...], "n_tied": n}."""
    universe = nfl_universe.active_universe(base)
    by_gsis = {r["gsis_id"]: r for r in roster if r.get("gsis_id")}
    skill = [p for p in players if p.get("position") in SKILL]
    gsis_rows: dict[str, int] = {}
    for p in players:
        gsis = (p.get("metadata") or {}).get("gsis_id")
        if gsis:
            gsis_rows[gsis] = gsis_rows.get(gsis, 0) + 1
    change, skipped, n_tied = [], [], 0
    for p in sorted(skill, key=lambda p: p["player_key"]):
        gsis = (p.get("metadata") or {}).get("gsis_id")
        listed = by_gsis.get(gsis) if gsis else None
        sleeper = universe.get(str((listed or {}).get("sleeper_id") or ""))
        if not sleeper or not sleeper["team"]:
            continue
        n_tied += 1
        new = listed["position"]
        if new == p["position"] or new not in SKILL or sleeper["pos"] != new:
            continue
        norm = norm_player_name(p["full_name"])
        reason = None
        if gsis_rows[gsis] > 1:
            reason = "two rows carry this gsis_id"
        elif any(q["player_key"] != p["player_key"] and q["position"] == new and q.get("active")
                 and norm_player_name(q["full_name"]) == norm for q in skill):
            reason = f"another active {new} has this name"
        row = {"player_key": p["player_key"], "full_name": p["full_name"], "from": p["position"], "to": new,
               "team": sleeper["team"]}
        if reason:
            skipped.append(row | {"reason": reason})
        else:
            change.append(row | {"metadata": p.get("metadata") or {}})
    return {"change": change, "skipped": skipped, "n_tied": n_tied}


def write(sb, rows: list[dict], today: date) -> None:
    for r in rows:
        corrected = {"from": r["from"], "to": r["to"], "on": today.isoformat(), "ticket": "JEG-2149",
                     "evidence": "NFL roster + Sleeper, by id"}
        sb.patch("players", {"position": r["to"], "metadata": r["metadata"] | {"position_corrected": corrected}},
                 f"?player_key=eq.{r['player_key']}&position=eq.{r['from']}")


def read_roster(path: Path | None, today: date) -> list[dict]:
    if path:
        text = path.read_text(encoding="utf-8")
    else:
        with urllib.request.urlopen(ROSTER_URL.format(season=season_of(today)), timeout=60) as resp:
            text = resp.read().decode("utf-8")
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows or not {"gsis_id", "sleeper_id", "position"} <= set(rows[0]):
        raise ValueError("the NFL roster file has no rows or lacks gsis_id, sleeper_id or position")
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", type=Path, default=BASE)
    ap.add_argument("--roster", type=Path, help="a saved roster CSV (default: download this season's)")
    ap.add_argument("--write", action="store_true", help="patch players.position (default: dry run)")
    args = ap.parse_args(argv)
    today = date.today()
    try:
        roster = read_roster(args.roster, today)
    except Exception as e:  # noqa: BLE001 -- a truncated download raises IncompleteRead, not OSError
        # The rest of the refresh does not depend on this check.
        print(f"::warning title=Player positions not checked::{type(e).__name__}: {e}")
        return 0
    import sbclient  # noqa: PLC0415 -- gh_sbclient shim in CI
    base = json.loads(args.base.read_text(encoding="utf-8"))
    try:
        players = sbclient.get_all("players", "?select=player_key,full_name,position,active,metadata")
    except Exception as exc:  # noqa: BLE001 -- IncompleteRead, HTTP 500, etc.
        # The rest of the refresh does not depend on this check.
        print(f"::warning title=Player positions not checked::{type(exc).__name__}: {exc}")
        return 0
    result = plan(base, roster, players)
    change = result["change"]
    print(f"players tied by id {result['n_tied']}; position out of date {len(change)}, "
          f"skipped {len(result['skipped'])}")
    for r in change:
        print(f"::warning title=Player position out of date::{r['player_key']} {r['full_name']} ({r['team']}): "
              f"ours {r['from']}, NFL roster and Sleeper {r['to']}")
    for r in result["skipped"]:
        print(f"  skipped {r['player_key']} {r['full_name']} {r['from']} -> {r['to']}: {r['reason']}")
    if len(change) > MAX_CHANGES:
        # Exit 0: the rest of the refresh does not depend on this check.
        print(f"::warning title=Player positions not written::{len(change)} positions differ, more than "
              f"{MAX_CHANGES}: check the NFL roster and Sleeper pulls")
        return 0
    if args.write:
        write(sbclient, change, today)
        print(f"written: {len(change)}")
    else:
        print("dry run: nothing written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
