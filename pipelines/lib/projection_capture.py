"""Row shapes, write rule and completeness check for public.source_projection_captures (JEG-944).

Pure functions; no I/O except `write_capture` and `fetch_capture_counts`, which
take the Supabase client as an argument. Nothing here reads or changes a value
a published page shows.

What each source offers (checked 2026-10-23, docs/projection-captures.md):
  espn      one projection block per future week (every unplayed week 1-18); no
            ROS total (ROS is the sum of those weeks, not stored)
  cbs       ROS totals; a per-week page for the current week and next week only
            (weeks further out answer with the current week's page)
  razzball  ROS only (per-game columns and games); no per-week page
"""
from __future__ import annotations

import sys
import uuid
from collections import Counter
from pathlib import Path
from datetime import datetime, time, timedelta, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nfl_week import content_week, content_week_start, today_ny, NEW_YORK

SOURCES = ("espn", "cbs", "razzball")
PHASES = ("midweek", "sunday", "backfill")
FORMATS = ("standard", "half_ppr", "full_ppr")
TABLE = "source_projection_captures"
CONFLICT = "source,season,source_week,capture_phase,horizon,target_week,player_key,scoring_format"
FINAL_WEEK = 18
# First content week every source is captured from (JEG-944, 2026-10-23).
# Earlier weeks are only the week-history backfill and are not required.
# The Sunday capture is required from FIRST_SUNDAY_WEEK (the first Sunday after
# the feature exists is content week 7's, 2026-10-25, which may predate the apply).
FIRST_REQUIRED_WEEK = 7
FIRST_SUNDAY_WEEK = 8
# Horizons each source must have for every required week.
REQUIRED_HORIZONS = {
    "espn": ("week",),
    "cbs": ("ros", "week"),
    "razzball": ("ros",),
}
# Fewest rows a capture may hold per (source, horizon). Far below a real pull
# (cbs week ~1k, cbs ros ~1.1k, razzball ros ~1.9k): a floor that catches a
# near-empty write, not a tuning knob. ESPN's follows the weeks left: min_rows.
MIN_ROWS = {("cbs", "week"): 300, ("cbs", "ros"): 300, ("razzball", "ros"): 300}
# ESPN: fewest rows (players x 3 formats) for EACH week a capture holds. The 18
# captures saved for weeks 7-16 of 2026 hold 1,776 to 1,926 rows a week, and Week 18
# alone 1,935 (JEG-2109). One total for the whole capture (3,000 before) rejects a
# good pull with one week left and lets a short one through with many.
ESPN_ROWS_PER_WEEK = 1500


def min_rows(source: str, horizon: str, source_week: int) -> int:
    """Fewest rows the stored capture of `source_week` may hold. ESPN: ESPN_ROWS_PER_WEEK
    for every later week, at least one. The capture's own week is not counted: a first
    copy made after its games (Monday) holds only the weeks after it. The writer checks
    every week it holds (espn_short_weeks)."""
    if source == "espn":
        return ESPN_ROWS_PER_WEEK * max(1, FINAL_WEEK - source_week)
    return MIN_ROWS[(source, horizon)]


def espn_short_weeks(rows: list[dict], unplayed_weeks, source_week: int) -> dict[int, int]:
    """{week: rows} for each week under ESPN_ROWS_PER_WEEK in a planned ESPN capture: every
    unplayed week, and every week after source_week whatever the pull calls played."""
    need = set(unplayed_weeks) | set(range(source_week + 1, FINAL_WEEK + 1))
    have = Counter(r["target_week"] for r in rows)
    return {w: have[w] for w in sorted(need) if have[w] < ESPN_ROWS_PER_WEEK}


def capture_phase(now: datetime) -> str:
    """'sunday' on a New York Sunday, else 'midweek' (JEG-2045). The first run of a
    phase in a content week wins, so midweek is the first run from the Tuesday flip
    on. The New York day, not the UTC day: a Saturday-night run (Sunday in UTC) is
    midweek, and a Sunday-evening run (Monday in UTC) is still Sunday."""
    return "sunday" if now.astimezone(NEW_YORK).weekday() == 6 else "midweek"


