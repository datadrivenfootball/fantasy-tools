#!/usr/bin/env python3
"""Verify import health for the six active dashboard trade-value sources.

Fail-checking gate (Jeremy directive): every active source's snapshot must
VERIFY it landed with fresh content vintage before any fixture update
(match/reference/section/promote). A missing, stale, or failed import fails
closed (no fixture update, loud signal).

For each source (espn, usatoday, fantasycalc, fantasypros, cbs, cbsros, razzball --
never ecr/vegas; unknown names are a hard error), the gate checks:
  - a snapshot exists under data/raw/sources/<source>/ with a manifest;
  - the snapshot bytes match the manifest sha256
    (defect guarded: unverified bytes promoted);
  - DB-backed sources (fantasycalc, usatoday, fantasypros, espn, cbs, cbsros): the
    Supabase table's LATEST vintage still matches the manifest, re-queried
    through the same skill path the importer used (sbclient.get_all).
    Tables keep every historical vintage (rows are never deleted); only the
    newest vintage of this season (nfl_week.SEASON) verifies, older rows
    are ignored in every check
    (defect guarded: partial/stale table treated as complete);
  - FRESHNESS on content vintage, never pull time. Week-designated trade
    charts (fantasycalc, usatoday, fantasypros, cbs, cbsros) are fresh iff
    their NFL week >= --nfl-week (a source AHEAD of the others is fresh).
    ESPN projections are a daily live iff the content vintage is within 2
    days of the check date.
    (defect guarded: a vintage-less import backing fixture updates.)
  - LAG TOLERANCE (decision build-lag-001, 2026-10-07): a week-designated
    source exactly ONE content week behind --nfl-week is a non-blocking
    `warning` ("LAGGING_ONE_WEEK (non-blocking): ..."); the build uses its
    newest data labelled with its own week. Two or more weeks behind still
    blocks. --nfl-week defaults to pipelines/nfl_week.py (content week,
    flips Tuesday), never ops/watchdog/_common.nfl_week (flips Thursday).

Writes output/source-import-health.json in the consumer-contract shape
("trade-value-import-health-v1", see docs/import-health-schema.md) consumed
by the pull watchdog. Exit 0 only if no source is BLOCKING (see
entry_is_blocking: fail-closed, only an explicit allow-list of statuses is
non-blocking); any blocking source -> non-zero exit with a loud
human-readable summary on stderr.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

# Source-specific publication windows for yellow/red status
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import final_week, trade_value_reads  # noqa: E402
from lib.publication_windows import get_publication_status  # noqa: E402
# Content-week calendar (flips Tuesday). GAP-WEEK-CALENDARS: never the
# Thursday-flip ops/watchdog/_common.nfl_week.
import nfl_week as nfl_calendar  # noqa: E402
from nfl_week import content_week_or_none, current_nfl_week, today_ny  # noqa: E402

# Canonical bake-aware selection pattern (JEG-90): a week may hold multiple
# immutable bakes; never blend them. Imported, not reimplemented -- single
# source of truth for what "latest bake" means.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_supabase_references import _select_latest_bake  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCES_ROOT = ROOT / "data" / "raw" / "sources"
DEFAULT_OUTPUT = ROOT / "output" / "source-import-health.json"
HEALTH_SCHEMA = "trade-value-import-health-v1"

DB_SOURCES = ("fantasycalc", "usatoday", "fantasypros", "espn", "cbs", "cbsros", "razzball")
# All seven dashboard sources are now DB-backed (razzball: JEG-18). (cbsros was snapshot-only until
# 2026-10-01 when public.cbs_ros_projections was created.)
SNAPSHOT_ONLY_SOURCES: tuple[str, ...] = ()
DASHBOARD_SOURCES = DB_SOURCES + SNAPSHOT_ONLY_SOURCES
WEEK_DESIGNATED_SOURCES = ("fantasycalc", "usatoday", "fantasypros", "cbs", "cbsros")

# JEG-307: Razzball freshness thresholds (file-scraped source, GAP-024: no CI
# puller refreshes the snapshot, so it can go silently stale). The c5 verdict
# is driven from this entry (snapshot directory date -> age_days) so the
# monitor catches a drifting snapshot before the dashboard reads it.
RAZZBALL_FRESH_DAYS = 2   # age_days <= 2 -> ok
RAZZBALL_WARN_DAYS = 6    # 3 <= age_days <= 6 -> warn
# age_days > RAZZBALL_WARN_DAYS -> bad

# Per-source table verification config. qb_slots=eq.1: the importer's
# snapshot holds the 1-QB rows; the publisher's superflex rows (qb_slots = 2,
# GAP-SUPERFLEX-PUBLISHER-VALUES) are carried apart and never counted here.
# The big three import FROM
# public.source_trade_values, so the table holds every row the importer saw
# (clean + review + ECR-backstop drops). ESPN/CBS tables are written BY the
# save step (stage 1b closed 2026-09-22) and hold exactly the clean rows the
# manifest's row_count counts -- review rows never touched the table.
SOURCE_CONFIGS = {
    "fantasycalc": {
        "api_table": "source_trade_values",
        "params": "?select=player_key,source_content_date,season,week,created_at,bake_id,position&source=eq.fantasycalc&variant=eq.as_published&qb_slots=eq.1",
        "vintage_date_col": "source_content_date",
        # The saver writes only identity-matched rows, but the manifest's
        # review_count is the IMPORTER's: rows it read FROM this table and
        # could not use (JEG-512: 3 rows, 594 in the table vs 591 clean). So,
        # like the other source_trade_values sources, the table holds them.
        "table_holds_review_rows": True,
    },
    "usatoday": {
        "api_table": "source_trade_values",
        "params": "?select=player_key,source_content_date,season,week,created_at,bake_id,position&source=eq.usatoday&variant=eq.as_published&qb_slots=eq.1",
        "vintage_date_col": "source_content_date",
        "table_holds_review_rows": True,
    },
    "fantasypros": {
        "api_table": "source_trade_values",
        "params": "?select=player_key,source_content_date,season,week,created_at,bake_id,position&source=eq.fantasypros&variant=eq.as_published&qb_slots=eq.1",
        "vintage_date_col": "source_content_date",
        "table_holds_review_rows": True,
    },
    "espn": {
        "api_table": "espn_season_projections",
        "params": "?select=player_key,espn_snapshot_date,week,created_at",
        "vintage_date_col": "espn_snapshot_date",
        "table_holds_review_rows": False,
    },
    "cbs": {
        "api_table": "cbs_trade_values",
        "params": "?select=player_key,source_content_date,season,week,created_at,bake_id,position&source=eq.cbs&variant=eq.as_published&qb_slots=eq.1",
        "vintage_date_col": "source_content_date",
        "table_holds_review_rows": False,
    },
    "cbsros": {
        "api_table": "cbs_ros_projections",
        "params": "?select=player_key,cbs_snapshot_date,week,created_at",
        "vintage_date_col": "cbs_snapshot_date",
        "table_holds_review_rows": False,
    },
    "razzball": {
        "api_table": "razzball_projections",
        "params": "?select=player_key,razzball_snapshot_date,week,created_at,pulled_at,pos",
        "position_col": "pos",
        "vintage_date_col": "razzball_snapshot_date",
        "table_holds_review_rows": False,
        # A date re-saved in place keeps rows of players dropped since; the
        # import reads only the newest save (lib/latest_save.py), so does this
        # check (GAP-RAZZBALL-CHART-BEHIND-STORED).
        "save_stamp_col": "pulled_at",
    },
}

# ---------------------------------------------------------------------------
# Gate blocking policy (decision build-lag-001, 2026-10-07).
#
# Fail-closed: a source entry blocks the gate unless its status is on an
# explicit non-blocking allow-list. Before build-lag-001 the gate counted
# only stale/missing/failed, so a publication-window "red" (MISSED_WINDOW)
# -- and any status outside the vocabulary -- silently passed.
#
#   ok       -> fresh; promotable.
#   warning  -> non-blocking. Two producers: TABLE_DRIFT stamping lag (table
#               fresher than the manifest; NOT promotable) and
#               LAGGING_ONE_WEEK (exactly one content week behind; promotable
#               under its own week label).
#   razzball warn/bad/unk -> advisory: Razzball is not a rebuild-chain source
#               (rebuild_comparison_chain.SOURCES) and has no CI puller
#               (GAP-024), so its snapshot-age verdict feeds the monitor (c5)
#               but does not hold the chain. Its byte/table failures still
#               block.
#   anything else (stale, missing, failed, red, yellow, unknown) -> blocks.
# ---------------------------------------------------------------------------
LAG_TOLERANCE_WEEKS = 1
LAGGING_CODE = "LAGGING_ONE_WEEK"
LAGGING_PREFIX = f"{LAGGING_CODE} (non-blocking): "
NON_BLOCKING_STATUSES = frozenset({"ok", "warning"})
# Count drift (Jeremy 2026-10-09, JEG-512: "Hold only on big drops"). At the
# same vintage, a table/manifest player-count difference is publisher churn
# or bookkeeping: alert-only (a warning) and promotable. A drop of more than
# this fraction at any position, or in total, holds the source.
COUNT_DROP_HOLD_PCT = 0.10
COUNT_DRIFT_CODE = "COUNT_DRIFT"
COUNT_DRIFT_PREFIX = f"{COUNT_DRIFT_CODE} (non-blocking): "
ADVISORY_FRESHNESS = {"razzball": frozenset({"warn", "bad", "unk"})}


def entry_is_blocking(source: str, entry: dict[str, Any]) -> bool:
    """True when this source entry must hold the gate RED (fail-closed)."""
    status = entry.get("status")
    if status in NON_BLOCKING_STATUSES:
        return False
    if status in ADVISORY_FRESHNESS.get(source, frozenset()):
        return False
    return True


def entry_is_lagging(entry: dict[str, Any]) -> bool:
    """True for a LAGGING_ONE_WEEK warning (one week behind, non-blocking)."""
    return (
        entry.get("status") == "warning"
        and str(entry.get("failure_reason") or "").startswith(LAGGING_PREFIX)
    )


def entry_is_count_drift(entry: dict[str, Any]) -> bool:
    """True for a COUNT_DRIFT warning (small same-vintage count change)."""
    return (
        entry.get("status") == "warning"
        and str(entry.get("failure_reason") or "").startswith(COUNT_DRIFT_PREFIX)
    )


def entry_is_promotable(entry: dict[str, Any]) -> bool:
    """Promotion contract (promote_comparison_section.check_l1_freshness).

    ok, a one-week lag promoted under its own content_vintage, or a
    COUNT_DRIFT alert (same vintage, no position dropped more than
    COUNT_DROP_HOLD_PCT). A TABLE_DRIFT warning is NOT promotable: the table
    is a newer vintage than the snapshot, so the snapshot is not current.
    """
    return (entry.get("status") == "ok" or entry_is_lagging(entry)
            or entry_is_count_drift(entry))


# Sources that must never be health-checked here, even if someone names them.
HARD_EXCLUSIONS = ("ecr", "vegas", "prediction_markets", "prediction-markets")

FAILURE_CODES = (
    "MISSING_SNAPSHOT",
    "STALE_VINTAGE",
    "BYTE_MISMATCH",
    "TABLE_DRIFT",
    "NO_VINTAGE",
    "IMPORT_FAILED",
    "RAZZBALL_STALE",
)

# ---------------------------------------------------------------------------
# Alert thresholds (Jeremy 2026-10-03): minor drift is a warning, not a page.
# Direction matters. Fresher data + stale manifest = bookkeeping lag (warning);
# stale or missing data = real problem (failed). A 1-row drift on a successful
# load must never page.
# ---------------------------------------------------------------------------
DRIFT_WARN_ROW_PCT = 0.02  # row drift within 2% -> warning
DRIFT_WARN_ROW_ABS = 10     # ...or within 10 rows absolute, whichever is larger

def nfl_week_for_date(d: date) -> int | None:
    """Map a calendar date to its 2026 content week, or None pre-season.
    The calendar is pipelines/nfl_week.py (one week rule; GAP-WEEK-CALENDARS)."""
    return content_week_or_none(d)


def is_ecr_flavored(source_name: Any) -> bool:
    return "ecr" in str(source_name or "").lower()


def check_source(source: str) -> str:
    name = str(source or "").strip().lower()
    if name in HARD_EXCLUSIONS or is_ecr_flavored(name):
        raise SystemExit(
            f"Refusing to health-check '{source}': not a dashboard trade-value source "
            f"(hard exclusions: ECR, Vegas, Razzball, prediction markets)."
        )
    if name not in DASHBOARD_SOURCES:
        raise SystemExit(
            f"Unknown source '{source}'. Health-checkable dashboard sources: "
            f"{', '.join(DASHBOARD_SOURCES)}."
        )
    return name


# ---------------------------------------------------------------------------
# Supabase access (read-only, minimal columns). Module-level callable so tests
# can inject recorded fixtures without touching the network.
# ---------------------------------------------------------------------------

def _default_table_summary(table: str, params: str) -> list[dict[str, Any]]:
    sys.path.insert(0, os.path.expanduser("~/workspace/skills/supabase-football-signal/bin"))
    from sbclient import get, get_all  # noqa: E402

    if table == trade_value_reads.INDEXED_TABLE and "source=eq.fantasycalc" not in params:
        rows = trade_value_reads.read_rows(lambda p: get(table, p), params)  # JEG-2047
    else:  # FantasyCalc is about half of the table: walking it by id throws little away
        rows = get_all(table, params=params)
    if not isinstance(rows, list):
        raise SystemExit(f"Unexpected Supabase response for {table}: {type(rows)}")
    return [row for row in rows if isinstance(row, dict)]


fetch_table_summary: Callable[[str, str], list[dict[str, Any]]] = _default_table_summary


def utc_today() -> date:
    """Check date for the ESPN daily-freshness rule. Module-level for tests."""
    return datetime.now(timezone.utc).date()


def razzball_freshness_entry(sources_root: Path, check_date: date) -> dict[str, Any]:
    """Read-only freshness entry for Razzball from the snapshot directory date.

    Razzball has no CI puller (GAP-024), so the DB landing can lie about
    freshness while the snapshot sits unchanged. This entry looks only at the
    newest directory under data/raw/sources/razzball/<vintage-date>/snapshot.json,
    parses the directory name as an ISO date, and computes age_days =
    check_date - vintage_date. The c5 health verdict is driven from this
    entry because nothing else in the rebuild chain pulls Razzball.

    Returns a dict with vintage_date (str|None), age_days (int|None), and
    status ('ok' | 'warn' | 'bad' | 'unk'). Never raises for a missing dir --
    missing is reported as status='unk' so the caller can distinguish "no
    snapshot at all" from "snapshot exists and is N days old".
    """
    source_dir = sources_root / "razzball"
    if not source_dir.is_dir():
        return {"vintage_date": None, "age_days": None, "status": "unk"}
    candidates: list[tuple[str, date]] = []
    for child in source_dir.iterdir():
        if not child.is_dir():
            continue
        snapshot = child / "snapshot.json"
        if not snapshot.is_file():
            continue
        try:
            vintage = date.fromisoformat(child.name.strip())
        except ValueError:
            continue
        candidates.append((child.name.strip(), vintage))
    if not candidates:
        return {"vintage_date": None, "age_days": None, "status": "unk"}
    # newest ISO date string wins
    candidates.sort(key=lambda item: item[0])
    vintage_date_str, vintage_date = candidates[-1]
    age_days = (check_date - vintage_date).days
    if age_days <= RAZZBALL_FRESH_DAYS:
        status = "ok"
    elif age_days <= RAZZBALL_WARN_DAYS:
        status = "warn"
    else:
        status = "bad"
    return {
        "vintage_date": vintage_date_str,
        "age_days": age_days,
        "status": status,
    }


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Vintage derivation (content vintage, never pull time)
# ---------------------------------------------------------------------------

WEEK_RE = re.compile(r"^\s*week\s+(\d+)\s*$", re.IGNORECASE)
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ECR_DROPPED_RE = re.compile(r"dropped\s+(\d+)\s+ECR-flavored")


def derive_vintage(manifest: dict[str, Any], source: str) -> tuple[str, str, int | None]:
    """Return (vintage_display, vintage_kind, nfl_week_or_none).

    Raises _NoVintage when no vintage is derivable from the manifest --
    a vintage-less snapshot may never back a fixture update.
    """
    content_vintage = manifest.get("content_vintage")
    week_designated = manifest.get("week_designated")

    if isinstance(week_designated, int) and not isinstance(week_designated, bool):
        return str(content_vintage), "week_designated", week_designated

    if isinstance(content_vintage, str):
        m = WEEK_RE.match(content_vintage)
        if m:
            return content_vintage, "week_designated", int(m.group(1))
        if ISO_DATE_RE.match(content_vintage.strip()):
            vintage_date = date.fromisoformat(content_vintage.strip())
            week = nfl_week_for_date(vintage_date)
            if week is None:
                raise _NoVintage(
                    f"content_vintage {content_vintage} predates the 2026 season; "
                    "no NFL week derivable"
                )
            kind = "file_meta" if source == "espn" else "source_content_date"
            return content_vintage, kind, week

    raise _NoVintage(
        f"content vintage not derivable from manifest "
        f"(content_vintage={content_vintage!r}, week_designated={week_designated!r})"
    )


class _NoVintage(Exception):
    pass


class _MissingSnapshot(Exception):
    pass


def find_latest_manifest(sources_root: Path, source: str) -> tuple[Path, dict[str, Any]]:
    """Return (manifest_dir, manifest) for the most recently pulled snapshot."""
    source_dir = sources_root / source
    candidates: list[tuple[str, Path]] = []
    if source_dir.is_dir():
        for child in source_dir.iterdir():
            manifest_path = child / "snapshot-manifest.json"
            if child.is_dir() and manifest_path.is_file():
                try:
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    continue
                pulled = str(manifest.get("pulled_at") or "")
                candidates.append((pulled, child))
    if not candidates:
        raise _MissingSnapshot(
            f"no snapshot-manifest.json under {source_dir} (expected "
            f"data/raw/sources/{source}/<content-vintage>/snapshot-manifest.json)"
        )
    candidates.sort(key=lambda item: item[0])
    manifest_dir = candidates[-1][1]
    manifest = json.loads((manifest_dir / "snapshot-manifest.json").read_text(encoding="utf-8"))
    return manifest_dir, manifest


def snapshot_path_from_manifest(manifest: dict[str, Any], manifest_dir: Path) -> Path | None:
    recorded = manifest.get("snapshot_path")
    if isinstance(recorded, str) and recorded:
        candidate = Path(recorded)
        if not candidate.is_absolute():
            candidate = ROOT / recorded
        if candidate.is_file():
            return candidate
    fallback = manifest_dir / "snapshot.json"
    return fallback if fallback.is_file() else None


def expected_table_rows(manifest: dict[str, Any], source: str) -> int:
    """Rows the table must hold for the manifest to verify.

    Big-three rule (unchanged): the importer read FROM the table, so it saw
    clean + review + ECR-backstop drops. ESPN/CBS rule: the save step wrote
    exactly the clean rows (review rows never touched the table), so the
    table must hold row_count and nothing else.
    """
    row_count = manifest.get("row_count")
    expected = row_count if isinstance(row_count, int) and not isinstance(row_count, bool) else 0
    if SOURCE_CONFIGS[source]["table_holds_review_rows"]:
        review = manifest.get("review_count")
        if isinstance(review, int) and not isinstance(review, bool):
            expected += review
        filter_note = str(manifest.get("filter") or "")
        m = ECR_DROPPED_RE.search(filter_note)
        if m:
            expected += int(m.group(1))
    return expected


def _week_sort_key(week: Any) -> tuple[int, Any]:
    """Order weeks numerically when possible (2 < 3), lexically otherwise."""
    try:
        return (0, int(str(week).strip()))
    except (TypeError, ValueError):
        return (1, str(week))


def this_season_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rows of nfl_week.SEASON; all rows while that season has none yet.

    JEG-2259: a week number says nothing across seasons (2026's Week 17 would beat
    2027's Week 1). The fallback is the import's own (latest_week_param), so both
    look at the same save before a season's first one. Only the trade charts ask for
    `season`: the projection tables are ordered by a full date.

    Filtered here, not in the request: with `season=eq.` and order=id the read of a
    new season's few rows would walk the whole table (JEG-2047).
    """
    return [r for r in rows if r.get("season") == nfl_calendar.SEASON] or rows


