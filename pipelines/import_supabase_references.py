#!/usr/bin/env python3
"""Import scraped trade-value references from Supabase into versioned snapshots.

Stage 1 of the repo import chain: Supabase -> data/raw/sources/.

All seven dashboard sources (fantasycalc, usatoday, fantasypros, espn, cbs, cbsros,
razzball) are DB-backed. The big three read public.source_trade_values
(variant='as_published' only -- that is the source's own scraped value;
'bias_adjusted' is our fitted calibration and is never imported here).
ESPN reads public.espn_season_projections and CBS reads
public.cbs_trade_values (their tables were DDL'd 2026-09-22 and loaded by
pipelines/save_espn_cbs_references.py -- stage 1b closed). CBS ROS reads
public.cbs_ros_projections (DDL'd 2026-10-01 via the browser SQL editor,
loaded by pipelines/save_cbsros_references.py).

Snapshots use schema "trade-value-source-snapshot-v1" -- the SAME record shape
as pipelines/import_source_snapshot.py, so the downstream
match -> reference -> section chain works unchanged. (cbsros is the exception:
its snapshot keeps the native "trade-value-cbsros-snapshot-v1" shape because
its production chain is snapshot -> DDF leg -> section, never the generic
match chain.) Normalization helpers
(parse_float, parse_int, normalize_scoring, first_value, slug) are imported
from that module rather than duplicated.

Every snapshot is content-vintage-stamped and written to
data/raw/sources/<source>/<content-vintage>/snapshot.json with a
snapshot-manifest.json sidecar. Pull time is recorded as pull time and is
never presented as vintage.

Provenance migration: the espn/cbs snapshots that were stamped from FILE
caches (save_gap='no-supabase-table-stage1b') are superseded by the DB-backed
imports. When a stamped snapshot exists for the same (source, vintage) but
the new import's provenance (supabase_table / from_file / save_gap) differs,
the old pair is archived under <vintage-dir>/_superseded/<timestamp>/ and the
new pair is stamped with manifest["supersedes"] recording the old sha. Same
provenance with different bytes still fails closed -- a stamped snapshot is
never silently replaced.

Fail-closed guards (each negative-tested in tests/test_supabase_import.py):
  - unknown source name (ECR/Vegas can never sneak in)
  - source resolves to zero rows (never writes an empty snapshot)
  - content vintage undeterminable (NULL source_content_date AND no week/file vintage)
  - stamped snapshot exists with different bytes under the SAME provenance
    (no silent overwrite)
  - non-numeric player_key or non-numeric/non-null value -> review_rows, never guessed/zero-filled
  - fantasypros: ECR-flavored rows excluded even if the table filter is widened
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = ROOT / "data" / "raw" / "sources"
MANIFEST_SCHEMA = "trade-value-source-manifest-v1"
SUPABASE_TABLE = "public.source_trade_values"
SUPABASE_SKILL_BIN = os.environ.get(
    "SUPABASE_FOOTBALL_SIGNAL_BIN",
    os.path.expanduser("~/workspace/skills/supabase-football-signal/bin"),
)

sys.path.insert(0, str(ROOT / "pipelines"))
from import_source_snapshot import (  # noqa: E402
    SCHEMA,
    first_value,
    normalize_scoring,
    parse_float,
    parse_int,
    slug,
    utc_now,
)
from lib import final_week  # noqa: E402
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))

DB_SOURCES = ("fantasycalc", "usatoday", "fantasypros", "espn", "cbs", "cbsros", "razzball")
DASHBOARD_SOURCES = DB_SOURCES

# Supabase table per source. The big three share public.source_trade_values;
# ESPN and CBS have their own reference tables (stage 1b closed 2026-09-22).
# CBS ROS has its own projections table (wired 2026-10-01); Razzball likewise (JEG-18).
SOURCE_TABLES = {
    "fantasycalc": "public.source_trade_values",
    "usatoday": "public.source_trade_values",
    "fantasypros": "public.source_trade_values",
    "espn": "public.espn_season_projections",
    "cbs": "public.cbs_trade_values",
    "cbsros": "public.cbs_ros_projections",
    "razzball": "public.razzball_projections",
}

# Sources that must never be importable here, even if someone names them.
HARD_EXCLUSIONS = ("ecr", "vegas", "prediction_markets", "prediction-markets")

# Repo reference-level scoring vocabulary: ppr/half_ppr/standard (the fixture
# maps these onto full/half/standard at the comparison stage).
REPO_SCORING_OVERRIDES = {"full": "ppr"}


def repo_scoring(raw: Any) -> str | None:
    """Map a source scoring label onto the repo reference vocabulary."""
    normalized = normalize_scoring(raw)
    if normalized is None:
        return None
    return REPO_SCORING_OVERRIDES.get(normalized, normalized)


def is_ecr_flavored(source_name: Any) -> bool:
    """Backstop: any source string smelling of ECR is excluded, always."""
    return "ecr" in str(source_name or "").lower()


def check_source(source: str) -> str:
    name = str(source or "").strip().lower()
    if name in HARD_EXCLUSIONS or is_ecr_flavored(name):
        raise SystemExit(
            f"Refusing to import '{source}': not a dashboard trade-value source "
            f"(hard exclusions: ECR, Vegas, prediction markets)."
        )
    if name not in DASHBOARD_SOURCES:
        raise SystemExit(
            f"Unknown source '{source}'. Importable dashboard sources: "
            f"{', '.join(DASHBOARD_SOURCES)}."
        )
    return name


# ---------------------------------------------------------------------------
# Supabase access (read-only). Module-level callables so tests can inject
# recorded fixtures without touching the network.
# ---------------------------------------------------------------------------

def _default_supabase_rows(table: str, params: str) -> list[dict[str, Any]]:
    if SUPABASE_SKILL_BIN not in sys.path:
        sys.path.insert(0, SUPABASE_SKILL_BIN)
    from sbclient import get, get_all  # noqa: E402

    # A read that names its own limit= is one page (get_all drops limit= and
    # pages through everything); the latest-week lookup relies on this.
    if "limit=" in params:
        rows = get(table, params)
    else:
        rows = get_all(table, params=params)
    if not isinstance(rows, list):
        raise SystemExit(f"Unexpected Supabase response for {table}: {type(rows)}")
    return [row for row in rows if isinstance(row, dict)]


def _default_player_names(keys: list[int]) -> dict[int, str]:
    """Resolve canonical full_name for numeric player_keys via the players table."""
    if SUPABASE_SKILL_BIN not in sys.path:
        sys.path.insert(0, SUPABASE_SKILL_BIN)
    from sbclient import get_all  # noqa: E402

    names: dict[int, str] = {}
    for start in range(0, len(keys), 500):
        chunk = keys[start : start + 500]
        in_list = ",".join(str(key) for key in chunk)
        rows = get_all("players", params=f"?select=player_key,full_name&player_key=in.({in_list})")
        for row in rows:
            key = row.get("player_key")
            name = row.get("full_name")
            if isinstance(key, int) and name:
                names[key] = str(name)
    return names


def _default_player_positions(keys: list[int]) -> dict[int, str]:
    """Resolve canonical position for numeric player_keys via the players table.

    The players table carries position but no team column, so pos comes from
    here (canonical) while team comes from the repo fixture players.json map
    (see fixture_pos_team). Documented choice: canonical position from the
    naming-authority table; team from the fixture map.
    """
    if SUPABASE_SKILL_BIN not in sys.path:
        sys.path.insert(0, SUPABASE_SKILL_BIN)
    from sbclient import get_all  # noqa: E402

    positions: dict[int, str] = {}
    for start in range(0, len(keys), 500):
        chunk = keys[start : start + 500]
        in_list = ",".join(str(key) for key in chunk)
        rows = get_all("players", params=f"?select=player_key,position&player_key=in.({in_list})")
        for row in rows:
            key = row.get("player_key")
            pos = str(row.get("position") or "").strip().upper() or None
            if isinstance(key, int) and pos:
                positions[key] = pos
    return positions


def fixture_pos_team() -> dict[int, tuple[str | None, str | None]]:
    """player_key -> (pos, team) from the repo fixture players.json.

    Fallback for fields the Supabase players table does not carry (team).
    Pos is taken from the players table (canonical) when available.
    """
    payload = json.loads((ROOT / "data" / "fixtures" / "current" / "players.json").read_text(encoding="utf-8"))
    out: dict[int, tuple[str | None, str | None]] = {}
    for row in payload.get("players", []):
        key = row.get("player_key")
        if isinstance(key, int) and not isinstance(key, bool):
            out[key] = (
                str(row.get("pos") or "").strip().upper() or None,
                str(row.get("team") or "").strip().upper() or None,
            )
    return out


fetch_supabase_rows: Callable[[str, str], list[dict[str, Any]]] = _default_supabase_rows
fetch_player_names: Callable[[list[int]], dict[int, str]] = _default_player_names
fetch_player_positions: Callable[[list[int]], dict[int, str]] = _default_player_positions


def _rel_to_root(path: Path) -> str:
    """Repo-relative path when under the repo tree, absolute otherwise."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Row normalization -> v1 snapshot record shape
