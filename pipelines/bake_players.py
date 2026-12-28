#!/usr/bin/env python3
"""Repo-owned players.json bake for the trade-value chart.

Deterministic: same inputs -> byte-identical players.json. The PRIMARY and
scheduled writer of data/fixtures/current/players.json — never hand-edit
that file.

Writer contract (JEG-423, verified 2026-10-05): bake_players.py is the only
scheduled writer; no workflow (rebuild-chain.yml etc.) or Makefile target
writes the fixture through anything else. One surgical, manual-only tool
also writes the fixture, in an emergency path when the full bake cannot
run (e.g. Supabase unreachable); it is called by no automation and touches
only its own field family, so baked values are untouched:
  - pipelines/annotate_cbsros_ppg.py — refreshes cbsros_* fields + the
    cbsros meta block from the latest CBS ROS snapshot (same intake the
    full bake uses; the bake normally writes these itself).
(Note: refresh_players_espn_fields.py was retired by JEG-402, archived to
archive/2026-10-08/pipelines/ by JEG-438, and
is no longer a writer.)
Anything else claiming to write players.json is a bug.

Inputs (all repo-local unless noted):
  - Supabase (via the supabase-football-signal skill):
      teams, games           (games-remaining math, team-id -> abbr)
      players                (canonical names + position + team_id,
                              via lib.canonical_players)
  - data/inputs/espn_projections.csv        (ESPN season projections, ROS)
                                              -- PRIMARY PROJECTION LEG
  - data/inputs/razzball_projections.csv    (Razzball per-game projections)
  - data/inputs/ecr_draft.json              (preseason draft ECR ranks,
                                              preseason reference only)
  - data/raw/sources/{cbs,usatoday,fantasycalc,fantasypros}/<latest>/
      snapshot.json                          (the imported published charts;
                                              universe only: every skill player
                                              they price gets a row,
                                              GAP-UNIVERSE-CHART-ONLY)

Outputs:
  - data/fixtures/current/players.json      (the chart fixture)
  - data/fixtures/current/actuals_<today>.json (key-keyed banked actuals,
      for future prior-week movement)
  - data/fixtures/snapshots/players_<date>.json (pre-rebuild snapshot of
      the previous fixture, for genuine bake-over-bake deltas)

Fail-closed gates (each aborts the build, never publishes partial data):
  - ESPN intake priced zero (no NPC projections to set the primary value)
  - canonical-name gate: every display name == players.full_name for its key
  - source-accounting audit: pricing labels, ESPN-purity, Razzball doubling guard
  - ESPN purity (user directive 2026-09-21, extended 2026-10-05): every
    ESPN-labeled field is sourced ONLY from ESPN projections. The PRIMARY
    leg (blend_ros/blend_ppg) is 100% ESPN for skill players (pricing=
    "espn_only"); ESPN-purity now applies to skill players as the
    primary leg. Kickers and defenses are not carried (GAP-029).

Ported from the retired trade-value/build_values.py (2026-09-22) with one
deliberate fix: the retired bake appended K/DST rows with pricing="espn"
but a later universal loop overwrote every row's pricing to "experts_only"
while the comments claimed K/DST were ESPN-priced. This bake sets the
pricing label per position and the audit rejects any other label.

JEG-ECR-EXIT (2026-10-05): the prior blend (ECR-laden, 2026-09-16) is
replaced by ESPN as the primary leg. ESPN is already rest-of-season
(no actuals subtraction). Full-season ECR content / tables / loaders /
checks have been retired.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import os
import sys
import zlib
from datetime import date as _date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "pipelines" / "lib"
sys.path.insert(0, str(LIB))

from canonical_players import (  # noqa: E402
    load_registry, resolve, resolve_skill, require_canonical_name,
    assert_canonical_names, norm_plain, SKILL_POSITIONS,
)
from scoring import fantasy_points  # noqa: E402
from dataset_status import build_dataset_status  # noqa: E402
from games_remaining import (  # noqa: E402
    LAST_COUNTED_WEEK, LAST_NFL_WEEK, load_byes, parse_window, schedule_problems,
    window_from_csv, window_from_rows, games_by_team,
    canonical_team, PPG_DECIMALS,
)
from cbsros_games import NOTE as CBSROS_NOTE, spread_players  # noqa: E402
from preseason_ecr import (  # noqa: E402
    load_preseason_ecr_ranks, annotate_rows, provenance_note as pecr_note,
)
sys.path.insert(0, str(ROOT / "pipelines"))
import projection_identity  # noqa: E402
import nfl_universe  # noqa: E402
from pull_player_status import check_snapshot  # noqa: E402
from pull_sleeper_identity import MIN_FANTASY_PLAYERS  # noqa: E402

SKILL_BIN = os.environ.get(
    "SUPABASE_FOOTBALL_SIGNAL_BIN",
    os.path.expanduser("~/workspace/skills/supabase-football-signal/bin"),
)

FIXTURE_DIR = ROOT / "data" / "fixtures" / "current"
SNAPSHOT_DIR = ROOT / "data" / "fixtures" / "snapshots"
INPUTS_DIR = ROOT / "data" / "inputs"


# ---------------------------------------------------------------------------
# Supabase query layer (PostgREST via the skill's sbclient)
# ---------------------------------------------------------------------------

def _sbclient():
    if SKILL_BIN not in sys.path:
        sys.path.insert(0, SKILL_BIN)
    import sbclient
    return sbclient


def query_all(table, params):
    """get_all wrapper returning a list of row dicts."""
    return _sbclient().get_all(table, params)


# ---------------------------------------------------------------------------
# Intake helpers
# ---------------------------------------------------------------------------

COMPS = ["passing_yards", "passing_tds", "rushing_yards", "rushing_tds",
         "receptions", "receiving_yards", "receiving_tds"]

NEED = {
    "QB": ["passing_yards", "passing_tds"],
    "RB": ["rushing_yards", "rushing_tds"],
    "WR": ["receiving_yards", "receptions", "receiving_tds"],
    "TE": ["receiving_yards", "receptions", "receiving_tds"],
}

ESPN_COMPS = {
    "r_pass_yds": "passing_yards",
    "r_pass_tds": "passing_tds",
    "r_rush_yds": "rushing_yards",
    "r_rush_tds": "rushing_tds",
    "r_receptions": "receptions",
    "r_rec_yds": "receiving_yards",
    "r_rec_tds": "receiving_tds",
}

RZ_LEGS = (("rz_std_ppg", "standard"),
           ("rz_half_ppr_ppg", "half_ppr"),
           ("rz_ppr_ppg", "ppr"))

# JEG-555: Razzball publishes only a per-game number, and we publish it as it
# is. For most players it is per game PLAYED: it hardly moves when a player is
# newly expected to miss games. For a few it also carries a cut for games
# Razzball expects them to miss (Lamar Jackson "O", Mahomes' snaps/game down to
# 45). This hold is for those few (JEG-1830, docs/research/
# per-game-basis-by-source.md). The ESPN reference here is ESPN per game PLAYED
# through Week 18 (espn_hold_ppg), not the rate we publish for ESPN, which is
# its total through Week 17 over the team's games (JEG-702, JEG-2109). The CBS
# reference is
# the rate the site uses, CBS's total over the team's games (JEG-2192): with
# CBS's own per-game number Davante Adams (CBS 14.4 in 1 of 3 games) stayed
# held, and Jeremy approved the value without that hold. A Razzball
# rate below RZ_OUTLIER_RATIO of the ESPN/CBS mean (references at least
# RZ_OUTLIER_MIN_REF) is HELD: the Razzball number is dropped from the row and
# the row says why (rz_held). Never filled, never zero.
RZ_OUTLIER_RATIO = 0.60
RZ_OUTLIER_MIN_REF = 3.0


def hold_espn_ppg(row):
    """The ESPN rates the bake held this players.json row's Razzball number
    against: per game played, through Week 18 as Razzball's rate covers it
    (JEG-2109, JEG-2181). A row baked before it was stored has only espn_ppg."""
    return row.get("espn_hold_ppg") or row.get("espn_ppg")


def razzball_outlier_reason(rz, espn_ppg, cbsros_ppg):
    """Why Razzball's per-game rates are held for this player, or None.

    rz / espn_ppg / cbsros_ppg are {scoring: ppg} (the latter two may be
    None); espn_ppg is ESPN through Week 18 (hold_espn_ppg). The reference is
    the mean of the ESPN and CBS ROS rates present.
    """
    for s in SCORINGS:
        refs = [d[s] for d in (espn_ppg, cbsros_ppg)
                if d and isinstance(d.get(s), (int, float)) and d[s] > 0]
        if not refs or s not in rz:
            continue
        ref = sum(refs) / len(refs)
        if ref >= RZ_OUTLIER_MIN_REF and rz[s] < RZ_OUTLIER_RATIO * ref:
            return (f"razzball {s} {rz[s]:.1f} ppg is {rz[s] / ref:.0%} of the "
                    f"ESPN/CBS mean {ref:.1f} (< {RZ_OUTLIER_RATIO:.0%}): "
                    "likely an expected-missed-games discount")
    return None


# Team-abbreviation variants for the games-remaining lookup.
# The games table (via teams.abbreviation) is canonical; source CSVs use
# variants. ESPN's CSV uses WSH for Washington (canonical WAS) — same class
# as the long-standing LAR->LA / JAC->JAX variants. canonical_players
# documents ESPN's LAR/WSH vs canonical LA/WAS for DST tokens.
_TEAM_ABBR_FIX = {"LAR": "LA", "JAC": "JAX", "WSH": "WAS"}

# Stale teams-table rows (STL/SD/OAK/LAR alongside LA/LAC/LV) that must map
# to the current abbreviation before the games-remaining lookup. Mirrors
# canonical_players._STALE_ABBR.
_STALE_TEAM_FIX = {"LAR": "LA", "JAC": "JAX", "STL": "LA",
                  "OAK": "LV", "SD": "LAC"}


def _resolve_team_abbr(espn_team, key, registry, team_abbr):
    """Resolve the display/games team abbreviation for one baked row.

    Primary: the ESPN CSV team, normalized through _TEAM_ABBR_FIX.
    Fallback: the canonical registry's team_id -> teams-table abbreviation
    (normalized through _STALE_TEAM_FIX) when the CSV is silent. No code
    here updates team_id after the insert, so the caller puts Sleeper's team
    ahead of this fallback for every player Sleeper lists (JEG-2166, JEG-2169).
    Returns "" only when neither source knows the team.
    """
    team = (espn_team or "").strip().upper()
    if team:
        return _TEAM_ABBR_FIX.get(team, team)
    entry = registry.by_key.get(key) if registry is not None else None
    tid = entry.get("team_id") if entry else None
    abbr = (team_abbr.get(tid) or "").strip().upper() if tid else ""
    return _STALE_TEAM_FIX.get(abbr, abbr)

# CBS ROS snapshot columns (CBS's own per-game rates: ROS totals / CBS's gp).
CBSROS_LEGS = (("per_game_standard", "standard"),
               ("per_game_half_ppr", "half_ppr"),
               ("per_game_ppr", "ppr"))

CBSROS_SNAPSHOT_DIR = ROOT / "data" / "raw" / "sources" / "cbsros"
RAZZBALL_SNAPSHOT_DIR = ROOT / "data" / "raw" / "sources" / "razzball"

SCORINGS = ("standard", "half_ppr", "ppr")


def _elig_flag(v):
    return str(v or "").strip().lower() in ("true", "1", "yes")


def _resolve_csv_row(name, pos, source_label, registry):
    name = (name or "").strip()
    if not name:
        return None
    try:
        if pos in ("QB", "RB", "WR", "TE"):
            return resolve(name, position=pos, registry=registry)
        return resolve_skill(name, registry=registry)
    except Exception as e:  # noqa: BLE001 - fail-closed, logged
        print(f"{source_label} intake: unresolved '{name}' ({pos}): {e}",
              flush=True)
        return None


def _intake_razzball(path, registry):
    med, snap = {}, None
    n_rows = n_unres = n_incomplete = 0
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            n_rows += 1
            d = (r.get("razzball_snapshot_date") or "").strip()
            if d:
                snap = d if snap is None else max(snap, d)
            key = _resolve_csv_row(r.get("player", ""), (r.get("pos") or "").strip(),
                                   "razzball", registry)
            if key is None:
                n_unres += 1
                continue
            ppg = {}
            for csv_col, s in RZ_LEGS:
                raw = r.get(csv_col)
                if raw is None or str(raw).strip() == "":
                    continue
                ppg[s] = float(raw)
            if len(ppg) == 3:
                if key in med:
                    print(f"razzball intake WARNING: duplicate key: {key} "
                          f"({r.get('player')})")
                med[key] = ppg
            else:
                n_incomplete += 1
    print(f"razzball intake: {len(med)} priced players "
          f"({n_rows} rows, {n_incomplete} partial-ppg excluded), "
          f"snapshot {snap}, {n_unres} unresolved")
    return med, snap


def _latest_razzball_snapshot():
    """Newest data/raw/sources/razzball/<date>/snapshot.json by vintage_date.

    import_supabase_references.py --source razzball writes it from the latest
    public.razzball_projections vintage. None when there is none.
    """
    best, best_vintage = None, ""
    for p in sorted(RAZZBALL_SNAPSHOT_DIR.glob("*/snapshot.json")):
        try:
            v = str(json.loads(p.read_text(encoding="utf-8")).get("vintage_date") or "")
        except Exception:  # noqa: BLE001 - unparseable snapshot is skipped
            continue
        if v and (v, p.parent.name) > (best_vintage, best.parent.name if best else ""):
            best, best_vintage = p, v
    return best


def _intake_razzball_snapshot(snapshot_path, registry):
    """Razzball snapshot (Supabase import) intake -> {player_key: {scoring: ppg}}.

    GAP-RAZZBALL-SUFFIX-POOL (2026-10-08): the browser's Razzball (rz_ppg)
    was baked from data/inputs/razzball_projections.csv, a 2026-09-22 file
    nothing refreshed, while the chain's Razzball section moved on. This
    reads the snapshot the chain's Razzball legs read, so both price one
    vintage. Identity is the row's player_key (the saver's verified key);
    a row without one (a file-built snapshot) resolves by name, fail-closed.
    Only rows with all three published per-game columns are priced.
    """
    snap = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    vintage = snap.get("vintage_date")
    if not vintage:
        raise SystemExit("FAIL-CLOSED: Razzball snapshot has no vintage_date.")
    med = {}
    n_rows = n_unres = n_incomplete = 0
    for r in snap.get("rows", []):
        n_rows += 1
        key = r.get("player_key")
        if not isinstance(key, int) or isinstance(key, bool):
            key = _resolve_csv_row(r.get("player_name", ""), (r.get("pos") or "").strip(),
                                   "razzball", registry)
        if key is None:
            n_unres += 1
            continue
        ppg = {}
        for col, s in RZ_LEGS:
            v = r.get(col)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                ppg[s] = float(v)
        if len(ppg) == 3:
            if key in med:
                print(f"razzball intake WARNING: duplicate key: {key} "
                      f"({r.get('player_name')})")
            med[key] = ppg
        else:
            n_incomplete += 1
    print(f"razzball intake: {len(med)} priced players "
          f"({n_rows} rows, {n_incomplete} partial-ppg excluded), "
          f"snapshot {vintage} ({snapshot_path}), {n_unres} unresolved")
    return med, vintage


def razzball_carried(snapshot_path):
    """{player_key: the date Razzball last listed him} for the snapshot's carried rows.

    JEG-2174: a player Razzball dropped keeps his last number for 3 days. The import
    decides who (lib/latest_save.py) and marks the row; the bake copies the mark.
    """
    if not snapshot_path:
        return {}
    snap = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    return {r["player_key"]: r["carried_from"] for r in snap.get("rows", []) if r.get("carried_from")}


def razzball_intake(args, registry):
    """The browser's Razzball: the imported snapshot, else the legacy CSV."""
    rz_snapshot = getattr(args, "razzball_snapshot", None)
    if rz_snapshot:
        return _intake_razzball_snapshot(rz_snapshot, registry)
    print("razzball intake WARNING: no Razzball snapshot; reading the "
          f"committed CSV {args.razzball_csv}. players.json rz_snapshot must "
          "match the Razzball section vintage or validate fails "
          "(tests/test_razzball_refresh.py).")
    return _intake_razzball(args.razzball_csv, registry)


