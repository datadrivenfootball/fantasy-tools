#!/usr/bin/env python3
"""Fail-closed check on the ESPN CSV the daily anchor bake is about to commit.

rebuild-chain.yml (bake_players=true) downloads the CSV the latest ESPN scrape
uploaded and copies it over data/inputs/espn_projections.csv, the input of
bake_players.py and the chain's ESPN DDF legs. This refuses a CSV that is not
the snapshot Supabase holds as latest (an older artifact, a scrape whose save
failed), is not in the shape the bake reads, or is too small to be a real pull.
The date alone can't tell two pulls of one day apart (the Mac and GitHub each keep
their own file), so the numbers must equal the saved rows too (JEG-2145). Columns
the table drops (team, eligible, espn_projected_games) can't be compared.

Exit 0 when clean; non-zero with every problem printed otherwise.
"""
from __future__ import annotations

import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

REQUIRED_COLUMNS = ("player", "player_norm", "pos", "team", "has_espn_projection",
                    "eligible", "r_pass_yds", "r_pass_tds", "r_rush_yds",
                    "r_rush_tds", "r_receptions", "r_rec_yds", "r_rec_tds",
                    "ros_half_ppr", "espn_snapshot_date")
MIN_ROWS = 100  # the scrape's own floor (espn-supabase-sync.yml)

# Per-position player-count floors.  From 61 dates (2026-09-30 – 2026-12-23):
#   QB low 76 median 82 | RB low 122 median 159
#   WR low 188 median 245 | TE low 109 median 132
# Floors are set well below each observed low (JEG-2104).
ROW_FLOORS = {"QB": 65, "RB": 100, "WR": 150, "TE": 90}

# The numbers save_espn_cbs_references.py stores as they are in the CSV (double precision, no rounding).
NUMBER_COLUMNS = ("ros_half_ppr", "r_pass_yds", "r_pass_tds", "r_rush_yds", "r_rush_tds",
                  "r_receptions", "r_rec_yds", "r_rec_tds")
# CSV players the save may leave out because no player_key resolves. In 88 saves sampled from
# 2026-10-04 to 2026-12-24 it left out none, except 2 on 2026-10-09.
MAX_NOT_SAVED = 5


def csv_problems(header, rows, db_vintage):
    """Problems with an ESPN CSV (header + row dicts) against Supabase's latest date."""
    missing = [c for c in REQUIRED_COLUMNS if c not in (header or ())]
    if missing:
        return [f"missing columns: {missing}"]
    problems = []
    if len(rows) < MIN_ROWS:
        problems.append(f"only {len(rows)} rows (floor {MIN_ROWS})")
    for pos, floor in ROW_FLOORS.items():
        n = sum(1 for r in rows if (r.get("pos") or "").strip() == pos)
        if n < floor:
            problems.append(f"{pos}: only {n} rows (floor {floor})")
    dates = {(r.get("espn_snapshot_date") or "").strip() for r in rows}
    if len(dates) != 1 or "" in dates:
        problems.append(f"espn_snapshot_date is not one unanimous date: {sorted(dates)[:5]}")
    elif db_vintage is None:
        problems.append("Supabase espn_season_projections has no snapshot date")
    elif next(iter(dates)) != str(db_vintage):
        problems.append(f"CSV vintage {next(iter(dates))} != Supabase latest "
                        f"espn_snapshot_date {db_vintage}")
    if not any(str(r.get("eligible")).strip().lower() == "true" for r in rows):
        problems.append("no eligible rows")
    return problems


def _numbers(row):
    out = []
    for col in NUMBER_COLUMNS:
        try:
            out.append(round(float(row.get(col)), 6))
        except (TypeError, ValueError):
            out.append(None)
    return tuple(out)