def latest_vintage_rows(
    rows: list[dict[str, Any]], *, date_col: str = "source_content_date"
) -> tuple[str, list[dict[str, Any]]]:
    """Return (latest_vintage, rows_at_latest_vintage).

    Latest-vintage wins: tables keep every historical vintage (rows are NEVER
    deleted), but verification and display only ever see the newest one --
    older rows are ignored, never removed. Multiple dates -> newest date;
    no dates -> newest week.

    Bake-aware (JEG-90): within the selected week, multiple immutable bakes
    may coexist; this read scopes to exactly one bake via the canonical
    _select_latest_bake (imported from import_supabase_references). Single
    source of truth for what "latest bake" means -- greatest max(created_at)
    across the bake's rows, tie-broken by greatest bake_id for determinism,
    fail-closed when no row carries created_at. Re-reads that omit bake_id
    collapse every row into one implicit bake and the no-blend guarantee is
    only as good as the table contract.
    """
    dates = sorted({str(r.get(date_col)) for r in rows if r.get(date_col)})
    weeks = sorted(
        {r.get("week") for r in rows if r.get("week") not in (None, "")},
        key=_week_sort_key,
    )
    if dates:
        latest = dates[-1]
        candidates = [r for r in rows if str(r.get(date_col)) == latest]
    elif weeks:
        latest_week = weeks[-1]
        latest = f"Week {latest_week}"
        candidates = [
            r for r in rows if _week_sort_key(r.get("week")) == _week_sort_key(latest_week)
        ]
    else:
        raise _NoVintage("table has no source_content_date and no week on any row")
    # _select_latest_bake raises SystemExit when multiple bakes have no
    # created_at -- preserve that as a fail-closed signal at the call site.
    scoped, _ = _select_latest_bake(candidates)
    return latest, scoped