def _latest_cbsros_snapshot():
    """Return the latest data/raw/sources/cbsros/<date>/snapshot.json path.

    Latest = max vintage_date among snapshots that parse; ties broken by
    directory name. Fail-closed: SystemExit when none parse.
    """
    cands = sorted(CBSROS_SNAPSHOT_DIR.glob("*/snapshot.json"))
    best, best_vintage = None, ""
    for p in cands:
        try:
            v = str(json.loads(p.read_text(encoding="utf-8"))
                    .get("vintage_date") or "")
        except Exception:  # noqa: BLE001 - unparseable snapshot is skipped
            continue
        if (v, p.parent.name) > (best_vintage, best.parent.name if best else ""):
            best, best_vintage = p, v
    if best is None:
        raise SystemExit(
            "FAIL-CLOSED: no parseable CBS ROS snapshot under "
            f"{CBSROS_SNAPSHOT_DIR} — refusing to bake without CBS data.")
    return best


def _intake_cbsros(snapshot_path, registry, details=None):
    """CBS ROS snapshot intake -> {player_key: {scoring: per-game ppg}}.

    The snapshot carries pre-computed per-game rates (per_game_standard /
    per_game_half_ppr / per_game_ppr = ROS totals / CBS's gp). `details`, when
    given, is filled with {player_key: {"gp", "ros": {scoring: total}}}, what
    lib/cbsros_games.py spreads the total with (JEG-2192). Only rows with all
    three scorings finite are priced (never partially). Identity is the
    row's player_key (the saver's verified key, carried by
    export_cbsros_snapshot.py and the Supabase import); a row without one
    (a file-built snapshot) resolves by name through the canonical naming
    table, fail-closed. Returns (med, vintage).

    GAP-CBSROS-BAKE-IDENTITY (2026-10-08): re-resolving the saved
    player_norm by name dropped 'chigoziem okonkwo' and 'mitch trubisky'
    (the saver and the legs applied verified aliases the registry once lacked; it now reads the same list),
    so the browser priced a different TE pool from the section.
    """
    snap = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    vintage = snap.get("vintage_date")
    if not vintage:
        raise SystemExit("FAIL-CLOSED: CBS ROS snapshot has no vintage_date.")
    med = {}
    n_rows = n_unres = n_incomplete = 0
    for r in snap.get("rows", []):
        n_rows += 1
        key = r.get("player_key")
        if not isinstance(key, int) or isinstance(key, bool):
            key = _resolve_csv_row(r.get("player_name", ""),
                                   (r.get("pos") or "").strip(),
                                   "cbsros", registry)
        if key is None:
            n_unres += 1
            continue
        ppg = {}
        for col, s in CBSROS_LEGS:
            v = r.get(col)
            if isinstance(v, (int, float)) and math.isfinite(v):
                ppg[s] = float(v)
        if len(ppg) == 3:
            if key in med:
                print(f"cbsros intake WARNING: duplicate key: {key} "
                      f"({r.get('player_name')})")
            med[key] = ppg
            if details is not None:
                details[key] = {"gp": r.get("gp"),
                                "ros": {s: r.get(f"ros_{s}") for s in SCORINGS}}
        else:
            n_incomplete += 1
    print(f"cbsros intake: {len(med)} priced players "
          f"({n_rows} rows, {n_incomplete} partial-ppg excluded), "
          f"vintage {vintage}, {n_unres} unresolved")
    return med, vintage