def content_problems(rows, saved):
    """Problems with the CSV's numbers against the rows Supabase holds for its date.

    Matched on player_norm, which the save copies from the CSV. A label can name two
    players, so each label's rows are compared as a set, in any order.
    """
    ours, theirs = defaultdict(Counter), defaultdict(Counter)
    for r in rows:
        numbers = _numbers(r)
        projected = str(r.get("has_espn_projection")).strip().lower() in ("true", "1", "yes")
        if projected and numbers[0] is not None:  # the save skips the others
            ours[r["player_norm"]][numbers] += 1
    for r in saved:
        theirs[r["player_norm"]][_numbers(r)] += 1

    differ, not_saved, not_in_csv = [], [], []
    for name in sorted(set(ours) | set(theirs)):
        a = list((ours[name] - theirs[name]).elements())
        b = list((theirs[name] - ours[name]).elements())
        pairs = min(len(a), len(b))
        differ += [(name, x, y) for x, y in zip(a, b)]
        not_saved += [name] * (len(a) - pairs)
        not_in_csv += [name] * (len(b) - pairs)

    problems = []
    if differ:
        differ.sort(key=lambda d: -abs((d[1][0] or 0) - (d[2][0] or 0)))
        examples = []
        for name, x, y in differ[:3]:
            i = next(i for i in range(len(x)) if x[i] != y[i])
            examples.append(f"{name} {NUMBER_COLUMNS[i]} {x[i]} (Supabase {y[i]})")
        problems.append(f"{len(differ)} players' numbers differ from Supabase's rows for the same date: "
                        + "; ".join(examples))
    # No allowance here: the save deletes stored players its CSV lacks, then checks the row count.
    if not_in_csv:
        problems.append(f"{len(not_in_csv)} players Supabase holds are not in the CSV: {not_in_csv[:5]}")
    if len(not_saved) > MAX_NOT_SAVED:
        problems.append(f"{len(not_saved)} CSV players are not in Supabase (limit {MAX_NOT_SAVED}): "
                        f"{not_saved[:5]}")
    elif not_saved:
        print(f"note: CSV players the save left out: {not_saved}")
    return problems


def supabase_latest_vintage():
    import sbclient  # noqa: PLC0415 - env-shimmed client (gh_sbclient.py)
    rows = sbclient.get(  # get_all ignores limit
        "espn_season_projections",
        "?select=espn_snapshot_date&espn_snapshot_date=not.is.null&order=espn_snapshot_date.desc&limit=1")
    return str(rows[0]["espn_snapshot_date"]) if rows else None


def supabase_rows(vintage):
    import sbclient  # noqa: PLC0415 - env-shimmed client (gh_sbclient.py)
    return sbclient.get_all(  # pages past PostgREST's 1000-row cap
        "espn_season_projections",
        f"?select=player_norm,{','.join(NUMBER_COLUMNS)}&espn_snapshot_date=eq.{vintage}")


def is_newest_save(path):
    """Whether a CSV holds the newest set Supabase has (date and numbers); None when either can't be read."""
    try:
        with Path(path).open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        vintage = supabase_latest_vintage()
        if not rows or not vintage:
            return None
        return {r.get("espn_snapshot_date") for r in rows} == {vintage} and not content_problems(rows, supabase_rows(vintage))
    except Exception as e:  # noqa: BLE001 - unknown is an answer (lib/final_week.py)
        print(f"::warning title=final-week::ESPN's CSV not compared with its newest save ({type(e).__name__})", file=sys.stderr)
        return None


def main(argv):
    if len(argv) != 2:
        print("usage: check_espn_bake_csv.py <espn_projections.csv>", file=sys.stderr)
        return 2
    with Path(argv[1]).open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        header = reader.fieldnames
    vintage = supabase_latest_vintage()
    problems = csv_problems(header, rows, vintage) or content_problems(rows, supabase_rows(vintage))
    for p in problems:
        print(f"FAIL-CLOSED: {p}", file=sys.stderr)
    if not problems:
        print(f"ESPN CSV ok: {len(rows)} rows, vintage {rows[0]['espn_snapshot_date']} "
              "(date and numbers match Supabase latest)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