def skips_sunday(phase: str, sunday_copy: bool, source: str) -> bool:
    """True, with a line in the log, when a regular CBS or Razzball sync runs on a Sunday
    (JEG-2270; Jeremy 2026-12-29: "Use 9:30 AM copy"). Only capture_projections_only.py
    (the 15:30 UTC job and its 16:20 UTC backstop) passes sunday_copy=True. The first copy
    wins, so an overnight sync's copy would keep the morning one, with its late news, out."""
    if phase != "sunday" or sunday_copy:
        return False
    print(f"capture {source} sunday: not saved by the regular sync; the Sunday pre-kickoff job saves it")
    return True


def capture_week(now: datetime) -> int:
    """The content week a capture made at `now` is filed under: the New York day's
    content week (JEG-2044/JEG-2045). The UTC day filed a Monday-night capture
    (after 20:00 EDT / 19:00 EST) under the next week."""
    return content_week(today_ny(now))


def capture_slot(now: datetime) -> tuple[int, str]:
    """(source_week, capture_phase) of a capture made at `now`, both on the New York calendar."""
    return capture_week(now), capture_phase(now)


def capture_row(*, source, season, source_week, capture_at, phase, horizon, target_week,
                player_key, scoring_format, basis, batch_id,
                points=None, ppg=None, games=None) -> dict:
    if phase not in PHASES:
        raise ValueError(f"unknown capture phase {phase!r}")
    if source not in SOURCES:
        raise ValueError(f"unknown source {source!r}")
    if scoring_format not in FORMATS:
        raise ValueError(f"unknown scoring format {scoring_format!r}")
    if horizon == "ros":
        target_week = 0
    if points is None and ppg is None:
        raise ValueError("a capture row needs points or ppg")
    return {"source": source, "season": season, "source_week": source_week,
            "capture_at": capture_at, "capture_phase": phase, "horizon": horizon, "target_week": target_week,
            "player_key": player_key, "scoring_format": scoring_format,
            "points": None if points is None else round(float(points), 2),
            "ppg": None if ppg is None else round(float(ppg), 3),
            "games": None if games is None else round(float(games), 2),
            "basis": basis, "batch_id": batch_id}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_batch() -> str:
    return str(uuid.uuid4())


def dedupe(rows: list[dict]) -> list[dict]:
    """Keep the first row per unique key (two source names can resolve to one player)."""
    seen, out = set(), []
    for r in rows:
        k = tuple(r[c] for c in CONFLICT.split(","))
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out


def _cell_params(source, season, source_week, phase, horizon, offset):
    # JEG-2085: order by the rest of source_projection_captures_key, never by id.
    # With order=id Postgres walks the primary key through every older capture (the
    # whole table for an empty cell) and hits the 8 s statement timeout.
    return (f"?select=id&source=eq.{source}&season=eq.{season}&source_week=eq.{source_week}"
            f"&capture_phase=eq.{phase}&horizon=eq.{horizon}"
            f"&order=target_week,player_key,scoring_format&offset={offset}&limit=1")


def capture_exists(sb, source: str, season: int, source_week: int, phase: str, horizon: str) -> bool:
    return bool(sb.get(TABLE, _cell_params(source, season, source_week, phase, horizon, 0)))


def fetch_capture_counts(sb, season: int, cells) -> dict:
    """{source: {(week, phase, horizon): n}} for the (week, phase) cells asked, without
    pulling rows: n is min_rows when the capture holds at least that many rows, 1 when
    it holds fewer, absent when empty. Two one-row offset probes per cell."""
    out: dict = {s: {} for s in SOURCES}
    for source in SOURCES:
        for wk, phase in cells:
            for horizon in REQUIRED_HORIZONS[source]:
                floor = min_rows(source, horizon, wk)
                if sb.get(TABLE, _cell_params(source, season, wk, phase, horizon, floor - 1)):
                    out[source][(wk, phase, horizon)] = floor
                elif capture_exists(sb, source, season, wk, phase, horizon):
                    out[source][(wk, phase, horizon)] = 1
    return out


def write_capture(sb, rows: list[dict], *, chunk: int = 500) -> int:
    """Append rows; a key already stored is left alone (first capture of a week wins)."""
    rows = dedupe(rows)
    for i in range(0, len(rows), chunk):
        sb.post(TABLE, rows[i:i + chunk], params=f"?on_conflict={CONFLICT}",
                prefer="resolution=ignore-duplicates,return=minimal")
    return len(rows)