def pts(stats, scoring):
    return fantasy_points(stats, scoring)

# ---------------------------------------------------------------------------
# Main bake
# ---------------------------------------------------------------------------

def fetch_espn_intake(path, registry):
    """ESPN skill-player intake from data/inputs/espn_projections.csv.

    Returns (espn_med, espn_snapshot_date). espn_med maps player_key ->
    {"comps": {...}, "pos": ..., "team": ...}. Fails closed when the CSV
    prices zero eligible skill players — never bakes a chart with
    silently missing primary-leg intake.

    JEG-ECR-EXIT (2026-10-05): replaces fetch_ecr_intake(). The prior
    fetch_ecr_intake() lived on full-season ECR tables
    (fp_season_latest_norm / fp_season_projections); ESPN is already
    rest-of-season so no snapshot_date / content-vintage gate applies.
    """
    espn_med, snap = {}, None
    n_rows = n_unres = n_unpriced = 0
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            n_rows += 1
            d = (r.get("espn_snapshot_date") or "").strip()
            if d:
                snap = d if snap is None else max(snap, d)
            if not _elig_flag(r.get("eligible")):
                continue
            pos = (r.get("pos") or "").strip()
            key = _resolve_csv_row(r.get("player", ""), pos, "espn", registry)
            if key is None:
                n_unres += 1
                continue
            comps = {}
            for csv_col, comp in ESPN_COMPS.items():
                raw = r.get(csv_col)
                if raw is None or str(raw).strip() == "":
                    continue
                comps[comp] = float(raw)
            if not comps:
                n_unpriced += 1
                continue
            if key in espn_med:
                print(f"espn intake WARNING: duplicate key: {key} "
                      f"({r.get('player')})")
            # JEG-535 (MR-20a): espn_projected_games = count of ROS weeks
            # where ESPN projects any scoring stat. Since JEG-702 only the
            # JEG-555 Razzball hold divides by it (ESPN per game played).
            epg_raw = (r.get("espn_projected_games") or "").strip()
            espn_med[key] = {
                "comps": comps,
                "pos": pos,
                "team": (r.get("team") or "").strip(),
                "espn_projected_games": int(epg_raw) if epg_raw else None,
            }
    print(f"espn intake: {len(espn_med)} priced players "
          f"({n_rows} rows, {n_unpriced} unpriced excluded, "
          f"{n_unres} unresolved), snapshot {snap}")
    if not espn_med:
        raise SystemExit("FAIL-CLOSED: ESPN intake priced 0 skill players — "
                         "refusing to bake a chart with no primary-leg input.")
    return espn_med, snap


def fetch_espn_hold(path, registry):
    """{player_key: {"ros": {scoring: points}, "projected_games", "window"}}:
    ESPN over every unplayed week, for the Razzball hold (JEG-555, JEG-2109).

    Every row is read, also one the published average leaves out (a player ESPN
    projects only in Week 18). Fails closed when the average ends before Week 18
    and the CSV does not carry the hold columns: comparing Razzball with the
    shorter average would release or hold players by accident. An older CSV's
    average runs through Week 18 and is its own hold reference ({}).
    """
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    if "hold_half_ppr" not in (reader.fieldnames or []):
        if window_from_rows(rows)[1] < LAST_NFL_WEEK:
            raise SystemExit("FAIL-CLOSED: the ESPN CSV ends before Week "
                             f"{LAST_NFL_WEEK} and has no hold_* columns for the Razzball hold.")
        return {}
    out = {}
    for r in rows:
        half = float(r.get("hold_half_ppr") or 0)
        if not half:
            continue
        key = _resolve_csv_row(r.get("player", ""), (r.get("pos") or "").strip(), "espn", registry)
        if key is None:
            continue
        rec = float(r.get("hold_receptions") or 0)
        out[key] = {"ros": {"standard": round(half - 0.5 * rec, 2), "half_ppr": half,
                            "ppr": round(half + 0.5 * rec, 2)},
                    "projected_games": int(r.get("hold_projected_games") or 0),
                    "window": parse_window(r.get("hold_weeks_covered"))}
    return out


SKILL_POS = ("QB", "RB", "WR", "TE")


# GAP-UNIVERSE-CHART-ONLY (Jeremy, 2026-10-08): a player any current-week
# published chart or projection source prices gets a row, even when ESPN's
# list does not have him. The published charts are read from the snapshots
# the chain's import step writes before the bake (the very files the chain
# builds those sections from), so the matcher can key every charted player
# against players.json.
PUBLISHED_CHART_SOURCES = ("cbs", "usatoday", "fantasycalc", "fantasypros")
RAW_SOURCES_DIR = ROOT / "data" / "raw" / "sources"
ESPN_ABSENT_REASON = "not on ESPN's list"
# JEG-502 (Jeremy GL-20, 2026-10-09): every active NFL QB/RB/WR/TE gets a row,
# priced or not. Definition and roster statuses: pipelines/lib/nfl_universe.py.
IDENTITY_BASE = ROOT / "data" / "inputs" / "sleeper_identity_base.json"
# JEG-2166: Sleeper's clubs, pulled twice a day; the identity base is Tue + Thu.
PLAYER_STATUS = ROOT / "data" / "inputs" / "player_status.json"
# JEG-1505: who has played, by id. The first is refreshed weekly and starts in
# 2024; the second reaches back to 2015 and ends in 2025, keyed by gsis id.
WEEKLY_ACTUALS = ROOT / "data" / "inputs" / "weekly_actuals_2024_2026.csv"
WEEKLY_ACTUALS_HISTORY = ROOT / "data" / "inputs" / "weekly_actuals_nflverse_2015_2025.csv.gz"
IDENTITY_SNAPSHOT = ROOT / "data" / "inputs" / "players_identity_snapshot.json"
ROSTER_FIELDS = ("roster_status", "roster_status_label", "injury_status",
                 "depth_chart_position", "depth_chart_order", "sleeper_id")


def load_identity_base(path=None):
    """The Sleeper identity base, fail-closed: the universe needs it."""
    path = Path(path or IDENTITY_BASE)
    try:
        base = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SystemExit(f"FAIL-CLOSED: identity base {path} unreadable: {e}")
    if base.get("schema") != "sleeper-identity-base-v2" or not base.get("by_sleeper_id"):
        raise SystemExit(f"FAIL-CLOSED: identity base {path} has schema "
                         f"{base.get('schema')!r} or no players")
    return base


def load_player_status(path):
    """player_status.json, or None (said in the log) when it is missing or
    fails its own check: the identity base then stands alone."""
    if not path:
        return None
    try:
        status = json.loads(Path(path).read_text(encoding="utf-8"))
        problems = check_snapshot(status)
    except (OSError, ValueError) as e:
        problems = [f"{type(e).__name__}: {e}"]
    if problems:
        print(f"player status WARNING: {path} not used: {'; '.join(problems)}")
        return None
    return status


