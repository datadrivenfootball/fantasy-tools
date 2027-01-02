#!/usr/bin/env python3
"""Python reference for every value the page shows: the source-neutral value
pipeline (JEG-508).

Written from docs/methodology.md "Value Pipeline (source-neutral,
2026-10-09)", steps VP-0..VP-12 and the decided OC table, and from nothing
else: not from the browser engine (curve-widget.js / value-model.js) and not
from the clean-room spec reference (pipelines/spec_reference/). The three are
written independently on purpose; pipelines/value_check.py diffs this module
against the engine on every chain run (JEG-479).

Two layers:

  run_pipeline(league, sources, pos_of, included, ...)
      The math, VP-0 to VP-7, on plain inputs: each source's natives
      (points per game for a projection, trade value for a chart), the league
      setting and the included set. tests/test_value_reference_worked_example
      runs it on tests/fixtures/value_pipeline_worked_example.json and checks
      every intermediate to 1e-6.

  Setting / compute(inp, setting)
      The build's inputs (data/fixtures/current/comparison-sources-data.json,
      players.json, the week history in dist/assets/history): which sources
      are eligible and included (VP-1), their natives at the setting, the
      prior week (VP-8), and the page's rows per tab (VP-11) in the shape
      value_check compares.

Every "Lead's reading" in the spec is followed as written. Where this module
had to choose a reading the spec leaves open it says "Reference reading" at
the spot; the list is also on JEG-508 and in docs/claude-log.md.
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "pipelines"))
sys.path.insert(0, str(REPO / "pipelines" / "lib"))
sys.path.insert(0, str(REPO))

from lib.roster_convention import (
    bench_seats as _convention_bench_seats,
    starter_line as _convention_starter_line,
    waiver_line as _convention_waiver_line,
    waiver_band_line as _convention_waiver_band_line,
    market_bench_ratios as _convention_market_bench_ratios,
    vorp_bench_allocate as _vorp_bench_allocate,
    vorp_bench_discount as _vorp_bench_discount,
    league_depth as _league_depth,
    market_order as _market_order,
    replacement_waiver_index as _replacement_waiver_index,
    POSITIONS as _CONV_POSITIONS,
)
from lib import fractional_seats as _FS  # noqa: E402  (JEG-1335: fractional flex and bench seats)
from nfl_week import today_ny  # noqa: E402  (JEG-1177: one New York-time calendar)
from week_state import week_state as _week_state  # noqa: E402  (JEG-1177: shared defaultWeek rule)

VERSION = "value-reference-002/2"
PIPELINE_VERSION = "value-pipeline/2"
FIXTURE = REPO / "data" / "fixtures" / "current" / "comparison-sources-data.json"
PLAYERS = REPO / "data" / "fixtures" / "current" / "players.json"
HISTORY = REPO / "dist" / "assets" / "history"
DIVERGENCE_RESOLUTIONS = REPO / "data" / "source-divergence-resolutions.json"


def sum(values):  # noqa: A001 - on purpose, so every total in this module adds the way the page does
    """Left to right, one rounding per step: the additions value-model.js makes.

    From Python 3.12 the built-in sum() carries the rounding error along, so its last bit can differ from the page's.
    That bit decides an exact tie: two players on the same projected points swapped places here only, and the last
    rosterable spot went to another player than on the page (JEG-2109, tests/test_value_reference_ties.py)."""
    total = 0
    for v in values:
        total += v
    return total


# ---------------------------------------------------------------------------
# VP-0 definitions and constants
# ---------------------------------------------------------------------------

POSITIONS = ("QB", "RB", "WR", "TE")
POS_ORDER = {p: i for i, p in enumerate(POSITIONS)}
FLEX_ELIGIBLE = ("RB", "WR", "TE")
BENCH_MIX_12 = {"QB": 14, "RB": 28, "WR": 35, "TE": 6}  # legacy reference; bench allocation uses the convention module
IMPUTE_MIN_FIT = 3
ESTIMATE_FIT_N = 10
DEFAULT_BENCH_SHARE = 0.15
PIE_PER_STARTING_SLOT = 28.0
# The pie's total basis (JEG-1745). "per_team" = budget_per_team x teams, so a
# league's values sum to its budget; the default since Jeremy, 2026-12-09: "in
# a 12 team league, the whole pie is 12 x 200". "per_slot_28" = the old OC-1
# total, 28 x teams x starting slots, kept to reproduce earlier results. The
# pipeline is linear in the pie, so the two differ by 200 / (28 x starters).
PIE_BASIS_PER_SLOT = "per_slot_28"
PIE_BASIS_PER_TEAM = "per_team"
PIE_BASES = (PIE_BASIS_PER_SLOT, PIE_BASIS_PER_TEAM)
DEFAULT_PIE_BASIS = PIE_BASIS_PER_TEAM
BUDGET_PER_TEAM = 200.0
GROUPS = tuple(f"{p}|{r}" for p in POSITIONS for r in ("starter", "bench"))

# The page's sources (VP-0) and series (VP-11).
PUBLISHED = ("usatoday", "fantasycalc", "fantasypros", "cbs")
PROJECTIONS = ("espn", "cbsros", "razzball")
SOURCES = (*PUBLISHED, *PROJECTIONS)          # source-key order
FAMILY = {**{k: "chart" for k in PUBLISHED}, **{k: "projection" for k in PROJECTIONS}}
VORP_KEYS = {"espn_vorp": "espn", "cbsros_vorp": "cbsros", "razzball_vorp": "razzball"}
SERIES_KEYS = (*SOURCES, *VORP_KEYS)
PPG_FIELD = {"espn": "espn_ppg", "cbsros": "cbsros_ppg", "razzball": "rz_ppg"}
VIEWS = ("indexed", "vorp", "adj")
# VP-11: the series drawn in each tab. Projections in the Indexed tab carry
# their Adjusted values (available, off by default, OC-7); in the VORP vs
# waivers tab they are drawn only as *_vorp.
VIEW_SERIES = {
    "indexed": (*PUBLISHED, *PROJECTIONS),
    "vorp": (*PUBLISHED, *VORP_KEYS),
    "adj": (*PUBLISHED, *PROJECTIONS),
}
COMPOSITE_KEY = "ddf_value"
DDF_VERSIONS = {"ddf_value": "blended", "ddf_value_charts": "charts", "ddf_value_projections": "projections"}
# JEG-1073 (Jeremy, 2026-10-25): DDF Value = the Adjusted trade charts, equal
# weight; the projections version is the alternate. Reverses JEG-804.
DDF_FAMILY = {"blended": "chart", "charts": "chart", "projections": "projection"}
# JEG-2063 (Jeremy, 2026-12-22, "Under 2 charts"): the blended DDF Value
# averages the charts only while at least MIN_CURRENT_CHARTS are current (in I,
# not on a red hold; the week view already left out a chart on an older week).
# Under it, the blended version is the projections version. value-model.js
# MIN_CURRENT_CHARTS / vpDdfBasis is the twin.
MIN_CURRENT_CHARTS = 2


def ddf_basis(sources: dict, inc: list, hidden: set | None = None) -> str:
    """"charts" | "projections": the family the blended DDF Value averages.
    With no current projection the charts stay (no all-blank fallback)."""
    h = hidden or set()
    current = [k for k in inc if k not in h]
    charts = sum(1 for k in current if sources[k].family == "chart")
    projections = sum(1 for k in current if sources[k].family == "projection")
    return "projections" if charts < MIN_CURRENT_CHARTS and projections > 0 else "charts"


def ddf_family(version: str, basis: str = "charts") -> str:
    """DDF_FAMILY with JEG-2063's switch applied to the blended version."""
    return "projection" if version == "blended" and basis == "projections" else DDF_FAMILY[version]


def value_above_waivers(row: dict, basis: str = "charts") -> float | None:
    """The site's Value above waivers for one run_pipeline row (answer_tables.cjs valueAboveWaivers and ddf-engine.js
    record() are the twins). JEG-1992 (Jeremy, 2026-12-22, "Yes, use projections too"): it follows DDF Value's basis.
    On "charts", the mean VORP of the published charts DDF Value's charts version averages (JEG-2079: held
    charts left out). On
    "projections", the projections version's own sources: every current, not hidden projection that prices his
    position, one whose list does not reach him counting 0 (projections are never missing; JEG-2081, "Count it as 0").
    One held for him, or whose holds are unknown (projection_holds), is skipped.
    Under 2 inputs it is None (the Market Consensus rule, Jeremy 2026-12-11)."""
    vorp = row["vorp_vs_waivers"]
    if basis == "projections":
        keys = row["ddf"]["projections"]["sources"]
        vals = [vorp[k] if _finite(vorp.get(k)) else 0.0 for k in keys]
    else:
        # JEG-2079 (Jeremy, 2026-12-22, "Leave them out"): only the charts version's (not held) charts.
        vals = [vorp[k] for k in PUBLISHED if k in row["ddf"]["charts"]["sources"] and _finite(vorp.get(k))]
    total = 0.0
    for v in vals:
        total += v   # left to right, as the JS twins add
    return total / len(vals) if len(vals) >= 2 else None


DDF_COUNT_FIELD = {"ddf_value": "ddf_count", "ddf_value_charts": "ddf_charts_count",
                   "ddf_value_projections": "ddf_projections_count"}
# JEG-1058: the fixed-pie scale a reader override lives on (spec 3.6).
OVERRIDE_MIN = 0.0
OVERRIDE_MAX = 100.0


def _override_number(value):
    """JEG-1058: a number or a numeric string, the same set the JS engine's
    normalizeOverride accepts. None when the value cannot be a number."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, str):
        if value == "":
            return None
        try:
            text = float(value)
        except ValueError:
            return None
        return text if math.isfinite(text) else None
    return None


def _override_spec(override) -> dict | None:
    """JEG-1058: what the reader set, as one record: {"type": "absolute",
    "value"} or {"type": "adjustment", "delta"}. None when it cannot be used.
    A value past the top of the scale is capped and an adjustment is capped to
    the scale's span, so an override from outside the editor lands on the same
    numbers the editor shows."""
    if override is None or isinstance(override, bool):
        return None
    if isinstance(override, (int, float, str)):
        value = _override_number(override)
        if value is None or value < OVERRIDE_MIN:
            return None
        return {"type": "absolute", "value": min(OVERRIDE_MAX, value)}
    if isinstance(override, dict):
        if override.get("type") == "adjustment":
            delta = _override_number(override.get("delta"))
            if delta is None:
                return None
            return {"type": "adjustment", "delta": min(OVERRIDE_MAX, max(-OVERRIDE_MAX, delta))}
        value = _override_number(override.get("value"))
        if value is None or value < OVERRIDE_MIN:
            return None
        return {"type": "absolute", "value": min(OVERRIDE_MAX, value)}
    return None


SCORINGS = ("standard", "half_ppr", "ppr")
TEAM_COUNTS = (8, 10, 12, 14)
COMBO_PREFIX = {"ppr": "full", "half_ppr": "half", "standard": "standard"}
HISTORY_SCORING_INDEX = {"standard": 0, "half_ppr": 1, "ppr": 2}
QB_AWARE = frozenset({"fantasycalc"})
DEFAULT_ROSTER = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 0, "BENCH": 7}
SAVED_TEAMS = 12
HOLD_FIELDS = ("validationHold", "promotionHold")


def roster(superflex: int = 0) -> dict:
    return {**DEFAULT_ROSTER, "SUPERFLEX": int(superflex)}


def uses_superflex_values(shape: dict) -> bool:
    """A chart's superflex / 2-QB values (native_superflex) price the league
    when it has a superflex slot or starts 2+ dedicated QBs (JEG-1365, Jeremy
    2026-10-29, audit decision 9 A: a 2QB league uses superflex values)."""
    return int(shape.get("SUPERFLEX", 0) or 0) >= 1 or int(shape.get("QB", 1) or 0) >= 2


CONTENT_WEEK_SETTINGS = [
    # JEG-527: content-week case — a non-default content week with the regular-season objective.
    {"scoring": "ppr", "teams": 12, "superflex": 0,
     "lineup": {"content_week": 9, "objective": "regular"}},
]


def settings(superflex_too: bool = True) -> list[dict]:
    """The settings every chain run compares: 3 scorings x 4 team counts on
    the default roster, plus the same with one superflex slot, plus at least
    one content-week case (JEG-527)."""
    out = []
    for sf in ((0, 1) if superflex_too else (0,)):
        for scoring in SCORINGS:
            for teams in TEAM_COUNTS:
                out.append({"scoring": scoring, "teams": teams, "superflex": sf})
    out.extend(CONTENT_WEEK_SETTINGS)
    return out


def setting_id(s: dict) -> str:
    base = f"{s['scoring']}/{s['teams']}/sf{s['superflex']}"
    # JEG-702: the QB stepper (1 is the default and keeps the old ids).
    if int(s.get("qb", 1) or 1) != 1:
        base += f"/qb{int(s['qb'])}"
    # JEG-1044: a non-default reader basis is part of the setting's identity.
    basis = s.get("basis")
    if basis and basis.get("mode") not in (None, "default"):
        w = basis.get("weights") or {}
        keys = basis.get("sources") or ([basis["source"]] if basis.get("source") else sorted(w))
        base += "/basis:" + basis["mode"] + ":" + "+".join(
            f"{k}.{w[k]}" if k in w and basis["mode"] == "blend" else str(k) for k in keys)
    # JEG-1745: a non-default pie basis or budget is part of the setting's
    # identity (the default, $200 per team, adds nothing).
    if s.get("pie_basis") not in (None, DEFAULT_PIE_BASIS):
        base += f"/pie:{s['pie_basis']}"
    elif s.get("budget_per_team") not in (None, BUDGET_PER_TEAM):
        base += f"/pie:{DEFAULT_PIE_BASIS}{s['budget_per_team']:g}"
    lineup = s.get("lineup")
    if not lineup:
        return base
    parts = []
    if lineup.get("content_week") is not None:
        parts.append(f"cw{lineup['content_week']}")
    if lineup.get("objective"):
        parts.append(lineup["objective"])
    return f"{base}/{'+'.join(parts)}" if parts else base


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def round_half_up(x: float) -> int:
    return int(math.floor(x + 0.5))


def median(values: list[float]) -> float:
    s = sorted(values)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2.0


@dataclass
class League:
    """League setting L (VP-0)."""
    teams: int
    slots: dict                      # dedicated slots per team, D_p
    flex: int = 1                    # F (RB/WR/TE)
    superflex: int = 0               # SF (QB/RB/WR/TE)
    bench: int = 7                   # B
    bench_share: float = DEFAULT_BENCH_SHARE
    flex_eligible: tuple = FLEX_ELIGIBLE
    position_shares: dict | None = None   # reader position shares (VP-4.4)
    bench_share_override: float | None = None   # ES-14: the reader's override, off by default
    # JEG-1188: a loaded league's rostered keys and the bench level ("ddf" =
    # his value, best free agent as replacement; "market" = the league's
    # rostered depth, for the other side). None = no league.
    league_rostered: tuple | None = None
    bench_level: str = "ddf"
    league_reserve: tuple = ()   # JEG-1188: keys in IR or taxi slots
    # JEG-1335: projection noise of the fractional flex and bench seats, in
    # mean points per game. None = SEAT_SIGMA; 0 = the hard cutoffs.
    seat_sigma: float | None = None
    # JEG-1569 (VP-4.6): which sources set the DDF weights. "all" = every
    # source in I (the old split); "charts" = the trade charts in I (and the
    # projections their own split; live since the flip). Setting resolves it (argument, then the DDF_VALUE_SPLIT
    # environment variable); a League built directly takes this default.
    ddf_split: str = "charts"   # JEG-1569 flip (Jeremy's go: "Flip all now.", 2026-11-09 CT; "Flip now", 2026-11-11)
    # JEG-1745: the pie's total basis (PIE_BASES); default $200 per team.
    pie_basis: str = DEFAULT_PIE_BASIS
    budget_per_team: float = BUDGET_PER_TEAM

    @property
    def starting_slots(self) -> int:
        return sum(int(self.slots.get(p, 0)) for p in POSITIONS) + int(self.flex) + int(self.superflex)

    @property
    def pie(self) -> float:
        """VP-5.1: budget x teams (per_team, the default); per_slot_28: 28 per starting slot."""
        return pie_total(self.teams, self.starting_slots, self.pie_basis, self.budget_per_team)


def pie_total(teams: int, starting_slots: int, basis: str = DEFAULT_PIE_BASIS,
              budget_per_team: float = BUDGET_PER_TEAM) -> float:
    """VP-5.1: the league's value total under the chosen basis (JEG-1745)."""
    if basis == PIE_BASIS_PER_SLOT:
        return PIE_PER_STARTING_SLOT * teams * starting_slots
    if basis == PIE_BASIS_PER_TEAM:
        return float(budget_per_team) * teams
    raise ValueError(f"unknown pie basis {basis!r}; expected one of {PIE_BASES}")