# When a content week's Sunday copy is due, counted from 00:00 UTC on the date of its
# opening Tuesday (the New York date the week opens; content_week_start).
# SUNDAY_DUE: the following Monday 12:00 UTC (the daily 12:40 UTC run flags it).
# SUNDAY_DUE_PRE_KICKOFF (JEG-1377): that Sunday 16:00 UTC, after the 15:30 UTC capture
# and before the 18:00 UTC (noon CST) main slate, so the 16:20 UTC Sunday run of
# espn-weekly-store.yml goes red while there is still time to act. pg_cron runs in GMT,
# so both times hold on either side of the US DST change.
SUNDAY_DUE = timedelta(days=6, hours=12)
SUNDAY_DUE_PRE_KICKOFF = timedelta(days=5, hours=16)


def required_cells(now: datetime, *, first_week: int = FIRST_REQUIRED_WEEK,
                   sunday_due: timedelta = SUNDAY_DUE) -> list[tuple[int, str]]:
    """(week, phase) captures that must exist at `now`.

    Weeks are the New York calendar (JEG-2045): the current week is capture_week(now).
    Due times are UTC clock times on that week's New York dates, because the schedules
    they follow (pg_cron, GMT) are UTC; JEG-1377 pins the pre-kickoff time between
    the 15:30 UTC capture and the 16:20 UTC check on both sides of the DST change.

    midweek: every content week from first_week; the current week only once it is
      past 12:00 UTC on the Wednesday after it opens (the week's first run is due).
    sunday: every content week from FIRST_SUNDAY_WEEK once `sunday_due` past 00:00 UTC
      on its opening Tuesday's date (SUNDAY_DUE, or SUNDAY_DUE_PRE_KICKOFF for the
      pre-kickoff check).
    Past weeks never get grace."""
    cur = capture_week(now)
    cells = []
    for wk in range(first_week, cur + 1):
        day0_utc = datetime.combine(content_week_start(wk), time(0), tzinfo=timezone.utc)
        if now >= day0_utc + timedelta(days=1, hours=12):
            cells.append((wk, "midweek"))
        if wk >= FIRST_SUNDAY_WEEK and now >= day0_utc + sunday_due:
            cells.append((wk, "sunday"))
    return cells


# Dated exceptions for captures that cannot be recovered and must not block the gate.
# Each entry is (season, source, horizon, phase, content_week).
# Add exactly one entry per missed capture; never loosen the check generally.
# 2026-11-29: GitHub Actions flagged for the whole org (JEG-1749); the Sunday
# pre-kickoff run of espn-weekly-store.yml did not execute and cannot be re-run.
EXCEPTED_GAPS: frozenset[tuple[int, str, str, str, int]] = frozenset({
    (2026, "espn", "week", "sunday", 12),  # JEG-1749 outage 2026-11-29
    # JEG-2045 (Jeremy 2026-12-22, "A"): real lost captures from the UTC capture-week
    # bug. A Monday-night pull filed under the next week held these midweek slots, so
    # first-capture-wins ignored the week's real captures; re-filing that pull under its
    # New York week (tools/jeg2045_redate_captures.py, stage 2) leaves the slot empty.
    (2026, "cbs", "ros", "midweek", 12),        # JEG-2045 lost capture (UTC bug)
    (2026, "cbs", "week", "midweek", 12),       # JEG-2045 lost capture (UTC bug)
    (2026, "razzball", "ros", "midweek", 8),    # JEG-2045 lost capture (UTC bug)
    (2026, "razzball", "ros", "midweek", 10),   # JEG-2045 lost capture (UTC bug)
})


def missing_captures(counts: dict, cells, *, season: int | None = None) -> list[str]:
    """Problems with stored captures; empty list = every required capture is there.

    counts: {source: {(week, phase, horizon): rows}}; cells from required_cells.
    Each source must hold every horizon it offers, at least min_rows rows, per cell.
    season: when given, EXCEPTED_GAPS entries for this season are silently skipped."""
    problems = []
    for source in SOURCES:
        have = counts.get(source, {})
        for wk, phase in cells:
            for horizon in REQUIRED_HORIZONS[source]:
                if season is not None and (season, source, horizon, phase, wk) in EXCEPTED_GAPS:
                    continue
                n = have.get((wk, phase, horizon), 0)
                floor = min_rows(source, horizon, wk)
                what = f"{source} {horizon} {phase} capture for content week {wk}"
                if n == 0:
                    problems.append(f"{what}: MISSING")
                elif n < floor:
                    problems.append(f"{what}: {n} rows, below the floor of {floor}")
    return problems