# ---------------------------------------------------------------------------

def canonical_player_key(raw: Any) -> int | None:
    """Numeric player_key only. Anything else is unresolved, never guessed."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    text = str(raw or "").strip()
    if text.isdigit():
        return int(text)
    return None


def normalize_db_row(row: dict[str, Any], names: dict[int, str]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Return (clean_row, review_row); exactly one is not None."""
    key = canonical_player_key(row.get("player_key"))
    if key is None:
        return None, {
            "reason": "non_numeric_player_key",
            "player_key_raw": row.get("player_key"),
            "player_norm": row.get("player_norm"),
            "value_raw": row.get("value"),
        }
    name = names.get(key)
    if not name:
        return None, {
            "reason": "unresolved_player_key",
            "player_key": key,
            "player_norm": row.get("player_norm"),
            "value_raw": row.get("value"),
        }
    value = parse_float(row.get("value"))
    if value is None:
        return None, {
            "reason": "missing_or_non_numeric_value",
            "player_key": key,
            "player_name": name,
            "value_raw": row.get("value"),
        }
    teams = parse_int(row.get("league_teams"))
    clean = {
        "player_name": name,
        "value": value,
        "pos": str(row.get("position") or "").strip() or None,
        "team": str(row.get("team") or "").strip() or None,
        "scoring": repo_scoring(row.get("scoring")),
        "teams": teams,
        "source_player_id": key,
        # Carried alongside value: the source's scraped native before any
        # reindexing. Downstream stages ignore unknown keys; this one is for
        # review/copy and for the manifest's provenance note.
        "native_value": parse_float(row.get("native_value")),
    }
    return clean, None


def derive_db_vintage(rows: list[dict[str, Any]], *, date_column: str = "source_content_date") -> tuple[str, str, int | None]:
    """Return (content_vintage, derivation_note, week_or_none).

    The date column (source_content_date, or espn_snapshot_date for ESPN) is
    the honest vintage when the source publishes one. FantasyCalc and CBS
    carry no date by design -- their week column IS the vintage. Multiple
    distinct dates or weeks fail closed: one stamp, one vintage.
    """
    dates = sorted({str(r.get(date_column)) for r in rows if r.get(date_column)})
    weeks = sorted({r.get("week") for r in rows if r.get("week") not in (None, "")})
    if len(dates) > 1:
        raise SystemExit(f"Fail closed: mixed source_content_date values {dates}; cannot stamp one vintage.")
    if len(weeks) > 1:
        raise SystemExit(f"Fail closed: mixed week values {weeks}; cannot stamp one vintage.")
    if dates:
        return dates[0], f"{date_column} (unanimous across {len(rows)} rows)", None
    if weeks:
        week = weeks[0]
        return f"Week {week}", (
            f"week column ({date_column} is NULL by design for this source; "
            "a weekly snapshot, not a dated publication)"
        ), (int(week) if str(week).isdigit() else None)
    raise SystemExit(
        "Fail closed: content vintage undeterminable "
        "(source_content_date is NULL and no week/file vintage available). "
        "A vintage-less snapshot would reset freshness; refusing to write one."
    )


def latest_week_param(table: str, params: str) -> str:
    """`&week=eq.<N>` for the newest 1-QB week of this read, looked up server-side.

    GAP-IMPORTER-ALL-WEEKS (2026-10-08): the weekly tables keep every week and
    every bake, so an unscoped read grows all season (FantasyCalc bakes ~585
    rows per pull, up to ~4 a day). One `limit=1` row picks the week, and the
    full read is filtered to it. _select_latest_week still runs on the result,
    so the selection is unchanged. Superflex rows (qb_slots = 2) never pick
    the week (split_qb_slots: NULL counts as 1). Returns "" when no row
    carries a week (the unscoped read and its fail-closed paths are kept).
    """
    probe = params.replace("select=*", "select=week,qb_slots", 1)
    top = fetch_supabase_rows(
        table,
        f"{probe}&week=not.is.null&or=(qb_slots.is.null,qb_slots.eq.1)"
        "&order=week.desc&limit=1",
    )
    weeks = [
        r.get("week") for r in top
        if r.get("week") is not None and parse_int(r.get("qb_slots")) in (None, 1)
    ]
    return f"&week=eq.{max(weeks)}" if weeks else ""


def latest_date_param(table: str, date_key: str) -> str:
    """`&<date_key>=eq.<newest>` looked up server-side (JEG-793 egress trim).

    The snapshot tables (ESPN, CBS ROS, Razzball) keep every dated save, but
    the importer only ever uses the newest snapshot date
    (_select_latest_snapshot_date still runs on the result, so the selection
    is unchanged). Captures dated after the season's last counted week are saved
    but never selected (JEG-2109, lib/final_week.py). One limit=1 row picks the date; NULL dates never win
    (order=desc sorts NULLs first, so they are filtered). Returns "" when no
    row carries a date: the unscoped read and its fail-closed paths are kept.
    """
    top = fetch_supabase_rows(
        table, f"?select={date_key}&{date_key}=not.is.null{final_week.date_cap(date_key)}"
               f"&order={date_key}.desc&limit=1"
    )
    dates = [r.get(date_key) for r in top if r.get(date_key)]
    return f"&{date_key}=eq.{max(dates)}" if dates else ""


def sealed_rows(sealed: dict[str, Any], date_key: str) -> list[dict[str, Any]]:
    """The kept rows under the snapshot's own date and week, for the vintage: each kept row has the date of its save."""
    return [{**r, date_key: sealed["vintage"], "source_content_date": None, "week": sealed["table_week"], "pulled_at": None}
            for r in sealed["rows"]]


def late_listed(review_rows: list[dict[str, Any]]) -> int:
    """Players the newest save lists and this snapshot leaves out on purpose (final_week_rows below)."""
    return sum(r["reason"] == "first_listed_after_kickoff" for r in review_rows)


