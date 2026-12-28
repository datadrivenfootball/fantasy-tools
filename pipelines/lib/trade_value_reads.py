"""Reads of public.source_trade_values that an index answers (JEG-2047).

A REST read is cancelled at 8 s. Two plain requests on this table can get there:

- `source=eq.X&order=week.desc&limit=1`: no index has week right after source, so it
  reads every row the source ever saved (6,422 pages for FantasyCalc, 2026-12-27).
- `...&order=id&limit=1000`: the ids are random, so Postgres walks the primary key and
  throws away every other source's and week's rows until it has 1,000 (15,932 pages for
  FantasyCalc's week, 28,208 for all of USA Today).

source_trade_values_lookup_idx is (source, scoring, season, week, variant). Both reads
here order by scoring first, which that index gives and the primary key does not.

PostgREST reuses one plan for all values of a request. An equality on qb_slots or bake_id
makes that plan take source_trade_values_bake_version_uidx, where week comes late: it then
walks the source's whole season for every page (21,337 pages, 2026-12-28). Inside or=()
neither can be used that way, so ask with ONE_QB, and for a save with newest_save_rows.

Scorings come from the table, never from a list: one nobody expected, or a null one
(DESC puts it first), is read like the rest. A failed read raises.
"""
from __future__ import annotations

import re
from typing import Any, Callable
from urllib.parse import quote

Read = Callable[[str], list[dict[str, Any]]]  # one request, no paging

# cbs_trade_values has no such index and needs none (8,047 rows, 169 pages, 4 ms).
INDEXED_TABLE = "source_trade_values"
PAGE = 1000  # PostgREST's own cap
SAVE_SIZE = re.compile(r"_n(\d+)$")
ONE_QB = "&or=(qb_slots.is.null,qb_slots.eq.1)"


def _one_qb(rows: list[dict[str, Any]]) -> int:
    return sum(int(r.get("qb_slots") or 1) == 1 for r in rows)


def sized_bake_id(bake_id: str, rows: list[dict[str, Any]]) -> str:
    """`bake_id` ending in the number of 1-QB rows of the save: ..._v1_n565.

    A save takes several requests, so a reader can meet half of one (JEG-2258). The saver
    posts the superflex rows first: once every 1-QB row is there, the whole save is.
    """
    return f"{bake_id}_n{_one_qb(rows)}"


def is_unfinished(bake_id: Any, rows: list[dict[str, Any]]) -> bool:
    """True when `rows`, all that was read of this save, are fewer 1-QB rows than it has.
    A bake_id without a count says nothing, so that save counts as it always did."""
    size = SAVE_SIZE.search(str(bake_id or ""))
    return bool(size) and _one_qb(rows) < int(size.group(1))


def _selecting(params: str, *columns: str) -> str:
    """`params` with `columns` in its select."""
    chosen = re.search(r"[?&]select=([^&]*)", params).group(1).split(",")
    missing = [] if "*" in chosen else [c for c in columns if c not in chosen]
    return params.replace("select=", "select=" + "".join(f"{c}," for c in missing), 1)


def newest_row_per_scoring(read: Read, params: str, season: int) -> list[dict[str, Any]]:
    """One newest-week row for each scoring that has rows matching `params`.

    `params` is the caller's own select and filter with no order or limit. Each request
    takes the last scoring left and the next asks for those before it, until none is
    left. The highest week of these rows is the highest week of all the rows.
    """
    found: list[dict[str, Any]] = []
    before = ""
    while True:
        rows = read(f"{_selecting(params, 'week', 'scoring')}&season=eq.{season}{before}"
                    "&order=scoring.desc,week.desc&limit=1")
        if not rows:
            return found
        row = rows[0]
        if "scoring" not in row or any(row["scoring"] == r["scoring"] for r in found):
            raise SystemExit(f"Fail closed: the newest-week lookup got no new scoring from {row}; "
                             "stopping here could pick an older week.")
        found.append(row)
        before = ("&scoring=not.is.null" if row["scoring"] is None
                  else f"&scoring=lt.{quote(str(row['scoring']), safe='')}")


def _in_or(value: Any) -> str:
    """`value` as it must stand inside or=(): a comma, dot or bracket needs quotes."""
    text = str(value)
    if re.fullmatch(r"\w+", text, re.ASCII):
        return text
    return quote('"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"', safe="")


def _after(row: dict[str, Any]) -> str:
    """The filter for the rows behind `row` in scoring.desc,id order."""
    if row["scoring"] is None:
        return f"&or=(scoring.not.is.null,and(scoring.is.null,id.gt.{row['id']}))"
    value = _in_or(row["scoring"])
    return f"&or=(scoring.lt.{value},and(scoring.eq.{value},id.gt.{row['id']}))"


def read_rows(read: Read, params: str) -> list[dict[str, Any]]:
    """Every row matching `params`, in id order: what `order=id` paging returned.

    Pages run through scoring.desc,id. (scoring, id) is unique, so the next page starts
    right behind the last row, also when a page ends inside a scoring or on its last row.
    Good for one week, or for a source with few rows: a page sorts one scoring's rows.
    """
    params = _selecting(params, "id", "scoring")
    rows: list[dict[str, Any]] = []
    seen: set[Any] = set()
    after = ""
    while True:
        page = read(f"{params}{after}&order=scoring.desc,id&limit={PAGE}")
        ids = {r["id"] for r in page if "id" in r}
        if ids & seen:
            raise SystemExit("Fail closed: a page of source_trade_values repeats rows of the page before it.")
        seen |= ids
        rows.extend(page)
        if len(page) < PAGE:
            return sorted(rows, key=lambda r: str(r.get("id")))  # uuid text sorts as the uuid does
        after = _after(page[-1])


def newest_save_rows(read: Read, params: str) -> list[dict[str, Any]]:
    """The rows of the newest whole save matching `params`, in id order.

    A week holds up to about 30 saves of FantasyCalc and a reader uses one. `params` is the
    caller's own select and filter, already kept to one week. The caller still runs its
    _select_latest_bake on the result and gets what it got from the whole week: an unfinished
    save is returned together with the older ones down to the first whole one, so the rule,
    its warning and its error stay in one place. What only the whole week can settle (a save
    without a bake_id, or two saves with the same newest created_at) is read whole, as before.
    """
    params = _selecting(params, "bake_id", "created_at", "qb_slots")
    lookup = re.sub(r"select=[^&]*", "select=bake_id,created_at", params, count=1)
    if ONE_QB not in lookup:  # superflex rows never pick the save
        lookup += ONE_QB
    rows: list[dict[str, Any]] = []
    skipped = ""
    while True:
        top = read(f"{lookup}{skipped}&order=created_at.desc,bake_id.desc&limit=1")
        if not top:  # no save, or only unfinished ones
            return sorted(rows, key=lambda r: str(r.get("id")))
        bake_id, saved = top[0].get("bake_id"), top[0].get("created_at")
        if bake_id is None or saved is None:
            return read_rows(read, params)
        if any(r.get("bake_id") == bake_id for r in rows):
            raise SystemExit(f"Fail closed: the newest-save lookup returned {bake_id} again after it was skipped.")
        save = read_rows(read, f"{params}&or=(bake_id.eq.{_in_or(bake_id)},created_at.eq.{_in_or(saved)})")
        if {r.get("bake_id") for r in save} != {bake_id}:
            return read_rows(read, params)
        rows += save
        if not is_unfinished(bake_id, save):
            return sorted(rows, key=lambda r: str(r.get("id")))
        skipped += f"&bake_id=isdistinct.{quote(str(bake_id), safe='')}"