# ------------------------------------------------- per-source row builders

_FORMAT_OF = {"standard": "standard", "half_ppr": "half_ppr", "ppr": "full_ppr"}


def cbs_capture_rows(ros_rows, weekly, resolve, *, season, source_week, capture_at,
                     phase, batch_id, vintage):
    """CBS: ROS rows (total, per game, games) plus each offered week's totals.

    ros_rows: snapshot.json rows. weekly: weekly_snapshot.json (or None).
    resolve(name, pos, player_norm) -> player_key or None. -> (rows, report).
    """
    out, unresolved = [], 0
    for r in ros_rows:
        key = resolve(r.get("player_name"), r.get("pos"), r.get("player_norm"))
        if key is None:
            unresolved += 1
            continue
        for src_fmt, fmt in _FORMAT_OF.items():
            out.append(capture_row(
                source="cbs", season=season, source_week=source_week, capture_at=capture_at, phase=phase,
                horizon="ros", target_week=0, player_key=key, scoring_format=fmt,
                points=r.get(f"ros_{src_fmt}"), ppg=r.get(f"per_game_{src_fmt}"),
                games=r.get("gp"), batch_id=batch_id,
                basis=f"cbs rest-of-season page (nonppr + receptions); snapshot vintage {vintage}"))
    weeks = {}
    for wk, rows in ((weekly or {}).get("weeks") or {}).items():
        n = 0
        for r in rows:
            key = resolve(r.get("player_name"), r.get("pos"), r.get("player_norm"))
            if key is None:
                unresolved += 1
                continue
            for src_fmt, fmt in _FORMAT_OF.items():
                out.append(capture_row(
                    source="cbs", season=season, source_week=source_week, capture_at=capture_at, phase=phase,
                    horizon="week", target_week=int(wk), player_key=key, scoring_format=fmt,
                    points=r.get(f"points_{src_fmt}"), games=r.get("gp"), batch_id=batch_id,
                    basis=f"cbs week {wk} projection page (nonppr + receptions)"))
                n += 1
        weeks[wk] = n
    return dedupe(out), {"rows": len(dedupe(out)), "unresolved": unresolved, "week_rows": weeks,
                         "not_offered_weeks": (weekly or {}).get("not_offered_weeks"),
                         "weekly_errors": (weekly or {}).get("errors")}


def razzball_capture_rows(clean_rows, *, season, source_week, capture_at, phase, batch_id, vintage):
    """Razzball: ROS only. clean_rows are the saver's resolved rows (per_game_*, games_reported)."""
    out = []
    for r in clean_rows:
        for src_fmt, fmt in _FORMAT_OF.items():
            ppg = r.get(f"per_game_{src_fmt}")
            if ppg is None:
                continue
            out.append(capture_row(
                source="razzball", season=season, source_week=source_week,
                capture_at=capture_at, phase=phase, horizon="ros", target_week=0,
                player_key=r["player_key"], scoring_format=fmt, ppg=ppg,
                games=r.get("games_reported"), batch_id=batch_id,
                basis=f"razzball rest-of-season page, published per-game column; page vintage {vintage}"))
    return dedupe(out)


def save_capture_or_flag(sb, rows, source: str, season: int, source_week: int, phase: str, horizons) -> list[str]:
    """Write one source's capture, horizon by horizon, unless this content week already
    has that horizon (first one wins). Returns one line per horizon. A fault is
    returned as an '::error' annotation, never raised, so a pipeline that feeds a
    published value is not held back; check_projection_captures.py is the gate
    that fails the run."""
    lines = []
    for h in horizons:
        try:
            if capture_exists(sb, source, season, source_week, phase, h):
                lines.append(f"capture {source} {h} {phase} week {source_week}: already stored, first one wins")
                continue
            part = [r for r in rows if r["horizon"] == h]
            if len(part) < (floor := min_rows(source, h, source_week)):
                raise RuntimeError(f"{len(part)} {h} rows planned, floor {floor}; "
                                   "nothing written for this horizon")
            lines.append(f"capture {source} {h} {phase} week {source_week}: {write_capture(sb, part)} rows written")
        except Exception as exc:  # noqa: BLE001
            lines.append(f"::error title=projection capture {source} {h}::{type(exc).__name__}: {exc}")
    return lines
