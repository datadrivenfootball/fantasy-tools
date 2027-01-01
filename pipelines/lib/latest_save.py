"""One snapshot date = one save (GAP-RAZZBALL-CHART-BEHIND-STORED, 2026-10-09).

Razzball re-saves the same snapshot date in place when the
publisher updates the same day: the saver upserts on (player_key, date). A
player the publisher dropped between two saves keeps its row from the earlier
save, so the stored date mixes two pulls: on 2026-10-08 Kaytron Allen and
Emari Demercado (19:26 save) sat beside the 03:25 save's 688 rows, the saver's
own count check failed (690 vs 688) after the upsert had already landed, and
the chain imported all 690 under the new snapshot id.

Every row of one save carries the save's single ``pulled_at``, so the newest
save is the rows with the newest ``pulled_at``; older rows are superseded.

A player missing from the newest save keeps his last number for CARRY_DAYS days
(JEG-2174, Jeremy 2026-12-24, Razzball only): ``carried_rows`` below. The import,
the saved weeks and the fidelity pulse all call it, so they agree on who is carried.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
try:
    from .timestamps import parse_iso_timestamp  # any package path: lib.x or pipelines.lib.x
except ImportError:  # pipelines/lib itself on sys.path (flat import)
    from timestamps import parse_iso_timestamp
from typing import Any


def _ts(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return parse_iso_timestamp(str(value))
    except ValueError:
        return None


def latest_save_rows(rows: list[dict], stamp_key: str = "pulled_at") -> tuple[list[dict], list[dict]]:
    """(rows of the newest save, superseded rows) for one snapshot date.

    Rows without a readable stamp are superseded when any row has one; when
    none has one (rows saved before the stamp existed), nothing is dropped.
    """
    stamps = [_ts(r.get(stamp_key)) for r in rows]
    known = [s for s in stamps if s is not None]
    if not known:
        return list(rows), []
    newest = max(known)
    keep, dropped = [], []
    for row, stamp in zip(rows, stamps):
        (keep if stamp == newest else dropped).append(row)
    return keep, dropped


# JEG-2174 (Jeremy, 2026-12-24, "Razzball only"): how many calendar days after his
# last listing a player Razzball dropped keeps that number. From the next day he is
# unlisted and counts 0. Measured against Razzball's own newest date, never the clock.
CARRY_DAYS = 3
RAZZBALL_DATE = "razzball_snapshot_date"


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _key(row: dict) -> str | None:
    key = row.get("player_key")
    return None if key is None or isinstance(key, bool) else str(key).strip() or None


def _name_pos(row: dict) -> tuple[str, str] | None:
    name, pos = row.get("player_norm"), row.get("pos")
    return (str(name), str(pos)) if name and pos else None


def carry_filter(listed: list[dict], newest: str, date_key: str = RAZZBALL_DATE) -> str:
    """The PostgREST filter for the rows of the CARRY_DAYS days before `newest` whose
    player `listed` does not have: a few dozen rows, not the days' full lists (JEG-793)."""
    first = (date.fromisoformat(str(newest)[:10]) - timedelta(days=CARRY_DAYS)).isoformat()
    keys = sorted({k for k in map(_key, listed) if k and k.isdigit()}, key=int)
    return (f"&{date_key}=gte.{first}&{date_key}=lt.{str(newest)[:10]}"
            + (f"&player_key=not.in.({','.join(keys)})" if keys else ""))


def carried_rows(listed: list[dict], earlier: list[dict], newest: str,
                 date_key: str = RAZZBALL_DATE) -> list[dict]:
    """The players `listed` (the newest save) no longer has, on their last number.

    `earlier` holds any older rows: the same date's superseded rows and the dates
    before it. A player is carried when his last row is 0 to CARRY_DAYS days older
    than `newest`; the copy says so in ``carried_from``. A player `listed` has under
    his key, or under the same name and position with another key (one man re-keyed),
    is on the list now and is never carried. A man re-keyed and then dropped is carried
    once, on the later of his two rows (the later date, then the later save).
    """
    top = _day(newest)
    if top is None:
        return []
    here = {_key(r) for r in listed}
    here_names = {_name_pos(r) for r in listed} - {None}
    last: dict[Any, tuple[tuple, dict]] = {}
    for row in earlier:
        key, day = _key(row), _day(row.get(date_key))
        if key is None or day is None or key in here or _name_pos(row) in here_names:
            continue
        if not 0 <= (top - day).days <= CARRY_DAYS:
            continue
        saved = _ts(row.get("pulled_at"))
        rank = (day, saved.timestamp() if saved else 0.0, key)
        if key not in last or rank > last[key][0]:
            last[key] = (rank, row)
    men: dict[Any, tuple[tuple, dict]] = {}
    for key, (rank, row) in last.items():
        man = _name_pos(row) or key
        if man not in men or rank > men[man][0]:
            men[man] = (rank, row)
    return [{**row, "carried_from": rank[0].isoformat()}
            for rank, row in sorted(men.values(), key=lambda kept: kept[0][2])]
