"""The newest saved week of a trade chart, read through an index (JEG-2047).

No index of public.source_trade_values has week right after source, so
`source=eq.X&order=week.desc&limit=1` reads every row the source ever saved: 6,422
pages for FantasyCalc on 2026-12-27, seconds when they are not in memory, against a
limit of 8 s for a REST read. source_trade_values_lookup_idx is (source, scoring,
season, week, variant): within one season, ordered by scoring and then week, the
first row is one step into it.
"""
from __future__ import annotations

from typing import Any, Callable
from urllib.parse import quote

# The table that has that index. cbs_trade_values has none like it and needs none
# (8,047 rows, 169 pages, 4 ms).
INDEXED_TABLE = "source_trade_values"


def newest_row_per_scoring(
    read: Callable[[str], list[dict[str, Any]]], params: str, season: int
) -> list[dict[str, Any]]:
    """One newest-week row for each scoring that has rows matching `params`.

    `params` is the caller's own filter with no order or limit; its select must
    include week and scoring. Each read takes the last scoring left and the next one
    asks for those before it, until none is left. So the scorings come from the table,
    not from a list here: one nobody expected, or a null one (DESC puts it first),
    counts like the rest, and the highest week of these rows is the highest week of
    all the rows. A failed read raises; it never ends the walk early.
    """
    found: list[dict[str, Any]] = []
    before = ""
    while True:
        rows = read(f"{params}&season=eq.{season}{before}&order=scoring.desc,week.desc&limit=1")
        if not rows:
            return found
        row = rows[0]
        if "scoring" not in row or any(row["scoring"] == r["scoring"] for r in found):
            raise SystemExit(f"Fail closed: the newest-week lookup got no new scoring from {row}; "
                             "stopping here could pick an older week.")
        found.append(row)
        before = ("&scoring=not.is.null" if row["scoring"] is None
                  else f"&scoring=lt.{quote(str(row['scoring']), safe='')}")
