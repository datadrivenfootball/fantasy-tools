#!/usr/bin/env python3
"""JEG-502: add active NFL players missing from public.players.

Every players.json row ties back to the canonical players table (JEG-438).
The active NFL universe (pipelines/lib/nfl_universe.py, from the Sleeper
identity base) holds players the table has never seen: undrafted rookies,
practice-squad call-ups, late signings. This step inserts them so the bake
can give them a row under a real player_key.

Rules (additive only: an existing row is never updated, re-keyed or removed):
  - A universe player gets a row only when the bake's own resolver
    (resolve(name, pos), then a unique skill-position name) finds no
    players-table row for him, and no row already carries his Sleeper id
    (metadata.sleeper_id).
  - Skipped, never guessed: a name the table already holds at a skill
    position (a new namesake would make position-less lookups of the
    existing player ambiguous), two missing players sharing one name, and
    (JEG-1351) a Sleeper id that data/inputs/sleeper_projection_idmap.csv
    already ties, through gsis with status matched, to an existing row: the
    name differs (Sleeper "Nyheim Miller-Hines", "Jody Fortson", "Mitch
    Tinsley") but it is the same person, so a new row would be a duplicate.
    All are listed in the output for review. Names are compared without
    accents (JEG-2217: "Trebor Peña" got a second row beside 3224 "Trebor
    Pena"). A player who reaches a row that way takes it only under
    nfl_universe.refused_accent_ties(), the bake's rule too; otherwise he is
    listed, never inserted.
  - player_key is the table's identity column (GENERATED ALWAYS): the
    database assigns it; rows go in Sleeper-id order. full_name is Sleeper's
    spelling; metadata carries sleeper_id, team and the source.

Runs in sleeper-identity-refresh.yml after the base is refreshed (main only).

Usage: python3 pipelines/sync_sleeper_players.py [--write] [--base P]
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))
from canonical_players import (  # noqa: E402
    accent_free_form, load_registry, sleeper_key, SKILL_POSITIONS,
)
import nfl_universe  # noqa: E402

BASE = ROOT / "data" / "inputs" / "sleeper_identity_base.json"
IDMAP = ROOT / "data" / "inputs" / "sleeper_projection_idmap.csv"
SOURCE = "sleeper-identity-refresh (JEG-502)"
_STALE_ABBR = {"LAR": "LA", "JAC": "JAX", "STL": "LA", "OAK": "LV", "SD": "LAC"}


def load_idmap_keys(path: Path = IDMAP) -> dict[str, int]:
    """{sleeper_id: player_key} for idmap rows with status matched (JEG-949:
    exact ids only, sleeper_id -> gsis -> public.players)."""
    if not path.exists():
        return {}
    out = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r.get("status") == "matched" and str(r.get("player_key") or "").isdigit():
                out[str(r["sleeper_id"])] = int(r["player_key"])
    return out


def plan(base: dict, registry, known_sleeper_ids: set[str], team_ids: dict[str, str],
         idmap_keys: dict[str, int] | None = None) -> dict:
    """{"insert": [row, ...], "skipped": [{sleeper_id, name, pos, reason}, ...]}."""
    idmap_keys = idmap_keys or {}
    universe = nfl_universe.active_universe(base)
    refused = nfl_universe.refused_accent_ties(base, registry, idmap_keys)
    missing = {sid: rec for sid, rec in universe.items() if sid in refused or (
        sid not in known_sleeper_ids and sleeper_key(rec["name"], rec["pos"], registry) is None)}
    names: dict[str, list[str]] = {}
    for sid, rec in missing.items():
        names.setdefault(accent_free_form(rec["name"]), []).append(sid)
    skill_names = {accent_free_form(e["full_name"]) for e in registry.by_key.values()
                   if e["position"] in SKILL_POSITIONS}
    insert, skipped = [], []
    for sid in sorted(missing, key=lambda s: (len(s), s)):
        rec = missing[sid]
        norm = accent_free_form(rec["name"])
        reason = None
        linked = idmap_keys.get(sid)
        if linked is not None and linked in registry.by_key:
            reason = (f"the Sleeper id is tied by gsis to player_key {linked} "
                      f"({registry.by_key[linked]['full_name']}) in sleeper_projection_idmap.csv")
        elif sid in refused:
            reason = refused[sid]
        elif norm in skill_names:
            reason = "the players table already has a skill-position player with this name"
        elif len(names[norm]) > 1:
            reason = "two missing players share this name"
        if reason:
            skipped.append({"sleeper_id": sid, "name": rec["name"], "pos": rec["pos"], "reason": reason})
            continue
        team = rec["team"]
        insert.append({
            "full_name": rec["name"],
            "position": rec["pos"],
            "active": True,
            "team_id": team_ids.get(team) if team else None,
            "metadata": {"sleeper_id": sid, "team": team or None, "source": SOURCE,
                         "roster_status": rec["roster_status"]},
        })
    return {"insert": insert, "skipped": skipped, "n_universe": len(universe), "n_missing": len(missing)}


REFRESH_POSITIONS = ("K",)


def plan_team_refresh(base: dict, players: list[dict], team_ids: dict[str, str],
                      positions=REFRESH_POSITIONS) -> list[dict]:
    """JEG-1757: patches for existing rows whose metadata.team is stale.

    The insert path above never touches an existing row, and the universe
    excludes K, so a kicker who changed teams kept his old team. For each
    players row at a refreshed position that carries metadata.sleeper_id, a
    Sleeper team that differs from metadata.team is written (team_id too,
    when the team is known). A Sleeper entry with no team (free agent or
    missing) never overwrites a team. Other metadata keys are kept.
    """
    by_sid = base.get("by_sleeper_id") or {}
    out = []
    for r in players:
        meta = dict(r.get("metadata") or {})
        sid = str(meta.get("sleeper_id") or "")
        if r.get("position") not in positions or sid not in by_sid:
            continue
        team = nfl_universe.board_team(by_sid[sid].get("team"))
        if not team or team == meta.get("team"):
            continue
        meta["team"] = team
        patch = {"metadata": meta}
        if team in team_ids:
            patch["team_id"] = team_ids[team]
        out.append({"player_key": r["player_key"], "name": r.get("full_name"),
                    "old_team": (r.get("metadata") or {}).get("team"), "new_team": team,
                    "patch": patch})
    return out


def _team_ids(sb) -> dict[str, str]:
    out = {}
    for t in sorted(sb.get_all("teams", "?select=id,abbreviation&abbreviation=not.is.null"),
                    key=lambda t: str(t["id"])):
        abbr = (t.get("abbreviation") or "").strip().upper()
        if abbr and abbr not in _STALE_ABBR and abbr not in out:
            out[abbr] = t["id"]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", type=Path, default=BASE)
    ap.add_argument("--write", action="store_true", help="insert (default: dry run)")
    args = ap.parse_args(argv)
    import sbclient  # noqa: PLC0415 -- gh_sbclient shim in CI
    base = json.loads(args.base.read_text(encoding="utf-8"))
    registry = load_registry()
    known = {str(r["sleeper_id"]) for r in sb_get_sleeper_ids(sbclient)}
    result = plan(base, registry, known, _team_ids(sbclient), load_idmap_keys())
    print(f"universe {result['n_universe']}, not on the players table {result['n_missing']}: "
          f"insert {len(result['insert'])}, skipped {len(result['skipped'])}")
    for s in result["skipped"]:
        print(f"  skipped {s['name']} ({s['pos']}, sleeper {s['sleeper_id']}): {s['reason']}")
    for r in result["insert"][:10]:
        print(f"  + {r['full_name']} {r['position']} {r['metadata']['team']}")
    team_ids = _team_ids(sbclient)
    players = sbclient.get_all("players", "?select=player_key,full_name,position,metadata"
                                          "&metadata->>sleeper_id=not.is.null")
    refresh = plan_team_refresh(base, players, team_ids)
    print(f"team refresh ({'/'.join(REFRESH_POSITIONS)}): {len(refresh)} stale")
    for u in refresh:
        print(f"  ~ {u['name']} {u['old_team']} -> {u['new_team']}")
    if args.write:
        for u in refresh:
            sbclient.patch("players", u["patch"], f"?player_key=eq.{u['player_key']}")
    if args.write and result["insert"]:
        made = sbclient.post("players", result["insert"],
                             params="?select=player_key,full_name,position") or []
        print(f"inserted {len(made)} players: " + ", ".join(
            f"{m['player_key']} {m['full_name']} ({m['position']})" for m in made))
    elif not args.write:
        print("dry run: nothing written")
    return 0


def sb_get_sleeper_ids(sb) -> list[dict]:
    return sb.get_all("players", "?select=sleeper_id:metadata->>sleeper_id&metadata->>sleeper_id=not.is.null")


if __name__ == "__main__":
    sys.exit(main())