def last_season_played(actuals, history, snapshot=IDENTITY_SNAPSHOT):
    """{player_key: newest season with a game}, joined on ids only, never names.

    {} (said in the log) when a file is missing or unreadable: nobody is added
    this bake, and nobody already in players.json leaves (espn_zero_universe
    keeps every key the comparison fixture holds)."""
    if not actuals or not history:
        return {}
    out, older = {}, 0
    try:
        by_gsis = {r["gsis_id"]: int(r["player_key"])
                   for r in json.loads(Path(snapshot).read_text(encoding="utf-8")) if r.get("gsis_id")}
        with open(actuals, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                key = int(r["player_key"])
                out[key] = max(out.get(key, 0), int(r["season"]))
        with gzip.open(history, "rt", newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                key = by_gsis.get(r["player_id"])
                if key is not None:
                    older += 1
                    out[key] = max(out.get(key, 0), int(r["season"]))
    except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError,
            csv.Error, zlib.error) as e:
        print(f"::warning title=players-who-played::not used, no player added: {type(e).__name__}: {e}")
        return {}
    if not older:
        print(f"::warning title=players-who-played::no player read from {history}; "
              "players whose last game is in it are not added")
    return out


def sleeper_key(name, pos, registry):
    """The skill player's player_key for a Sleeper name, or None."""
    key = resolve(name, position=pos, registry=registry)
    if key is None:
        key = resolve_skill(name, registry=registry)
    if key is None:
        return None
    entry = registry.by_key.get(key) or {}
    return key if entry.get("position") in SKILL_POS else None


def nfl_universe_keys(base, registry):
    """({player_key: universe record}, [records with no key]).

    The key is the players-table row the bake's own resolver places the
    Sleeper name on (position first, then a unique skill-position name, the
    same rule as the ESPN leg). A player the table does not carry yet has no
    row this bake; sync_sleeper_players.py (Sleeper identity refresh) inserts
    him, and meta.universe.nfl_active lists him meanwhile.
    """
    universe = nfl_universe.active_universe(base)
    keys = nfl_universe.assign_keys(universe, lambda name, pos: sleeper_key(name, pos, registry))
    out = {key: universe[sid] for sid, key in keys.items()}
    unkeyed = [universe[sid] for sid in sorted(universe) if sid not in keys]
    print(f"nfl universe: {len(universe)} active QB/RB/WR/TE "
          f"({len(out)} on the players table, {len(unkeyed)} not yet)")
    return out, unkeyed


def _snapshot_order(path):
    """Chronological key for a snapshot directory (week-N or a date); the
    same ordering as rebuild_comparison_chain.snapshot_sort_key."""
    import re
    return (tuple(int(n) for n in re.findall(r"\d+", path.name)), path.name)


def latest_chart_snapshots(raw_dir=None, sources=PUBLISHED_CHART_SOURCES):
    """{source: latest snapshot.json} for each published chart, chosen the way
    the chain chooses (rebuild_comparison_chain.find_latest_snapshot)."""
    raw_dir = Path(raw_dir) if raw_dir else RAW_SOURCES_DIR
    out = {}
    for source in sources:
        d = raw_dir / source
        if not d.is_dir():
            continue
        cands = [c for c in d.iterdir() if c.is_dir() and not c.name.startswith("_")
                 and (c / "snapshot.json").is_file()]
        if cands:
            out[source] = max(cands, key=_snapshot_order) / "snapshot.json"
    return out


def _chart_row_key(row, registry):
    """Canonical player_key for one published-chart snapshot row, or None.

    Supabase-imported rows carry the canonical player_key as source_player_id
    (the saver's verified key, named from public.players); it is accepted
    only when the canonical registry knows it. Any other row resolves its
    name through the canonical registry (verified aliases applied), with
    the position only splitting namesakes. Never guessed.
    """
    sid = row.get("source_player_id")
    if registry is not None and isinstance(sid, int) and not isinstance(sid, bool) \
            and sid in registry.by_key:
        return sid
    pos = (row.get("pos") or "").strip().upper()
    key = _resolve_csv_row(row.get("player_name", ""), pos, "chart-universe", registry)
    if key is None and pos in SKILL_POS:
        key = _resolve_csv_row(row.get("player_name", ""), "", "chart-universe", registry)
    return key


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def published_chart_universe(snapshots, registry):
    """Skill players each published chart prices, plus per-chart depth.

    snapshots: {source: snapshot.json path}. Returns (priced, depth):
      priced: {player_key: {"pos", "sources": [source, ...]}}. A superflex
        (2-QB) row counts as priced by that chart ("<source>:superflex").
      depth: {source: {"week", "content_vintage", "by_combo":
        {"<scoring>-<teams>": {pos: n_priced}}}} from the 1-QB rows, so the
        engine can tell a fully loaded chart (a missing player is below its
        floor) from one too shallow at a position.
    """
    priced, depth = {}, {}
    for source, path in sorted(snapshots.items()):
        path = Path(path)
        snap = json.loads(path.read_text(encoding="utf-8"))
        manifest = {}
        mpath = path.parent / "snapshot-manifest.json"
        if mpath.is_file():
            manifest = json.loads(mpath.read_text(encoding="utf-8"))
        by_combo = {}
        n_unres = 0
        for grain, rows in (("", snap.get("rows") or []),
                            (":superflex", snap.get("superflex_rows") or [])):
            seen = set()
            for row in rows:
                if not _number(row.get("value")):
                    continue
                key = _chart_row_key(row, registry)
                entry = registry.by_key.get(key) if (key is not None and registry is not None) else None
                if not entry:
                    n_unres += 1
                    continue
                pos = entry.get("position")
                if pos not in SKILL_POS:
                    continue
                label = source + grain
                rec = priced.setdefault(key, {"pos": pos, "sources": []})
                if label not in rec["sources"]:
                    rec["sources"].append(label)
                if grain:
                    continue
                combo = f"{row.get('scoring') or snap.get('default_scoring')}-" \
                        f"{row.get('teams') or snap.get('default_teams')}"
                if (combo, key) in seen:
                    continue
                seen.add((combo, key))
                cell = by_combo.setdefault(combo, {p: 0 for p in SKILL_POS})
                cell[pos] += 1
        depth[source] = {
            "week": manifest.get("week_designated"),
            "content_vintage": manifest.get("content_vintage"),
            "snapshot": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
            "by_combo": dict(sorted(by_combo.items())),
        }
        n_src = sum(1 for r in priced.values() if any(s.split(":")[0] == source for s in r["sources"]))
        print(f"chart universe: {source} prices {n_src} skill players "
              f"({n_unres} rows unresolved, skipped)")
    for rec in priced.values():
        rec["sources"].sort()
    return priced, depth


def projection_universe(intakes):
    """Skill players a projection source prices: {key: [source, ...]}.

    intakes: {source: {player_key: {scoring: ppg}}} (the bake's own
    Razzball / CBS ROS intakes, complete three-scoring reads only). A
    player counts as priced when his PPR per-game projection is above 0.
    """
    out = {}
    for source, med in sorted(intakes.items()):
        for key, ppg in med.items():
            if _number(ppg.get("ppr")) and ppg["ppr"] > 0:
                out.setdefault(key, []).append(source)
    return out


def espn_zero_universe(espn_csv, comparison_fixture, espn_med, registry,
                       priced_elsewhere=None):
    """Skill players the board carries at an ESPN value of zero (JEG-392).

    JEG-ECR-EXIT narrowed the board to ESPN's 348 *eligible* skill players,
    which orphaned 185 identities the comparison artifact still prices and
    made every downstream universe assumption (pie totals, bench mix, CBS
    ROS coverage, the source-chain coverage review) fail. ESPN's own
    projection for those players is zero, so carrying them at zero is the
    ESPN-only value, not a fill:

      - "ineligible": listed in the ESPN CSV with eligible=False (ESPN
        projects 0; includes season-ending IR, which the chart badges via
        the comparison artifact's espn_zeroed list per the IR rule).
      - "absent": not in the ESPN CSV at all, but priced/keyed by the
        comparison artifact (ESPN publishes no projection = 0).

      - "absent" too (GAP-UNIVERSE-CHART-ONLY, 2026-10-08): priced by a
        current-week published chart or projection source
        (priced_elsewhere: {player_key: [source, ...]}) but not on ESPN's
        list. ESPN shows "—" for these ("not on ESPN's list"), never 0;
        a player ESPN explicitly lists stays "ineligible" (ESPN's 0).

    Returns {player_key: {"pos", "team", "espn_status"[, "universe_sources"]}}.
    Never includes a key already in espn_med; identity still resolves
    fail-closed through the canonical registry (unresolvable names are
    skipped, never guessed).
    """
    out = {}
    with open(espn_csv, newline="") as f:
        for r in csv.DictReader(f):
            if _elig_flag(r.get("eligible")):
                continue
            pos = (r.get("pos") or "").strip()
            if pos not in SKILL_POS:
                continue
            key = _resolve_csv_row(r.get("player", ""), pos, "espn-zero",
                                   registry)
            if key is None:
                # GAP-ESPN-LEG-STATUS-EDGE: the ESPN leg (FixtureIdentity)
                # takes a unique name whatever position ESPN prints; the
                # position only splits namesakes. Same rule here, so a
                # player ESPN files under another position is "ineligible"
                # (in the leg at 0.0), not "absent".
                key = resolve_skill(r.get("player", ""), registry=registry)
            if key is None or key in espn_med or key in out:
                continue
            reg_pos = (registry.by_key.get(key) or {}).get("position") if registry is not None else None
            out[key] = {"pos": reg_pos if reg_pos in SKILL_POS else pos,
                        "team": (r.get("team") or "").strip(),
                        "espn_status": "ineligible"}
    if comparison_fixture and Path(comparison_fixture).exists():
        payload = json.loads(Path(comparison_fixture).read_text(encoding="utf-8"))
        for key in set((payload.get("player_keys") or {}).values()):
            if not isinstance(key, int) or key in espn_med or key in out:
                continue
            entry = registry.by_key.get(key) if registry is not None else None
            if not entry or entry.get("position") not in SKILL_POS:
                continue
            out[key] = {"pos": entry["position"], "team": "",
                        "espn_status": "absent"}
    for key, sources in sorted((priced_elsewhere or {}).items()):
        if key in espn_med:
            continue
        if key in out:
            out[key].setdefault("universe_sources", sorted(sources))
            continue
        entry = registry.by_key.get(key) if registry is not None else None
        if not entry or entry.get("position") not in SKILL_POS:
            continue
        out[key] = {"pos": entry["position"], "team": "",
                    "espn_status": "absent",
                    "universe_sources": sorted(sources),
                    "priced_elsewhere_only": True}
    n_inel = sum(1 for v in out.values() if v["espn_status"] == "ineligible")
    print(f"espn zero universe: {len(out)} skill players at ESPN 0 "
          f"({n_inel} ineligible, {len(out) - n_inel} absent from ESPN CSV)")
    return out


def team_games_remaining(game_rows, team_abbr, espn_csv):
    """{team: games inside ESPN's ROS window}, (first, last ROS week).

    The window is the ESPN CSV's own weeks_covered (what its ROS totals sum
    over); byes come from data/inputs/nfl_byes_2026.json, verified against
    the schedule rows (Supabase public.games: week/home/away) -- fail closed
    on any disagreement. games.status is deliberately not read: nothing
    keeps it current (GAP-GAMES-REMAINING-STALE).
    """
    byes, season_weeks = load_byes()
    problems = schedule_problems(byes, season_weeks, game_rows, team_abbr)
    if problems:
        raise SystemExit("FAIL-CLOSED: bye table disagrees with the Supabase "
                         "schedule:\n  " + "\n  ".join(problems))
    window = window_from_csv(espn_csv)
    return games_by_team(window, byes), window


def bake(args):
    registry = load_registry()

    # JEG-405 (2026-10-05): assign `today` once at the top of bake().
    # The prior-snapshot scan below reads it before the meta block ran,
    # which raised UnboundLocalError on any bake with an existing snapshot.
    today = str(_date.today())

    # ---- ESPN intake (PRIMARY LEG) -----------------------------------------
    # JEG-ECR-EXIT (2026-10-05): ESPN replaces ECR as the primary blend
    # leg. ESPN is already rest-of-season (no actuals subtraction). No
    # content-vintage gate: ESPN is daily-morning pulled and overwritten
    # in place; freshness is checked at the source pull, not here.
    espn_med, espn_snapshot_date = fetch_espn_intake(args.espn_csv, registry)

    # ---- Other comparison intakes (unchanged) --------------------------------
    rz_med, rz_snapshot_date = razzball_intake(args, registry)
    rz_carried = razzball_carried(getattr(args, "razzball_snapshot", None))
    cbsros_snapshot = args.cbsros_snapshot or _latest_cbsros_snapshot()
    cbsros_details = {}
    cbsros_med, cbsros_snapshot_date = _intake_cbsros(cbsros_snapshot,
                                                      registry, cbsros_details)

    # ---- Games remaining -----------------------------------------------------
    team_rows = query_all("teams", "?select=id,abbreviation&abbreviation=not.is.null")
    team_abbr = {r["id"]: r["abbreviation"] for r in team_rows}
    # GAP-GAMES-REMAINING-STALE (2026-10-08): games remaining = the games each
    # team plays inside ESPN's own ROS window (the CSV's weeks_covered), from
    # the season's bye table -- never from games.status, which nothing keeps
    # current (it stopped at week 2 final, giving 15/16 where the truth was 13).
    # The bye table is cross-checked against the Supabase schedule; any
    # disagreement aborts the bake.
    game_rows = query_all(
        "games", "?select=week,home_team_id,away_team_id&season=eq.2026")
    games_left, ros_window = team_games_remaining(game_rows, team_abbr,
                                                  args.espn_csv)
    print(f"games remaining: ESPN ROS weeks {ros_window[0]}-{ros_window[1]}, "
          f"per team {sorted(set(games_left.values()))}")
    # JEG-2109: the Razzball hold's own ESPN reference, through Week 18.
    espn_hold = fetch_espn_hold(args.espn_csv, registry)
    hold_windows = {h.pop("window") for h in espn_hold.values()}
    if len(hold_windows) > 1:
        raise SystemExit(f"FAIL-CLOSED: ESPN hold_weeks_covered disagree: {sorted(hold_windows)}.")
    hold_window = next(iter(hold_windows), ros_window)
    hold_games_left = games_by_team(hold_window, load_byes()[0])

    # ---- Skill-player rows ----------------------------------------------------
    # Iterate over ESPN intake keys (every charted skill player has an
    # ESPN projection). pos / team come from the ESPN CSV row; fall back
    # to the canonical registry when the CSV is silent on one.
    # GAP-UNIVERSE-CHART-ONLY: the universe is ESPN's list plus every player
    # a current-week published chart or projection source prices.
    chart_snapshots = latest_chart_snapshots(getattr(args, "raw_sources_dir", None))
    chart_priced, chart_depth = published_chart_universe(chart_snapshots, registry)
    proj_priced = projection_universe({"razzball": rz_med, "cbsros": cbsros_med})
    priced_elsewhere = {k: list(v["sources"]) for k, v in chart_priced.items()}
    for k, srcs in proj_priced.items():
        priced_elsewhere.setdefault(k, []).extend(srcs)
    espn_zero = espn_zero_universe(
        args.espn_csv, getattr(args, "comparison_fixture", None), espn_med,
        registry, priced_elsewhere=priced_elsewhere)
    skill_rows = [(k, r, None) for k, r in espn_med.items()]
    skill_rows += [(k, {"comps": {}, "pos": z["pos"], "team": z["team"],
                        "universe_sources": z.get("universe_sources"),
                        "priced_elsewhere_only": z.get("priced_elsewhere_only", False)},
                    z["espn_status"]) for k, z in sorted(espn_zero.items())]
    # JEG-502: the rest of the active NFL universe, at ESPN "absent" (ESPN has
    # no row for them) and no other leg: the engine shows 0 where a source is
    # fully loaded and a reason elsewhere (row.missingReasons).
    identity_base = load_identity_base(getattr(args, "identity_base", None))
    universe, universe_unkeyed = nfl_universe_keys(identity_base, registry)
    if nfl_universe.lost_its_clubs(identity_base):
        print("::warning title=sleeper-clubs::the Sleeper identity base has almost no clubs; "
              "no team is blanked and nobody is called a free agent on its word")
        universe = nfl_universe.without_free_agents(
            universe, lambda k: _resolve_team_abbr("", k, registry, team_abbr))
    player_status = load_player_status(getattr(args, "player_status", None))
    clubs = nfl_universe.with_newer_clubs(universe, identity_base, player_status)
    # JEG-2169: the same answer for players outside the active universe.
    listed_clubs = nfl_universe.listed_clubs(
        identity_base, player_status, lambda name, pos: sleeper_key(name, pos, registry), MIN_FANTASY_PLAYERS)
    have = {k for k, _r, _s in skill_rows}
    skill_rows += [(k, {"comps": {}, "pos": (registry.by_key.get(k) or {}).get("position") or u["pos"],
                        "team": u["team"], "universe_only": True}, "absent")
                   for k, u in sorted(clubs.items()) if k not in have]
    # JEG-1505: and everyone with a game in the last four seasons, so a player
    # who comes back is already here. No status: nothing says where he stands.
    # Only players Sleeper lists: for the rest (mostly fullbacks) the players
    # table's old club would be the only team we have.
    have |= set(clubs)
    played = nfl_universe.played_recently(last_season_played(
        getattr(args, "weekly_actuals", None), getattr(args, "weekly_actuals_history", None)))
    returning = [k for k in sorted((played & set(listed_clubs)) - have)
                 if (registry.by_key.get(k) or {}).get("position") in SKILL_POS]
    skill_rows += [(k, {"comps": {}, "pos": registry.by_key[k]["position"], "team": ""}, "absent")
                   for k in returning]
    print(f"played in the last {nfl_universe.PLAYED_SEASONS} seasons: {len(returning)} players added")

    def place(key, espn_row):
        """(team on the row, ESPN's team or "") for one player."""
        # Team: the ESPN CSV, then Sleeper, then the players table. The
        # players table is last because no code in this repo updates its team_id
        # after the insert, so it keeps the club he was released from
        # (JEG-2166: Aaron Rodgers showed PIT with status "Free agent").
        team = _resolve_team_abbr(espn_row["team"], key, registry,
                                  team_abbr)
        if not (espn_row["team"] or "").strip():
            team = listed_clubs.get(key, team)
        # Track whether ESPN itself placed this player on a team. Free
        # agents (team="" in the CSV) divide ROS by the window length, not
        # by a universe team's game count, matching load_espn_lists (the
        # DDF leg).  The universe team still goes on the row for display.
        espn_has_team = bool((espn_row["team"] or "").strip())
        espn_team = team if espn_has_team else ""
        uni = clubs.get(key)
        if uni and (not espn_has_team or universe[key]["roster_status"] == "free_agent"):
            # Sleeper's team, from the newer of its two files and the same
            # record as roster_status: "" when neither has a club for him,
            # also when ESPN still lists his last one.
            team = uni["team"]
        return team, espn_team

    # JEG-2192: CBS's total spread over the games the team has left, counted in
    # CBS's own capture. From here on cbsros_med is the rate DDF Value uses.
    cbsros_med, cbsros_games, cbsros_team_games, no_count = spread_players(
        cbsros_med, cbsros_details, {k: place(k, r)[0] for k, r, _s in skill_rows},
        cbsros_snapshot_date)
    print(f"cbsros games: {len(cbsros_games)} players spread over their team's games left; "
          f"{len(cbsros_team_games)} teams counted")
    if no_count:
        print("::warning title=cbsros-games::no usable count of games left, CBS's own per-game "
              "number kept for: " + "; ".join(no_count))

    players = []
    n_unplaceable = 0
    for key, espn_row, espn_status in skill_rows:
        v = espn_row["comps"]
        pos = espn_row["pos"]
        team, espn_team = place(key, espn_row)
        espn_has_team = bool(espn_team)
        uni = clubs.get(key)

        # ESPN-PRIMARY (2026-10-05, JEG-ECR-EXIT): the board's primary
        # number IS the ESPN leg. ESPN is already rest-of-season so
        # espn_ros_comps is taken as-is (no actuals subtraction). Missing
        # components default to 0.0 — fantasy_points() treats 0 identically
        # to "missing" (stats.get(k, 0.0)) so no KeyError and no fill.
        espn_ros_comps = {c: v.get(c, 0.0) for c in COMPS}
        blend = dict(espn_ros_comps)  # primary = ESPN comps
        espn_complete = pos in NEED and all(c in v for c in NEED[pos])
        espn_covered = sorted(c for c in COMPS if c in v)

        z = rz_med.get(key, {})
        rz_complete = (pos in ("QB", "RB", "WR", "TE")
                       and all(s in z for s in SCORINGS))
        rz_covered = sorted(s for s in SCORINGS if s in z)

        c = cbsros_med.get(key, {})
        cbsros_complete = (pos in ("QB", "RB", "WR", "TE")
                           and all(s in c for s in SCORINGS))
        cbsros_covered = sorted(s for s in SCORINGS if s in c)

        row = {
            "player_key": key,
            "name": require_canonical_name(key, registry=registry),
            "pos": pos,
            "team": team,
            # Primary leg = ESPN (already ROS, no actuals subtraction).
            "espn_ros": {s: pts(blend, s) for s in SCORINGS},
            "espn_complete": bool(espn_complete),
            "espn_comp_count": sum(1 for c in COMPS if c in v),
            "espn_covered": espn_covered,
            "rz_complete": bool(rz_complete),
            "rz_comp_count": len(rz_covered),
            "rz_covered": rz_covered,
            "cbsros_complete": bool(cbsros_complete),
            "cbsros_comp_count": len(cbsros_covered),
            "cbsros_covered": cbsros_covered,
            "blend_ros": {s: pts(blend, s) for s in SCORINGS},
            # pricing label: the board's primary number is 100% ESPN.
            # ESPN-purity (extended 2026-10-05) now covers skill players
            # too — the primary blend is ESPN-sourced for every position.
            "pricing": "espn_only",
        }
        if espn_status:
            # JEG-392: ESPN projects this player at zero (ineligible or not
            # published). The ESPN-only primary value is therefore 0.
            row["espn_zeroed"] = True
            row["espn_status"] = espn_status
            if espn_status == "absent":
                # GAP-UNIVERSE-CHART-ONLY: missing, not 0. The page shows
                # ESPN as "—" with this reason.
                row["espn_missing_reason"] = ESPN_ABSENT_REASON
        if espn_row.get("universe_sources"):
            # Which current-week sources price this player (why he has a row
            # although ESPN's list does not carry him at a value).
            row["universe_sources"] = list(espn_row["universe_sources"])
        if uni:
            # JEG-502: roster status for search and the row's reason.
            for field in ROSTER_FIELDS:
                if uni.get(field) not in (None, ""):
                    row[field] = uni[field]
            if uni.get("roster_status_inferred"):
                row["roster_status_inferred"] = True
        if (uni and espn_status == "absent" and not row.get("universe_sources")
                and not rz_complete and not cbsros_complete):
            # In the row set only because he is in the active NFL universe
            # (also when an earlier bake left his slug in the comparison
            # fixture): nothing prices him.
            row["universe_only"] = True
            row["unpriced_reason"] = nfl_universe.unpriced_reason(uni)

        # games_remaining: the team's games inside the ESPN window (bye
        # excluded).  This is the display/Razzball value and must match
        # games_in_window(team) so test_players_json_games_match_window
        # stays green.
        gr = games_left.get(canonical_team(team)) if team else (
            ros_window[1] - ros_window[0] + 1)
        row["games_remaining"] = gr
        # ppg divisor: for players ESPN places on a team, that team's games;
        # for free agents (empty team in the CSV), use the window length —
        # ESPN projects every ROS week for a teamless player.  This matches
        # load_espn_lists in the DDF leg.
        ppg_divisor = games_left.get(canonical_team(espn_team)) if espn_has_team else (
            ros_window[1] - ros_window[0] + 1)
        # espn_expected_games = the count of ROS weeks where ESPN projects
        # any scoring stat for this player (JEG-535). Since JEG-702 it no
        # longer divides ESPN's published rate; only the JEG-555 Razzball
        # hold reads it (ESPN per game played, below).
        eg = espn_row.get("espn_projected_games")
        row["espn_expected_games"] = eg
        # JEG-392: ESPN-zeroed rows publish no ESPN per-game projection and
        # no ESPN-relative deltas (ESPN has none to compare against), the
        # same contract the pre-JEG-ECR-EXIT fixture used for ESPN-unpriced
        # players. The chart's ESPN pools (curves, waiver lines, bench mix)
        # therefore see exactly the ESPN-priced players, as before.
        has_espn = not espn_status
        if ppg_divisor:
            # JEG-702 (Jeremy 2026-10-16, "Undo ESPN only; hold keeps
            # comparing per game played"): ESPN's published rate is ROS
            # points / team games remaining (bye excluded), the pre-JEG-535
            # basis, so a part-timer's few projected games no longer price
            # him like a starter.
            if has_espn:
                row["blend_ppg"] = {s: round(v / ppg_divisor, PPG_DECIMALS) for s, v in row["blend_ros"].items()}
                row["espn_ppg"] = {s: round(v / ppg_divisor, PPG_DECIMALS) for s, v in row["espn_ros"].items()}
            # The JEG-555 hold still compares Razzball against ESPN per
            # game PLAYED (the weeks ESPN projects him in, else team games), so
            # Razzball's held set and values are unchanged by JEG-702 -- and by
            # JEG-2109: this ESPN rate runs through Week 18, as Razzball's does,
            # also for a player whose counted weeks are all 0.
            hold = espn_hold.get(key) or ({"ros": row["espn_ros"], "projected_games": eg}
                                          if has_espn and not espn_hold else None)
            espn_played_ppg = None
            if hold:
                hold_divisor = hold_games_left.get(canonical_team(espn_team)) if espn_has_team else (
                    hold_window[1] - hold_window[0] + 1)
                espn_played = hold["projected_games"] or hold_divisor
                espn_played_ppg = {s: round(v / espn_played, PPG_DECIMALS)
                                   for s, v in hold["ros"].items()}
                # The other readers of the hold (hold_espn_ppg: the Razzball
                # leg, the fidelity pulse) get this same rate, so they hold
                # back the same players (JEG-2181).
                row["espn_hold_ppg"] = espn_played_ppg
            # Razzball: rz_ros = rz_ppg x the pipeline's OWN games_remaining.
            # Razzball's displayed Games/totals are doubled (Allen: 32 games)
            # and are NEVER used. The source-accounting audit below fails the
            # build if rz_filled_ros != rz_ppg x games_remaining.
            rz_held = None
            if rz_complete:
                rz_held = razzball_outlier_reason(
                    z, espn_played_ppg,
                    {s: c[s] for s in SCORINGS} if cbsros_complete else None)
                if key in rz_carried:   # JEG-2174: not on Razzball's list now
                    row["rz_carried_from"] = rz_carried[key]
            if rz_held:
                # JEG-555 fail-closed: held, not zeroed or filled.
                row["rz_complete"] = False
                row["rz_comp_count"] = 0
                row["rz_covered"] = []
                row["rz_held"] = rz_held
            elif rz_complete:
                row["rz_ppg"] = {s: round(z[s], PPG_DECIMALS) for s in SCORINGS}
                row["rz_ros"] = {s: round(z[s] * gr, 2) for s in SCORINGS}
                row["rz_filled_ppg"] = dict(row["rz_ppg"])
                row["rz_filled_ros"] = dict(row["rz_ros"])
                if has_espn:
                    row["delta_rz_espn"] = round(
                        row["rz_filled_ros"]["ppr"] - row["espn_ros"]["ppr"], 2)
                    row["delta_rz_espn_ppg"] = round(
                        row["rz_filled_ppg"]["ppr"] - row["espn_ppg"]["ppr"], 2)
            # CBS ROS: CBS's total / the games the team has left (JEG-2192),
            # which is CBS's own per-game number unless it projects the player
            # for fewer games. No ROS fill here: the curve re-prices live
            # from cbsros_ppg via the two-tier math (JEG-33); the comparison
            # dashboard reads the baked cbsros DDF leg.
            if cbsros_complete:
                row["cbsros_ppg"] = {s: round(c[s], PPG_DECIMALS) for s in SCORINGS}
                if key in cbsros_games:
                    row["cbsros_games"] = cbsros_games[key]
        if (espn_row.get("priced_elsewhere_only")
                and key not in universe
                and not any(src.split(":")[0] in PUBLISHED_CHART_SOURCES
                            for src in row.get("universe_sources", []))
                and not row.get("rz_ppg") and not row.get("cbsros_ppg")):
            # Projection-only player whose per-game projection cannot be
            # placed (no team / games remaining): no value would show.
            n_unplaceable += 1
            continue
        players.append(row)

    # GAP-029 (Jeremy 2026-10-08, JEG-211 reconfirmed): kickers and team
    # defenses are not carried. The chart excludes them and nothing else
    # read them, so the bake publishes skill positions only; the audit below
    # rejects any other position.
    # Revival: the K/DST block is in bake_players.py at dac0ff2
    # (docs/claude-log/2026-10-08-kdst.md).

    # rank by primary (ESPN-based) full-PPR value for convenience
    players.sort(key=lambda p: p["blend_ros"]["ppr"], reverse=True)

    # ---- prior bake snapshot: ROS values for week-over-week movement ---------
    # JEG-ECR-EXIT (2026-10-05): the prior section previously read
    # fp_season_projections at a prior snapshot_date and subtracted banked
    # actuals. With ECR retired, the prior is sourced from the previous
    # baked fixture (data/fixtures/snapshots/players_<date>.json), written
    # by every bake just before the rebuild. blend_ros is now ESPN-primary
    # so prior_blend_ros / prior_espn_ros carry the same value.
    prior_date = None
    prior_espn_ros, prior_blend_ros = {}, {}
    snap_candidates = []
    for sp in SNAPSHOT_DIR.glob("players_*.json"):
        try:
            d = json.loads(sp.read_text()).get("meta", {}).get("as_of", "")
            if d and d < today:
                snap_candidates.append((d, sp))
        except Exception:
            continue
    if snap_candidates:
        prior_date, prior_path = sorted(snap_candidates)[-1]
        prior_payload = json.load(open(prior_path))
        for pp in prior_payload.get("players", []):
            pk = pp.get("player_key")
            if pk is None:
                continue
            prior_espn_ros[pk] = pp.get("espn_ros")
            prior_blend_ros[pk] = pp.get("blend_ros")
        print(f"prior bake: {prior_path.name} "
              f"({len(prior_espn_ros)} players with espn_ros/blend_ros)")
    for p in players:
        pk = p["player_key"]
        if pk in prior_espn_ros:
            p["prior_espn_ros"] = prior_espn_ros[pk]
            p["prior_blend_ros"] = prior_blend_ros[pk]
        elif "prior_espn_ros" not in p:
            p["prior_espn_ros"] = None
            p["prior_blend_ros"] = None

    # ---- positional shade / demeaned deltas -----------------------------------
    # JEG-ECR-EXIT (2026-10-05): the shade baseline was ESPN-vs-ECR
    # (ESPN reads compared to the ECR primary). With ESPN now primary,
    # the comparison shade stays meaningful (Razzball vs ESPN) but
    # the ECR-vs-ESPN shade disappears (it is now zero by construction).
    def _shade(leg_ppg, leg_complete, label):
        out = {}
        for pos in ("QB", "RB", "WR", "TE"):
            vals = [r[leg_ppg]["ppr"] - r[leg_complete]["ppr"] for r in players
                    if r["pos"] == pos and r.get(leg_ppg) and r.get(leg_complete)
                    # JEG-392: ESPN-zeroed rows measure ESPN's absence, not
                    # its bias; they must not move the positional shade.
                    and not r.get("espn_zeroed")]
            # leg_ppg is the comparison leg, leg_complete is ESPN (primary):
            # shade = mean(comparison_ppg - espn_ppg); positive = ESPN cooler.
            out[pos] = {"ppr": round(sum(vals) / len(vals), 3)} if vals else {"ppr": 0.0}
        return out

    rz_shade_ppg = _shade("rz_filled_ppg", "espn_ppg", "rz")
    # ESPN-vs-ESPN shade is zero by construction (ESPN primary vs itself);
    # keep an empty entry so the meta.disagree_baseline_note can still
    # reference shade_ppg without a structural fork.
    shade_ppg = {p: {"ppr": 0.0} for p in ("QB", "RB", "WR", "TE")}
    for p in players:
        if p.get("delta_rz_espn_ppg") is not None:
            p["delta_rz_espn_ppg_demeaned"] = round(
                p["delta_rz_espn_ppg"] - rz_shade_ppg[p["pos"]]["ppr"], 2)

    # ---- source-accounting audit (fail-closed) ---------------------------------
    # Every row must account for its sources. Pricing labels are set per
    # position above and are NEVER overwritten by a universal loop (the
    # retired bake's defect). ESPN-purity (extended 2026-10-05): every
    # ESPN-labeled value comes from ESPN projections only. The primary
    # blend is 100% ESPN for skill players too — espn_ros IS the primary.
    violations = []
    seen_keys = set()
    for p in players:
        pid = f"{p['name']} (key={p['player_key']})"
        if p["player_key"] in seen_keys:
            violations.append(f"{pid}: two rows share this player_key")
        seen_keys.add(p["player_key"])
        if p.get("universe_only") and any(
                p.get(f) for f in ("espn_ppg", "rz_ppg", "cbsros_ppg", "blend_ppg")):
            violations.append(f"{pid}: universe-only row carries a projection")
        pricing = p.get("pricing")
        if p["pos"] not in SKILL_POSITIONS:
            violations.append(f"{pid}: position {p['pos']!r} is not carried "
                              "(skill positions only; K/DST removed, GAP-029)")
            continue
        if pricing != "espn_only":
            violations.append(f"{pid}: skill pricing must be 'espn_only' "
                              f"(ESPN-primary, JEG-ECR-EXIT), got '{pricing}'")
        if p.get("blend_ros") is None or p.get("espn_ros") is None:
            violations.append(f"{pid}: skill row missing espn/blend legs")
        # ESPN comps consistency: espn_ros must equal pts(espn_ros_comps).
        espn_entry = espn_med.get(p["player_key"])
        if espn_entry:
            v = espn_entry["comps"]
            comps_full = {c: v.get(c, 0.0) for c in COMPS}
            check = {s: pts(comps_full, s) for s in SCORINGS}
            for s in SCORINGS:
                if abs(check[s] - p["espn_ros"][s]) > 0.01:
                    violations.append(
                        f"{pid}: espn_ros[{s}] inconsistent with "
                        "ESPN-med recomputation")
                    break
        # Razzball doubling guard: rz_filled_ros == rz_ppg x games_remaining.
        if p.get("rz_filled_ros"):
            gr = p.get("games_remaining")
            z = rz_med.get(p["player_key"], {})
            for s in SCORINGS:
                if abs(p["rz_filled_ros"][s] - round(z.get(s, 0) * (gr or 0), 2)) > 0.01:
                    violations.append(
                        f"{pid}: rz_filled_ros[{s}] != rz_ppg x games_remaining "
                        "(Razzball doubled-games guard)")
                    break
        if p.get("rz_complete") and not p.get("rz_filled_ros"):
            violations.append(f"{pid}: complete Razzball coverage but "
                              "rz_filled_ros missing")
    if violations:
        raise SystemExit("SOURCE-ACCOUNTING AUDIT FAILED:\n  " +
                         "\n  ".join(violations))
    print(f"source-accounting audit passed ({len(players)} players)")

    # ---- preseason ECR ranks (preseason reference only, post-ECR-EXIT) ------
    # ECR ranks are preseason-snapshot ranks (data/inputs/ecr_draft.json) —
    # they describe draft rankings before the season started, not the
    # full-season ECR leg that the bake used to consume. Kept for the
    # preseason-rank comparison column; not a runtime input.
    ranks, pecr_report = load_preseason_ecr_ranks(registry=registry)
    annotate_rows(players, ranks)
    print(f"preseason ECR ranks: {pecr_report['resolved']} resolved, "
          f"{pecr_report['unmatched']} unmatched")

    # ---- meta ---------------------------------------------------------------------
    # JEG-405: `today` is assigned once at the top of bake(); do not reassign.
    meta = {
        "as_of": today,
        "prior_blend_snapshot": str(prior_date) if prior_date else None,
        "espn_snapshot": str(espn_snapshot_date),
        "rz_snapshot": str(rz_snapshot_date),
        "cbsros_snapshot": str(cbsros_snapshot_date),
        # GAP-BAKE-ON-CHANGE: content identity of each projection input (a
        # date cannot tell two same-day saves apart). The chain builds a
        # section only from the input with this exact id
        # (pipelines/projection_identity.py).
        "espn_snapshot_id": projection_identity.file_id(args.espn_csv),
        "cbsros_snapshot_id": projection_identity.file_id(cbsros_snapshot),
        "rz_snapshot_id": (projection_identity.file_id(args.razzball_snapshot)
                           if getattr(args, "razzball_snapshot", None) else None),
        "n_players": len(players),
        "n_espn_complete": sum(1 for p in players if p["espn_complete"]),
        "n_rz_complete": sum(1 for p in players if p["rz_complete"]),
        "n_rz_held": sum(1 for p in players if p.get("rz_held")),
        "n_rz_carried": sum(1 for p in players if p.get("rz_carried_from")),
        "n_cbsros_complete": sum(1 for p in players
                                 if p.get("cbsros_complete")),
        # GAP-UNIVERSE-CHART-ONLY (Jeremy, 2026-10-08): the universe is
        # ESPN's list plus every player a current-week published chart or
        # projection source prices. chart_depth is each chart's priced count
        # per position and league combo (1-QB rows), for the engine's
        # "absent from a fully loaded chart = 0, unless the chart is too
        # shallow at that position" rule.
        "universe": {
            "note": ("Rows = ESPN's list (priced or listed at 0) + players "
                     "any current-week published chart or projection source "
                     "prices. A player not on ESPN's list is espn_status "
                     "'absent' (ESPN shown as missing, never 0)."),
            "n_espn_listed": sum(1 for p in players if p.get("espn_status") != "absent"),
            "n_not_on_espn": sum(1 for p in players if p.get("espn_status") == "absent"),
            "chart_only": sorted(
                p["player_key"] for p in players
                if p.get("espn_status") == "absent" and any(
                    s.split(":")[0] in PUBLISHED_CHART_SOURCES
                    for s in p.get("universe_sources", []))),
            "n_projection_unplaceable_skipped": n_unplaceable,
            "chart_depth": chart_depth,
            # JEG-502: every active NFL QB/RB/WR/TE has a row; counts by
            # roster status (also reported in the fidelity pulse).
            "nfl_active": nfl_universe.summary(players, identity_base, universe_unkeyed),
        },
        "scoring_note": "No INT/fumble data in season sources; values exclude them.",
        "ppg_note": ("Per-game points = ROS fantasy points / the games the "
                     "team plays inside ESPN's ROS window (weeks_covered "
                     "minus the bye when it falls inside). The window ends at "
                     f"Week {LAST_COUNTED_WEEK} (JEG-2109)."),
        "espn_hold_note": ("espn_hold_ppg = ESPN per game played over every "
                           f"unplayed week through Week {LAST_NFL_WEEK}. Only the "
                           "Razzball hold reads it: Razzball's rate still covers "
                           "that week (JEG-555, JEG-2109)."),
        "ros_weeks": f"{ros_window[0]}-{ros_window[1]}",
        "espn_note": ("espn_ros/espn_ppg = ESPN primary leg: pure ESPN read "
                      "over priced components, with missing components "
                      "defaulting to 0 (never zero-filled from another input). "
                      "JEG-ECR-EXIT (2026-10-05): ESPN is now the primary leg "
                      "for skill players — espn_ros IS blend_ros for skill "
                      "rows. Every ESPN-labeled field is sourced ONLY from "
                      "ESPN projections."),
        "rz_note": ("rz_ppg = pure Razzball per-game projection read "
                    "(rz_std_ppg / rz_half_ppr_ppg / rz_ppr_ppg — already pure "
                    "per-game rates). rz_ros = rz_ppg x the pipeline's own "
                    "games_remaining: Razzball's displayed Games column and "
                    "counting totals are DOUBLED (e.g. Josh Allen: 32 games) "
                    "and are never used as ROS totals — the source-accounting "
                    "audit fails the build if rz_filled_ros != rz_ppg x "
                    "games_remaining. rz_filled_ppg/rz_filled_ros = Razzball "
                    "where priced (complete reads need no component fill). "
                    "delta_rz_espn(_ppg) is filled minus full ESPN. Verified "
                    "independent third projection source 2026-09-17 (rank corr "
                    "vs ECR 0.78-0.91, never 0.99+; deviations largely "
                    "independent of ESPN). Source: the Razzball snapshot imported from "
                    "public.razzball_projections (the same vintage the "
                    "comparison chain's Razzball section is built from); "
                    "rz_snapshot is its vintage."),
        "cbsros_team_games": cbsros_team_games,
        "cbsros_note": CBSROS_NOTE,
        "method_note": ("Primary trade value (blend_ros/blend_ppg): JEG-ECR-EXIT "
                        "(2026-10-05) the primary value IS the ESPN leg — ESPN "
                        "season projections (already rest-of-season, no actuals "
                        "subtraction) translated to fantasy points with the DDF "
                        "value-above-waivers methodology applied. Razzball "
                        "/ CBS ROS live in the comparison columns (no ESPn now "
                        "primary). The chart engine applies the DDF "
                        "value-above-waivers methodology: raw value is projected "
                        "points above the positional waiver line; each 1-point "
                        "slice is priced on a two-tier marginal curve (bench "
                        "rate below the starter line, starter rate above, smooth "
                        "S-curve glide of 25% of starter-minus-waiver); bench "
                        "totals exactly 15% and starters 85% per position before "
                        "rounding; 70-point display scale."),
        "shade_baseline_ppg": shade_ppg,
        "disagree_baseline_note": (
            "JEG-ECR-EXIT (2026-10-05): the prior ESPN-vs-ECR shade baseline "
            "is gone (ESPN is the primary leg, so ESPN-vs-ESPN is zero by "
            "construction). The Razzball comparison shade is still "
            "measured against ESPN: rz_shade_ppg = mean(rz_filled_ppg - "
            "espn_ppg). Positive shade = comparison cooler than ESPN; "
            "negative = warmer. delta_rz_espn_ppg_demeaned "
            "subtract the positional baseline so rank gaps are genuine "
            "ordering differences, not shade."),
        "pricing_note": ("pricing labels are uniform 'espn_only' across all "
                         "positions (JEG-ECR-EXIT 2026-10-05): the primary "
                         "value IS ESPN, with ESPN-purity (every ESPN-labeled "
                         "field sourced ONLY from ESPN projections) for every "
                         "charted position. The source-accounting audit rejects any "
                         "other label."),
    }

    # Fail-closed name gate: every display name == players.full_name for its key.
    assert_canonical_names(
        [(p["player_key"], p["name"]) for p in players],
        registry=registry, context="players.json")
    from content_observations import recorded_scopes
    meta["content_observation_scopes"] = recorded_scopes()
    meta["dataset_status"] = build_dataset_status(
        meta, players, snapshot_dir=str(SNAPSHOT_DIR), rz_live=True)
    meta["preseason_ecr"] = pecr_note()

    # ---- snapshot the previous fixture, then write ------------------------------
    out_path = FIXTURE_DIR / "players.json"
    if out_path.exists():
        SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
        prev = json.load(open(out_path))
        prev_asof = (prev.get("meta") or {}).get("as_of", "unknown")
        snap_path = SNAPSHOT_DIR / f"players_{prev_asof}.json"
        if not snap_path.exists():
            snap_path.write_text(json.dumps(prev, indent=1))
            print(f"snapshotted previous fixture -> {snap_path.name}")

    payload = {"meta": meta, "players": players}
    out_path.write_text(json.dumps(payload, indent=1))
    print(f"wrote {out_path} ({len(players)} players)")

    # JEG-ECR-EXIT (2026-10-05): actuals were subtracted from the (now
    # retired) ECR leg. ESPN is already rest-of-season — no actuals needed.
    # The actuals_<date>.json banking is dropped; prior bake deltas now come
    # from the snapshotted previous fixture (data/fixtures/snapshots/).

    # sanity: top 8 primary-value PPR
    for p in players[:8]:
        print(p["name"], p["pos"], p["team"], p["blend_ros"]["ppr"],
              "espn" if p["espn_complete"] else "espn-partial")

    return {"meta": meta, "n_players": len(players)}


def main():
    ap = argparse.ArgumentParser(description="Repo-owned players.json bake")
    ap.add_argument("--espn-csv", default=str(INPUTS_DIR / "espn_projections.csv"))
    ap.add_argument("--razzball-snapshot", default=None,
                    help="Razzball snapshot.json (import_supabase_references.py "
                         "--source razzball); default: latest under "
                         "data/raw/sources/razzball/, else --razzball-csv")
    ap.add_argument("--razzball-csv", default=None,
                    help="legacy Razzball CSV; used only when no snapshot "
                         "exists (or when given explicitly)")
    ap.add_argument("--cbsros-snapshot", default=None,
                    help="CBS ROS snapshot.json path; default: latest dated "
                         "snapshot under data/raw/sources/cbsros/")
    ap.add_argument("--comparison-fixture",
                    default=str(FIXTURE_DIR / "comparison-sources-data.json"),
                    help="comparison artifact whose keyed identities the board "
                         "must carry (JEG-392); ESPN-absent ones bake at 0")
    ap.add_argument("--identity-base", default=str(IDENTITY_BASE),
                    help="Sleeper identity base (JEG-502: the active NFL "
                         "universe every row set must cover)")
    ap.add_argument("--player-status", default=str(PLAYER_STATUS),
                    help="Sleeper's twice-daily club and injury file; its club "
                         "is used when it is newer than the identity base")
    ap.add_argument("--weekly-actuals", default=str(WEEKLY_ACTUALS),
                    help="weekly fantasy points since 2024 by player_key (JEG-1505: who has played)")
    ap.add_argument("--weekly-actuals-history", default=str(WEEKLY_ACTUALS_HISTORY),
                    help="the same from 2015 to 2025, by gsis id")
    ap.add_argument("--raw-sources-dir", default=str(RAW_SOURCES_DIR),
                    help="where the imported published-chart snapshots live "
                         "(GAP-UNIVERSE-CHART-ONLY: every player they price "
                         "gets a row)")
    args = ap.parse_args()
    if args.razzball_snapshot is None and args.razzball_csv is None:
        latest = _latest_razzball_snapshot()
        args.razzball_snapshot = str(latest) if latest else None
    if args.razzball_csv is None:
        args.razzball_csv = str(INPUTS_DIR / "razzball_projections.csv")
    result = bake(args)
    print(json.dumps({k: v for k, v in result["meta"].items()
                      if k in ("as_of", "prior_blend_snapshot",
                               "n_players", "n_espn_complete",
                               "n_rz_complete", "n_cbsros_complete")}, indent=1))


if __name__ == "__main__":
    main()
