"""Reviewed position conflicts: a source lists a player at a position we have checked and don't use (JEG-2149).

A name the resolver refuses with position_conflict puts an amber hold on its
source until someone looks. Some conflicts are looked at and stay: CBS prints
fullbacks Connor Heyward and Max Bredeson in its TE table, while ESPN and
Sleeper have them at RB, and the position is ESPN's or Sleeper's (Jeremy,
2026-10-12, JEG-539). config/reviewed_position_exceptions.json records those.

This never resolves a name and never stores a row. It only tells the fidelity
pulse that a refusal is already reviewed. An entry covers one source, one name,
one listed position and one player_key, and stops applying (the amber comes
back) when:
  - our position for the player is no longer the one reviewed,
  - another active player has the name, or
  - the source prints more than max_points_per_game in any column, or no
    games: a bigger number could move DDF Value, where a refused row counts 0
    (JEG-2103). The page prints rest-of-season totals, so a limit on the total
    would loosen as games run out: 10 points is 3.3 a game with 3 games left
    and 10 a game with 1 left.
"""

from __future__ import annotations

import json
from pathlib import Path

from canonical_players import norm_player_name

PATH = Path(__file__).resolve().parents[2] / "config" / "reviewed_position_exceptions.json"


def load(path: Path = PATH) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["exceptions"]


def applies(entry: dict, source: str, row: dict, registry) -> bool:
    """`row` is a pulse unresolved row: {name, pos, reason, gp, values: {column: printed total}}."""
    norm = norm_player_name(row["name"])
    if (row.get("reason") != "position_conflict" or entry["source"] != source
            or norm_player_name(entry["name"]) != norm
            or entry["listed_position"] != (row.get("pos") or "").upper()):
        return False
    active = [(c["player_key"], c["position"]) for c in registry.by_norm.get(norm, []) if c["active"]]
    if active != [(entry["player_key"], entry["our_position"])]:
        return False
    games = float(row.get("gp") or 0)
    return games > 0 and all(float(v) / games <= entry["max_points_per_game"] for v in row["values"].values())


def split(source: str, unresolved: list[dict], registry, entries: list[dict] | None = None) -> tuple[list, list]:
    """(rows still unresolved, reviewed rows)."""
    entries = load() if entries is None else entries
    still, reviewed = [], []
    for row in unresolved:
        (reviewed if any(applies(e, source, row, registry) for e in entries) else still).append(row)
    return still, reviewed
