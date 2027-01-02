"""Reviewed position conflicts: a source lists a player at a position we have checked and don't use (JEG-2149).

A name the resolver refuses with position_conflict puts an amber hold on its
source until someone looks. Some conflicts are looked at and stay: CBS prints
fullbacks (Connor Heyward, Max Bredeson, Riley Nowakowski) in its TE table, while ESPN and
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
import logging
from pathlib import Path

from canonical_players import norm_player_name

PATH = Path(__file__).resolve().parents[2] / "config" / "reviewed_position_exceptions.json"

_REQUIRED_KEYS = {"source", "name", "listed_position", "player_key", "our_position", "max_points_per_game"}


def load(path: Path | None = None) -> list[dict]:
    """Return validated entries from the config file.

    On any config error (missing file, invalid JSON, wrong structure, or an
    entry missing a required key) the error is logged as a warning and the
    function returns an empty list so that no exceptions are silenced.
    """
    if path is None:
        path = PATH
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        logging.warning("reviewed_positions: config file not readable (%s): no exceptions apply", exc)
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        logging.warning("reviewed_positions: config file is not valid JSON (%s): no exceptions apply", exc)
        return []
    if not isinstance(data, dict) or not isinstance(data.get("exceptions"), list):
        logging.warning("reviewed_positions: config file has wrong top-level structure: no exceptions apply")
        return []
    entries = []
    for i, entry in enumerate(data["exceptions"]):
        missing = _REQUIRED_KEYS - set(entry if isinstance(entry, dict) else {})
        if missing:
            logging.warning(
                "reviewed_positions: entry %d missing keys %s: entry skipped, no exception applies for it",
                i, sorted(missing),
            )
            continue
        entries.append(entry)
    return entries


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
    """(rows still unresolved, reviewed rows).

    On any unexpected error (e.g. a malformed entry that slipped past load())
    the error is logged and all unresolved rows are returned unchanged so that
    no hold is silently removed.
    """
    try:
        entries = load() if entries is None else entries
        still, reviewed = [], []
        for row in unresolved:
            (reviewed if any(applies(e, source, row, registry) for e in entries) else still).append(row)
        return still, reviewed
    except Exception as exc:  # noqa: BLE001
        logging.warning("reviewed_positions: unexpected error in split (%s): all unresolved rows kept", exc)
        return list(unresolved), []