@dataclass
class SourceInput:
    key: str
    family: str                      # "projection" | "chart"
    values: dict                     # {player_key: native}; a finite native = listed
    label: str = ""
    # A projection's players we hold back (projection_holds); None = unknown, so nobody missing from it counts as 0.
    held: frozenset | None = None

    def __post_init__(self):
        self.label = self.label or self.key


def projection_holds(source: str, players: dict | None) -> frozenset | None:
    """value-model.js projectionHolds: ESPN and CBS rest of season have no per-player hold rule; Razzball's holds are
    the rz_held rows of the players its values were read from (JEG-555, JEG-611: never filled, never zero). Nobody
    held is a known, empty list when any row carries the field (null = judged, not held; JEG-2190). None = unknown:
    a saved week (players None) or a bake from before the field."""
    if source in ("espn", "cbsros"):
        return frozenset()
    if source != "razzball" or players is None:
        return None
    if not any("rz_held" in p for p in players.values()):
        return None
    return frozenset(k for k, p in players.items() if p.get("rz_held"))


def saved_week_holds(source: str, saved) -> frozenset | None:
    """value-model.js savedWeekHolds (JEG-2105): the holds of a source priced on its saved copy of the week shown. A
    week saved without `held` is unknown (None), so nobody missing from it counts 0."""
    always = projection_holds(source, None)
    if always is not None:
        return always
    return frozenset(int(k) for k in saved) if isinstance(saved, list) else None


def saved_projection_holds(source: str, saved, current: SourceInput | None) -> frozenset | None:
    """value-model.js savedProjectionHolds (JEG-2100): a saved week's holds. The entry's own `held` when it has one;
    else a player missing then counts 0 only if he is unlisted now too, so those listed or held now stand in as held.
    None when this week's own holds are unknown."""
    always = projection_holds(source, None)
    if always is not None:
        return always
    if current is None or current.held is None:
        return None
    if isinstance(saved, list):
        return frozenset(int(k) for k in saved)
    return frozenset(current.values) | current.held


# ---------------------------------------------------------------------------
# VP-2.2 league allocation
# ---------------------------------------------------------------------------

def bench_seats(league: League, *, flex_filled: dict | None = None) -> dict:
    """VP-2.2d: D'Hondt bench seats via roster convention (market bench
    ratios, JEG-560). Replaces the fixed BENCH_MIX_12 weights.

    flex_filled: optional {pos: count} of superflex+flex starters assigned
    to that position (MR-28, JEG-969).  When provided, those starters count
    toward bench weights just as allocate_league does in the ES model."""
    slots = {p: int(league.slots.get(p, 0)) for p in _CONV_POSITIONS}
    seats = _convention_bench_seats(
        slots, league.teams, league.bench,
        superflex=(league.superflex > 0),
        flex_filled=flex_filled,
    )
    return {p: seats.get(p, 0) for p in POSITIONS}


def allocate(league: League, order: dict, score: dict, *,
             flex_bench_seats: bool = True, flex_counts: dict | None = None,
             bench_counts: dict | None = None) -> dict:
    """VP-2.2 a-e on per-position orders (best first) and a score per
    player (mean points per game, or a source's own natives in the
    degenerate week, or blended DDF Value for VP-7.2's degenerate slot fill).

    flex_bench_seats (MR-28, JEG-969): when True, bench-seat weights count
    superflex+flex starters the way allocate_league does in the ES model.
    On by default (2026-10-23, Jeremy approved).

    Skipped in 2-QB / superflex rosters (Jeremy, 2026-10-23, option A):
    market_bench 2-QB data (bps 0.28) already reflects supply-capped QB
    benches from FFC draft data; applying flex_bench_seats on top
    double-counts the effect and inverts the 2-QB direction gate.

    flex_counts, bench_counts (JEG-1335): one vertex of allocation_mix. The
    flex seats by position (of the held players in a loaded league's market
    level) and, with no league loaded, the bench seats, in place of the hard
    cutoffs. None = today's hard rule."""
    t = int(league.teams)
    d = {p: t * int(league.slots.get(p, 0)) for p in POSITIONS}

    def take(cands, n):
        cands.sort(key=lambda c: (-score[c[1]], POS_ORDER[c[0]], c[1]))
        got = {p: 0 for p in POSITIONS}
        for p, _i in cands[:max(0, n)]:
            got[p] += 1
        return got

    def fill(o, d, fixed=None):
        sf = take([(p, i) for p in POSITIONS for idx, i in enumerate(o.get(p, [])) if idx >= d[p]],
                  t * int(league.superflex))
        if fixed is not None:
            return sf, {p: int(fixed.get(p, 0)) for p in POSITIONS}
        fx = take([(p, i) for p in POSITIONS if p in league.flex_eligible
                   for idx, i in enumerate(o.get(p, [])) if idx >= d[p] + sf[p]],
                  t * int(league.flex))
        return sf, fx

    market = league.league_rostered is not None and league.bench_level == "market"
    sf, fx = fill(order, d, None if market else flex_counts)
    depth = None
    if league.league_rostered is not None:
        # JEG-1188: a loaded league sets the bench and the replacement line
        # from its own rosters.
        modeled = {p: d[p] + sf[p] + fx[p] for p in POSITIONS}
        if league.bench_level == "market":
            # JEG-1249: market starters come from held players only.
            held = _market_order(order, league.league_rostered, league.league_reserve)
            d = {p: min(d[p], len(held.get(p, []))) for p in POSITIONS}
            sf, fx = fill(held, d, flex_counts)
        depth = _league_depth({p: d[p] + sf[p] + fx[p] for p in POSITIONS}, order,
                              league.league_rostered, league.bench_level, league.league_reserve)
        for p in POSITIONS:
            depth[p]["modeled_starters"] = modeled[p]
        b = {p: depth[p]["bench"] for p in POSITIONS}
    elif bench_counts is not None:
        b = {p: int(bench_counts.get(p, 0)) for p in POSITIONS}
    elif flex_bench_seats:
        # JEG-1121 VORP: bench fills by VORP × usage discount.
        _starters = {p: d[p] + sf[p] + fx[p] for p in POSITIONS}
        _remaining = {p: order.get(p, [])[_starters[p]:] for p in POSITIONS}
        _is_2qb = league.superflex > 0 or int(league.slots.get("QB", 1)) >= 2
        _ff = (None if _is_2qb
               else {p: (sf[p] + fx[p]) / t for p in POSITIONS})
        b = _vorp_bench_allocate(
            _starters, _remaining, score,
            t, t * int(league.bench),
            {p: int(league.slots.get(p, 0)) for p in POSITIONS},
            _is_2qb, _ff,
        )
    else:
        # D'Hondt bench (backward compat: flex_bench_seats=False).
        is_two_qb = league.superflex > 0 or int(league.slots.get("QB", 1)) >= 2
        use_flex = not is_two_qb
        ff = {p: (sf[p] + fx[p]) / t for p in POSITIONS} if use_flex else None
        b = bench_seats(league, flex_filled=ff)
    out = {}
    for p in POSITIONS:
        s = d[p] + sf[p] + fx[p]
        out[p] = {"dedicated": d[p], "superflex": sf[p], "flex": fx[p], "bench": b[p],
                  "starters": s, "rostered": s + b[p]}
        if depth is not None:
            out[p].update({k: depth[p][k] for k in ("replacement", "replacement_key", "held", "reserve",
                                                    "bench_basis", "modeled_starters")})
    return out


# JEG-1335 (JEG-1333 option B; Jeremy, 2026-10-29 "Go with B", 2026-10-30
# "Letter A"): flex seats, and with no league loaded the bench seats too, are
# shared by the players near the cutoff instead of handed whole to whoever
# ranks above it. sigma is the projection noise in mean points per game.
SEAT_SIGMA = 0.75


def allocation_mix(league: League, order: dict, score: dict, *,
                   flex_bench_seats: bool = True, sigma: float | None = None) -> list:
    """VP-2.2 with fractional seats: [(weight, allocation)], weights summing
    to 1, each allocation the shape of allocate()'s (pipelines/lib/
    fractional_seats.py builds the mix). Flex is fractional everywhere. The
    bench is fractional only with no league loaded and the VORP bench rule;
    a loaded league's bench comes from its rosters (JEG-1188) and the D'Hondt
    bench from the flex split, per vertex. Superflex keeps the hard rule.
    sigma = 0 is [(1, allocate(...))], today's allocation; None = the
    league's seat_sigma, else SEAT_SIGMA."""
    if sigma is None:
        sigma = league.seat_sigma
    sigma = SEAT_SIGMA if sigma is None else float(sigma)
    base = allocate(league, order, score, flex_bench_seats=flex_bench_seats)
    if sigma <= 0:
        return [(1.0, base)]
    t = int(league.teams)
    o = order
    if league.league_rostered is not None and league.bench_level == "market":
        o = _market_order(order, league.league_rostered, league.league_reserve)
    soft_bench = league.league_rostered is None and flex_bench_seats
    mix = _FS.allocation_mix(
        teams=t, dedicated={p: base[p]["dedicated"] for p in POSITIONS},
        superflex={p: base[p]["superflex"] for p in POSITIONS},
        flex_eligible=tuple(league.flex_eligible), flex_seats=t * int(league.flex),
        bench_seats=t * int(league.bench), order=o, score=score, sigma=sigma,
        bench_discount=_vorp_bench_discount, positions=POSITIONS, soft_bench=soft_bench)
    return [(w, allocate(league, order, score, flex_bench_seats=flex_bench_seats,
                         flex_counts={p: a[p]["flex"] for p in POSITIONS},
                         bench_counts={p: a[p]["bench"] for p in POSITIONS} if soft_bench else None))
            for w, a in mix]


# Counts and indexes in a pipeline result: a blend of vertices takes them
# from the heaviest vertex instead of averaging (JEG-1335).
BLEND_HELD = frozenset({
    "dedicated", "superflex", "flex", "bench", "starters", "rostered", "modeled_starters",
    "replacement", "held", "reserve", "listed", "rank", "players", "band", "shared_players",
    "count", "prior_count", "setting",
})


def blend_values(parts: list, key: str | None = None):
    """Weight-average a list of (weight, value) from the vertices' runs
    (JEG-1335). Dicts blend key by key over the vertices that hold the key;
    numbers average over the vertices where they are a number (weights
    renormalized; the one value when they all agree), None when none is;
    everything else, and the counts in BLEND_HELD, comes from the heaviest
    vertex (the first on a tie). A None beside dicts counts as no entry.
    value-model.js vpBlend is the twin."""
    heavy = max(parts, key=lambda x: x[0])[1]
    if key in BLEND_HELD and not (key == "players" and isinstance(heavy, dict)):
        # "players" is held as a count; a source's per-player records blend.
        return heavy
    first = parts[0][1]
    if all(v == first for _w, v in parts[1:]):
        # Equal in every vertex: the blend is that value (a number keeps the
        # first vertex's, as below; anything else the heaviest's).
        return first if _finite(first) else heavy
    dicts = [(w, v) for w, v in parts if isinstance(v, dict)]
    if dicts and all(isinstance(v, dict) or v is None for _w, v in parts):
        keys = []
        seen = set()
        for _w, v in dicts:
            for k in v:
                if k not in seen:
                    seen.add(k)
                    keys.append(k)
        return {k: blend_values([(w, v[k]) for w, v in dicts if k in v], k) for k in keys}
    nums = [(w, v) for w, v in parts if _finite(v)]
    if nums and all(_finite(v) or v is None for _w, v in parts):
        if all(v == nums[0][1] for _w, v in nums):
            return nums[0][1]
        tot = sum(w for w, _v in nums)
        return sum(w * float(v) for w, v in nums) / tot
    return heavy


SLICE_FIELDS = (("bench_slice", "bench"), ("starter_slice", "starter"),
                ("option_bench_slice", "bench"), ("option_starter_slice", "starter"))
SOURCE_VALUE_FIELDS = ("adjusted", "vorp_display", "option_adjusted", "timing_adjusted")