def _position_counts(rows: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        pos = str(row.get(key) or "").strip().upper()
        if pos:
            counts[pos] = counts.get(pos, 0) + 1
    return counts


def count_drops(
    table_rows: list[dict[str, Any]],
    expected_total: int,
    snapshot_rows: list[dict[str, Any]],
    *,
    position_col: str,
) -> list[str]:
    """Drops of more than COUNT_DROP_HOLD_PCT, table against what was imported.

    The total is checked against the expected table rows. Each position the
    snapshot carries (rows[].pos) is checked against the table's position
    column; a table without that column (ESPN, CBS ROS) checks the total only.
    Growth never counts.
    """
    drops: list[str] = []
    floor = 1 - COUNT_DROP_HOLD_PCT
    if expected_total > 0 and len(table_rows) < floor * expected_total:
        drops.append(f"total {len(table_rows)} < {expected_total}")
    table_pos = _position_counts(table_rows, position_col)
    if table_pos:
        for pos, want in sorted(_position_counts(snapshot_rows, "pos").items()):
            have = table_pos.get(pos, 0)
            if have < floor * want:
                drops.append(f"{pos} {have} < {want}")
    return drops


def table_vintage(rows: list[dict[str, Any]], *, date_col: str = "source_content_date") -> str:
    """Latest table vintage, never the earliest (older rows stay, ignored)."""
    vintage, _ = latest_vintage_rows(rows, date_col=date_col)
    return vintage


# ---------------------------------------------------------------------------
# Per-source verification
# ---------------------------------------------------------------------------

def verify_source(
    source: str,
    *,
    sources_root: Path,
    nfl_week: int,
    check_date: date,
    prev_entry: dict[str, Any] | None,
    checked_at: str,
) -> tuple[dict[str, Any], list[str]]:
    """Return (health_entry, loud_lines). Never raises for a named source."""
    entry: dict[str, Any] = {
        "status": "failed",
        "last_successful_import": None,
        "content_vintage": None,
        "vintage_kind": "unknown",
        "row_count": None,
        "supabase_table": None,
        "supabase_landing": source in DB_SOURCES,
        "snapshot_path": None,
        "failure_reason": None,
        # Older table vintages are never deleted but ignored everywhere;
        # counted here so the monitor can show the latest version is what
        # verifies and displays.
        "ignored_older_rows": None,
        # Checkpoint visibility: the dashboard shows the pipeline stages
        # separately so a mismatch between what's in the DB and what's
        # snapshotted is visually obvious (not buried in failure_reason).
        # db_latest_* = newest vintage actually sitting in Supabase.
        # content_vintage/row_count/snapshot_path = what the manifest points to.
        "db_latest_vintage": None,
        "db_latest_rows": None,
        "db_latest_arrived_at": None,
        # build-lag-001: the NFL content week the vintage maps to (null until
        # derivable) and whether this entry holds the gate RED. `blocking`
        # is set by run_health from entry_is_blocking.
        "content_week": None,
        "blocking": True,
    }
    loud: list[str] = []
    count_drift_note: str | None = None

    def fail(code: str, detail: str) -> tuple[dict[str, Any], list[str]]:
        assert code in FAILURE_CODES, code
        entry["failure_reason"] = f"{code}: {detail}"
        entry["status"] = "missing" if code == "MISSING_SNAPSHOT" else "failed"
        # Stateful carry-forward: a failed check keeps the previous known-good
        # import time; null if the source never verified.
        if prev_entry:
            entry["last_successful_import"] = prev_entry.get("last_successful_import")
        return entry, loud

    def warn(code: str, detail: str) -> tuple[dict[str, Any], list[str]]:
        assert code in FAILURE_CODES, code
        entry["failure_reason"] = f"{code}: {detail}"
        entry["status"] = "warning"
        # A warning is not a failure: the data verified, only the bookkeeping
        # drifted. Keep the previous known-good import time like fail() does.
        if prev_entry:
            entry["last_successful_import"] = prev_entry.get("last_successful_import")
        return entry, loud

    # 1. snapshot + manifest exist ------------------------------------------
    try:
        manifest_dir, manifest = find_latest_manifest(sources_root, source)
    except _MissingSnapshot as exc:
        return fail("MISSING_SNAPSHOT", str(exc))
    entry["row_count"] = manifest.get("row_count")
    entry["supabase_table"] = manifest.get("supabase_table")
    entry["supabase_landing"] = manifest.get("supabase_table") is not None

    snapshot_path = snapshot_path_from_manifest(manifest, manifest_dir)
    if snapshot_path is None:
        return fail("MISSING_SNAPSHOT", f"snapshot.json not found for manifest at {manifest_dir}")
    try:
        rel = snapshot_path.relative_to(ROOT)
        entry["snapshot_path"] = rel.as_posix()
    except ValueError:
        entry["snapshot_path"] = str(snapshot_path)

    # 2. bytes match the manifest sha ----------------------------------------
    try:
        snapshot_bytes = snapshot_path.read_bytes()
    except OSError as exc:
        return fail("IMPORT_FAILED", f"cannot read snapshot bytes at {snapshot_path}: {exc}")
    actual_sha = sha256_bytes(snapshot_bytes)
    expected_sha = manifest.get("snapshot_sha256")
    if not expected_sha or actual_sha != expected_sha:
        return fail(
            "BYTE_MISMATCH",
            f"snapshot bytes do not match manifest sha256 "
            f"(manifest {str(expected_sha)[:16]}..., actual {actual_sha[:16]}...); "
            "unverified bytes must never be promoted",
        )

    # 3. vintage derivable (content vintage, never pull time) -----------------
    try:
        vintage_display, vintage_kind, vintage_week = derive_vintage(manifest, source)
    except _NoVintage as exc:
        return fail("NO_VINTAGE", str(exc))
    entry["content_vintage"] = vintage_display
    entry["vintage_kind"] = vintage_kind
    entry["content_week"] = vintage_week

    # 4. DB sources: table row count / vintage still matches the manifest -----
    # (All six dashboard sources are DB-backed as of 2026-10-01; cbsros was
    # snapshot-only until its public.cbs_ros_projections table was created.)
    # JEG-2109: from the season's cutoff on, the build uses the copy the site already has
    # (lib/final_week.py), so the table's later saves are not compared with them.
    final = source in final_week.PROJECTIONS and final_week.is_final() and check_date >= today_ny(final_week.cutoff())
    if source not in SNAPSHOT_ONLY_SOURCES and not final:
        config = SOURCE_CONFIGS[source]
        table_label = f"public.{config['api_table']}"
        try:
            # sbclient builds /rest/v1/<table> with PostgREST's default schema,
            # so it takes the bare table name; the manifest keeps the
            # schema-qualified name for the health JSON contract.
            rows = fetch_table_summary(config["api_table"], config["params"])
        except Exception as exc:  # noqa: BLE001 -- any query failure fails closed
            return fail("IMPORT_FAILED", f"Supabase re-query of {table_label} failed: {exc}")
        expected = expected_table_rows(manifest, source)
        # Latest-vintage wins: the table keeps every historical vintage (rows are
        # NEVER deleted), but only the newest vintage verifies against the
        # manifest -- older rows are ignored here and in every process.
        try:
            live_vintage, latest_rows = latest_vintage_rows(this_season_rows(rows), date_col=config["vintage_date_col"])
        except _NoVintage as exc:
            return fail("TABLE_DRIFT", f"table vintage undeterminable: {exc}")
        except SystemExit as exc:
            # _select_latest_bake fails closed (no-blend): multiple bakes, no
            # created_at on any row -> recency would be a guess.
            return fail("TABLE_DRIFT", f"bake scoping failed (no-blend guard): {exc}")
        if config.get("save_stamp_col"):
            sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
            from latest_save import latest_save_rows  # noqa: PLC0415
            # Superseded rows count as ignored older rows (same contract).
            latest_rows = latest_save_rows(latest_rows, config["save_stamp_col"])[0]
        entry["ignored_older_rows"] = len(rows) - len(latest_rows)
        # Checkpoint fields: expose what's actually in the DB so the dashboard
        # can show it separately from the snapshot vintage.
        entry["db_latest_vintage"] = live_vintage
        entry["db_latest_rows"] = len(latest_rows)
        # When did the newest DB rows arrive? (for lag detection - best practice:
        # show how long data has been waiting between pipeline stages)
        arrived = [r.get("created_at") for r in latest_rows if r.get("created_at")]
        entry["db_latest_arrived_at"] = max(arrived) if arrived else None
        drift_bits: list[str] = []
        warn_bits: list[str] = []
        manifest_vintage = str(manifest.get("content_vintage"))
        # Row drift: small differences are noise (a publisher adding/dropping a
        # player), large ones signal a partial load or data problem.
        row_drift = len(latest_rows) - expected
        row_tol = max(DRIFT_WARN_ROW_ABS, DRIFT_WARN_ROW_PCT * expected)
        # Vintage drift: direction matters. Table NEWER than the manifest means
        # a load succeeded and the stamp is lagging -- bookkeeping, not data
        # loss. Table OLDER means the data is genuinely stale. Same vintage
        # with row drift means the table doesn't hold what was snapshotted.
        vintage_newer = live_vintage > manifest_vintage
        vintage_older = live_vintage < manifest_vintage
        if row_drift != 0:
            bit = (
                f"table has {len(latest_rows)} rows at latest vintage {live_vintage}, "
                f"manifest expects {expected}"
            )
            if vintage_newer and abs(row_drift) <= row_tol:
                warn_bits.append(bit + " (within tolerance; stamping lag)")
            elif vintage_newer or vintage_older:
                drift_bits.append(bit)
            else:
                # Same vintage: "hold only on big drops" (JEG-512).
                try:
                    # JEG-2174: a carried Razzball player is not in the newest save.
                    snapshot_rows = [r for r in json.loads(snapshot_bytes).get("rows") or []
                                     if not r.get("carried_from")]
                except (ValueError, AttributeError):
                    snapshot_rows = []
                drops = count_drops(
                    latest_rows, expected, snapshot_rows,
                    position_col=config.get("position_col", "position"),
                )
                if drops:
                    drift_bits.append(
                        f"{bit}; dropped more than {COUNT_DROP_HOLD_PCT:.0%}: "
                        + ", ".join(drops)
                    )
                else:
                    count_drift_note = (
                        f"{bit} (no position dropped more than "
                        f"{COUNT_DROP_HOLD_PCT:.0%}; alert only)"
                    )
        if vintage_older:
            drift_bits.append(
                f"table latest vintage {live_vintage} < manifest vintage "
                f"{manifest_vintage} -- run stage-1 import to stamp it"
            )
        elif vintage_newer:
            warn_bits.append(
                f"table latest vintage {live_vintage} != manifest vintage "
                f"{manifest_vintage} -- run stage-1 import to stamp it "
                f"(table is fresher: stamping lag)"
            )
        # Same vintage: no vintage bit. Any row drift above already failed.
        if drift_bits:
            return fail("TABLE_DRIFT", "; ".join(drift_bits) + " -- partial/stale table, not complete")
        if warn_bits:
            return warn("TABLE_DRIFT", "; ".join(warn_bits))

    # 5. freshness ------------------------------------------------------------
    # Uses source-specific publication windows (pipelines/lib/publication_windows.py)
    # to determine yellow (within window) vs red (missed window) vs stale (no verified schedule).
    # Razzball is handled FIRST and exempt from the ESPN-style 2d daily-staleness
    # early-return: Razzball is a file-scraped source with no CI puller (GAP-024),
    # so its freshness window is the JEG-307 2d/6d bands driven from the snapshot
    # directory date, not the ESPN daily-live reference rule.
    verified_at = checked_at  # the snapshot landed and verified; record it
    if final:
        # The clock stops at the cutoff: a save that was current then stays so, and a source
        # that had already stopped by then stays flagged.
        entry["final_week"] = final_week.LAST_COUNTED_WEEK
        check_date, nfl_week = min(check_date, today_ny(final_week.cutoff())), min(nfl_week, final_week.LAST_COUNTED_WEEK)
    if source == "razzball":
        # JEG-307: Razzball freshness. The DB-backed verification above can pass
        # while the snapshot itself is stale (GAP-024: no CI puller refreshes it).
        # The c5 health verdict is driven from the snapshot directory's date so a
        # drifting snapshot fails the gate even when the DB still agrees. Must
        # ALWAYS write vintage_date/age_days for Razzball so the downstream c5
        # branch sees them -- prior implementation placed this AFTER step 5's
        # ESPN-style early-return and never ran when the snapshot was older than
        # the 2d daily limit (JEG-307 review: dead code).
        freshness = razzball_freshness_entry(sources_root, check_date)
        entry["vintage_date"] = freshness["vintage_date"]
        entry["age_days"] = freshness["age_days"]
        if freshness["status"] == "ok":
            entry["status"] = "ok"
            entry["last_successful_import"] = verified_at
            return _with_count_drift(entry, count_drift_note), loud
        entry["status"] = freshness["status"]
        if freshness["status"] == "unk":
            # No snapshot at all (no source dir, no parseable ISO dir with
            # snapshot.json). Never interpolate None into the reason string --
            # report the missing snapshot as the cause so the dashboard doesn't
            # show "snapshot dated None is Noned old".
            entry["failure_reason"] = (
                "RAZZBALL_STALE: no Razzball snapshot found under "
                "data/raw/sources/razzball/ (GAP-024, no CI puller)"
            )
            return entry, loud
        vd = freshness["vintage_date"]
        age = freshness["age_days"]
        if freshness["status"] == "warn":
            entry["failure_reason"] = (
                f"RAZZBALL_STALE: snapshot dated {vd} is {age}d old "
                f"(>{RAZZBALL_FRESH_DAYS}d fresh, <= {RAZZBALL_WARN_DAYS}d warn). "
                "No CI puller refreshes Razzball (GAP-024)."
            )
        else:  # bad
            entry["failure_reason"] = (
                f"RAZZBALL_STALE: snapshot dated {vd} is {age}d old "
                f"(>{RAZZBALL_WARN_DAYS}d). Snapshot is too old to back a fixture update."
            )
        return entry, loud
    if source in WEEK_DESIGNATED_SOURCES:
        # Use publication window logic for week-designated sources
        pub_status, pub_reason = get_publication_status(
            source=source,
            vintage_week=vintage_week,
            current_week=nfl_week,
            check_date=check_date,
        )
        if pub_status != "ok":
            entry["last_successful_import"] = verified_at
            lag = (nfl_week - vintage_week) if vintage_week is not None else None
            if lag is not None and 0 < lag <= LAG_TOLERANCE_WEEKS:
                # build-lag-001: exactly one week behind is non-blocking. The
                # build uses this source's newest data, labelled with its own
                # week; the publication-window verdict (yellow awaiting / red
                # missed / stale unverified schedule) is kept in the reason.
                entry["status"] = "warning"
                entry["failure_reason"] = (
                    f"{LAGGING_PREFIX}{source} content Week {vintage_week} is one "
                    f"week behind current content Week {nfl_week}; built and "
                    f"labelled as Week {vintage_week}. Window verdict "
                    f"{pub_status}: {pub_reason}"
                    + (f"; {COUNT_DRIFT_CODE}: {count_drift_note}" if count_drift_note else "")
                )
                return entry, loud
            # Two or more weeks behind (or vintage unknown): blocks. The
            # window status (red/stale) is reported as-is; the gate's
            # fail-closed allow-list treats both as blocking.
            entry["failure_reason"] = pub_reason
            entry["status"] = pub_status
            return entry, loud
    else:  # espn: daily live reference
        if vintage_kind in ("file_meta", "source_content_date"):
            vintage_date = date.fromisoformat(str(vintage_display).strip()[:10])
            age_days = abs((check_date - vintage_date).days)
            if age_days > 2:
                entry["last_successful_import"] = verified_at
                # Source-aware: only ESPN applies the 2d daily-live rule.
                entry["failure_reason"] = (
                    f"STALE_VINTAGE: ESPN content vintage {vintage_display} is "
                    f"{age_days} days from check date {check_date} (> 2d daily limit)"
                )
                entry["status"] = "stale"
                return entry, loud
        else:
            return fail(
                "NO_VINTAGE",
                f"ESPN vintage {vintage_display!r} is not a content date; "
                "daily freshness needs a date",
            )

    entry["status"] = "ok"
    entry["last_successful_import"] = verified_at
    return _with_count_drift(entry, count_drift_note), loud


def _with_count_drift(entry: dict[str, Any], note: str | None) -> dict[str, Any]:
    """An ok entry with a small count change: a promotable alert (JEG-512)."""
    if note and entry.get("status") == "ok":
        entry["status"] = "warning"
        entry["failure_reason"] = COUNT_DRIFT_PREFIX + note
    return entry


# ---------------------------------------------------------------------------
# Gate runner
# ---------------------------------------------------------------------------

def load_previous_health(output_path: Path) -> dict[str, Any]:
    if output_path.is_file():
        try:
            data = json.loads(output_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("sources"), dict):
                return data
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def run_health(
    *,
    nfl_week: int,
    sources_root: Path = DEFAULT_SOURCES_ROOT,
    output_path: Path = DEFAULT_OUTPUT,
    check_date: date | None = None,
) -> int:
    """Verify all six sources, write the health JSON, return the exit code."""
    checked_at = utc_now_iso()
    today = check_date or utc_today()
    calendar_week = nfl_week_for_date(today)
    calendar_note = None
    if calendar_week is not None and calendar_week != nfl_week:
        # Not blocking (tests and back-fills pass explicit weeks), but loud:
        # the usual cause is a caller on the Thursday-flip game-week calendar
        # (GAP-WEEK-CALENDARS), which hides a one-week lag on Tue/Wed.
        calendar_note = (
            f"NOTE: --nfl-week {nfl_week} differs from content week "
            f"{calendar_week} for {today} (pipelines/nfl_week.py, flips Tuesday)"
        )
    prev = load_previous_health(output_path)
    prev_sources = prev.get("sources", {}) if isinstance(prev, dict) else {}

    sources: dict[str, dict[str, Any]] = {}
    loud: list[str] = []
    for source in DASHBOARD_SOURCES:
        entry, lines = verify_source(
            source,
            sources_root=sources_root,
            nfl_week=nfl_week,
            check_date=today,
            prev_entry=prev_sources.get(source),
            checked_at=checked_at,
        )
        entry["blocking"] = entry_is_blocking(source, entry)
        sources[source] = entry
        loud.extend(lines)

    health = {
        "schema": HEALTH_SCHEMA,
        "checked_at": checked_at,
        "nfl_week": nfl_week,
        "sources": sources,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(health, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    counts = {"ok": 0, "warning": 0, "stale": 0, "missing": 0, "failed": 0}
    for entry in sources.values():
        counts[entry["status"]] = counts.get(entry["status"], 0) + 1
    blocking = [s for s in DASHBOARD_SOURCES if sources[s]["blocking"]]
    lagging = [s for s in DASHBOARD_SOURCES if entry_is_lagging(sources[s])]
    other = {k: v for k, v in counts.items()
             if k not in ("ok", "warning", "stale", "missing", "failed")}

    err: list[str] = []
    err.append(
        f"IMPORT HEALTH [{checked_at} | NFL week {nfl_week}]: "
        f"{counts['ok']} ok / {counts['warning']} warn / {counts['stale']} stale / "
        f"{counts['missing']} missing / {counts['failed']} failed"
        + "".join(f" / {v} {k}" for k, v in sorted(other.items()))
    )
    if calendar_note:
        err.append(calendar_note)
    for source in DASHBOARD_SOURCES:
        entry = sources[source]
        if entry["status"] != "ok":
            tag = "BLOCKING" if entry["blocking"] else "non-blocking"
            err.append(
                f"  {entry['status'].upper():7} {source:12} [{tag}] "
                f"vintage={entry['content_vintage']} kind={entry['vintage_kind']} "
                f"rows={entry['row_count']} :: {entry['failure_reason']}"
            )
    err.extend(loud)
    green = not blocking
    if green:
        if lagging:
            err.append(
                "GATE: GREEN -- no blocking source; lagging one week (built under "
                f"their own week labels): {', '.join(lagging)}"
            )
        else:
            err.append("GATE: GREEN -- all import sources verified fresh")
    else:
        err.append(
            "GATE: RED -- no fixture update (match/reference/section/promote) may run "
            f"on this health check (blocking: {', '.join(blocking)})"
        )
    print("\n".join(err), file=sys.stderr)

    return 0 if green else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--nfl-week",
        type=int,
        default=None,
        help="Current NFL content week (default: pipelines/nfl_week.py, which "
             "flips Tuesday; never the Thursday-flip _common.nfl_week).",
    )
    parser.add_argument(
        "--sources-root",
        type=Path,
        default=DEFAULT_SOURCES_ROOT,
        help="Root of data/raw/sources (default: repo data/raw/sources).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Where to write the health JSON (default: output/source-import-health.json).",
    )
    args = parser.parse_args()
    for source in DASHBOARD_SOURCES:
        check_source(source)  # hard error on unknown/excluded names
    return run_health(
        nfl_week=args.nfl_week if args.nfl_week is not None else current_nfl_week(),
        sources_root=args.sources_root,
        output_path=args.output,
    )


if __name__ == "__main__":
    raise SystemExit(main())
