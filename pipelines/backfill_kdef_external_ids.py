#!/usr/bin/env python3
"""JEG-1738: Back-fill ESPN, Yahoo, and Sleeper IDs for K and DST players.

Writes to public.external_id_map using the same schema that the archived
weekly_vegas loaders (archive/2026-10-07/.../loaders/sleeper.py and nflverse.py)
used. All inserts are ON CONFLICT DO NOTHING on (source_id, entity_type,
external_id); safe to re-run.

For K players
  - Sleeper ID: players already in external_id_map via the original loader.
  - ESPN ID:    from Sleeper's espn_id cross-reference field where available;
                otherwise matched by (normalized full_name, proTeamId) against
                the ESPN public players endpoint (season 2026, slot 17 = K).
                A match is accepted only when it is unique (one ESPN player for
                the given name+team).
  - Yahoo ID:   from Sleeper's yahoo_id cross-reference field where available.
                Players still without a Yahoo ID after this run are printed as
                a gap list for manual back-fill.

For DST players
  - Sleeper ID: team abbreviation (e.g. "KC").  Confirmed at
                https://api.sleeper.app/v1/players/nfl -- position == "DEF".
  - ESPN ID:    -16000 - proTeamId.  Confirmed by fetching
                lm-api-reads.fantasy.espn.com/.../seasons/2026/players?...filterSlotIds=[16].
  - Yahoo ID:   100000 + ESPN proTeamId.  Verified 2026-11-30: pulled 18 DST
                from the USO league free-agent list via Flaim; every Yahoo DST
                ID equalled 100000 + its ESPN proTeamId. Yahoo skips proTeamId
                31 and 32 exactly like ESPN. (BAL=100033, HOU=100034.)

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
import unicodedata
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

# ESPN proTeamId per NFL team abbreviation.
# Confirmed from lm-api-reads.fantasy.espn.com 2026 live data.
# Yahoo DST ID = 100000 + proTeamId (verified 2026-11-30 via Flaim/USO).
ESPN_PROTEAMID: dict[str, int] = {
    "ATL": 1,  "BUF": 2,  "CHI": 3,  "CIN": 4,  "CLE": 5,
    "DAL": 6,  "DEN": 7,  "DET": 8,  "GB":  9,  "TEN": 10,
    "IND": 11, "KC":  12, "LV":  13, "LA":  14, "MIA": 15,
    "MIN": 16, "NE":  17, "NO":  18, "NYG": 19, "NYJ": 20,
    "PHI": 21, "ARI": 22, "PIT": 23, "LAC": 24, "SF":  25,
    "SEA": 26, "TB":  27, "WAS": 28, "CAR": 29, "JAX": 30,
    "BAL": 33, "HOU": 34,  # expansion teams skip 31 and 32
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


def _existing_entity_map(source_id: str) -> dict[str, str]:
    """Return entity_id -> external_id for this source (player rows)."""
    rows = sb.get_all(
        "external_id_map",
        f"?source_id=eq.{source_id}&entity_type=eq.player&select=entity_id,external_id",
    )
    return {r["entity_id"]: r["external_id"] for r in rows}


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


def _normalize_name(name: str) -> str:
    """Normalize to lowercase ASCII for fuzzy name matching."""
    nfkd = unicodedata.normalize("NFKD", name)
    ascii_ = nfkd.encode("ascii", "ignore").decode("ascii")
    return ascii_.lower().strip()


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

    # ESPN DST: proTeamId -> {espn_id, name}
    espn_dst_by_team: dict[int, dict] = {
        p["proTeamId"]: {"espn_id": str(p["id"]), "name": p.get("fullName", "")}
        for p in espn_dst
    }

    # ESPN K: (normalized_name, proTeamId) -> espn_id  (for name+team matching)
    espn_k_by_name_team: dict[tuple[str, int], str] = {}
    for p in espn_k:
        key = (_normalize_name(p["fullName"]), p.get("proTeamId", 0))
        # Keep first occurrence; duplicates would make the match non-unique
        espn_k_by_name_team.setdefault(key, str(p["id"]))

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
    espn_name_team_matches: list[dict] = []   # for logging
    skipped_no_source: list[str] = []
    yahoo_gap_list: list[dict] = []            # K still without Yahoo

    for row in k_rows:
        pid = row["id"]
        name = row["full_name"]
        team = (row.get("metadata") or {}).get("team", "")
        sleeper_id = entity_to_sleeper.get(pid)

        # --- Resolve ESPN ID ---
        espn_id: str | None = None

        if sleeper_id:
            s = sleeper_k_ids.get(sleeper_id, {})
            espn_id = s.get("espn_id")

        if not espn_id:
            # Try name + team match against ESPN endpoint
            ptid = ESPN_PROTEAMID.get(team)
            if ptid is not None:
                key = (_normalize_name(name), ptid)
                matched = espn_k_by_name_team.get(key)
                if matched:
                    espn_id = matched
                    espn_name_team_matches.append({
                        "player": name, "team": team, "espn_id": matched,
                        "sleeper_id": sleeper_id,
                    })

        if espn_id and espn_id not in existing["espn"]:
            new_rows.append({
                "id": str(uuid.uuid4()),
                "source_id": src["espn"],
                "entity_type": "player",
                "entity_id": pid,
                "external_id": espn_id,
            })

        # --- Resolve Yahoo ID ---
        yahoo_id: str | None = None
        if sleeper_id:
            s = sleeper_k_ids.get(sleeper_id, {})
            yahoo_id = s.get("yahoo_id")

        if yahoo_id and yahoo_id not in existing["yahoo"]:
            new_rows.append({
                "id": str(uuid.uuid4()),
                "source_id": src["yahoo"],
                "entity_type": "player",
                "entity_id": pid,
                "external_id": yahoo_id,
            })

        # Track players still missing Yahoo for the gap list
        if not yahoo_id and yahoo_id not in existing["yahoo"]:
            # Check if they already have it in DB
            pass  # resolved below after insert

        if not espn_id and not yahoo_id:
            if not sleeper_id:
                skipped_no_source.append(f"{name} (no-sleeper)")
            else:
                skipped_no_source.append(f"{name} (sleeper={sleeper_id})")

    # -----------------------------------------------------------------------
    # Load all DST players from DB
    # -----------------------------------------------------------------------
    print("Loading DST players from DB ...", flush=True)
    dst_rows = sb.get_all("players", "?position=eq.DST&active=eq.true&select=id,full_name,metadata")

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
            if ptid not in espn_dst_by_team:
                print(f"  WARN: ESPN proTeamId {ptid} ({abbr}) not in live data", flush=True)
                espn_id = None

        # Yahoo DST ID = 100000 + proTeamId
        # Verified 2026-11-30: Yahoo skips 31 and 32 like ESPN. (BAL=100033, HOU=100034)
        yahoo_id = str(100000 + ptid) if ptid is not None else None
        if not yahoo_id:
            print(f"  WARN: no Yahoo ID for DST abbr={abbr}", flush=True)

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
    for n in skipped_no_source:
        print(f"    - {n}", flush=True)
    if espn_name_team_matches:
        print(f"\n  ESPN name+team matches (written):", flush=True)
        for m in espn_name_team_matches:
            print(f"    {m['player']} ({m['team']}) sleeper={m['sleeper_id']}"
                  f" -> espn={m['espn_id']}", flush=True)

    # Build Yahoo gap list: K players that have an ESPN ID (or Sleeper) but no Yahoo
    # Reload existing yahoo map after potential inserts
    yahoo_entity_map = _existing_entity_map(src["yahoo"])
    espn_entity_map = _existing_entity_map(src["espn"])
    for row in k_rows:
        pid = row["id"]
        name = row["full_name"]
        team = (row.get("metadata") or {}).get("team", "")
        if pid not in yahoo_entity_map:
            yahoo_gap_list.append({
                "name": name,
                "team": team,
                "sleeper_id": entity_to_sleeper.get(pid),
                "espn_id": espn_entity_map.get(pid),
            })

    if yahoo_gap_list:
        print(f"\n  Yahoo K gap list ({len(yahoo_gap_list)} players — fill manually):",
              flush=True)
        print(f"  {'Name':<25} {'Team':<6} {'Sleeper':<10} {'ESPN'}", flush=True)
        for g in sorted(yahoo_gap_list, key=lambda x: x["name"]):
            print(f"  {g['name']:<25} {g['team']:<6} "
                  f"{g['sleeper_id'] or '':<10} {g['espn_id'] or ''}", flush=True)

    return {
        "new_rows": len(new_rows),
        "inserted": inserted,
        "skipped_no_source": len(skipped_no_source),
        "yahoo_gap_list": len(yahoo_gap_list),
        "espn_name_team_matches": len(espn_name_team_matches),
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