def _blend_source_players(mix: list, runs: list, out: dict) -> None:
    """JEG-1335: a source's per-player records after the blend. A player off
    the source's work list in one vertex holds 0 there, so his adjusted value
    (and display VORP, option and timing values) is the weight-average with
    0 for that vertex, as his row's value is, and the source still sums to
    the pie. Players on the list only in other vertices rank after the
    heaviest vertex's. Each slice is restated at the blended rate,
    sum_v w_v * rate_v * slice_v / rate, so rate x slice adds up to the
    blended value for each player and group."""
    tot = sum(w for w, _ in mix)
    heavy = max(range(len(mix)), key=lambda j: mix[j][0])
    for key, src in (out.get("sources") or {}).items():
        vsrc = [((r.get("sources") or {}).get(key) or {}) for r in runs]
        # A budget moved to the other role (or left unpaid) in some vertices:
        # the blended amount is the weight-average with 0 where it was not.
        if "unfunded_moved" in src:
            moved = {}
            for (w, _), rs in zip(mix, vsrc):
                for mv in rs.get("unfunded_moved") or []:
                    k = (mv["from"], mv["to"])
                    moved[k] = moved.get(k, 0.0) + w * mv["amount"]
            src["unfunded_moved"] = [{"from": f, "to": t, "amount": a / tot} for (f, t), a in moved.items()]
        if "unfunded_groups" in src:
            src["unfunded_groups"] = list(dict.fromkeys(g for rs in vsrc for g in rs.get("unfunded_groups") or []))
        rates, players = src.get("rates") or {}, src.get("players")
        if not isinstance(players, dict):
            continue
        # The work order: the heaviest vertex's, then the players on the list
        # only in other vertices, by their own rank there.
        hp = vsrc[heavy].get("players") or {}
        by_pos = {}
        for i, pl in players.items():
            if isinstance(pl, dict) and isinstance(pl.get("rank"), int):
                by_pos.setdefault(pl.get("pos"), []).append(i)
        for keys in by_pos.values():
            keys.sort(key=lambda i: (i not in hp, players[i]["rank"], str(i)))
            for n, i in enumerate(keys, 1):
                players[i]["rank"] = n
        for i, pl in players.items():
            if not isinstance(pl, dict):
                continue
            recs = []
            for (w, _), r in zip(mix, runs):
                rs = (r.get("sources") or {}).get(key) or {}
                recs.append((w, (rs.get("players") or {}).get(i) or {}, rs.get("rates") or {}))
            for field in SOURCE_VALUE_FIELDS:
                if field in pl and _finite(pl[field]):
                    pl[field] = sum(w * (v[field] if _finite(v.get(field)) else 0.0) for w, v, _ in recs) / tot
            for field, kind in SLICE_FIELDS:
                g = f"{pl.get('pos')}|{kind}"
                rate = rates.get(g)
                if field not in pl or not _finite(pl[field]) or not _finite(rate) or rate == 0:
                    continue
                part = sum(w * vr[g] * v[field] for w, v, vr in recs if _finite(v.get(field)) and _finite(vr.get(g)))
                pl[field] = part / tot / rate
            # Value above waivers is restated at the blended display factor,
            # so vorp x factor is the blended display VORP, as for one run.
            f = src.get("vorp_display_factor")
            if _finite(pl.get("vorp")) and _finite(pl.get("vorp_display")) and _finite(f) and f > 0:
                pl["vorp"] = pl["vorp_display"] / f


def _reindex_blended(out: dict) -> None:
    """JEG-1335: Indexed stays one factor per chart under the seat mix (VP-6.4,
    JEG-482): the factor is the weight-average of the vertices' factors, and
    every player the blended chart prices is his native times it. A player
    priced in only some vertices would otherwise carry a part value there and
    could sit below a player the chart ranks lower."""
    for key, ix in (out.get("indexed") or {}).items():
        f = ix.get("factor")
        players = ((out.get("sources") or {}).get(key) or {}).get("players")
        if f is None or not isinstance(players, dict):
            continue
        for i, pl in players.items():
            if i in out["rows"]:
                v = pl["native"] * f
                out["rows"][i]["indexed"][key] = v
                if isinstance(ix.get("values"), dict):
                    ix["values"][i] = v


def _blend_runs(mix: list, runs: list, m: dict) -> dict:
    """One run_pipeline result from the runs at each vertex of `mix`."""
    parts = [(w, r) for (w, _a), r in zip(mix, runs)]
    out = blend_values(parts)
    _blend_source_players(mix, runs, out)
    _reindex_blended(out)
    heavy = max(range(len(mix)), key=lambda j: mix[j][0])
    alloc = mix[heavy][1]
    rows = out["rows"]
    # A row's estimate and reason labels start as the heaviest vertex's; the
    # estimates made only at lighter ones are added below.
    for i, r in rows.items():
        hr = runs[heavy]["rows"].get(i)
        if hr is not None:
            for f in ("estimated", "reasons"):
                if f in hr:
                    r[f] = dict(hr[f]) if isinstance(hr[f], dict) else hr[f]
    # JEG-2143: a player one chart estimates only at a lighter vertex has part of
    # that estimate in his blended value, so his row is marked too, with the label
    # of the heaviest vertex that estimated him; the "below rosterable depth"
    # reason is then no longer true. Labels only: no value is read or written.
    for j in sorted(range(len(mix)), key=lambda j: (-mix[j][0], j)):
        for i, r in rows.items():
            for src, label in ((runs[j]["rows"].get(i) or {}).get("estimated") or {}).items():
                if src not in r["estimated"]:
                    r["estimated"][src] = label
                    r["reasons"].pop(src, None)
    for r in rows.values():
        r.pop("ddf_tier", None)
    _tiers(rows, alloc, m)
    _player_tags(rows)
    out["allocation"] = alloc
    out["slot_fill"] = alloc
    # The blended imputation ratios are the union over the vertices, so a
    # position is extended when any vertex estimated a player there.
    for src in (out.get("sources") or {}).values():
        for info in (src.get("positions") or {}).values():
            if isinstance(info, dict) and "extended" in info:
                info["extended"] = bool(info.get("imputation_ratios"))
    out["fill_sets"] = runs[heavy]["fill_sets"]
    out["allocation_mix"] = [{"weight": w, "allocation": a} for w, a in mix]
    out["allocation_expected"] = _FS.expected_counts(mix, POSITIONS)
    out["default_ranking"] = sorted(rows, key=lambda i: (rows[i]["ddf"]["blended"]["value"] is None,
                                                         -(rows[i]["ddf"]["blended"]["value"] or 0.0), i))
    return out


# ---------------------------------------------------------------------------
# VP-2.4 fill-in of rosterable players a chart does not list
# ---------------------------------------------------------------------------

def _estimate(c: SourceInput, i: int, c_order_p: list, peers: list, m: dict) -> dict:
    """One estimate for chart c, player i at position p (VP-2.4 c-g).
    c_order_p: c's listed players at p in c's sort order."""
    cv = c.values
    cap = cv[c_order_p[-1]]           # lowest listed native at p
    peer_info, ests = {}, []
    for k in peers:
        kv = k.values
        if i not in kv:
            continue
        shared = [j for j in c_order_p if j in kv]
        n_fit = min(ESTIMATE_FIT_N, len(shared))
        fit = shared[len(shared) - n_fit:] if n_fit else []
        num = 0.0
        den = 0.0
        for j in fit:
            num += cv[j]
            den += kv[j]
        entry = {"usable": False, "fit_players": list(fit), "num": num, "den": den}
        if len(fit) >= IMPUTE_MIN_FIT and den > 0:
            ratio = num / den
            est = ratio * kv[i]
            entry.update({"usable": True, "ratio": ratio, "peer_native": kv[i], "estimate": est})
            ests.append(est)
        peer_info[k.key] = entry
    out = {"peers": peer_info, "cap": cap}
    if ests:
        out["path"] = "peers"
        raw = median(ests)
    else:
        # Curve path: no chart lists him, or none that does is usable.
        out["path"] = "curve"
        pts_all = [j for j in c_order_p if j in m]
        n_pts = min(ESTIMATE_FIT_N, len(pts_all))
        pts = pts_all[len(pts_all) - n_pts:] if n_pts else []
        if len(pts) >= IMPUTE_MIN_FIT and len({m[j] for j in pts}) > 1:
            n = len(pts)
            mean_m = sum(m[j] for j in pts) / n
            mean_x = sum(cv[j] for j in pts) / n
            sxy = sum((m[j] - mean_m) * (cv[j] - mean_x) for j in pts)
            sxx = sum((m[j] - mean_m) ** 2 for j in pts)
            slope = sxy / sxx
            intercept = mean_x - slope * mean_m
            raw = intercept + slope * m[i]
            out["curve"] = {"points": pts, "slope": slope, "intercept": intercept, "mean_ppg": m[i]}
        else:
            positive = [j for j in c_order_p if j in m and m[j] > 0]
            if positive:
                low = positive[-1]
                raw = cv[low] * m[i] / m[low]
                out["curve"] = {"points": pts, "low": low, "mean_ppg": m[i]}
            else:
                raw = 0.0
                out["curve"] = {"points": pts, "low": None, "mean_ppg": m[i]}
    out["raw"] = raw
    out["value"] = min(max(raw, 0.0), cap)
    out["capped"] = raw > cap
    return out


# ---------------------------------------------------------------------------
# Expected starts (docs/methodology.md ES-0..ES-15; JEG-536, es-value-001)
# ---------------------------------------------------------------------------
# With `lineup` (resolved parameters, derive_lineup_parameters.resolve) the two
# parts of ES-5 replace the VP-2.6 slices and the bench share is an output;
# without it the pipeline is VP-2.6 at the bench share, unchanged.

LINEUP_CONFIG = REPO / "config" / "lineup_parameters.json"
CHART_SIGMA_DEFAULT = 0.2
CHART_COMMON_TOTAL = 1000.0


def load_lineup_config(path: Path = LINEUP_CONFIG) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def resolve_lineup(cfg: dict, **settings) -> dict:
    """ES-14: reader settings -> parameters. The Python reference is
    derive_lineup_parameters.resolve; this is a thin pass-through."""
    import derive_lineup_parameters as dl
    return dl.resolve(cfg, **settings)


def _norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _p_between(mu: float, sd: float, lo: float, hi: float) -> float:
    """P(lo < X <= hi), X ~ N(mu, sd); point mass at sd = 0; hi may be inf."""
    if hi <= lo:
        return 0.0
    if sd <= 0:
        return 1.0 if lo < mu <= hi else 0.0
    upper = 1.0 if math.isinf(hi) else _norm_cdf((hi - mu) / sd)
    return upper - _norm_cdf((lo - mu) / sd)


def _norm_pdf(z: float) -> float:
    return math.exp(-0.5 * z * z) / math.sqrt(2.0 * math.pi)


def _band_surplus(mu: float, sd: float, w: float, lo: float, hi: float) -> float:
    """E[(X - w)⁺ × 1{lo < X <= hi}] for X ~ N(mu, sd), w <= lo.

    JEG-530: the convex option form (manifesto §5): pays for the SIZE of the
    upside in each band, not just the probability of being in it. Port of
    expected_starts_model.band_surplus."""
    if hi <= lo:
        return 0.0
    if sd <= 0:
        return (mu - w) if (lo < mu <= hi and mu > w) else 0.0
    za = (lo - mu) / sd
    if math.isinf(hi):
        return (mu - w) * (1.0 - _norm_cdf(za)) + sd * _norm_pdf(za)
    zc = (hi - mu) / sd
    return (mu - w) * (_norm_cdf(zc) - _norm_cdf(za)) + sd * (_norm_pdf(za) - _norm_pdf(zc))


def _at_least(n: int, q: float, k: int) -> float:
    """P(Binomial(n, q) >= k)."""
    if k <= 0:
        return 1.0
    if n <= 0 or k > n:
        return 0.0
    return sum(math.comb(n, j) * q ** j * (1.0 - q) ** (n - j) for j in range(k, n + 1))


