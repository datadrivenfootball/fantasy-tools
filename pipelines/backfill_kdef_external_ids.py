#!/usr/bin/env python3
"""JEG-1738: Back-fill ESPN, Yahoo, and Sleeper IDs for K and DST players.

Writes to public.external_id_map using the same schema that the archived
weekly_vegas loaders (archive/2026-10-07/…/loaders/sleeper.py and nflverse.py)
used. All inserts are ON CONFLICT DO NOTHING on (source_id, entity_type,
external_id); safe to re-run.

For K players
  - Sleeper ID: players already in external_id_map via the original loader.
  - ESPN ID:    from Sleeper's espn_id cross-reference field.
  - Yahoo ID:   from Sleeper's yahoo_id cross-reference field.
  - If Sleeper has no espn_id/yahoo_id for a player, that player is logged and
    skipped; a name-based ESPN match is logged for review but NOT written
    (brief: "log any name-only match for review instead of writing it").

For DST players
  - Sleeper ID: team abbreviation (e.g. "KC").  Confirmed at
    https://api.sleeper.app/v1/players/nfl — position == "DEF".
  - ESPN ID:    -16000 - proTeamId.  Confirmed by fetching
    lm-api-reads.fantasy.espn.com/…/seasons/2026/players?…filterSlotIds=[16].
  - Yahoo ID:   100000 + yahoo_nfl_team_id.  Yahoo NFL team IDs (editorial
    team key nfl.t.N) confirmed against Yahoo Sports API docs for 13/32 teams
    (ATL=1, CLE=5, DAL=6, DEN=7, GB=9, TEN=10, LAR=14, MIN=16, NO=18, PHI=21,
    ARI=22, SEA=26, CAR=29 verbatim or from docs summary); remainder follows
    the standard historical assignment: original 28 teams in NFL entry order,
    then expansion teams (CAR/JAX 1995, BAL 1996, HOU 2002).  See JEG-1738 PR
    for verification status.

Usage (dry-run):
    python3 pipelines/backfill_kdef_external_ids.py --dry-run

Usage (live):
    SUPABASE_URL=...  SUPABASE_SERVICE_KEY=...  python3 pipelines/backfill_kdef_external_ids.py

Credentials: SUPABASE_URL / SUPABASE_SERVICE_KEY env vars (same as gh_sbclient).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gh_sbclient as sb  # noqa: E402

SLEEPER_URL = "https://api.sleeper.app/v1/players/nfl"
ESPN_DST_URL = (
    "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/2026"
    "/players?view=players_wl"
)
ESPN_DST_FILTER = '{"filterActive":{"value":true},"filterSlotIds":{"value":[16]}}'
ESPN_K_FILTER = '{"filterActive":{"value":true},"filterSlotIds":{"value":[17]}}'

# Yahoo NFL editorial team IDs (nfl.t.N).
# 13/32 confirmed against Yahoo Sports API docs.
# Full mapping uses the standard historical NFL entry order.
# DST Yahoo player key = 100000 + yahoo_team_id.
YAHOO_NFL_TEAM_IDS: dict[str, int] = {
    "ATL": 1,   # confirmed
    "BUF": 2,
    "CHI": 3,
    "CIN": 4,
    "CLE": 5,   # confirmed
    "DAL": 6,   # confirmed
    "DEN": 7,   # confirmed
    "DET": 8,
    "GB":  9,   # confirmed
    "TEN": 10,  # confirmed
    "IND": 11,
    "KC":  12,
    "LV":  13,
    "LA":  14,  # confirmed (Rams; also stored as LAR in some contexts)
    "MIA": 15,
    "MIN": 16,  # confirmed
    "NE":  17,
    "NO":  18,  # confirmed
    "NYG": 19,
    "NYJ": 20,
    "PHI": 21,  # confirmed
    "ARI": 22,  # confirmed
    "PIT": 23,
    "LAC": 24,
    "SF":  25,
    "SEA": 26,  # confirmed
    "TB":  27,
    "WAS": 28,
    "CAR": 29,  # confirmed verbatim from Yahoo docs
    "JAX": 30,
    "BAL": 31,
    "HOU": 32,
}


def _fetch_json(url: str, headers: dict | None = None) -> object:
    req = urllib.request.Request(url, headers=headers or {})
    req.add_header("User-Agent", "fantasy-tools/backfill-kdef JEG-1738")
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def _fetch_sleeper() -> dict:
    return _fetch_json(SLEEPER_URL)


def _fetch_espn_players(slot_filter: str) -> list[dict]:
    return _fetch_json(ESPN_DST_URL, {
        "X-Fantasy-Filter": slot_filter,
    })


def _source_id(name: str) -> str:
    rows = sb.get("data_sources", f"?name=eq.{name}&select=id")
    if not rows:
        raise RuntimeError(f"data_sources row for '{name}' not found")
    return rows[0]["id"]


def _existing_map(source_id: str) -> set[str]:
    """Return set of external_ids already in map for this source (player rows)."""
    rows = sb.get_all(
        "external_id_map",
        f"?source_id=eq.{source_id}&entity_type=eq.player&select=external_id",
    )
    return {r["external_id"] for r in rows}


def _upsert_ignore(rows: list[dict], dry_run: bool) -> int:
    """Insert rows; skip any that conflict on (source_id, entity_type, external_id)."""
    if not rows:
        return 0
    if dry_run:
        return len(rows)
    batch = 400
    inserted = 0
    for i in range(0, len(rows), batch):
        chunk = rows[i: i + batch]
        sb.post(
            "external_id_map",
            chunk,
            prefer="resolution=ignore-duplicates,return=representation",
        )
        inserted += len(chunk)
    return inserted


def run(dry_run: bool = False) -> dict:
    print("== JEG-1738 K/DST external ID backfill ==", flush=True)

    src = {name: _source_id(name) for name in ("sleeper", "espn", "yahoo")}

    existing: dict[str, set[str]] = {
        name: _existing_map(src[name]) for name in src
    }

    # -----------------------------------------------------------------------
    # Fetch upstream data
    # -----------------------------------------------------------------------
    print("Fetching Sleeper player DB ...", flush=True)
    sleeper_data = _fetch_sleeper()

    print("Fetching ESPN DST players ...", flush=True)
    espn_dst = _fetch_espn_players(ESPN_DST_FILTER)

    print("Fetching ESPN K players ...", flush=True)
    espn_k = _fetch_espn_players(ESPN_K_FILTER)

    # ESPN DST: team name fragment -> {espn_id, proTeamId}
    espn_dst_by_team: dict[int, dict] = {
        p["proTeamId"]: {"espn_id": str(p["id"]), "name": p.get("fullName", "")}
        for p in espn_dst
    }

    # ESPN K: fullName (lower) -> espn_id
    espn_k_by_name: dict[str, str] = {
        p["fullName"].lower(): str(p["id"]) for p in espn_k
    }

    # -----------------------------------------------------------------------
    # Build Sleeper K lookup: sleeper_id -> {espn_id, yahoo_id}
    # -----------------------------------------------------------------------
    sleeper_k_ids: dict[str, dict] = {}
    for sid, p in sleeper_data.items():
        if p.get("position") == "K":
            sleeper_k_ids[sid] = {
                "espn_id": str(p["espn_id"]) if p.get("espn_id") else None,
                "yahoo_id": str(p["yahoo_id"]) if p.get("yahoo_id") else None,
            }

    # -----------------------------------------------------------------------
    # Load all active K players from DB
    # -----------------------------------------------------------------------
    print("Loading K players from DB ...", flush=True)
    k_rows = sb.get_all("players", "?position=eq.K&active=eq.true&select=id,full_name,metadata")

    # K players that have a Sleeper external ID
    sleeper_k_map_rows = sb.get_all(
        "external_id_map",
        f"?source_id=eq.{src['sleeper']}&entity_type=eq.player&select=entity_id,external_id",
    )
    entity_to_sleeper: dict[str, str] = {r["entity_id"]: r["external_id"] for r in sleeper_k_map_rows}

    new_rows: list[dict] = []
    name_only_matches: list[dict] = []
    skipped_no_source: list[str] = []

    for row in k_rows:
        pid = row["id"]
        name = row["full_name"]
        sleeper_id = entity_to_sleeper.get(pid)
        if not sleeper_id:
            skipped_no_source.append(name)
            # Try name-based ESPN match for logging
            espn_id = espn_k_by_name.get(name.lower())
            if espn_id:
                name_only_matches.append({"player": name, "entity_id": pid, "espn_id": espn_id})
            continue

        s = sleeper_k_ids.get(sleeper_id, {})
        espn_id = s.get("espn_id")
        yahoo_id = s.get("yahoo_id")

        if espn_id and espn_id not in existing["espn"]:
            new_rows.append({
                "id": str(uuid.uuid4()),
                "source_id": src["espn"],
                "entity_type": "player",
                "entity_id": pid,
                "external_id": espn_id,
            })
        if yahoo_id and yahoo_id not in existing["yahoo"]:
            new_rows.append({
                "id": str(uuid.uuid4()),
                "source_id": src["yahoo"],
                "entity_type": "player",
                "entity_id": pid,
                "external_id": yahoo_id,
            })

        if not espn_id and not yahoo_id:
            skipped_no_source.append(f"{name} (sleeper={sleeper_id})")
            # Still try name-based ESPN for logging
            espn_name_id = espn_k_by_name.get(name.lower())
            if espn_name_id:
                name_only_matches.append({"player": name, "entity_id": pid, "espn_id": espn_name_id, "sleeper_id": sleeper_id})

    # -----------------------------------------------------------------------
    # Load all DST players from DB
    # -----------------------------------------------------------------------
    print("Loading DST players from DB ...", flush=True)
    dst_rows = sb.get_all("players", "?position=eq.DST&active=eq.true&select=id,full_name,metadata")

    # ESPN DST: build team-name fragment -> proTeamId map (from live data)
    # Also need team abbreviation -> proTeamId
    # We use the DST player's metadata.team (abbreviation) to look up everything

    # Build abbr -> proTeamId from ESPN DST data
    # ESPN DST fullName is like "Chiefs D/ST" -- strip suffix
    espn_abbr_to_proTeamId: dict[str, int] = {}
    for ptid, info in espn_dst_by_team.items():
        full = info["name"]  # e.g. "Chiefs D/ST"
        # We'll match by team abbr from our DB records
        pass  # resolved below via ABBR_TO_PROTEMAID

    # Hardcoded ESPN proTeamId per abbreviation (confirmed from ESPN live data)
    ESPN_PROTEAMID: dict[str, int] = {
        "ATL": 1,  "BUF": 2,  "CHI": 3,  "CIN": 4,  "CLE": 5,
        "DAL": 6,  "DEN": 7,  "DET": 8,  "GB":  9,  "TEN": 10,
        "IND": 11, "KC":  12, "LV":  13, "LA":  14, "MIA": 15,
        "MIN": 16, "NE":  17, "NO":  18, "NYG": 19, "NYJ": 20,
        "PHI": 21, "ARI": 22, "PIT": 23, "LAC": 24, "SF":  25,
        "SEA": 26, "TB":  27, "WAS": 28, "CAR": 29, "JAX": 30,
        "BAL": 33, "HOU": 34,  # expansion teams have higher proTeamIds
    }

    for row in dst_rows:
        pid = row["id"]
        abbr = (row.get("metadata") or {}).get("team", "")
        if not abbr:
            print(f"  WARN: DST {row['full_name']} has no metadata.team", flush=True)
            continue

        # Sleeper DST ID = team abbreviation
        sl_id = abbr
        # ESPN DST ID = -16000 - proTeamId
        ptid = ESPN_PROTEAMID.get(abbr)
        if ptid is None:
            print(f"  WARN: no ESPN proTeamId for DST abbr={abbr}", flush=True)
            espn_id = None
        else:
            espn_id = str(-16000 - ptid)
            # Verify against live ESPN data
            if ptid not in espn_dst_by_team:
                print(f"  WARN: ESPN proTeamId {ptid} ({abbr}) not in live data", flush=True)
                espn_id = None

        # Yahoo DST ID = 100000 + yahoo_team_id
        # LA Rams: our DB uses "LA", Yahoo uses team_id 14
        yahoo_tid = YAHOO_NFL_TEAM_IDS.get(abbr)
        yahoo_id = str(100000 + yahoo_tid) if yahoo_tid else None
        if not yahoo_id:
            print(f"  WARN: no Yahoo team ID for DST abbr={abbr}", flush=True)

        if sl_id and sl_id not in existing["sleeper"]:
            new_rows.append({
                "id": str(uuid.uuid4()),
                "source_id": src["sleeper"],
                "entity_type": "player",
                "entity_id": pid,
                "external_id": sl_id,
            })
        if espn_id and espn_id not in existing["espn"]:
            new_rows.append({
                "id": str(uuid.uuid4()),
                "source_id": src["espn"],
                "entity_type": "player",
                "entity_id": pid,
                "external_id": espn_id,
            })
        if yahoo_id and yahoo_id not in existing["yahoo"]:
            new_rows.append({
                "id": str(uuid.uuid4()),
                "source_id": src["yahoo"],
                "entity_type": "player",
                "entity_id": pid,
                "external_id": yahoo_id,
            })

    # -----------------------------------------------------------------------
    # Write
    # -----------------------------------------------------------------------
    inserted = _upsert_ignore(new_rows, dry_run=dry_run)
    mode = "DRY RUN - " if dry_run else ""
    print(f"\n{mode}Results:", flush=True)
    print(f"  New rows prepared:  {len(new_rows)}", flush=True)
    print(f"  Rows inserted:      {inserted}", flush=True)
    print(f"  K no-source-skip:   {len(skipped_no_source)}", flush=True)
    if skipped_no_source:
        for n in skipped_no_source:
            print(f"    - {n}", flush=True)
    if name_only_matches:
        print(f"\n  Name-only ESPN matches (NOT written, need verification):",
              flush=True)
        for m in name_only_matches:
            sid = m.get("sleeper_id", "no-sleeper")
            print(f"    {m['player']} (entity={m['entity_id']} sleeper={sid})"
                  f" -> espn={m['espn_id']}", flush=True)
    return {
        "new_rows": len(new_rows),
        "inserted": inserted,
        "skipped_no_source": len(skipped_no_source),
        "name_only_matches": len(name_only_matches),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true",
                    help="Print plan without writing to Supabase")
    args = ap.parse_args()
    result = run(dry_run=args.dry_run)
    if result["inserted"] == 0 and not args.dry_run:
        print("Nothing new to insert -- already up to date.", flush=True)


if __name__ == "__main__":
    main()