def final_week_rows(source: str, rows: list[dict[str, Any]], day: str | None, final, *, table: str, date_key: str,
                    columns: tuple[str, ...], team_of: dict, table_week=None, review_rows: list) -> list[dict[str, Any]]:
    """The save's rows, with every team past its last counted kickoff on its last number from before it
    (JEG-2109, lib/final_week.py). Before that week, and without a FinalWeek, `rows` as they are.
    review_rows: gets the players the source first listed after their team's kickoff, who have no number from before it."""
    if final is None or not final.active or day is None:
        return rows
    final.load_kickoffs(fetch_supabase_rows)
    earlier: list[dict[str, Any]] = []
    if final.entry(source) is None and any(final.locked(t) for t in final.doc["kickoffs"]):
        earlier = fetch_supabase_rows(table, f"?select={','.join(columns)}&{date_key}=gte.{final_week.week_start()}"
                                             + final_week.date_cap(date_key))
    out, none = final.choose(source, rows, team_of=team_of, earlier=earlier, date_key=date_key)
    n = sum(1 for r in out if r.get(final_week.KEPT))
    if n or none:
        print(f"{table}: {n} players on their last number before their team's Week {final_week.LAST_COUNTED_WEEK} "
              f"game; {len(none)} first listed after it, so without a number {none[:20]} (JEG-2109)")
    review_rows += [{"reason": "first_listed_after_kickoff", "player_key": k} for k in none]
    final.keep(source, out, day, columns=columns, team_of=team_of, table_week=table_week)
    return out


def _select_latest_week(
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int | None]:
    """Scope a multi-week table read to the latest week present.

    The dashboard tables accumulate one row-set per published week ("prior
    weeks are retained"); a snapshot must still represent exactly one
    content vintage, so the import deterministically selects the latest
    week. This never blends vintages: rows from older weeks are excluded,
    not merged. Mixed dates *within* the selected week still fail closed
    in derive_db_vintage (genuine ambiguity). Rows carrying no week at all
    fall through unscoped to the old fail-closed path.
    """
    weeks = sorted({r.get("week") for r in rows if r.get("week") is not None})
    if not weeks:
        return rows, None
    latest = weeks[-1]
    return [r for r in rows if r.get("week") == latest], latest


def _select_latest_bake(
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], str | None]:
    """Scope one week's rows to a single bake version. Never blend bakes.

    Week-versioning practice (Jeremy 2026-10-02): a week may hold multiple
    immutable bakes (re-ingests of revised publisher content). A snapshot
    must represent exactly one of them, so the import deterministically
    selects the latest bake: greatest max(created_at) across the bake's
    rows, tie-broken by greatest bake_id for determinism. Older bakes are
    retained in the table as the audit trail; they are excluded, not merged.
    Fail-closed when no row carries created_at -- recency would be a guess.
    Rows with bake_id NULL (pre-versioning writes) form their own bake and
    lose to any timestamped bake.
    """
    bakes: dict[Any, list[dict[str, Any]]] = {}
    for r in rows:
        bakes.setdefault(r.get("bake_id"), []).append(r)
    if len(bakes) == 1:
        return rows, next(iter(bakes))
    stamps = {
        b: [r.get("created_at") for r in rs if r.get("created_at")]
        for b, rs in bakes.items()
    }
    if not any(stamps.values()):
        raise SystemExit(
            "Fail closed: multiple bakes present but no created_at on any "
            "row; cannot determine the latest bake without guessing."
        )
    best = max(
        bakes,
        key=lambda b: (max(stamps[b]) if stamps[b] else "", str(b or "")),
    )
    return bakes[best], best


def _select_latest_snapshot_date(
    rows: list[dict[str, Any]], *, date_key: str
) -> tuple[list[dict[str, Any]], str | None]:
    """Scope a multi-vintage table read to the latest snapshot date present.

    Same contract as _select_latest_week, for tables (ESPN) whose vintage
    is a snapshot date rather than a designated week.
    """
    dates = sorted({r.get(date_key) for r in rows if r.get(date_key)})
    if not dates:
        return rows, None
    latest = dates[-1]
    return [r for r in rows if r.get(date_key) == latest], latest


def unanimous_source_url(rows: list[dict[str, Any]]) -> str | None:
    """The article URL the selected rows were priced from (GAP-SOURCE-URL-WEEK2).

    One bake is one pull of one article, so its rows agree. None when no row
    carries one (sources without an article, rows saved before 2026-10-08) or
    when they disagree (never pick one of two URLs).
    """
    urls = {str(r.get("source_url")) for r in rows if r.get("source_url")}
    return next(iter(urls)) if len(urls) == 1 else None


def vintage_dir_slug(content_vintage: str) -> str:
    return slug(content_vintage)


# GAP-SUPERFLEX-PUBLISHER-VALUES: the trade-value tables hold the publisher's
# own superflex / 2-QB values as qb_slots = 2 rows beside the 1-QB rows
# (qb_slots = 1, the column default). They are a separate grain: the 1-QB
# snapshot never sees them (one (player, scoring) per row, or the matcher
# would review every QB as a duplicate), and they never pick the week or the
# bake. They ride along as `superflex_rows` priced from the SAME week and
# bake as the 1-QB rows (one publication), and the chain carries them to the
# fixture as `native_superflex` (build_comparison_source_section).
SUPERFLEX_QB_SLOTS = 2