def chart_sigma(league: League, sources: dict, chart_keys: list, pos_of: dict,
                *, flex_bench_seats: bool = True) -> dict:
    """ES-15.3: the chart family's relative spread per position, on the
    included charts' listed natives put on one common scale.

    Mean and spread are value-model.js esMean and esStdev step by step. `statistics` rounds once at the end instead: on
    three or more charts that can split a tie the page sees, and move a player across the band edge (JEG-2255). The two
    source orders (SOURCES here, PIPELINE_SOURCE_KEYS on the page) swap only the first two charts, so the sums match."""
    lists = [sources[k].values for k in chart_keys]
    shared = set.intersection(*(set(v) for v in lists)) if lists else set()
    factors = []
    for v in lists:
        tot = sum(v[i] for i in sorted(shared))
        factors.append(CHART_COMMON_TOTAL / tot if tot > 0 else 1.0)
    # MR-28: approximate flex_filled for bench weights when flex_bench_seats
    # is on.  Uses the same cap as the starters approximation below: at most
    # as many flex starters per position as there are extra listed players.
    # Skipped in 2-QB / superflex (Jeremy, 2026-10-23).
    is_two_qb = league.superflex > 0 or int(league.slots.get("QB", 1)) >= 2
    ff = None
    if flex_bench_seats and not is_two_qb:
        ff = {}
        sf_total = league.teams * int(league.superflex)
        fx_total = league.teams * int(league.flex)
        for p in POSITIONS:
            n_listed = sum(1 for i in shared if pos_of.get(i) == p)
            ded = league.teams * int(league.slots.get(p, 0))
            avail = max(0, n_listed - ded)
            # apportion conservatively: cap sf+fx by available players
            # JEG-1121: sf_total/fx_total/avail are league-wide; normalize to per-team.
            ff[p] = min(sf_total + (fx_total if p in league.flex_eligible else 0), avail) / league.teams
    seats = bench_seats(league, flex_filled=ff)
    out = {}
    for p in POSITIONS:
        acc = {}
        for v, f in zip(lists, factors):
            for i, x in v.items():
                if pos_of.get(i) == p:
                    acc.setdefault(i, []).append(x * f)
        rows = []
        for i, xs in acc.items():
            if len(xs) >= 2:
                mu = sum(xs) / len(xs)
                rows.append((mu, math.sqrt(sum((x - mu) * (x - mu) for x in xs) / (len(xs) - 1)), i))
        rows.sort(key=lambda r: (-r[0], r[2]))
        dedicated = league.teams * int(league.slots.get(p, 0))
        extra = league.teams * int(league.superflex) + (
            league.teams * int(league.flex) if p in league.flex_eligible else 0)
        starters = dedicated + min(extra, max(0, len(rows) - dedicated))
        rostered = starters + seats[p]
        band = [r for r in rows[starters // 2:rostered] if r[0] > 0]
        out[p] = {"sigma_rel": median([sd / mu for mu, sd, _ in band]) if band else CHART_SIGMA_DEFAULT,
                  "players": len(rows), "band": len(band), "shared_players": len(shared),
                  "starters": starters, "rostered": rostered}
    return out


def _expected_start_parts(xs: list, starters: int, teams: int, w: float, line: float, m_p: float,
                          bye: float, sig_rel: float, sig_floor: float) -> dict:
    """ES-3 / ES-4 on one work list (values best first)."""
    avail = (1.0 - bye) * (1.0 - m_p)
    q = bye + (1.0 - bye) * m_p
    n_team = max(1, round(starters / teams)) if teams else 1
    edges = [line]
    k = 1
    while teams:
        j = starters + k * teams
        if j >= len(xs) or xs[j] <= w:
            break
        edges.append(xs[j])
        k += 1
    bands = [{"depth": d, "lo": edges[d], "hi": edges[d - 1], "fill": _at_least(n_team, q, d)}
             for d in range(1, len(edges))]
    bands.append({"depth": len(edges), "lo": w, "hi": edges[-1], "fill": _at_least(n_team, q, len(edges))})
    parts = []
    for x in xs:
        sd = max(sig_rel * x, sig_floor) if x > 0 else sig_floor
        v = max(0.0, x - w)
        p_start = _p_between(x, sd, line, math.inf)
        p_fill = 0.0
        for b in bands:
            p_fill += b["fill"] * _p_between(x, sd, b["lo"], b["hi"])
        # JEG-530: option form parts (band_surplus = E[(X-w)+ x 1{band}]).
        opt_start = _band_surplus(x, sd, w, line, math.inf)
        opt_fill = 0.0
        for b in bands:
            opt_fill += b["fill"] * _band_surplus(x, sd, w, b["lo"], b["hi"])
        parts.append({"start_worthy": p_start, "lineup_share": avail * (p_start + p_fill),
                      "start_worthy_part": avail * (v * p_start), "fill_in_part": avail * (v * p_fill),
                      "option_starter_part": avail * opt_start, "option_fill_in_part": avail * opt_fill})
    return {"avail": avail, "unavailable": q, "n_per_team": n_team, "bands": bands, "parts": parts}


# ---------------------------------------------------------------------------
# JEG-969: promotion/demotion-aware expected starts (off by default)
# ---------------------------------------------------------------------------

# JEG-1142 (Jeremy, 2026-10-27): no role-change math (neither the bench
# promotion boost nor the starter demotion cut) applies to values until the
# JEG-1144 risk research supports it. This master switch overrides every
# caller's promotion_model flag; the model code below is kept for later.
# Mirrored in value-model.js and spec_reference/value_pipeline.py.
PROMOTION_MODEL_ENABLED = False

PROMOTION_CONFIG = REPO / "config" / "promotion_rates.json"


def load_promotion_config(path: Path = PROMOTION_CONFIG) -> dict:
    """Load promotion/demotion rates from config."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _promotion_rate(promo_cfg: dict, pos: str, depth: int) -> float:
    """Per-remaining-week promotion rate for a bench player at given depth."""
    rates = promo_cfg.get("promotion_rate_per_remaining_week", {}).get(pos, {})
    if depth <= 0:
        return 0.0
    key = str(min(depth, 4)) if depth <= 3 else "4+"
    return float(rates.get(key, rates.get("4+", 0.0)))


def _demotion_rate(promo_cfg: dict, pos: str) -> float:
    """Per-remaining-week demotion rate for a starter."""
    return float(promo_cfg.get("demotion_rate_per_remaining_week", {}).get(pos, 0.0))


def _apply_promotion_model(parts: dict, xs: list, starters: int, teams: int,
                           pos: str, promo_cfg: dict, weeks_remaining: float,
                           season_weeks: float) -> dict:
    """JEG-969: adjust expected-start parts for promotion/demotion dynamics.

    For bench players: increases lineup share by the probability of becoming
    a permanent starter, scaled by weeks remaining.
    For marginal starters: decreases lineup share by the probability of being
    demoted, scaled by weeks remaining.

    The adjustment modifies the start_worthy_part and fill_in_part so the
    single bench share number captures promotion/demotion value.

    weeks_remaining: weeks left in the fantasy regular season from the current
    content week. season_weeks: total regular season weeks (typically 17).
    """
    avail = parts["avail"]
    if avail <= 0 or season_weeks <= 0 or weeks_remaining <= 0:
        return parts

    # The promotion model adjusts the parts in place
    adjusted_parts = []
    n_per_team = max(1, round(starters / teams)) if teams else 1

    for rank_0, (pt, x) in enumerate(zip(parts["parts"], xs)):
        rank = rank_0 + 1  # 1-based
        v = max(0.0, x - (parts.get("w") or 0.0) if "w" in parts else pt.get("v", 0.0))
        # Use the existing part values
        sp = pt["start_worthy_part"]
        fp = pt["fill_in_part"]
        ls = pt["lineup_share"]

        if rank > starters:
            # Bench player: add promotion bonus
            depth = rank - starters  # depth 1 = first backup
            # Per-remaining-week probability of becoming a starter
            rate_pw = _promotion_rate(promo_cfg, pos, depth)
            # Expected weeks as a promoted starter: promo can happen any
            # remaining week, on average at the midpoint.  If promoted at
            # week w (of weeks_remaining), the player is a starter for
            # (weeks_remaining - w) weeks.  Integrating uniformly:
            # E[benefit] = rate_pw * sum_{w=1}^{W} (W - w)/W * avail
            # ~ rate_pw * W/2 * avail   (when rate_pw is the per-week hazard)
            # But we want a share increase, so:
            promo_bonus_share = rate_pw * weeks_remaining * 0.5
            # The promotion increases the lineup share toward avail (full-time starter)
            # The bonus to the start_worthy_part is proportional to the value above
            # the starter line that the player would gain if promoted.
            # We model this as shifting fill_in_part value to start_worthy_part:
            # The player's bench part gets a boost because promotion gives starter value.
            new_ls = min(avail, ls + promo_bonus_share * (avail - ls))
            if ls > 0 and v > 0:
                # Scale parts proportionally to maintain the split
                scale = new_ls / ls if ls > 0 else 1.0
                sp = sp * scale
                fp = fp * scale
            elif v > 0:
                # No existing lineup share; promotion gives some
                sp = avail * v * promo_bonus_share
                fp = 0.0
            ls = new_ls
        elif rank > starters - n_per_team * teams and rank <= starters:
            # Marginal starter (within one depth round of the line): demotion risk
            rate_pw = _demotion_rate(promo_cfg, pos)
            demo_penalty_share = rate_pw * weeks_remaining * 0.5
            # Reduce lineup share (starter loses value if demoted)
            new_ls = max(0.0, ls - demo_penalty_share * ls)
            if ls > 0:
                scale = new_ls / ls
                sp = sp * scale
                fp = fp * scale
            ls = new_ls

        adjusted_parts.append({
            "start_worthy": pt["start_worthy"],
            "lineup_share": ls,
            "start_worthy_part": sp,
            "fill_in_part": fp,
            "option_starter_part": pt["option_starter_part"],
            "option_fill_in_part": pt["option_fill_in_part"],
        })

    return {**parts, "parts": adjusted_parts}


# ---------------------------------------------------------------------------
# VP-2 .. VP-5 for one source
# ---------------------------------------------------------------------------

def _waiver_value(src: SourceInput, pos: str, values: list, n_rost: int) -> float:
    """VP-2.5 waiver line when the work list runs past the rostered count. A
    chart: the first non-rostered player. A projection: the 7-player band
    around that seat (JEG-1047, Jeremy 2026-10-29), so one fringe player's
    projection does not reprice the position."""
    if src.family == "projection":
        return _convention_waiver_band_line(values, n_rost)
    return values[n_rost]


def _source_lines(src: SourceInput, pos_of: dict, alloc: dict, estimates: dict,
                  es: dict | None = None, promotion: dict | None = None,
                  league_rostered=None) -> dict:
    """VP-2.3, 2.5, 2.6 and VP-3.1: work lists, waiver and starter lines,
    slices (or, with `es` = {teams, lineup, chart_sigma}, the ES-5 parts)
    and the 8 group totals. league_rostered: a loaded league's held keys
    (JEG-1249), for the ddf level's waiver by player identity."""
    positions, players = {}, {}
    groups = {g: 0.0 for g in GROUPS}
    surplus = 0.0
    for p in POSITIONS:
        a = alloc[p]
        listed = [(i, x, False) for i, x in src.values.items() if pos_of.get(i) == p]
        est = [(i, e["value"], True) for i, e in (estimates.get(p) or {}).items()]
        work = sorted(listed + est, key=lambda r: (-r[1], r[2], r[0]))
        n_rost, n_start = a["rostered"], a["starters"]
        n_line = a.get("replacement", n_rost)   # JEG-1188: may sit inside the starters
        if a.get("bench_basis") == "above_replacement":
            # JEG-1249: the replacement player's own row in this source.
            n_line = _replacement_waiver_index([r[0] for r in work], a["replacement_key"], league_rostered)
            if n_line is None:
                n_line = len(work)
        info = {**a, "listed": len(listed), "extended": bool(est),
                "imputation_ratios": dict(estimates.get(p) or {}) or None}
        if len(work) > n_line:
            # JEG-1047 / JEG-1249: the band (projection) or the one player (chart) at the line row.
            w = _waiver_value(src, p, [r[1] for r in work], n_line)
            method = "estimated" if work[n_line][2] else "roster_determined"
        elif work:
            w = work[-1][1]
            method = "insufficient_coverage"
        else:
            info.update({"waiver_value": None, "starter_line": None, "method": "no_players"})
            positions[p] = info
            continue
        # Convention rule 3 (JEG-560): midpoint of last starter and first
        # non-starter, replacing the old first-non-starter rule.
        work_values = [r[1] for r in work]
        line = _convention_starter_line(work_values, n_start)
        if line is None:
            line = w
        line = max(line, w)
        info.update({"waiver_value": w, "starter_line": line, "method": method})
        parts = None
        if es is not None:
            lp = es["lineup"]["positions"][p]
            if src.family == "chart":
                sig_rel = es["chart_sigma"][p]["sigma_rel"] * es["lineup"].get("projection_confidence", 1.0)
                sig_floor = 0.0
            else:
                sig_rel, sig_floor = lp["sigma_rel"], lp["sigma_floor"]
            got = _expected_start_parts([r[1] for r in work], n_start, es["teams"], w, line, lp["m"],
                                        es["lineup"]["bye"], sig_rel, sig_floor)
            # JEG-969: apply promotion/demotion model if enabled
            if promotion is not None:
                promo_cfg = promotion["config"]
                weeks_rem = promotion["weeks_remaining"]
                season_wks = promotion["season_weeks"]
                got_adj = _apply_promotion_model(
                    {**got, "w": w}, [r[1] for r in work], n_start, es["teams"],
                    p, promo_cfg, weeks_rem, season_wks)
                got = {**got, "parts": got_adj["parts"]}
            parts = got["parts"]
            info.update({"avail": got["avail"], "bands": got["bands"],
                         "lineup": {"m": lp["m"], "unavailable": got["unavailable"],
                                    "n_per_team": got["n_per_team"], "sigma_rel": sig_rel,
                                    "sigma_floor": sig_floor}})
        positions[p] = info
        g_s = g_b = v_sum = 0.0
        for rank, (i, x, is_est) in enumerate(work, start=1):
            v = max(0.0, x - w)
            role = "starter" if rank <= n_start else "bench" if rank <= n_rost else "waiver"
            rec = {"pos": p, "native": x, "imputed": is_est, "rank": rank, "role": role, "vorp": v,
                   "lineup_share": None, "start_worthy": None}
            if parts is not None:
                pt = parts[rank - 1]
                bsl, ssl = pt["fill_in_part"], pt["start_worthy_part"]   # ES-5: bsl := fi, ssl := sw
                opt_bsl, opt_ssl = pt["option_fill_in_part"], pt["option_starter_part"]
                rec.update({"lineup_share": pt["lineup_share"], "start_worthy": pt["start_worthy"]})
            else:
                bsl = max(0.0, min(x, line) - w)
                ssl = max(0.0, x - line)
                opt_bsl, opt_ssl = None, None
            rec.update({"bench_slice": bsl, "starter_slice": ssl,
                        "option_bench_slice": opt_bsl, "option_starter_slice": opt_ssl})
            players[i] = rec
            g_s += ssl
            g_b += bsl
            v_sum += v
        groups[f"{p}|starter"] = g_s
        groups[f"{p}|bench"] = g_b
        surplus += v_sum
    return {"positions": positions, "players": players, "groups": groups, "surplus_total": surplus}


def _mixes(groups: dict, bench_share: float | None) -> dict:
    """VP-3.2 - 3.4: mixes and the source's own weights. bench_share None
    (expected starts, no override; ES-15.1): each group's share of the
    source's parts."""
    total = sum(groups[g] for g in GROUPS)
    s_tot = sum(groups[f"{p}|starter"] for p in POSITIONS)
    b_tot = sum(groups[f"{p}|bench"] for p in POSITIONS)
    sig = {p: groups[f"{p}|starter"] / s_tot for p in POSITIONS} if s_tot > 0 else None
    beta = {p: groups[f"{p}|bench"] / b_tot for p in POSITIONS} if b_tot > 0 else None
    weights = None
    if total > 0:
        weights = {}
        for p in POSITIONS:
            if bench_share is None:
                ws, wb = groups[f"{p}|starter"] / total, groups[f"{p}|bench"] / total
            elif sig is not None and beta is not None:
                ws, wb = (1 - bench_share) * sig[p], bench_share * beta[p]
            elif sig is not None:
                ws, wb = sig[p], 0.0
            else:
                ws, wb = 0.0, beta[p]
            weights[f"{p}|starter"], weights[f"{p}|bench"] = ws, wb
    return {"total_vorp": total, "starter_mix": sig, "bench_mix": beta, "weights": weights}


DDF_VALUE_SPLITS = ("all", "charts")  # value-model.js DDF_VALUE_SPLITS


def resolve_ddf_split(asked: str | None = None) -> str:
    """JEG-1569: value-model.js vpDdfSplit. The asked split when known, else
    the DDF_VALUE_SPLIT environment variable when known, else League's default."""
    if asked in DDF_VALUE_SPLITS:
        return asked
    env = os.environ.get("DDF_VALUE_SPLIT")
    return env if env in DDF_VALUE_SPLITS else League.ddf_split


def uses_two_qb_native_share(shape: dict) -> bool:
    """JEG-1366 (Jeremy 2026-10-30, pick A): a league that starts 2+ dedicated
    QBs and has no superflex slot takes its QB share of the pie from its own
    points above the 2-QB replacement level (the projections' QB weights at
    the league's lines), not from the charts' superflex-market share. A
    superflex league is unchanged: its second QB seat has an RB/WR/TE fallback."""
    return int(shape.get("SUPERFLEX", 0) or 0) == 0 and int(shape.get("QB", 1) or 0) >= 2


def two_qb_native_weights(w: dict, details: dict, included: list, computed_share: bool,
                          bench_share: float) -> dict:
    """JEG-1366: replace the QB groups of the DDF weights w with the mean over
    the included projections (the league's own points above replacement) and
    rescale RB/WR/TE so they keep their relative shares of the rest. With a
    fixed bench share (slices) starters and bench are rescaled separately so
    the bench share stays bench_share. No projection in I = w unchanged."""
    projs = [k for k in included if details[k]["family"] == "projection"
             and details[k]["weights"] is not None and details[k]["positions"]["QB"]["method"] != "no_players"]
    if not projs:
        return w
    out = dict(w)
    if computed_share:
        q = {r: sum(details[k]["weights"][f"QB|{r}"] for k in projs) / len(projs) for r in ("starter", "bench")}
        rest = sum(v for g, v in w.items() if not g.startswith("QB|"))
        scale = (1.0 - q["starter"] - q["bench"]) / rest if rest > 0 else 0.0
        for g in GROUPS:
            out[g] = q[g.split("|")[1]] if g.startswith("QB|") else w[g] * scale
        return out
    mix = {"starter": "starter_mix", "bench": "bench_mix"}
    target = {"starter": 1.0 - bench_share, "bench": bench_share}
    for r in ("starter", "bench"):
        vals = [details[k][mix[r]]["QB"] for k in projs if details[k][mix[r]] is not None]
        if not vals:
            continue
        q = target[r] * sum(vals) / len(vals)
        rest = sum(w[f"{p}|{r}"] for p in POSITIONS if p != "QB")
        scale = (target[r] - q) / rest if rest > 0 else 0.0
        for p in POSITIONS:
            out[f"{p}|{r}"] = q if p == "QB" else w[f"{p}|{r}"] * scale
    return out


def ddf_weights(league: League, details: dict, included: list, computed_share: bool = False,
                family: str = "chart", reader_base: dict | None = None) -> dict:
    """VP-4: the average of the included sources' mixes, bench fixed at bs.
    computed_share (ES-15.1): the mean of the sources' own 8-group weights,
    renormalized; the bench share applied is then an output.
    league.ddf_split "charts" (JEG-1569): only the included sources of
    `family` are averaged and the JEG-1366 2-QB rule is not applied (no such
    source with weights: every source in I with the rule, as "all").
    reader_base (JEG-1616): the charts' weights before reader shares. Given
    for the projections' own split, which the reader's shares then scale by
    share / reader_base share, renormalized to 1, instead of replacing it."""
    split_src, two_qb_rule = included, True
    if league.ddf_split == "charts":
        fam = [k for k in included if details[k]["family"] == family and details[k]["weights"] is not None]
        if fam:
            split_src, two_qb_rule = fam, False
    s_raw, b_raw = {}, {}
    for p in POSITIONS:
        sv, bv = [], []
        for k in split_src:
            d = details[k]
            if d["weights"] is None or d["positions"][p]["method"] == "no_players":
                continue
            if d["starter_mix"] is not None:
                sv.append(d["starter_mix"][p])
            if d["bench_mix"] is not None:
                bv.append(d["bench_mix"][p])
        s_raw[p] = sum(sv) / len(sv) if sv else 0.0
        b_raw[p] = sum(bv) / len(bv) if bv else 0.0
    s_sum, b_sum = sum(s_raw.values()), sum(b_raw.values())
    w = {}
    if computed_share:
        raw = {}
        for p in POSITIONS:
            for r in ("starter", "bench"):
                g = f"{p}|{r}"
                vals = [details[k]["weights"][g] for k in split_src
                        if details[k]["weights"] is not None and details[k]["positions"][p]["method"] != "no_players"]
                raw[g] = sum(vals) / len(vals) if vals else 0.0
        tot = sum(raw[g] for g in GROUPS)
        w = {g: (raw[g] / tot if tot > 0 else 0.0) for g in GROUPS}
        bs_eff = sum(w[f"{p}|bench"] for p in POSITIONS)
    else:
        bs = league.bench_share
        if s_sum > 0 and b_sum > 0:
            bs_eff = bs
        elif b_sum == 0:
            bs_eff = 0.0
        else:
            bs_eff = 1.0
        for p in POSITIONS:
            w[f"{p}|starter"] = (1 - bs_eff) * s_raw[p] / s_sum if s_sum > 0 else 0.0
            w[f"{p}|bench"] = bs_eff * b_raw[p] / b_sum if b_sum > 0 else 0.0
    if two_qb_rule and uses_two_qb_native_share({"QB": league.slots.get("QB", 1), "SUPERFLEX": league.superflex}):
        w = two_qb_native_weights(w, details, included, computed_share, bs_eff)
        if computed_share:
            bs_eff = sum(w[f"{p}|bench"] for p in POSITIONS)
    before = dict(w)
    if league.position_shares:
        basis = reader_base if reader_base is not None else before
        for p in POSITIONS:
            share = league.position_shares.get(p)
            tot = basis[f"{p}|starter"] + basis[f"{p}|bench"]
            if share is None or tot == 0:
                continue
            for r in ("starter", "bench"):
                w[f"{p}|{r}"] = w[f"{p}|{r}"] * share / tot
        if reader_base is not None and sum(w.values()) > 0:
            total = sum(w.values())
            w = {g: v / total for g, v in w.items()}
    return {"starter_mix_mean": s_raw, "bench_mix_mean": b_raw, "bench_share_applied": bs_eff, "weights": w,
            "weights_before_shares": before}


def _price(detail: dict, budgets: dict, pie: float, timing_factor: float = 1.0) -> None:
    """VP-5.3 - 5.6 for one source, in place."""
    g = detail["groups"]
    b2 = dict(budgets)
    moved, unpaid = [], []
    for p in POSITIONS:
        for r, o in (("starter", "bench"), ("bench", "starter")):
            gk, ok = f"{p}|{r}", f"{p}|{o}"
            if g[gk] == 0 and budgets[gk] > 0:
                if g[ok] > 0:
                    b2[ok] += budgets[gk]
                    b2[gk] = 0.0
                    # Same record as the engine's unfundedMoved (JEG-1047: the
                    # worked example now pins one).
                    moved.append({"from": gk, "to": ok, "amount": budgets[gk]})
                else:
                    unpaid.append(gk)
    rates = {k: (b2[k] / g[k] if g[k] > 0 else 0.0) for k in GROUPS}
    total = detail["total_vorp"]
    surplus = detail.get("surplus_total", total)
    # VP-5.6 / ES-15.4: the display factor scales the surplus to the pie.
    factor = pie / surplus if total > 0 and surplus > 0 else 0.0
    for pl in detail["players"].values():
        rb = rates[f"{pl['pos']}|bench"]
        rs = rates[f"{pl['pos']}|starter"]
        if total > 0:
            pl["adjusted"] = rb * pl["bench_slice"] + rs * pl["starter_slice"]
            pl["vorp_display"] = pl["vorp"] * factor
            # JEG-530: option-form adjusted (band_surplus parts, share-form rates).
            if pl["option_bench_slice"] is not None and pl["option_starter_slice"] is not None:
                pl["option_adjusted"] = rb * pl["option_bench_slice"] + rs * pl["option_starter_slice"]
            else:
                pl["option_adjusted"] = pl["adjusted"]
            # JEG-528: timing-adjusted (bench part scaled by remaining-season fraction).
            pl["timing_adjusted"] = rb * pl["bench_slice"] * timing_factor + rs * pl["starter_slice"]
        else:
            pl["adjusted"] = 0.0
            pl["vorp_display"] = 0.0
            pl["option_adjusted"] = 0.0
            pl["timing_adjusted"] = 0.0
    detail.update({"rates": rates, "budgets_paid": b2, "unfunded_moved": moved, "unfunded_groups": unpaid,
                   "vorp_display_factor": factor})


# ---------------------------------------------------------------------------
# The pipeline
# ---------------------------------------------------------------------------

def mean_ppg(sources: dict, included: list) -> dict:
    """VP-0 m_i: mean native of the projections in I that list i."""
    projs = [sources[k] for k in included if sources[k].family == "projection"]
    keys = set()
    for s in projs:
        keys.update(s.values)
    m = {}
    for i in sorted(keys):
        vals = [s.values[i] for s in projs if i in s.values]
        m[i] = sum(vals) / len(vals)
    return m


def run_pipeline(league: League, sources: dict, pos_of: dict, included: list,
                 selection: list | None = None, lineup: dict | None = None,
                 hidden: set | None = None, promotion_model: bool = True,
                 flex_bench_seats: bool = True, basis: dict | None = None,
                 allocation: dict | None = None, seat_sigma: float | None = None) -> dict:
    """VP-1.3 .. VP-7 at one setting and week.

    allocation: one vertex of allocation_mix to run at (JEG-1335). None =
    build the mix at seat_sigma (None = SEAT_SIGMA), run each vertex and blend the runs; a mix of
    one vertex runs once, as before. The degenerate week keeps VP-2.2f.

    basis: JEG-1044, the reader's value basis ({"mode": "single"|"blend", ...});
    None or mode "default" = equal-weight projections. Only the blended DDF
    Value (and so tiers, ranking and the Indexed basis) reads it.

    sources: {key: SourceInput} in source-key order, every source shown (held
    and unpublished ones too); included: the keys in I; selection: the
    reader's DDF input selection (VP-1.5), None = all.
    """
    pos_of = {i: p for i, p in pos_of.items() if p in POSITIONS}
    for s in sources.values():
        s.values = {i: float(x) for i, x in s.values.items() if _finite(x) and i in pos_of}
    inc = [k for k in sources if k in set(included)]
    m = mean_ppg(sources, inc)
    degenerate = not any(sources[k].family == "projection" for k in inc)
    order_m = {p: sorted((i for i in m if pos_of[i] == p), key=lambda i: (-m[i], i)) for p in POSITIONS}

    if not degenerate and allocation is None:
        mix = allocation_mix(league, order_m, m, flex_bench_seats=flex_bench_seats, sigma=seat_sigma)
        if len(mix) > 1:
            runs = [run_pipeline(league, sources, pos_of, included, selection, lineup, hidden,
                                 promotion_model, flex_bench_seats, basis, allocation=a)
                    for _w, a in mix]
            return _blend_runs(mix, runs, m)
        allocation = mix[0][1]
    alloc = None if degenerate else allocation
    fill_sets = {} if degenerate else {p: order_m[p][:alloc[p]["rostered"] + 1] for p in POSITIONS}
    chart_peers = [sources[k] for k in inc if sources[k].family == "chart"]
    es = None
    if lineup is not None:
        es = {"teams": int(league.teams), "lineup": lineup,
              "chart_sigma": chart_sigma(league, sources, [k.key for k in chart_peers], pos_of,
                                         flex_bench_seats=flex_bench_seats)}
    share_in = league.bench_share
    if es is not None:
        share_in = league.bench_share_override   # None = computed (ES-14)

    # JEG-969: promotion/demotion model, off for everyone since JEG-1142
    # (PROMOTION_MODEL_ENABLED master switch).
    promo = None
    if PROMOTION_MODEL_ENABLED and promotion_model and es is not None and lineup is not None:
        promo_cfg = load_promotion_config()
        season_wks = float(promo_cfg.get("season_weeks", 17))
        # weeks_remaining from the lineup config window
        window = lineup.get("window")
        if window is not None:
            w0, w1 = window
            weeks_rem = max(0.0, float(w1 - w0 + 1))
        else:
            weeks_rem = season_wks
        promo = {"config": promo_cfg, "weeks_remaining": weeks_rem, "season_weeks": season_wks}

    details = {}
    for key, src in sources.items():
        own_order = {p: sorted((i for i in src.values if pos_of[i] == p), key=lambda i: (-src.values[i], i))
                     for p in POSITIONS}
        s_alloc = alloc if alloc is not None else allocate(league, own_order, src.values,
                                                               flex_bench_seats=flex_bench_seats)
        estimates = {}
        if src.family == "chart" and not degenerate:
            peers = [k for k in chart_peers if k.key != key]
            for p in POSITIONS:
                if not own_order[p]:
                    continue
                est = {}
                for i in fill_sets[p]:
                    if i not in src.values:
                        est[i] = _estimate(src, i, own_order[p], peers, m)
                if est:
                    estimates[p] = est
        d = _source_lines(src, pos_of, s_alloc, estimates, es, promo, league.league_rostered)
        d.update(_mixes(d["groups"], share_in))
        d.update({"family": src.family, "status": "included" if key in inc else "excluded",
                  "allocation": s_alloc})
        details[key] = d

    if es is not None and share_in is not None:
        league = League(**{**league.__dict__, "bench_share": share_in})
    wts = ddf_weights(league, details, inc, computed_share=es is not None and share_in is None)
    pie = league.pie
    budgets = {g: pie * wts["weights"][g] for g in GROUPS}
    # JEG-1569: on the "charts" split the projections are priced on their own
    # split (DDF Projections); absent when no chart or no projection has weights.
    wts_proj = budgets_proj = None
    if league.ddf_split == "charts" and any(details[k]["family"] == "chart" and details[k]["weights"] is not None for k in inc):
        if any(details[k]["family"] == "projection" and details[k]["weights"] is not None for k in inc):
            wts_proj = ddf_weights(league, details, inc, computed_share=es is not None and share_in is None,
                                   family="projection", reader_base=wts["weights_before_shares"])
            budgets_proj = {g: pie * wts_proj["weights"][g] for g in GROUPS}
    # JEG-528: timing factor = remaining-season fraction.
    FULL_SEASON_WEEKS = 17  # LINEUP_DEFAULT_LEAGUE_WEEKS.playoff_weeks[1]
    timing_factor = 1.0
    if lineup is not None and lineup.get("window") is not None:
        w0, w1 = lineup["window"]
        if w1 >= w0:
            timing_factor = min(1.0, (w1 - w0 + 1) / FULL_SEASON_WEEKS)
    for d in details.values():
        _price(d, budgets_proj if budgets_proj is not None and d["family"] == "projection" else budgets,
               pie, timing_factor)

    basis_family = ddf_basis(sources, inc, hidden)
    rows = _rows(sources, details, pos_of, inc, selection, m, hidden or set(), basis, basis_family)
    for i, r in rows.items():
        by_src = {k: details[k]["players"][i]["lineup_share"] for k in sources
                  if i in details[k]["players"] and details[k]["players"][i]["lineup_share"] is not None}
        in_i = [k for k in inc if k in by_src]
        r["lineup_share_by_source"] = by_src
        r["lineup_share"] = sum(by_src[k] for k in in_i) / len(in_i) if in_i else None
        r["start_worthy"] = (sum(details[k]["players"][i]["start_worthy"] for k in in_i) / len(in_i)
                             if in_i else None)
        # JEG-530: option value = mean over I of (option_adjusted - adjusted).
        # JEG-528: timing value = mean over I of (adjusted - timing_adjusted).
        opt_sum, opt_n, time_sum, time_n = 0.0, 0, 0.0, 0
        if es is not None:
            h = hidden or set()
            for k in inc:
                if k in h:
                    continue
                pl = details[k]["players"].get(i)
                if pl is None:
                    continue
                adj_v = pl["adjusted"]
                oa = pl.get("option_adjusted")
                ta = pl.get("timing_adjusted")
                if oa is not None and adj_v is not None:
                    opt_sum += oa - adj_v
                    opt_n += 1
                if ta is not None and adj_v is not None:
                    time_sum += adj_v - ta
                    time_n += 1
        r["option_value"] = opt_sum / opt_n if opt_n else None
        r["timing_value"] = time_sum / time_n if time_n else None
    if degenerate:
        blended = {i: r["ddf"]["blended"]["value"] for i, r in rows.items()}
        scored = {i: v for i, v in blended.items() if v is not None}
        order_d = {p: sorted((i for i in scored if pos_of[i] == p), key=lambda i: (-scored[i], i))
                   for p in POSITIONS}
        slot_fill = allocate(league, order_d, scored, flex_bench_seats=flex_bench_seats)
    else:
        slot_fill = alloc
    _tiers(rows, slot_fill, m)
    _player_tags(rows)
    indexed = _indexed(sources, details, rows)
    readout = None if degenerate else bench_share_readout(rows, order_m, alloc, inc, es is not None,
                                                         share_in, wts["bench_share_applied"], hidden or set())
    ranking = sorted(rows, key=lambda i: (rows[i]["ddf"]["blended"]["value"] is None,
                                          -(rows[i]["ddf"]["blended"]["value"] or 0.0), i))
    res = {
        "included": inc, "degenerate": degenerate, "pie": pie, "ddf_basis": basis_family,
        "starting_slots_per_team": league.starting_slots,
        "bench_share": league.bench_share, "bench_share_applied": wts["bench_share_applied"],
        "method": "expected-starts" if es is not None else "slices",
        "bench_share_readout": readout, "bench_share_override": share_in if es is not None else None,
        "timing_factor": timing_factor,
        "chart_sigma": es["chart_sigma"] if es is not None else None, "lineup": lineup,
        "mean_ppg": m, "allocation": alloc, "fill_sets": fill_sets, "slot_fill": slot_fill,
        "sources": details, "starter_mix_mean": wts["starter_mix_mean"],
        "bench_mix_mean": wts["bench_mix_mean"], "ddf_weights": wts["weights"],
        "group_budgets": budgets, "indexed": indexed, "rows": rows, "default_ranking": ranking,
    }
    if league.ddf_split == "charts":  # JEG-1569: absent on the live split, so its output is unchanged
        res["ddf_split"] = "charts" if any(details[k]["family"] == "chart" and details[k]["weights"] is not None
                                           for k in inc) else "all"
        res["ddf_weights_projections"] = wts_proj["weights"] if wts_proj else None
        res["group_budgets_projections"] = budgets_proj
    return res


def bench_share_readout(rows: dict, order_m: dict, alloc: dict, inc: list, expected_starts: bool,
                        override, applied: float, hidden: set | None = None) -> dict:
    """ES-14: the bench tier's share (ranks S_p+1..N_p on the projected-points
    order) of each position's blended DDF Value over I and of the whole.
    JEG-1073: uses the blended DDF basis (= the index basis in the engine),
    which is now the chart average, matching value-model.js indexBasis."""
    out = {"override": (override is not None) if expected_starts else True,
           "override_value": override, "fill_in_share": applied,
           "method": "expected-starts" if expected_starts else "fixed-share"}
    bench_all = total_all = 0.0
    for p in POSITIONS:
        bench = total = 0.0
        for idx, i in enumerate(order_m[p]):
            # Use the blended DDF Value (= the chart average after JEG-1073),
            # matching the engine's indexBasis.
            v = rows[i]["ddf"]["blended"]["value"]
            if v is None:
                continue
            total += v
            if alloc[p]["starters"] <= idx < alloc[p]["rostered"]:
                bench += v
        out[p] = bench / total if total > 0 else None
        bench_all += bench
        total_all += total
    out["overall"] = bench_all / total_all if total_all > 0 else None
    return out


def row_value(src: SourceInput, detail: dict, i: int, pos: str, field_name: str):
    """VP-6.2: (value, reason) of source src for player i in one view field
    ("adjusted" or "vorp_display")."""
    pl = detail["players"].get(i)
    if pl is not None:
        return pl[field_name], None
    if detail["positions"][pos]["method"] == "no_players":
        return None, f"{src.label} doesn't price {pos}"
    if src.family == "chart":
        return 0.0, f"Below rosterable depth; {src.label} doesn't list him"
    return None, f"{src.label} doesn't project this player"


def normalize_basis(cfg: dict | None, source_order: list) -> dict | None:
    """JEG-1044: None = default; else {mode, asked, keys (source order), weights}.
    single: one source, weight 1. blend: each named source with weight > 0
    (a missing weight reads as 1)."""
    if not cfg or not cfg.get("mode") or cfg["mode"] == "default":
        return None
    asked, weights = [], {}
    if cfg["mode"] == "single":
        one = cfg.get("source")
        if one is None and cfg.get("sources"):
            one = cfg["sources"][0]
        if one is None:
            return None
        asked, weights = [str(one)], {str(one): 1.0}
    elif cfg["mode"] == "blend":
        named = cfg.get("sources")
        if named is None:
            named = list((cfg.get("weights") or {}).keys())
        for k in named:
            k = str(k)
            w = float((cfg.get("weights") or {}).get(k, 1))
            if not (w > 0) or w == float("inf") or k in weights:
                continue
            asked.append(k)
            weights[k] = w
    else:
        return None
    if not asked:
        return None
    return {"mode": cfg["mode"], "asked": asked, "keys": [k for k in source_order if k in asked],
            "weights": weights}


def _ddf_weighted(values: dict, keys: list, weights: dict) -> dict:
    """VP-6.3 under a reader basis: sum(w * adjusted) / sum(w) over the sources
    that price the player."""
    used = [k for k in keys if values.get(k) is not None]
    if not used:
        return {"value": None, "count": 0, "low_confidence": False, "sources": [],
                "reason": "No source prices this player"}
    total = 0.0
    wsum = 0.0
    for k in used:
        total += weights[k] * values[k]
        wsum += weights[k]
    n = len(used)
    thin = n == 1 and len(keys) > 1   # a one-source basis is not "only one source"
    return {"value": total / wsum, "count": n, "low_confidence": thin, "sources": used,
            "reason": "Only one source prices this player" if thin else None}


def _ddf(values: dict, keys: list, hidden: set | None = None) -> dict:
    # JEG-569 part 2: hidden (held) sources are excluded from the DDF blend.
    h = hidden or set()
    used = [k for k in keys if k not in h and values.get(k) is not None]
    if not used:
        return {"value": None, "count": 0, "low_confidence": False, "sources": [],
                "reason": "No source prices this player"}
    total = sum(values[k] for k in used)
    n = len(used)
    return {"value": total / n, "count": n, "low_confidence": n == 1, "sources": used,
            "reason": "Only one source prices this player" if n == 1 else None}


def _rows(sources: dict, details: dict, pos_of: dict, inc: list, selection, m: dict,
          hidden: set | None = None, basis: dict | None = None, ddf_basis_family: str = "charts") -> dict:
    """VP-6.1 - 6.3: one row per player any source lists."""
    asked = normalize_basis(basis, list(sources))
    plan = None
    if asked is not None:
        usable = [k for k in asked["keys"] if k in inc and k not in (hidden or set())]
        if usable:
            plan = {"keys": usable, "weights": asked["weights"]}
    universe = set()
    for s in sources.values():
        universe.update(s.values)
    sel = set(selection) if selection is not None else None
    rows = {}
    for i in sorted(universe):
        pos = pos_of[i]
        adj, vorp, reasons, est = {}, {}, {}, {}
        for key, src in sources.items():
            d = details[key]
            adj[key], why = row_value(src, d, i, pos, "adjusted")
            vorp[key], _ = row_value(src, d, i, pos, "vorp_display")
            if why:
                # Held is not unlisted (JEG-2098), as value-model.js rowCell says.
                held = src.family == "projection" and i in (src.held or ())
                reasons[key] = f"{src.label} projects this player, but we hold its number back" if held else why
            pl = d["players"].get(i)
            if pl is not None and pl["imputed"]:
                e = d["positions"][pos]["imputation_ratios"][i]
                est[key] = e["path"]
        # JEG-1992, JEG-2081 (Jeremy, 2026-12-22, "Count it as 0"): the current, not hidden projections (in the
        # selection) that price the position, do not list him and do not hold him. Each counts 0 in DDF Value's
        # projections version, the implied 0 a chart already gets (VP-6.2); adjusted itself stays None. A held
        # player, or a source whose holds are unknown, is skipped.
        implied = [k for k in inc if sources[k].family == "projection" and k not in (hidden or set())
                   and (sel is None or k in sel) and sources[k].held is not None and i not in sources[k].held
                   and i not in details[k]["players"] and details[k]["positions"][pos]["method"] != "no_players"]
        adj_ddf = {**adj, **{k: 0.0 for k in implied}}
        ddf = {}
        for version in DDF_FAMILY:
            fam = ddf_family(version, ddf_basis_family)
            # JEG-930 (Jeremy, 2026-10-23): the charts-only version ignores the blend selection.
            keys = [k for k in inc if (fam is None or sources[k].family == fam) and (sel is None or version == "charts" or k in sel)]
            # JEG-1073: no fallback to the other family while MIN_CURRENT_CHARTS
            # charts are current; under it the blended version is the
            # projections' (JEG-2063).
            if plan is not None and version == "blended":
                ddf[version] = _ddf_weighted(adj, plan["keys"], plan["weights"])
            else:
                ddf[version] = _ddf(adj_ddf, keys, hidden)
        if not inc:
            for v in ddf.values():
                v["reason"] = "No source available this week"
        rows[i] = {"pos": pos, "implied_zero": implied, "adjusted": adj, "vorp_vs_waivers": vorp, "estimated": est,
                   "reasons": reasons, "ddf": ddf, "mean_ppg": m.get(i), "indexed": {}}
    return rows


def apply_value_overrides(rows: dict, overrides: dict) -> None:
    """JEG-1035 / JEG-1044 / JEG-1058: reader DDF Value overrides, a row-level
    overlay after the pipeline: the blended value only (JEG-1073 made the
    projections version a separate alternate). Adjusted, Indexed, the pie and
    the charts-only and projections versions are untouched.

    An override is an absolute value (a number) or an adjustment to the
    pipeline's own value ({"type": "adjustment", "delta": n}), clamped to the
    fixed-pie scale 0-100."""
    for i, row in rows.items():
        ov = overrides.get(i)
        for name in ("blended",):
            entry = row["ddf"][name]
            entry["pipeline_value"] = entry["value"]
            spec = _override_spec(ov)
            entry["overridden"] = spec is not None
            if spec is None:
                continue
            if spec["type"] == "adjustment":
                base = entry["pipeline_value"]
                base = float(base) if isinstance(base, (int, float)) else 0.0
                entry["value"] = min(OVERRIDE_MAX, max(OVERRIDE_MIN, base + spec["delta"]))
            else:
                entry["value"] = float(spec["value"])
            entry["low_confidence"] = False
            entry["reason"] = None


# VP-7.3 "a DDF Value of 0 is waiver": within this of 0 counts as 0, the
# twin of VP_TIER_ZERO in value-model.js (JEG-1853: the engine's 1.2e-18 and
# this file's 0.0 split one player between bench and waiver).
TIER_ZERO = 1e-9


def _tiers(rows: dict, slot_fill: dict, m: dict) -> None:
    """VP-7.3 ddfTier."""
    for p in POSITIONS:
        ranked = [i for i, r in rows.items() if r["pos"] == p and r["ddf"]["blended"]["value"] is not None]
        ranked.sort(key=lambda i: (-rows[i]["ddf"]["blended"]["value"], m.get(i) is None,
                                   -(m.get(i) or 0.0), i))
        for rank, i in enumerate(ranked, start=1):
            v = rows[i]["ddf"]["blended"]["value"]
            if abs(v) <= TIER_ZERO:
                tier = "waiver"
            elif rank <= slot_fill[p]["starters"]:
                tier = "starter"
            elif rank <= slot_fill[p]["rostered"]:
                tier = "bench"
            else:
                tier = "waiver"
            rows[i]["ddf_tier"] = tier
    for r in rows.values():
        r.setdefault("ddf_tier", None)


# ---------------------------------------------------------------------------
# Player tags: Start / Hold / Stash / Drop (JEG-571, JEG-521 G5).
# Python twin of app/trade-value-chart/assets/player-tags.js.
# ---------------------------------------------------------------------------

STASH_START_PROBABILITY = 0.25
PLAYER_TAGS = ("Start", "Hold", "Stash", "Drop")


def player_tag(ddf_tier: str | None, start_worthy: float | None,
               stash_start_probability: float = STASH_START_PROBABILITY) -> str | None:
    """Classify a player row exactly as the JS PlayerTags.playerTag does.
    Inputs are the row's ddfTier and startWorthy fields."""
    if ddf_tier == "starter":
        return "Start"
    if ddf_tier not in ("bench", "waiver"):
        return None
    if _finite(start_worthy) and start_worthy >= stash_start_probability:
        return "Stash"
    return "Hold" if ddf_tier == "bench" else "Drop"


def _player_tags(rows: dict) -> None:
    """Add 'player_tag' to every row in place."""
    for r in rows.values():
        r["player_tag"] = player_tag(r.get("ddf_tier"), r.get("start_worthy"))


def _indexed(sources: dict, details: dict, rows: dict) -> dict:
    """VP-6.4: one factor per chart over its listed players with a numeric
    blended DDF Value (zeros included, OC-8)."""
    out = {}
    for key, src in sources.items():
        if src.family != "chart":
            continue
        d = details[key]
        listed = sorted(src.values, key=lambda i: (-src.values[i], i))
        shared = [i for i in listed if rows[i]["ddf"]["blended"]["value"] is not None]
        ddf_total = 0.0
        nat_total = 0.0
        for i in shared:
            ddf_total += rows[i]["ddf"]["blended"]["value"]
            nat_total += src.values[i]
        # Null when nothing is shared or either sum is <= 0 (spec PR #484);
        # then the chart's whole Indexed column is null, below-depth included.
        factor = ddf_total / nat_total if shared and nat_total > 0 and ddf_total > 0 else None
        values = {}
        for i, r in rows.items():
            pl = d["players"].get(i)
            if factor is None:
                v = None
            elif pl is not None:
                v = pl["native"] * factor
            elif d["positions"][r["pos"]]["method"] == "no_players":
                v = None
            else:
                v = 0.0
            values[i] = v
            r["indexed"][key] = v
            if factor is None:
                r["reasons"].setdefault(f"{key}:indexed", "Not enough shared players to index")
        out[key] = {"factor": factor, "shared_players": len(shared), "ddf_total": ddf_total,
                    "native_total": nat_total, "values": values}
    return out


# ---------------------------------------------------------------------------
# The build's inputs
# ---------------------------------------------------------------------------

def espn_projects_zero(p: dict) -> bool:
    if p.get("espn_status") == "ineligible":
        return True
    if p.get("espn_status") == "absent":
        return False
    ppg = p.get("espn_ppg")
    if not isinstance(ppg, dict) or not ppg:
        return False
    return all(_finite(v) and v == 0 for v in ppg.values())


@dataclass
class Inputs:
    fixture: dict
    players: dict          # player_key -> player dict (QB/RB/WR/TE, named)
    key_of: dict           # fixture slug -> player_key
    today: date
    held: dict = field(default_factory=dict)  # section -> reason (explicit holds)

    @classmethod
    def load(cls, fixture=FIXTURE, players=PLAYERS, today: date | None = None, **_ignored):
        fx = json.loads(Path(fixture).read_text(encoding="utf-8"))
        pl = json.loads(Path(players).read_text(encoding="utf-8"))
        canon = {}
        for p in pl.get("players") or []:
            try:
                key = int(p.get("player_key"))
            except (TypeError, ValueError):
                continue
            if isinstance(p.get("player_key"), bool) or float(p.get("player_key")) != key:
                continue
            name = str(p.get("full_name") or p.get("name") or "").strip()
            if not name or p.get("pos") not in POSITIONS:
                continue
            canon[key] = {
                "player_key": key, "name": name, "pos": p["pos"],
                "espn_ppg": p.get("espn_ppg") or None, "rz_ppg": p.get("rz_ppg") or None,
                "cbsros_ppg": p.get("cbsros_ppg") or None, **({"rz_held": p["rz_held"]} if "rz_held" in p else {}),
                "espn_zero": espn_projects_zero(p),
            }
        key_of = {}
        for slug, k in (fx.get("player_keys") or {}).items():
            n = _num(k)
            if n is not None and n == int(n):
                key_of[slug] = int(n)
        return cls(fx, canon, key_of, today or today_ny(), {})

    def section(self, source: str) -> dict | None:
        sec = (self.fixture.get("sources") or {}).get(source)
        return sec if isinstance(sec, dict) else None

    def cell(self, source: str, scoring: str, teams: int, view: str = "native") -> dict | None:
        combo_key = f"{COMBO_PREFIX[scoring]}_{teams}" + ("_qb1" if source in QB_AWARE else "")
        combo = ((self.section(source) or {}).get("combos") or {}).get(combo_key)
        if not combo:
            return None
        raw = combo.get(view) if view != "values" else (combo.get("values") or combo.get("reindexed"))
        if not raw:
            return None
        out = {}
        for slug, value in raw.items():
            key = self.key_of.get(slug)
            v = _num(value)
            if key is None or v is None or key not in self.players:
                continue
            out[key] = v
        return {"values": out}

    def ppg(self, key: int, field_name: str, scoring: str):
        v = (self.players[key].get(field_name) or {}).get(scoring)
        return float(v) if _finite(v) else None


# ---------------------------------------------------------------------------
# Content weeks (Tuesday flip, pipelines/nfl_week.py) and holds (VP-1.1).
# VP-1.1 judges a source by the setting's JEG-1177 week view (week_view
# below); the calendar week is the fallback without a matching history.
# ---------------------------------------------------------------------------

def section_week(section: dict | None, today: date) -> tuple[int | None, bool]:
    """(content week, weekly?) of a fixture section."""
    from nfl_week import current_nfl_week
    if not isinstance(section, dict):
        return None, False
    for f in ("week_designated", "content_vintage"):
        mt = re.search(r"week\s*(\d+)|wk\s*(\d+)", str(section.get(f) or ""), re.I)
        if mt:
            return int(mt.group(1) or mt.group(2)), True
    for f in ("content_vintage", "vintage", "published", "fetched_at"):
        mt = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(section.get(f) or ""))
        if mt:
            d = date(int(mt.group(1)), int(mt.group(2)), int(mt.group(3)))
            return current_nfl_week(d), f == "content_vintage"
    return None, False


def freshness(inp: Inputs) -> dict:
    """{"current_week", "reference_week", "series": {source: {week, weekly,
    older, first_load_excluded}}}. Only charts are weekly; projections are
    rest-of-season and always current.

    VP-1.1 fallback only. With a week view (JEG-1177, Setting.week_view) a
    source with a served week is judged against the view's week, not the
    calendar's, and these flags are overridden in Setting.state; the
    calendar week here applies only to a source with no served week or a
    setting with no matching history (JEG-1782)."""
    from nfl_week import current_nfl_week
    current = current_nfl_week(inp.today)
    rows = {}
    for key in SOURCES:
        week, weekly = section_week(inp.section(key), inp.today)
        weekly = weekly and FAMILY[key] == "chart"
        rows[key] = {"week": week, "weekly": weekly, "older": weekly and week is not None and week < current}
    weekly_weeks = [r["week"] for r in rows.values() if r["weekly"] and r["week"] is not None]
    ref_week = min(max(weekly_weeks), current) if weekly_weeks else None
    for r in rows.values():
        r["first_load_excluded"] = bool(r["weekly"] and ref_week is not None and r["week"] is not None
                                        and r["week"] < ref_week)
    return {"current_week": current, "reference_week": ref_week, "series": rows}


def section_hold(inp: Inputs, section: str) -> str | None:
    """The hold reason on a fixture section, or None."""
    if section in inp.held:
        return inp.held[section]
    sec = inp.section(section)
    if not sec:
        return None
    for f in HOLD_FIELDS:
        hold = sec.get(f)
        if hold:
            if isinstance(hold, dict) and hold.get("reason"):
                return str(hold["reason"])
            return hold if isinstance(hold, str) else f
    return None


def section_hold_level(inp: Inputs, section: str) -> str | None:
    """The hold level ("amber" or "red") on a fixture section, or None.

    JEG-726: amber holds are merely lagging; the source stays eligible and
    visible in DDF Value, bench-share readout and projection ordering.
    Red holds (or holds without an explicit level) hide the source from
    DDF/bench-share/indexed (the JEG-569 semantics).
    """
    if section in inp.held:
        return "red"  # explicit (code-set) holds are always red
    sec = inp.section(section)
    if not sec:
        return None
    for f in HOLD_FIELDS:
        hold = sec.get(f)
        if hold:
            if isinstance(hold, dict):
                return hold.get("hold_level") or "red"
            return "red"
    return None


def load_divergence_exclusions(resolutions_path: Path = DIVERGENCE_RESOLUTIONS,
                               week: int | None = None) -> set:
    """Source keys excluded by a JEG-610 'exclude' resolution for the given week.

    Returns a set of source keys (e.g. {'fantasycalc'}) whose divergence
    resolution for the given content week is 'exclude'. These sources get held
    semantics (JEG-569): they stay in the pipeline for weights and pie but are
    hidden from the DDF blend, the Indexed basis and the bench-share readout.
    """
    if week is None or not resolutions_path.is_file():
        return set()
    try:
        doc = json.loads(resolutions_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    out = set()
    for entry in doc.get("resolutions", []):
        if (entry.get("resolution") == "exclude"
                and entry.get("week") == week
                and entry.get("source") in SOURCES
                and entry.get("note")):
            out.add(entry["source"])
    return out


# ---------------------------------------------------------------------------
# Week history (docs/methodology.md "Week-Over-Week Snapshots"; written by
# pipelines/build_week_history.py into dist/assets/history during make sync)
# ---------------------------------------------------------------------------

class History:
    def __init__(self, root: Path = HISTORY):
        self.root = Path(root)
        self.index = self._load("index.json") or {}
        self.served_versions = self._load("served.json") or {}
        self._weeks = {}

    def _load(self, name):
        try:
            return json.loads((self.root / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def week_doc(self, week: int):
        if week not in self._weeks:
            rec = (self.index.get("weeks") or {}).get(str(week)) or {}
            name = Path(str(rec.get("file") or "")).name
            doc = self._load(name) if name else None
            self._weeks[week] = doc if doc and doc.get("week") == week else None
        return self._weeks[week]

    def served(self, base: str):
        return (self.index.get("served") or {}).get(base)


def history_entry(hist: History, base: str, week: int):
    """(entry, None) | (None, reason): a source's saved entry for a week, the
    served version when the source serves that week from a kept version."""
    doc = hist.week_doc(week)
    entry = ((doc or {}).get("sources") or {}).get(base)
    served = hist.served(base) or {}
    if served.get("week") == week and served.get("version") == "superseded":
        version = (hist.served_versions.get("sources") or {}).get(base)
        if not version or version.get("fingerprint") != served.get("entry_fingerprint"):
            return None, "the served version is not saved"
        entry = version
    if not entry:
        return None, f"no Week {week} content saved"
    if entry.get("week") != week:
        return None, f"saved entry is labelled week {entry.get('week')}"
    return entry, None


def snapshot_natives(inp: Inputs, source: str, entry: dict, scoring: str) -> dict:
    """A source's natives from a saved week entry: a chart's 12-team natives
    at the scoring, a projection's per-game points at the scoring. Reference
    reading: the snapshot has no superflex natives, so a superflex setting's
    prior week uses the 1-QB natives (nothing from the current week enters
    the prior week, VP-8.1)."""
    out = {}
    if FAMILY[source] == "chart":
        for key, v in ((entry.get("natives") or {}).get(scoring) or {}).items():
            k, f = int(key), _num(v)
            if k in inp.players and f is not None:
                out[k] = f
    else:
        idx = HISTORY_SCORING_INDEX[scoring]
        for key, triple in (entry.get("ppg") or {}).items():
            k = int(key)
            v = triple[idx] if isinstance(triple, list) and len(triple) > idx else None
            if k in inp.players and _finite(v):
                out[k] = float(v)
    return out


# ---------------------------------------------------------------------------
# One setting on the build's inputs
# ---------------------------------------------------------------------------

class Setting:
    """Everything the page computes at one (scoring, teams, roster)."""

    def __init__(self, inp: Inputs, scoring: str, teams: int, superflex: int = 0,
                 hist: History | None = None, qb: int = 1, bench_share: float | None = None,
                 position_shares: dict | None = None, selection: list | None = None,
                 lineup_settings: dict | None = None, bench_share_override: float | None = None,
                 expected_starts: bool = True, divergence_exclusions: set | None = None,
                 promotion_model: bool = True, flex_bench_seats: bool = True,
                 basis: dict | None = None, week: int | None = None,
                 league_rostered=None, bench_level: str = "ddf", league_reserve=(),
                 ddf_split: str | None = None, pie_basis: str = DEFAULT_PIE_BASIS,
                 budget_per_team: float = BUDGET_PER_TEAM):
        """pie_basis / budget_per_team: JEG-1745, the pie's total basis
        (League fields; the default is $200 per team).
        league_rostered / bench_level / league_reserve: JEG-1188, a loaded
        league's rostered keys, the bench level to price at and the keys in
        IR or taxi slots (League fields).
        basis: JEG-1044, the reader's value basis (None = default).
        lineup_settings: derive_lineup_parameters.resolve() keyword
        arguments (objective, injury_history, league_weeks,
        projection_confidence); None = the config's defaults. expected_starts
        False runs the VP-2.6 slices at bench_share (the JEG-508 pipeline).
        divergence_exclusions: source keys excluded by a JEG-610 'exclude'
        resolution (treated as hidden, held semantics per JEG-569).
        promotion_model: JEG-969 (2026-10-23). Adjusts expected starts for
        promotion/demotion dynamics (persistent role changes scaled by weeks
        remaining). JEG-1142 (2026-10-27): ignored while the module-level
        PROMOTION_MODEL_ENABLED master switch is False (pending JEG-1144).
        flex_bench_seats: MR-28/JEG-969, on by default (2026-10-23, Jeremy
        approved). Bench-seat weights include flex starters (matching
        allocate_league in the ES model). QB drops from ~15 bench seats to ~4.
        week: JEG-1177, the week view the reader picked (None = the default
        week, week_state over this setting's DDF Value sources)."""
        self.inp, self.scoring, self.teams = inp, scoring, int(teams)
        self.promotion_model = promotion_model
        self.flex_bench_seats = flex_bench_seats
        self.lineup = (resolve_lineup(load_lineup_config(), **(lineup_settings or {}))
                       if expected_starts else None)
        # JEG-702: qb = the page's QB stepper (dedicated QB slots per team).
        self.shape = {**roster(superflex), "QB": int(qb)}
        self.hist = hist
        self.selection = selection
        self.basis = basis
        self.divergence_exclusions = divergence_exclusions or set()
        self.week = week
        self._week_view = False  # not resolved yet (None = no week view)
        self.league = League(
            teams=self.teams, slots={p: self.shape[p] for p in POSITIONS}, flex=self.shape["FLEX"],
            superflex=self.shape["SUPERFLEX"], bench=self.shape["BENCH"],
            bench_share=DEFAULT_BENCH_SHARE if bench_share is None else float(bench_share),
            position_shares=position_shares, bench_share_override=bench_share_override,
            league_rostered=tuple(league_rostered) if league_rostered is not None else None,
            bench_level=bench_level, league_reserve=tuple(league_reserve or ()),
            ddf_split=resolve_ddf_split(ddf_split),
            pie_basis=pie_basis,
            budget_per_team=BUDGET_PER_TEAM if budget_per_team is None else float(budget_per_team))
        self.pos_of = {k: p["pos"] for k, p in inp.players.items()}
        self._current = None
        self._prior = None
        self._state = None

    # -- natives (VP-0) --------------------------------------------------
    def natives(self, src: str) -> dict:
        """Current-week natives at this setting's scoring. A chart: the saved
        12-team list, the saved native_superflex replacing it for the players
        it covers when SF >= 1 or the roster starts 2+ QBs (JEG-1365). A
        projection: per-game points; ESPN lists a player it projects at zero (espn_status ineligible) at 0.0 (JEG-496;
        Reference reading of "every player on ESPN's list", VP-6.1, matching
        the ESPN week snapshot, which carries those players at 0)."""
        if self.inp.section(src) is None:
            return {}
        if FAMILY[src] == "chart":
            cell = self.inp.cell(src, self.scoring, SAVED_TEAMS, "native")
            out = dict(cell["values"]) if cell else {}
            if out and uses_superflex_values(self.shape):
                sf = self.inp.cell(src, self.scoring, SAVED_TEAMS, "native_superflex")
                if sf:
                    out.update(sf["values"])
            return out
        out = {}
        for k, p in self.inp.players.items():
            v = self.inp.ppg(k, PPG_FIELD[src], self.scoring)
            if v is not None:
                out[k] = v
            elif src == "espn" and p["espn_zero"]:
                out[k] = 0.0
        return out

    # -- JEG-1177 the week view -------------------------------------------
    def _history_matches_build(self) -> bool:
        hist = self.hist
        if hist is None:
            return False
        built = hist.index.get("fixture_built_at")
        return not (built and self.inp.fixture.get("built_at") and built != self.inp.fixture["built_at"])

    def week_view(self) -> dict | None:
        """The week this setting is priced on during a week transition, as
        curve-widget.js resolveWeekView: week_state over the DDF Value
        sources (eligible, not hidden; no week rule), each with its served
        week (history index). None without a matching history.
        {week, default_week, selected, newest, previous, transition, weeks,
        on_newest, total, views, served_weeks, saved, saved_held,
        missing_saved}."""
        if self._week_view is not False:
            return self._week_view
        self._week_view = None
        if not self._history_matches_build():
            return None
        hist = self.hist
        served = {}
        for k in SOURCES:
            w = (hist.served(k) or {}).get("week")
            served[k] = w if isinstance(w, int) and not isinstance(w, bool) else None
        candidates = []
        for k in SOURCES:
            if self.inp.section(k) is None or not self.natives(k):
                continue
            if section_hold(self.inp, k) and section_hold_level(self.inp, k) != "amber":
                continue
            if k in self.divergence_exclusions:
                continue
            candidates.append(k)
        state = _week_state([{"source": k, "week": served[k]} for k in candidates])
        if state["default_week"] is None:
            return None
        week = self.week if (isinstance(self.week, int) and self.week in state["weeks"]) else state["default_week"]
        saved, saved_held, missing_saved = {}, {}, {}
        for k in SOURCES:
            if served[k] is None or served[k] <= week:
                continue
            entry, why = history_entry(hist, k, week)
            nat = snapshot_natives(self.inp, k, entry, self.scoring) if entry else {}
            if nat:
                saved[k] = nat
                if FAMILY[k] == "projection":
                    saved_held[k] = saved_week_holds(k, entry.get("held"))
            else:
                missing_saved[k] = why or f"no {self.scoring} values saved for Week {week}"
        views = {}
        for w, view in state["views"].items():
            gone = [k for k in view["sources"] if int(w) == week and k in missing_saved]
            views[w] = {"sources": [k for k in view["sources"] if k not in gone],
                        "missing_sources": sorted(view["missing_sources"] + gone)}
        self._week_view = {**{k: state[k] for k in ("default_week", "newest", "previous", "transition", "weeks",
                                                     "on_newest", "total")},
                           "week": week, "selected": week != state["default_week"], "views": views,
                           "served_weeks": served, "saved": saved, "saved_held": saved_held,
                           "missing_saved": missing_saved}
        return self._week_view

    # -- VP-1 the included set -------------------------------------------
    def state(self) -> dict:
        """Eligible and included sources, exclusion reasons and the prior
        week's natives."""
        if self._state is not None:
            return self._state
        fresh = freshness(self.inp)
        current = {k: self.natives(k) for k in SOURCES}
        view = self.week_view()
        eligible, excluded, hidden, saved_held = [], {}, set(), {}
        for k in SOURCES:
            hold = section_hold(self.inp, k)
            hold_level = section_hold_level(self.inp, k)
            row = fresh["series"].get(k) or {}
            served = view["served_weeks"].get(k) if view else None
            if view and served is not None and served != view["week"]:
                # JEG-1177, no carry-forward: a source on an earlier week is
                # left out of this view; one on a later week is priced on its
                # saved copy of this week (curve-widget.js computePipeline).
                if served < view["week"]:
                    excluded[k] = f"not yet published for Week {view['week']} (serves Week {served})"
                    current[k] = {}
                    continue
                if k not in view["saved"]:
                    excluded[k] = f"no Week {view['week']} saved ({view['missing_saved'].get(k)})"
                    current[k] = {}
                    continue
                current[k] = dict(view["saved"][k])
                saved_held[k] = view["saved_held"].get(k)
            if view and served is not None:
                # Inside a week view "older" is judged against the view's week
                # (a weekly chart whose own label is behind it), not the
                # calendar's (curve-widget.js compositeKeyOlderWeek).
                row = {**row, "first_load_excluded": False,
                       "older": bool(row.get("weekly") and row.get("week") is not None
                                     and row["week"] < view["week"])}
            if hold and (hold_level != "amber" or k not in self.divergence_exclusions):
                # JEG-569 part 2: a held source with data stays in the pipeline
                # (weights, pie, allocation) but is hidden: left out of the DDF
                # blend, the Indexed basis and the bench-share readout.
                # JEG-726: amber holds (merely lagging) are eligible and NOT
                # hidden -- they stay in DDF/bench-share/indexed like a normal
                # source.  Only red holds get JEG-569 hidden semantics.
                # JEG-2381: nor does an amber bring back a source-week the
                # divergence review excluded (the next branch hides it).
                excluded[k] = f"held: {hold}"
                if self.inp.section(k) is not None and current[k]:
                    eligible.append(k)
                    if hold_level != "amber":
                        hidden.add(k)
            elif k in self.divergence_exclusions:
                # JEG-610 item 2: a source-week with an 'exclude' divergence
                # resolution gets held semantics (JEG-569): eligible (stays in
                # the pipeline for weights and pie) but hidden from the DDF
                # blend, the Indexed basis and the bench-share readout.
                excluded[k] = "divergence: excluded"
                if self.inp.section(k) is not None and current[k]:
                    eligible.append(k)
                    hidden.add(k)
            elif row.get("older") or row.get("first_load_excluded"):
                excluded[k] = f"not yet published for week {view['week'] if view else fresh['current_week']}"
            elif self.inp.section(k) is None:
                excluded[k] = "missing from this build"
            elif not current[k]:
                excluded[k] = "not available at this setting"
            else:
                eligible.append(k)
        prior, current_week = {}, None
        hist = self.hist
        built = (hist.index.get("fixture_built_at") if hist else None)
        same_build = not (built and self.inp.fixture.get("built_at") and built != self.inp.fixture["built_at"])
        if hist is not None and same_build:
            weeks = {k: (hist.served(k) or {}).get("week") for k in eligible}
            weeks = {k: w for k, w in weeks.items() if isinstance(w, int)}
            if view:
                # Every source left in the view is priced on the view's week.
                weeks = {k: view["week"] for k in weeks}
            current_week = max(weeks.values()) if weeks else None
            for k in eligible:
                if weeks.get(k) != current_week or current_week is None:
                    continue
                entry, _why = history_entry(hist, k, current_week - 1)
                nat = snapshot_natives(self.inp, k, entry, self.scoring) if entry else {}
                if nat:
                    prior[k] = nat
        prior_shown = {}
        if prior:
            included = [k for k in eligible if k in prior]
            for k in eligible:
                if k not in prior:
                    excluded[k] = "no prior week"
            # VP-6.1 in the prior week: a held or unpublished source that has
            # the week saved is run and shown (its listed players get rows),
            # never counted, as in the current week.
            for k in SOURCES:
                if k in eligible or not current[k] or self.inp.section(k) is None:
                    continue
                entry, _why = history_entry(hist, k, current_week - 1)
                nat = snapshot_natives(self.inp, k, entry, self.scoring) if entry else {}
                if nat:
                    prior_shown[k] = nat
        else:
            included = list(eligible)
            current_week = None
        self._state = {"eligible": eligible, "included": included, "excluded": excluded,
                       "current": current, "prior": prior, "prior_shown": prior_shown,
                       "current_week": current_week, "hidden": hidden, "saved_held": saved_held}
        return self._state

    def _sources(self, natives: dict, saved_held: dict | None = None) -> dict:
        """saved_held: {source: its holds} for the sources whose natives are a saved week's; the others' holds are read
        off the players rows. Left out: every source is a saved week's with unknown holds (the research scripts)."""
        if saved_held is None:
            saved_held = {k: projection_holds(k, None) for k in SOURCES}
        return {k: SourceInput(k, FAMILY[k], dict(natives[k]), held=None if FAMILY[k] != "projection"
                               else saved_held[k] if k in saved_held else projection_holds(k, self.inp.players))
                for k in SOURCES if k in natives}

    def result(self) -> dict:
        if self._current is None:
            st = self.state()
            self._current = run_pipeline(self.league, self._sources(st["current"], st["saved_held"]), self.pos_of,
                                         st["included"], self.selection, lineup=self.lineup,
                                         hidden=st.get("hidden"),
                                         promotion_model=self.promotion_model,
                                         flex_bench_seats=self.flex_bench_seats, basis=self.basis)
        return self._current

    def window_change(self) -> str | None:
        """JEG-2109: why this week shows no change (a source in I averages through another NFL week than the week
        before did), or None. I itself does not change."""
        from build_week_history import window_change_reason  # noqa: PLC0415
        st = self.state()
        return window_change_reason(self.hist.index, st["current_week"], st["included"]) if st["prior"] else None

    def prior_result(self) -> dict | None:
        """VP-8: the same L, I and pie on the prior week's inputs."""
        st = self.state()
        if not st["prior"] or self.window_change():
            return None
        if self._prior is None:
            now = self._sources(st["current"], st["saved_held"])
            prior_held = {}
            for k in SOURCES:
                if FAMILY[k] == "projection":
                    entry, _why = history_entry(self.hist, k, st["current_week"] - 1)
                    prior_held[k] = saved_projection_holds(k, (entry or {}).get("held"), now.get(k))
            sources = self._sources({**st["prior_shown"], **st["prior"]}, prior_held)
            self._prior = run_pipeline(self.league, sources,
                                       self.pos_of,
                                       st["included"], self.selection, lineup=self.lineup,
                                       hidden=st.get("hidden"),
                                       promotion_model=self.promotion_model,
                                       flex_bench_seats=self.flex_bench_seats, basis=self.basis)
        return self._prior

    # -- VP-11 rows --------------------------------------------------------
    def rows(self, view: str = "indexed") -> dict:
        """{player_key: {series: value or None}} -- the page's rows in a tab,
        with the three DDF versions and their counts."""
        res = self.result()
        out = {}
        for i, r in res["rows"].items():
            values = {}
            for key in VIEW_SERIES[view]:
                base = VORP_KEYS.get(key, key)
                if key in VORP_KEYS:
                    values[key] = r["vorp_vs_waivers"].get(base)
                elif view == "indexed":
                    values[key] = r["indexed"].get(key) if FAMILY[key] == "chart" else r["adjusted"].get(key)
                elif view == "vorp":
                    values[key] = r["vorp_vs_waivers"].get(key)
                else:
                    values[key] = r["adjusted"].get(key)
            for version, name in DDF_VERSIONS.items():
                values[version] = r["ddf"][name]["value"]
                values[DDF_COUNT_FIELD[version]] = r["ddf"][name]["count"]
            # ES-10 expected-starts fields and JEG-571 player tag.
            values["lineup_share"] = r.get("lineup_share")
            values["start_worthy"] = r.get("start_worthy")
            values["ddf_tier"] = r.get("ddf_tier")
            values["player_tag"] = r.get("player_tag")
            out[i] = values
        return out

    def diagnostics(self) -> dict:
        """The comparable part of TradeValueCurveDiagnostics.valuePipeline."""
        res, st = self.result(), self.state()
        srcs = {}
        for k, d in res["sources"].items():
            srcs[k] = {
                "family": d["family"], "totalVorp": d["total_vorp"], "weights": d["weights"],
                "starterMix": d["starter_mix"], "benchMix": d["bench_mix"], "rates": d["rates"],
                "unfundedGroups": d["unfunded_groups"], "vorpFactor": d["vorp_display_factor"],
                "indexedFactor": (res["indexed"].get(k) or {}).get("factor"),
                "positions": {p: {"method": pi["method"], "waiver": pi["waiver_value"],
                                  "starterLine": pi["starter_line"], "starters": pi["starters"],
                                  "rostered": pi["rostered"], "listed": pi["listed"],
                                  "nEstimated": len(pi["imputation_ratios"] or {})}
                              for p, pi in d["positions"].items()},
            }
        return {"version": PIPELINE_VERSION, "pie": res["pie"], "method": res["method"],
                "benchShare": res["bench_share_readout"], "benchShareApplied": res["bench_share_applied"],
                "included": res["included"],
                "excluded": [{"key": k, "reason": v} for k, v in st["excluded"].items()],
                "ddfWeights": res["ddf_weights"], "allocation": res["slot_fill"],
                "ddfBasis": res.get("ddf_basis"),
                **({"ddfSplit": res["ddf_split"], "ddfWeightsProjections": res["ddf_weights_projections"]}
                   if "ddf_split" in res else {}),
                "fillSets": res["fill_sets"], "sources": srcs}


def compute(inp: Inputs, setting_spec: dict, views=VIEWS, hist: History | None = None,
            divergence_exclusions: set | None = None, promotion_model: bool = True,
            flex_bench_seats: bool = True) -> dict:
    """One setting in the shape value_check compares: rows per tab, the
    estimated flags, each DDF version's prior-week pair (the shape of the
    engine's getPriorWeek(version)), the included set and the diagnostics."""
    s = Setting(inp, setting_spec["scoring"], setting_spec["teams"], setting_spec.get("superflex", 0), hist=hist,
                qb=setting_spec.get("qb", 1),
                lineup_settings=setting_spec.get("lineup"),
                bench_share_override=setting_spec.get("bench_share_override"),
                expected_starts=setting_spec.get("expected_starts", True),
                divergence_exclusions=divergence_exclusions,
                promotion_model=promotion_model,
                flex_bench_seats=flex_bench_seats,
                basis=setting_spec.get("basis"),
                # JEG-1188: a loaded league (absent = the modeled bench).
                league_rostered=setting_spec.get("league_rostered"),
                bench_level=setting_spec.get("bench_level", "ddf"),
                league_reserve=setting_spec.get("league_reserve", ()),
                # JEG-1745: the pie's total basis (absent = $200 per team).
                pie_basis=setting_spec.get("pie_basis") or DEFAULT_PIE_BASIS,
                budget_per_team=setting_spec.get("budget_per_team", BUDGET_PER_TEAM))
    res, st = s.result(), s.state()
    prior = s.prior_result()
    out = {"setting": setting_spec, "views": {}, "prior": {}, "composite": {}}
    for view in views:
        out["views"][view] = s.rows(view)
    out["estimated"] = {i: dict(r["estimated"]) for i, r in res["rows"].items() if r["estimated"]}
    for version, name in DDF_VERSIONS.items():
        fam = ddf_family(name, res.get("ddf_basis", "charts"))
        inputs = [k for k in st["included"] if fam is None or FAMILY[k] == fam]
        # JEG-1044: under a reader basis the blended version's inputs are the
        # basis' sources in I (any family); none in I = the default.
        asked = normalize_basis(setting_spec.get("basis"), list(SOURCES)) if name == "blended" else None
        if asked is not None:
            members = [k for k in st["included"] if k in asked["keys"]]
            if members:
                inputs = members
        excluded = {k: v for k, v in st["excluded"].items() if fam is None or FAMILY[k] == fam}
        out["composite"][version] = {"inputs": inputs, "excluded": excluded}
        if hist is None:
            continue
        if prior is not None:
            pv = {i: r["ddf"][name]["value"] for i, r in prior["rows"].items()}
            cv = {i: r["ddf"][name]["value"] for i, r in res["rows"].items()}
            entry = {"available": True, "sources": inputs, "currentWeek": st["current_week"],
                     "priorWeek": st["current_week"] - 1,
                     "values": {i: v for i, v in pv.items() if v is not None},
                     "currentValues": {i: v for i, v in cv.items() if v is not None}}
        else:
            entry = {"available": False, "sources": [], "reason": s.window_change()}
        for view in views:
            out["prior"].setdefault(view, {})[version] = entry
    out["composite_inputs"] = list(st["included"])
    out["composite_excluded"] = dict(st["excluded"])
    out["pipeline"] = s.diagnostics()
    return out


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=REPO / "output" / "value-reference.json")
    ap.add_argument("--fixture", type=Path, default=FIXTURE)
    ap.add_argument("--players", type=Path, default=PLAYERS)
    ap.add_argument("--history", type=Path, default=HISTORY)
    args = ap.parse_args(argv)
    inp = Inputs.load(args.fixture, args.players)
    hist = History(args.history)
    content_week = freshness(inp)["current_week"]
    div_exc = load_divergence_exclusions(week=content_week)
    result = {"version": VERSION, "settings": [compute(inp, s, hist=hist, divergence_exclusions=div_exc) for s in settings()]}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, separators=(",", ":"), default=str), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