def split_qb_slots(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """-> (1-QB rows, superflex rows). qb_slots NULL/absent counts as 1 (the
    column default); any other value is neither and is left out."""
    one_qb: list[dict[str, Any]] = []
    superflex: list[dict[str, Any]] = []
    for row in rows:
        slots = parse_int(row.get("qb_slots"))
        if slots in (None, 1):
            one_qb.append(row)
        elif slots == SUPERFLEX_QB_SLOTS:
            superflex.append(row)
    return one_qb, superflex


def scope_superflex_rows(
    rows: list[dict[str, Any]], *, week: Any, bake_id: Any
) -> list[dict[str, Any]]:
    """The superflex rows of the 1-QB snapshot's own week and bake.

    Never another bake's: a superflex column from an older publication would
    sit beside this week's 1-QB values. A bake with no superflex rows yields
    none (the engine then derives superflex from the 1-QB values)."""
    return [r for r in rows if r.get("week") == week and r.get("bake_id") == bake_id]


# JEG-480: save_usatoday_references stores a published player the save-time
# reindex cannot price (no ESPN anchor pair, e.g. Tyreek Hill week 5) with
# value NULL and the published native_value. The chain prices every chart
# from native_value (build_comparison_source_section), so such a row is
# priced by its native_value here instead of going to review, like the
# superflex rows below. Other sources keep the strict rule.
# JEG-512: save_fantasycalc_references calls the same apply_reindex, so it
# stores the same NULL-value rows (Tyreek Hill, bake fcwk5_2026-10-09t1705);
# left strict, they went to review and import health held FantasyCalc.
NATIVE_PRICED_SOURCES = ("usatoday", "fantasycalc")


def native_priced(source: str, row: dict[str, Any]) -> dict[str, Any]:
    """`row`, with value = native_value when `source` stores unanchored rows
    with a NULL value and the row has a numeric native_value."""
    if (source in NATIVE_PRICED_SOURCES and parse_float(row.get("value")) is None
            and parse_float(row.get("native_value")) is not None):
        return dict(row, value=row.get("native_value"))
    return row


def normalize_superflex_rows(
    rows: list[dict[str, Any]], names: dict[int, str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Clean/review superflex rows like the 1-QB rows, priced by native_value.

    The `value` column of a superflex row is NULL for the reindexed savers
    (the chart-scale reindex is defined against the 1-QB ESPN anchor only), so
    the published number in native_value is the value; the chain reads
    native_value for every row anyway."""
    clean: list[dict[str, Any]] = []
    review: list[dict[str, Any]] = []
    for row in rows:
        priced = dict(row, value=row.get("native_value"))
        row_clean, row_review = normalize_db_row(priced, names)
        if row_clean is not None:
            row_clean["qb_slots"] = SUPERFLEX_QB_SLOTS
            clean.append(row_clean)
        else:
            review.append({**row_review, "qb_slots": SUPERFLEX_QB_SLOTS})
    return clean, review


def attach_superflex(
    snapshot: dict[str, Any], clean: list[dict[str, Any]], review: list[dict[str, Any]]
) -> str:
    """Add the superflex keys to a snapshot only when there are any (a source
    without superflex rows keeps byte-identical snapshots). -> filter note."""
    if not clean and not review:
        return ""
    snapshot["superflex_rows"] = clean
    snapshot["superflex_review_rows"] = review
    return (
        f"; superflex (qb_slots=2) rows of the same week and bake carried apart "
        f"as superflex_rows ({len(clean)} clean, {len(review)} review)"
    )


def build_db_snapshot(source: str, final=None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Pull a DB-backed source and return (snapshot, manifest_fields)."""
    if source in ("fantasycalc", "usatoday", "fantasypros"):
        return build_source_trade_values_snapshot(source)
    if source == "espn":
        return build_espn_snapshot()
    if source == "cbs":
        return build_cbs_snapshot()
    if source == "cbsros":
        return build_cbsros_snapshot(final)
    if source == "razzball":
        return build_razzball_snapshot(final)
    raise SystemExit(f"No DB importer defined for source '{source}'")  # unreachable


def build_source_trade_values_snapshot(source: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """The big three: public.source_trade_values, variant='as_published' only."""
    params = f"?select=*&source=eq.{source}&variant=eq.as_published"
    params += latest_week_param("source_trade_values", params)
    raw_rows = fetch_supabase_rows("source_trade_values", params)

    # ECR backstop: the SQL filter names the source, but even if it is widened
    # later, anything ECR-flavored is dropped here and can never be imported.
    ecr_dropped = [r for r in raw_rows if is_ecr_flavored(r.get("source"))]
    rows = [r for r in raw_rows if not is_ecr_flavored(r.get("source"))]
    if not rows:
        raise SystemExit(
            f"Fail closed: source '{source}' resolved to zero usable rows "
            f"({len(ecr_dropped)} ECR-flavored rows dropped). Never writing an empty snapshot."
        )

    # GAP-SUPERFLEX-PUBLISHER-VALUES: qb_slots = 2 rows are a separate grain.
    rows, superflex_all = split_qb_slots(rows)
    if not rows:
        raise SystemExit(
            f"Fail closed: source '{source}' has no 1-QB (qb_slots = 1) rows. "
            "Never writing an empty snapshot."
        )

    # Multi-week tables: prior weeks are retained, but the snapshot is one
    # vintage -- select the latest week deterministically (never blended).
    rows, scoped_week = _select_latest_week(rows)
    week_scope_note = (
        f" import scoped to latest week present (week={scoped_week})"
        if scoped_week is not None else ""
    )

    # Multi-bake weeks: prior bakes are retained, but the snapshot is one
    # bake -- select the latest bake deterministically (never blended).
    rows, scoped_bake = _select_latest_bake(rows)
    bake_scope_note = (
        f" scoped to latest bake present (bake_id={scoped_bake})"
        if scoped_bake is not None else ""
    )
    superflex_rows = scope_superflex_rows(
        superflex_all, week=rows[0].get("week"), bake_id=rows[0].get("bake_id"))

    content_vintage, vintage_note, week = derive_db_vintage(rows)

    keys = sorted({k for k in (canonical_player_key(r.get("player_key"))
                               for r in rows + superflex_rows) if k is not None})
    names = fetch_player_names(keys)

    clean_rows: list[dict[str, Any]] = []
    review_rows: list[dict[str, Any]] = []
    for row in rows:
        clean, review = normalize_db_row(native_priced(source, row), names)
        if clean is not None:
            clean_rows.append(clean)
        else:
            review_rows.append(review)
    if not clean_rows:
        raise SystemExit(
            f"Fail closed: source '{source}' resolved to zero clean rows "
            f"({len(review_rows)} in review). Never writing an empty snapshot."
        )

    pulled_values = sorted({str(r.get("pulled_at")) for r in rows if r.get("pulled_at")})
    fetched_at = pulled_values[-1] if pulled_values else utc_now()
    teams_values = {r.get("teams") for r in clean_rows}
    default_teams = next(iter(teams_values)) if len(teams_values) == 1 else None

    snapshot = {
        "schema": SCHEMA,
        "source": source,
        "fetched_at": fetched_at,
        "source_url": unanimous_source_url(rows),
        "default_scoring": None,  # mixed scorings carried per row
        "default_teams": default_teams,
        "row_count": len(clean_rows),
        "rows": clean_rows,
        # Additive extension to the v1 schema: rows that failed import
        # validation, inspectable in place. The matcher only reads rows[].
        "review_rows": review_rows,
        "review_count": len(review_rows),
    }
    superflex_note = attach_superflex(snapshot, *normalize_superflex_rows(superflex_rows, names))
    manifest_fields = {
        "supabase_table": SUPABASE_TABLE,
        "from_file": None,
        "filter": (
            f"select=*&source=eq.{source}&variant=eq.as_published "
            f"(as_published only: the source's own scraped value); "
            f"python backstop dropped {len(ecr_dropped)} ECR-flavored row(s)"
            f"{week_scope_note}{bake_scope_note}{superflex_note}"
        ),
        "content_vintage": content_vintage,
        "content_vintage_derived_from": vintage_note,
        # Dated sources (usatoday/fantasypros) derive a date vintage, so
        # derive_db_vintage returns no week; the designated week is the
        # scoped week (unanimous across the selected rows). The health gate
        # scopes its table re-query to this week.
        "week_designated": week if week is not None else scoped_week,
        "save_gap": None,
        "fetched_at_note": "snapshot.fetched_at is the table's pulled_at (pull time), not content vintage",
    }
    return snapshot, manifest_fields


def build_espn_snapshot() -> tuple[dict[str, Any], dict[str, Any]]:
    """ESPN: public.espn_season_projections.

    The table stores per-player ROS stat projections verbatim; the snapshot
    carries ros_half_ppr as the row value with scoring='half_ppr' throughout
    (the same shape the old file-backed import produced).
    pos comes from the canonical players table; team from the repo fixture
    players.json map (public.players carries no team column) -- documented
    in fixture_pos_team.
    """
    rows = fetch_supabase_rows(
        "espn_season_projections",
        "?select=*" + latest_date_param("espn_season_projections", "espn_snapshot_date"),
    )
    if not rows:
        raise SystemExit(
            "Fail closed: source 'espn' resolved to zero rows in "
            "public.espn_season_projections. Never writing an empty snapshot."
        )

    # Multi-vintage tables: the snapshot is one vintage -- select the latest
    # snapshot date deterministically (never blended). (The save currently
    # upserts in place so only one date is present; this is defense in depth.)
    rows, scoped_date = _select_latest_snapshot_date(rows, date_key="espn_snapshot_date")
    date_scope_note = (
        f" import scoped to latest snapshot date present ({scoped_date})"
        if scoped_date is not None else ""
    )

    content_vintage, vintage_note, table_week = derive_db_vintage(rows, date_column="espn_snapshot_date")

    keys = sorted({k for k in (canonical_player_key(r.get("player_key")) for r in rows) if k is not None})
    names = fetch_player_names(keys)
    positions = fetch_player_positions(keys)
    fixture_map = fixture_pos_team()

    clean_rows: list[dict[str, Any]] = []
    review_rows: list[dict[str, Any]] = []
    for row in rows:
        key = canonical_player_key(row.get("player_key"))
        name = names.get(key) if key is not None else None
        value = parse_float(row.get("ros_half_ppr"))
        if key is None:
            review_rows.append(
                {
                    "reason": "non_numeric_player_key",
                    "player_key_raw": row.get("player_key"),
                    "player_norm": row.get("player_norm"),
                }
            )
            continue
        if not name:
            review_rows.append(
                {
                    "reason": "unresolved_player_key",
                    "player_key": key,
                    "player_norm": row.get("player_norm"),
                }
            )
            continue
        if value is None:
            review_rows.append(
                {
                    "reason": "missing_or_non_numeric_value",
                    "player_key": key,
                    "player_name": name,
                    "value_raw": row.get("ros_half_ppr"),
                }
            )
            continue
        fixture_pos, fixture_team = fixture_map.get(key, (None, None))
        clean_rows.append(
            {
                "player_name": name,
                "value": value,
                "pos": positions.get(key) or fixture_pos,
                "team": fixture_team,
                "scoring": "half_ppr",
                "teams": 12,
                "source_player_id": key,
                "native_value": value,
            }
        )
    if not clean_rows:
        raise SystemExit(
            f"Fail closed: source 'espn' resolved to zero clean rows "
            f"({len(review_rows)} in review). Never writing an empty snapshot."
        )

    pulled_values = sorted({str(r.get("pulled_at")) for r in rows if r.get("pulled_at")})
    fetched_at = pulled_values[-1] if pulled_values else utc_now()

    snapshot = {
        "schema": SCHEMA,
        "source": "espn",
        "fetched_at": fetched_at,
        "source_url": None,
        "default_scoring": "half_ppr",
        "default_teams": 12,
        "row_count": len(clean_rows),
        "rows": clean_rows,
        "review_rows": review_rows,
        "review_count": len(review_rows),
    }
    manifest_fields = {
        "supabase_table": SOURCE_TABLES["espn"],
        "from_file": None,
        "filter": (
            "public.espn_season_projections (latest snapshot date); value=ros_half_ppr "
            "(Mike Clay ROS half-PPR points); pos from public.players.position, "
            "team from the repo fixture players.json map (players carries no team)"
            f"{date_scope_note}"
        ),
        "content_vintage": content_vintage,
        "content_vintage_derived_from": vintage_note,
        # week_designated stays None for ESPN: the health gate must judge the
        # DATED vintage (daily rule), not the designated week. The table week
        # is recorded as table_week for transparency.
        "week_designated": None,
        "table_week": table_week,
        "save_gap": None,
        "fetched_at_note": "snapshot.fetched_at is the table's pulled_at (pull time), not content vintage",
    }
    return snapshot, manifest_fields


def build_cbs_snapshot() -> tuple[dict[str, Any], dict[str, Any]]:
    """CBS: public.cbs_trade_values (source='cbs', variant='as_published').

    Same grain as public.source_trade_values, so the generic row path is
    reused. QB rows were saved one-per-scoring with the published 1QB-4 value
    (IMPLIED: CBS publishes no per-scoring QB split -- see
    save_espn_cbs_references.py); they flow into the standard/half_ppr/ppr
    combos exactly like the live fixture's cbs section.
    """
    params = "?select=*&source=eq.cbs&variant=eq.as_published"
    params += latest_week_param("cbs_trade_values", params)
    rows = fetch_supabase_rows("cbs_trade_values", params)
    ecr_dropped = [r for r in rows if is_ecr_flavored(r.get("source"))]
    rows = [r for r in rows if not is_ecr_flavored(r.get("source"))]
    if not rows:
        raise SystemExit(
            f"Fail closed: source 'cbs' resolved to zero usable rows "
            f"({len(ecr_dropped)} ECR-flavored rows dropped). Never writing an empty snapshot."
        )

    # GAP-SUPERFLEX-PUBLISHER-VALUES: the 2QB column's qb_slots = 2 rows are
    # a separate grain (see split_qb_slots).
    rows, superflex_all = split_qb_slots(rows)
    if not rows:
        raise SystemExit(
            "Fail closed: source 'cbs' has no 1-QB (qb_slots = 1) rows. "
            "Never writing an empty snapshot."
        )

    # Multi-week tables: prior weeks are retained, but the snapshot is one
    # vintage -- select the latest week deterministically (never blended).
    rows, scoped_week = _select_latest_week(rows)
    week_scope_note = (
        f" import scoped to latest week present (week={scoped_week})"
        if scoped_week is not None else ""
    )

    # Single-bake scoping: CBS weeks are versioned (GAP-CBS-WEEK-OVERWRITE,
    # 2026-10-08), so a revised week holds several bakes; read the latest.
    rows, scoped_bake = _select_latest_bake(rows)
    superflex_rows = scope_superflex_rows(
        superflex_all, week=rows[0].get("week"), bake_id=rows[0].get("bake_id"))

    content_vintage, vintage_note, week = derive_db_vintage(rows)

    keys = sorted({k for k in (canonical_player_key(r.get("player_key"))
                               for r in rows + superflex_rows) if k is not None})
    names = fetch_player_names(keys)

    clean_rows: list[dict[str, Any]] = []
    review_rows: list[dict[str, Any]] = []
    for row in rows:
        clean, review = normalize_db_row(row, names)
        if clean is not None:
            clean_rows.append(clean)
        else:
            review_rows.append(review)
    if not clean_rows:
        raise SystemExit(
            f"Fail closed: source 'cbs' resolved to zero clean rows "
            f"({len(review_rows)} in review). Never writing an empty snapshot."
        )

    pulled_values = sorted({str(r.get("pulled_at")) for r in rows if r.get("pulled_at")})
    fetched_at = pulled_values[-1] if pulled_values else utc_now()
    teams_values = {r.get("teams") for r in clean_rows}
    default_teams = next(iter(teams_values)) if len(teams_values) == 1 else None

    snapshot = {
        "schema": SCHEMA,
        "source": "cbs",
        "fetched_at": fetched_at,
        "source_url": unanimous_source_url(rows),
        "default_scoring": None,  # mixed scorings carried per row
        "default_teams": default_teams,
        "row_count": len(clean_rows),
        "rows": clean_rows,
        "review_rows": review_rows,
        "review_count": len(review_rows),
    }
    superflex_note = attach_superflex(snapshot, *normalize_superflex_rows(superflex_rows, names))
    manifest_fields = {
        "supabase_table": SOURCE_TABLES["cbs"],
        "from_file": None,
        "filter": (
            "select=*&source=eq.cbs&variant=eq.as_published "
            "(as_published only: the chart's own scraped numbers); "
            "QB rows IMPLIED: CBS publishes one 1QB-4 column with no per-scoring "
            "split, so the 1QB-4 value is stored once per scoring "
            "(standard/half_ppr/ppr) -- the live fixture's cbs convention; "
            f"python backstop dropped {len(ecr_dropped)} ECR-flavored row(s)"
            f"{week_scope_note}"
            f"{f' scoped to latest bake present (bake_id={scoped_bake})' if scoped_bake else ''}"
            f"{superflex_note}"
        ),
        "content_vintage": content_vintage,
        "content_vintage_derived_from": vintage_note,
        "week_designated": week,
        "save_gap": None,
        "fetched_at_note": "snapshot.fetched_at is the table's pulled_at (pull time), not content vintage",
    }
    return snapshot, manifest_fields


# The columns a row kept from an earlier capture needs (JEG-2109); no raw_stats (JEG-793).
CBSROS_KEEP_COLS = ("player_key", "player_norm", "gp", "ros_standard", "ros_half_ppr", "ros_ppr",
                    "per_game_standard", "per_game_half_ppr", "per_game_ppr", "receptions",
                    "cbs_snapshot_date", "pulled_at")


def build_cbsros_snapshot(final=None) -> tuple[dict[str, Any], dict[str, Any]]:
    """CBS ROS: public.cbs_ros_projections -> NATIVE snapshot shape.

    cbsros does NOT go through the generic match -> reference -> section ->
    quantile-reindex chain. Its production pipeline is snapshot -> 12 DDF legs
    (build_cbsros_ddf_leg.py) -> section, and the DDF leg reads the snapshot's
    NATIVE shape: schema "trade-value-cbsros-snapshot-v1" with top-level
    vintage_date and rows carrying ros_standard / ros_half_ppr / ros_ppr,
    per_game_*, gp, player_norm, pos, team. Emitting the generic comparison
    shape here would silently break the DDF leg (it fail-closes on a missing
    vintage_date), so this builder reconstructs the native shape from the
    Supabase table verbatim -- the same fields the scraper wrote.
    pos comes from the canonical players table; team from the repo fixture
    players.json map (public.players carries no team column) -- documented
    in fixture_pos_team.
    """
    # JEG-2109: after the season's cutoff the rows the site already has, whatever the store holds.
    sealed = final.sealed("cbsros") if final else None
    rows = sealed_rows(sealed, "cbs_snapshot_date") if sealed else fetch_supabase_rows(
        "cbs_ros_projections",
        "?select=*" + latest_date_param("cbs_ros_projections", "cbs_snapshot_date"),
    )
    if not rows:
        raise SystemExit(
            "Fail closed: source 'cbsros' resolved to zero rows in "
            "public.cbs_ros_projections. Never writing an empty snapshot."
        )

    # Multi-vintage tables: the snapshot is one vintage -- select the latest
    # snapshot date deterministically (never blended).
    rows, scoped_date = _select_latest_snapshot_date(rows, date_key="cbs_snapshot_date")
    date_scope_note = (
        f" import scoped to latest snapshot date present ({scoped_date})"
        if scoped_date is not None else ""
    )

    content_vintage, vintage_note, table_week = derive_db_vintage(rows, date_column="cbs_snapshot_date")
    fixture_map = fixture_pos_team()
    review_rows: list[dict[str, Any]] = []
    rows = sealed["rows"] if sealed else final_week_rows(
        "cbsros", rows, scoped_date, final, table="cbs_ros_projections", date_key="cbs_snapshot_date",
        columns=CBSROS_KEEP_COLS, team_of={k: v[1] for k, v in fixture_map.items()}, table_week=table_week,
        review_rows=review_rows)

    keys = sorted({k for k in (canonical_player_key(r.get("player_key")) for r in rows) if k is not None})
    names = fetch_player_names(keys)
    positions = fetch_player_positions(keys)

    clean_rows: list[dict[str, Any]] = []
    for row in rows:
        key = canonical_player_key(row.get("player_key"))
        name = names.get(key) if key is not None else None
        if key is None:
            review_rows.append(
                {
                    "reason": "non_numeric_player_key",
                    "player_key_raw": row.get("player_key"),
                    "player_norm": row.get("player_norm"),
                }
            )
            continue
        if not name:
            review_rows.append(
                {
                    "reason": "unresolved_player_key",
                    "player_key": key,
                    "player_norm": row.get("player_norm"),
                }
            )
            continue
        fixture_pos, fixture_team = fixture_map.get(key, (None, None))
        pos = positions.get(key) or fixture_pos
        if not pos:
            review_rows.append(
                {
                    "reason": "missing_pos",
                    "player_key": key,
                    "player_name": name,
                    "player_norm": row.get("player_norm"),
                }
            )
            continue
        # The DDF leg builds all three scorings' legs from per_game_*; a row
        # missing any per-game value cannot price every leg, so review it here
        # rather than letting the leg stage drop it silently per-scoring.
        per_game = {
            s: parse_float(row.get(f"per_game_{s}"))
            for s in ("standard", "half_ppr", "ppr")
        }
        if any(v is None for v in per_game.values()):
            review_rows.append(
                {
                    "reason": "missing_or_non_numeric_per_game",
                    "player_key": key,
                    "player_name": name,
                    "per_game_raw": {
                        s: row.get(f"per_game_{s}") for s in ("standard", "half_ppr", "ppr")
                    },
                }
            )
            continue
        clean_rows.append(
            {
                "player_key": key,
                "player_name": name,
                "player_norm": row.get("player_norm"),
                "pos": pos,
                "team": fixture_team,
                "gp": parse_float(row.get("gp")),
                "ros_standard": parse_float(row.get("ros_standard")),
                "ros_half_ppr": parse_float(row.get("ros_half_ppr")),
                "ros_ppr": parse_float(row.get("ros_ppr")),
                "per_game_standard": per_game["standard"],
                "per_game_half_ppr": per_game["half_ppr"],
                "per_game_ppr": per_game["ppr"],
                "receptions": parse_float(row.get("receptions")),
                "raw_stats": row.get("raw_stats"),
                **{k: row[k] for k in ("kept_from", "listed") if k in row},
            }
        )
    if not clean_rows:
        raise SystemExit(
            f"Fail closed: source 'cbsros' resolved to zero clean rows "
            f"({len(review_rows)} in review). Never writing an empty snapshot."
        )

    by_pos: dict[str, int] = {}
    for r in clean_rows:
        by_pos[r["pos"]] = by_pos.get(r["pos"], 0) + 1

    snapshot = {
        "schema": "trade-value-cbsros-snapshot-v1",
        "source": "cbsros",
        # The DDF leg (build_cbsros_ddf_leg.py) fail-closes without this.
        "vintage_date": scoped_date,
        "rows": clean_rows,
        "review_rows": review_rows,
        "summary": {
            "n_rows": len(clean_rows),
            "n_review": len(review_rows),
            "by_pos": by_pos,
        },
        "scoring_note": (
            "CBS publishes nonppr ROS totals only. half_ppr / ppr are CBS fpts "
            "+ 0.5/1.0 per reception (reception points are the only scoring "
            "difference). per_game_* = ROS / gp."
        ),
        # row_count / review_count are read by the manifest stamper; the health gate compares them with the table.
        "row_count": sum(map(final_week.is_listed, clean_rows)) + late_listed(review_rows),
        "review_count": len(review_rows),
    }
    manifest_fields = {
        "supabase_table": SOURCE_TABLES["cbsros"],
        "from_file": None,
        "filter": (
            "public.cbs_ros_projections (latest snapshot date); native CBS ROS "
            "shape (ros_*/per_game_*/gp/receptions/raw_stats verbatim); pos from "
            "public.players.position, team from the repo fixture players.json "
            "map (players carries no team)"
            f"{date_scope_note}"
        ),
        "content_vintage": content_vintage,
        "content_vintage_derived_from": vintage_note,
        # week_designated stays None for cbsros: the health gate must judge the
        # DATED vintage (daily rule), not the designated week. The table week
        # is recorded as table_week for transparency.
        "week_designated": None,
        "table_week": table_week,
        "save_gap": None,
        "fetched_at_note": "no fetched_at on the native cbsros shape; content vintage is the table's cbs_snapshot_date",
    }
    return snapshot, manifest_fields


# The columns a carried row needs: identity and the published per-game rates. No
# raw_stats, which is most of a row's bytes (JEG-793).
RAZZBALL_CARRY_COLS = ("player_key", "player_norm", "pos", "team", "health", "games_reported",
                       "per_game_standard", "per_game_half_ppr", "per_game_ppr",
                       "razzball_snapshot_date", "pulled_at")


def build_razzball_snapshot(final=None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Razzball: public.razzball_projections -> NATIVE snapshot shape (JEG-18).

    Like cbsros, Razzball does not go through the generic match chain. Its
    production pipeline is snapshot -> 12 DDF legs (build_razzball_ddf_leg.py)
    -> section, and the leg reads the snapshot's NATIVE rows: top-level
    vintage_date, and per row player_name / player_norm / pos / team plus the
    published per-game columns rz_std_ppg / rz_half_ppr_ppg / rz_ppr_ppg.
    This rebuilds exactly that: the per-game columns come back from
    per_game_standard / per_game_half_ppr / per_game_ppr, and every other
    original row field comes back from raw_stats verbatim, so a file-built and a
    DB-rebuilt snapshot carry the same values.

    JEG-2174: a player the newest save no longer lists keeps his last number for
    CARRY_DAYS days (lib/latest_save.py). His row says ``carried_from``, the date
    Razzball last listed him. ``row_count`` and ``summary`` count listed rows only.
    """
    sealed = final.sealed("razzball") if final else None  # JEG-2109, as CBS rest of season above
    rows = sealed_rows(sealed, "razzball_snapshot_date") if sealed else fetch_supabase_rows(
        "razzball_projections",
        "?select=*" + latest_date_param("razzball_projections", "razzball_snapshot_date"),
    )
    if not rows:
        raise SystemExit(
            "Fail closed: source 'razzball' resolved to zero rows in "
            "public.razzball_projections. Never writing an empty snapshot."
        )
    rows, scoped_date = _select_latest_snapshot_date(rows, date_key="razzball_snapshot_date")
    # GAP-RAZZBALL-CHART-BEHIND-STORED: a date re-saved in place keeps rows of
    # players the publisher dropped since; only the newest save is the snapshot.
    from latest_save import carried_rows, carry_filter, latest_save_rows  # noqa: PLC0415
    rows, superseded = latest_save_rows(rows)
    date_scope_note = (
        f" import scoped to latest snapshot date present ({scoped_date})"
        if scoped_date is not None else ""
    )
    content_vintage, vintage_note, table_week = derive_db_vintage(
        rows, date_column="razzball_snapshot_date"
    )
    # JEG-2174, after the vintage: a carried row never dates the snapshot.
    if scoped_date is not None and not sealed:
        before = fetch_supabase_rows(
            "razzball_projections",
            f"?select={','.join(RAZZBALL_CARRY_COLS)}{carry_filter(rows, scoped_date)}",
        )
        rows = rows + carried_rows(rows, superseded + before, scoped_date)
    fixture_map = fixture_pos_team()
    review_rows: list[dict[str, Any]] = []
    rows = sealed["rows"] if sealed else final_week_rows(
        "razzball", rows, scoped_date, final, table="razzball_projections", date_key="razzball_snapshot_date",
        columns=RAZZBALL_CARRY_COLS, team_of={k: v[1] for k, v in fixture_map.items()}, table_week=table_week,
        review_rows=review_rows)

    keys = sorted({k for k in (canonical_player_key(r.get("player_key")) for r in rows) if k is not None})
    names = fetch_player_names(keys)
    positions = fetch_player_positions(keys)

    per_game_cols = (
        ("rz_std_ppg", "per_game_standard"),
        ("rz_half_ppr_ppg", "per_game_half_ppr"),
        ("rz_ppr_ppg", "per_game_ppr"),
    )
    clean_rows: list[dict[str, Any]] = []
    for row in rows:
        key = canonical_player_key(row.get("player_key"))
        if key is None:
            review_rows.append(
                {
                    "reason": "non_numeric_player_key",
                    "player_key_raw": row.get("player_key"),
                    "player_norm": row.get("player_norm"),
                }
            )
            continue
        name = names.get(key)
        if not name:
            review_rows.append(
                {"reason": "unresolved_player_key", "player_key": key, "player_norm": row.get("player_norm")}
            )
            continue
        fixture_pos, fixture_team = fixture_map.get(key, (None, None))
        # Razzball's own position label (stored in the table from the snapshot) wins over
        # public.players.position: the DDF leg was built with it, and 9 fringe players
        # differ between the two (e.g. RB vs TE). Using the canonical position here would
        # move them between positional pools depending on which path built the snapshot.
        pos = row.get("pos") or positions.get(key) or fixture_pos
        if not pos:
            review_rows.append(
                {"reason": "missing_pos", "player_key": key, "player_name": name,
                 "player_norm": row.get("player_norm")}
            )
            continue
        # The leg builds all three scorings from the per-game columns; a row
        # missing any of them cannot price every leg, so review it here rather
        # than letting the leg stage drop it silently per scoring.
        per_game = {out: parse_float(row.get(col)) for out, col in per_game_cols}
        if any(v is None for v in per_game.values()):
            review_rows.append(
                {
                    "reason": "missing_or_non_numeric_per_game",
                    "player_key": key,
                    "player_name": name,
                    "per_game_raw": {col: row.get(col) for _, col in per_game_cols},
                }
            )
            continue
        raw_stats = row.get("raw_stats") if isinstance(row.get("raw_stats"), dict) else {}
        clean_rows.append(
            {
                **raw_stats,
                # The saver's verified identity: bake_players.py prices the
                # browser's Razzball (rz_ppg) by this key, never re-resolving
                # the name (GAP-RAZZBALL-SUFFIX-POOL).
                "player_key": key,
                "player_name": name,
                "player_norm": row.get("player_norm"),
                "pos": pos,
                "team": row.get("team") or fixture_team,
                "health": row.get("health"),
                "games_reported": parse_float(row.get("games_reported")),
                **per_game,
                **({"carried_from": row["carried_from"]} if row.get("carried_from") else {}),
                **{k: row[k] for k in ("kept_from", "listed") if k in row},
            }
        )
    listed_rows = [r for r in clean_rows if final_week.is_listed(r)]
    if not listed_rows:
        raise SystemExit(
            f"Fail closed: source 'razzball' resolved to zero clean rows "
            f"({len(review_rows)} in review). Never writing an empty snapshot."
        )

    by_pos: dict[str, int] = {}
    for r in listed_rows:
        by_pos[r["pos"]] = by_pos.get(r["pos"], 0) + 1

    snapshot = {
        "schema": "trade-value-razzball-snapshot-v1",
        "source": "razzball",
        # The DDF leg (build_razzball_ddf_leg.py) fail-closes without this.
        "vintage_date": scoped_date,
        "rows": clean_rows,
        "review_rows": review_rows,
        "summary": {"n_rows": len(listed_rows), "n_review": len(review_rows), "by_pos": by_pos},
        "scoring_note": (
            "Razzball's Games column and counting totals are doubled; the published "
            "per-game columns (rz_*_ppg) are the canonical values the leg prices from."
        ),
        # What the newest save lists: the health gate compares it with the table.
        "row_count": len(listed_rows) + late_listed(review_rows),
        "carried_count": len(clean_rows) - len(listed_rows),
        "review_count": len(review_rows),
        # Rows of the same date from an earlier save (players the publisher
        # has dropped since), kept as a record. Not part of the snapshot id.
        "superseded_rows": [
            {"player_key": r.get("player_key"), "player_norm": r.get("player_norm"),
             "pulled_at": r.get("pulled_at")}
            for r in superseded
        ],
    }
    manifest_fields = {
        "supabase_table": SOURCE_TABLES["razzball"],
        "from_file": None,
        "filter": (
            "public.razzball_projections (latest snapshot date); native Razzball "
            "shape (rz_*_ppg from per_game_*, other row fields from raw_stats "
            "verbatim); pos and team from the table (Razzball's own labels; "
            "public.players.position only as a fallback); newest save of "
            f"that date ({len(superseded)} superseded rows), plus "
            f"{len(clean_rows) - len(listed_rows)} players it dropped in the last "
            "3 days on their last number (carried_from, JEG-2174)"
            f"{date_scope_note}"
        ),
        "content_vintage": content_vintage,
        "content_vintage_derived_from": vintage_note,
        # Daily rule like cbsros: the health gate judges the dated vintage.
        "week_designated": None,
        "table_week": table_week,
        "save_gap": None,
        "fetched_at_note": "no fetched_at on the native razzball shape; content vintage is the table's razzball_snapshot_date",
    }
    return snapshot, manifest_fields


# ---------------------------------------------------------------------------
# Stamping
# ---------------------------------------------------------------------------

def build_manifest(
    source: str,
    snapshot: dict[str, Any],
    fields: dict[str, Any],
    snapshot_path: Path,
    snapshot_sha: str,
) -> dict[str, Any]:
    try:
        rel_path = _rel_to_root(snapshot_path)
    except ValueError:
        rel_path = str(snapshot_path)
    return {
        "schema": MANIFEST_SCHEMA,
        "source": source,
        "snapshot_path": rel_path,
        "snapshot_sha256": snapshot_sha,
        "snapshot_schema": snapshot.get("schema"),
        "supabase_table": fields.get("supabase_table"),
        "from_file": fields.get("from_file"),
        "filter": fields.get("filter"),
        "content_vintage": fields.get("content_vintage"),
        "content_vintage_derived_from": fields.get("content_vintage_derived_from"),
        "week_designated": fields.get("week_designated"),
        # Informational only (ESPN): the table's designated week. Freshness
        # for ESPN judges the DATED content_vintage, never this week.
        "table_week": fields.get("table_week"),
        "save_gap": fields.get("save_gap"),
        # Pull time. Labeled as such. It is NEVER the content vintage.
        "pulled_at": utc_now(),
        "pulled_at_note": "PULL TIME, not content vintage. Freshness gates must use content_vintage.",
        "row_count": snapshot.get("row_count"),
        "review_count": snapshot.get("review_count"),
    }


def _provenance_key(fields: dict[str, Any]) -> tuple:
    return (fields.get("supabase_table"), fields.get("from_file"), fields.get("save_gap"))


def import_source(
    source: str,
    *,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    final=None,
) -> dict[str, Any]:
    """Run the import. Returns a result dict; raises SystemExit fail-closed.
    final: this job's final_week.FinalWeek (JEG-2109); None prices the newest save, as every week but the last."""
    name = check_source(source)
    snapshot, fields = build_db_snapshot(name, final)

    if not snapshot["rows"]:
        raise SystemExit(f"Fail closed: source '{name}' resolved to zero rows. Never writing an empty snapshot.")

    vintage_slug = vintage_dir_slug(str(fields["content_vintage"]))
    target_dir = output_dir / name / vintage_slug
    snapshot_path = target_dir / "snapshot.json"
    manifest_path = target_dir / "snapshot-manifest.json"

    snapshot_bytes = (json.dumps(snapshot, indent=2, sort_keys=True) + "\n").encode("utf-8")
    snapshot_sha = sha256_bytes(snapshot_bytes)

    superseded = None
    if snapshot_path.exists():
        existing_sha = sha256_bytes(snapshot_path.read_bytes())
        if existing_sha != snapshot_sha:
            if manifest_path.exists():
                old_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            else:
                old_manifest = {}
            if _provenance_key(old_manifest) != _provenance_key(fields):
                # Provenance migration (e.g. file cache -> Supabase table):
                # the old stamped pair is archived, never silently replaced.
                stamp = utc_now().replace("-", "").replace(":", "")
                archive_dir = target_dir / "_superseded" / stamp
                archive_dir.mkdir(parents=True, exist_ok=True)
                snapshot_path.rename(archive_dir / "snapshot.json")
                if manifest_path.exists():
                    manifest_path.rename(archive_dir / "snapshot-manifest.json")
                superseded = {
                    "sha256": existing_sha,
                    "archived_to": _rel_to_root(archive_dir),
                    "reason": (
                        "provenance migration: "
                        f"{_provenance_key(old_manifest)} -> {_provenance_key(fields)}"
                    ),
                }
                stamped = False
            else:
                raise SystemExit(
                    f"Fail closed: stamped snapshot already exists for ({name}, {fields['content_vintage']}) "
                    f"with DIFFERENT bytes (existing sha256 {existing_sha[:16]}..., new {snapshot_sha[:16]}...). "
                    "Refusing to silently overwrite a vintage-stamped snapshot."
                )
        else:
            stamped = True
    else:
        target_dir.mkdir(parents=True, exist_ok=True)
        stamped = False

    if not stamped:
        snapshot_path.write_bytes(snapshot_bytes)

    manifest = build_manifest(name, snapshot, fields, snapshot_path, snapshot_sha)
    if superseded:
        manifest["supersedes"] = superseded
    elif manifest_path.exists():
        # Idempotent re-run: keep the audit trail of any earlier migration.
        prior = json.loads(manifest_path.read_text(encoding="utf-8"))
        if isinstance(prior, dict) and prior.get("supersedes"):
            manifest["supersedes"] = prior["supersedes"]
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if final is not None:
        final.save()

    return {
        "source": name,
        "snapshot_path": snapshot_path,
        "manifest_path": manifest_path,
        "snapshot_sha256": snapshot_sha,
        "already_stamped": stamped,
        "superseded": superseded,
        "row_count": snapshot["row_count"],
        "review_count": snapshot["review_count"],
        "content_vintage": fields["content_vintage"],
        "manifest": manifest,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="fantasycalc | usatoday | fantasypros | espn | cbs")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    result = import_source(args.source, output_dir=args.output_dir, final=final_week.FinalWeek())
    status = "already stamped" if result["already_stamped"] else "stamped"
    print(
        f"{status}: {result['row_count']} {result['source']} rows "
        f"(vintage {result['content_vintage']}, {result['review_count']} review) -> {result['snapshot_path']}"
    )
    if result.get("superseded"):
        print(f"superseded archived snapshot: {result['superseded']['archived_to']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
