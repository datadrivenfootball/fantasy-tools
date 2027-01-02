#!/usr/bin/env python3
"""Build the DDF two-tier value-above-waivers leg from ESPN projections.

Stage 2 of the repo pipeline: ESPN projections -> DDF two-tier leg ->
versioned legs (the adjustment inputs they once fed were retired, JEG-539).

This began as a pure-Python port of the browser's TwoTier calibration in
app/trade-value-chart/assets/curve-widget.js (itself a port of
lottery/bin/starter_model.py). That browser copy is retired (JEG-508, see
docs/methodology.md VP-10); this module is now the implementation, and
pipelines/twotier_reference.py is its Python reference twin
(tests/test_calibrate_feasible_floor.py checks they agree).

Locked decisions (Jeremy, 2026-09-21/22):
  - ESPN-purity: every number labeled ESPN comes from ESPN projections only.
    Per-game projections are the CSV's ROS components rescored per scoring
    (arithmetic on ESPN components only -- never expert blending), divided
    by the games the player's team plays inside ESPN's ROS window
    (weeks_covered, minus the bye when it falls inside;
    pipelines/lib/games_remaining.py, shared with bake_players.py so the
    browser's espn_ppg and this leg use the same count). Until 2026-10-08
    this was a flat 16 (weeks 3-18), stale from week 5 on.
  - Positional pies: ESPN-measured pools (lottery/bin/espn_pies.json),
    vintage-recorded. Never guessed.
  - bench_share: 0.15 default (the UI parameter; the leg is built at the
    recommended share).
  - Glide width tau = 25% of (starter line - waiver line) per position.
  - normalize-then-round: full precision through calibration; ONE 70/max
    multiplier applied before any rounding; rounding is display-only and
    never enters this artifact. The 85/15 pie identity is verified
    pre-rounding (bench_raw == 0.15*pie, starter_raw == 0.85*pie).
  - Fail closed: an infeasible calibration at the active share, a
    non-positive pie, a position with no surplus, or an unresolvable
    identity publishes NO leg. Missing values stay absent (review rows),
    never zero-filled or guessed.

Identity: numeric player_key via the fixture's player_keys map
(source-id -> canonical key). Verified spelling aliases ('cameron ward' ->
Cam Ward 697, 'mitch trubisky' -> Mitchell Trubisky 4214, ...) come from the
one shared list, data/inputs/player_aliases.json (lib/player_aliases.py).
Generational suffixes, punctuation and first-name nicknames are matched
through the repo's single normalization rule (lib/canonical_players.
norm_player_name) by FixtureIdentity below: 'kenneth walker' (CBS ROS,
Razzball) and 'kenneth walker iii' (fixture slug) are the same player_key.
A normalized form that maps to more than one player_key (after the
position filter) is ambiguous and excluded, never guessed.
Anything else unresolvable is excluded to review_rows, never guessed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CSV = ROOT / "data" / "inputs" / "espn_projections.csv"
DEFAULT_PIES = ROOT / "data" / "inputs" / "espn_pies.json"
DEFAULT_FIXTURE = ROOT / "data" / "fixtures" / "current" / "comparison-sources-data.json"
DEFAULT_OUTPUT_DIR = ROOT / "data" / "ddf-two-tier"

SCHEMA = "trade-value-ddf-leg-v1"

# Roster config from shared config/roster.json — never hardcode.
def _load_roster_config():
    import json
    cfg = Path(__file__).resolve().parent.parent / "config" / "roster.json"
    try:
        return json.load(open(cfg))
    except (OSError, json.JSONDecodeError):
        return {"positions": ["QB", "RB", "WR", "TE"], "bench_share": 0.15}
_ROSTER_CFG = _load_roster_config()
POSITIONS = _ROSTER_CFG["positions"]
DEFAULT_BENCH_SHARE = _ROSTER_CFG["bench_share"]
GLIDE_WIDTH_FRAC = 0.25
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))
from games_remaining import (  # noqa: E402
    load_byes, window_from_rows, games_in_window, BYES_PATH, PPG_DECIMALS,
)
from canonical_players import has_generational_suffix, norm_player_name  # noqa: E402 -- the single normalization rule
import player_aliases  # noqa: E402 -- the single verified alias list
from roster_convention import (  # noqa: E402 -- JEG-561: convention module for bench allocation
    bench_seats as _convention_bench_seats,
    DEFAULT_BENCH,
)

# Reference league shape: unchanged from the live engine. The convention
# module (JEG-556) handles bench allocation; the reference shape stays the
# same so the VORP translation path (JEG-560) is not touched here.
REF_SLOTS = {"QB": 1, "RB": 2, "WR": 2, "TE": 1}
REF_FLEX_COUNT = 1
REF_FLEX_ELIGIBLE = ["RB", "WR", "TE"]

# Legacy bench mix weights: updated for the JEG-563 default roster (2 WR, 7 bench).
# The leg itself delegates to the convention module's D'Hondt allocation.
BENCH_MIX_12 = {"QB": 14, "RB": 28, "WR": 35, "TE": 6}
REF_BENCH_SLOTS = BENCH_MIX_12

# Verified spelling aliases live in ONE list, data/inputs/player_aliases.json,
# read through lib/player_aliases.py by every resolver (savers, legs, bake,
# matcher). Do not add a private map here (GAP-CBSROS-BAKE-IDENTITY).


# A trailing generational suffix on a source spelling names the suffixed
# player, so it may break a tie between same-name keys
# (canonical_players.has_generational_suffix, the one suffix rule).


class FixtureIdentity:
    """Resolve a source's normalized name to the fixture's numeric player_key.

    The fixture's player_keys slugs do not follow one suffix convention
    ('kenneth walker iii' keeps it, 'travis etienne' drops it), and sources
    differ too (CBS ROS and Razzball strip suffixes, ESPN keeps them). An
    exact slug lookup therefore dropped every suffixed player whose source
    and slug disagreed (GAP-CBSROS-LIVE-POOL), while bake_players.py, which
    feeds the browser, resolves through norm_player_name and priced them.

    Order: the shared verified alias list (lib/player_aliases), then the exact slug, then the slug's
    norm_player_name form (suffixes, punctuation and nicknames removed).
    Fail-closed: when the normalized form maps to more than one player_key
    in the row's position (or in any position when the fixture has no
    position for a key), the row is ambiguous and excluded -- unless the
    source spelling itself carries the suffix and hits a slug exactly.
    resolve() returns (player_key | None, how, alias) with how one of
    exact | alias | normalized | ambiguous | unresolved.
    """

    def __init__(self, player_keys: dict[str, Any], key_pos: dict[int, str] | None = None):
        self.player_keys = {slug: key for slug, key in player_keys.items() if isinstance(key, int)}
        self.key_pos = dict(key_pos or {})
        self.by_norm: dict[str, set[int]] = {}
        self.slug_by_key: dict[int, str] = {}
        for slug, key in self.player_keys.items():
            self.by_norm.setdefault(norm_player_name(slug), set()).add(key)
            self.slug_by_key.setdefault(key, slug)

    @classmethod
    def from_fixture(cls, fixture_path: Path) -> "FixtureIdentity":
        fixture = json.loads(Path(fixture_path).read_text(encoding="utf-8"))
        key_pos: dict[int, str] = {}
        players_path = Path(fixture_path).with_name("players.json")
        if players_path.exists():
            for p in json.loads(players_path.read_text(encoding="utf-8")).get("players", []):
                if isinstance(p.get("player_key"), int) and p.get("pos"):
                    key_pos[p["player_key"]] = str(p["pos"]).upper()
        return cls(fixture.get("player_keys") or {}, key_pos)

    def slug_for(self, key: int) -> str:
        """The fixture slug for a resolved key: what sections and leg checks join on."""
        return self.slug_by_key[key]

    def candidates(self, name: str, pos: str | None = None) -> set[int]:
        keys = self.by_norm.get(norm_player_name(name), set())
        if pos:
            keys = {k for k in keys if self.key_pos.get(k) in (None, pos.upper())}
        return keys

    def ambiguous_forms(self) -> dict[str, list[int]]:
        """Normalized forms shared by more than one player_key in one position."""
        out: dict[str, list[int]] = {}
        for form, keys in self.by_norm.items():
            by_pos: dict[str | None, list[int]] = {}
            for k in keys:
                by_pos.setdefault(self.key_pos.get(k), []).append(k)
            clash = [k for p, ks in by_pos.items() for k in ks
                     if len(ks) > 1 or (p is None and len(keys) > 1)]
            if clash:
                out[form] = sorted(clash)
        return out

    def resolve(self, norm: str, pos: str | None = None) -> tuple[int | None, str, str | None]:
        hit = player_aliases.lookup(norm)
        if hit is not None:
            # A verified alias names one public.players row: price that key
            # or nothing (never fall back to a name match on the alias).
            key = hit["player_key"]
            key_pos = self.key_pos.get(key)
            if key in self.slug_by_key and (not pos or key_pos in (None, pos.upper())):
                slug = self.slug_by_key[key]
                return key, ("exact" if slug == norm else "alias"), (None if slug == norm else slug)
            return None, "unresolved", None
        exact = self.player_keys.get(norm)
        cands = self.candidates(norm, pos)
        if len(cands) > 1:
            if exact in cands and has_generational_suffix(norm):
                return exact, "exact", None
            return None, "ambiguous", None
        if exact is not None and (not cands or exact in cands):
            return exact, "exact", None
        if len(cands) == 1:
            return next(iter(cands)), "normalized", None
        return None, "unresolved", None


def write_leg_json(out_path: Path, leg: dict[str, Any]) -> dict[str, Any]:
    """Write a DDF leg, keeping the file untouched when only generated_at differs.

    The chain rebuilds every leg hourly and commits data/ddf-two-tier
    (GAP-RAZZBALL-REFRESH-FOLLOWUPS (1)). An unchanged rebuild must not
    rewrite the file: the commit stays empty and the section's lineage
    (raw_built_at = the leg's generated_at) still names the committed leg.
    Returns the leg as it is on disk.
    """
    out_path = Path(out_path)
    if out_path.is_file():
        try:
            prior = json.loads(out_path.read_text(encoding="utf-8"))
        except ValueError:
            prior = None
        if isinstance(prior, dict) and "generated_at" in prior and \
                {k: v for k, v in prior.items() if k != "generated_at"} == \
                {k: v for k, v in json.loads(json.dumps(leg)).items() if k != "generated_at"}:
            return prior
    out_path.write_text(json.dumps(leg, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return leg


def drop_duplicate_keys(resolved: dict[str, list[dict[str, Any]]],
                        review: list[dict[str, Any]], name_field: str) -> None:
    """Fail closed when two source rows resolve to one player_key.

    Normalization can map two spellings ('x jr', 'x') onto one key; which
    row's projection is right is unknown, so neither is priced.
    """
    counts: dict[int, int] = {}
    for rows in resolved.values():
        for d in rows:
            counts[d["player_key"]] = counts.get(d["player_key"], 0) + 1
    dupes = {k for k, n in counts.items() if n > 1}
    if not dupes:
        return
    for pos, rows in resolved.items():
        keep = []
        for d in rows:
            if d["player_key"] in dupes:
                review.append({"reason": "duplicate_identity", "player": d.get(name_field),
                               "player_key": d["player_key"], "pos": pos})
            else:
                keep.append(d)
        resolved[pos] = keep


def identity_review_row(how: str, player: Any, norm: str, pos: str) -> dict[str, Any]:
    reason = "ambiguous_identity" if how == "ambiguous" else "unresolved_identity"
    return {"reason": reason, "player": player, "player_norm": norm, "pos": pos}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------------------
# Two-tier math: exact port of the widget's TwoTier helpers.
# ---------------------------------------------------------------------------

def softplus(z: float) -> float:
    return math.log1p(math.exp(-abs(z))) + (z if z > 0 else 0.0)


def slice_exposures(x: float, rw: float, rs: float, tau: float) -> tuple[float, float]:
    if not (x > rw):
        return (0.0, 0.0)
    glide = tau * (softplus((x - rs) / tau) - softplus((rw - rs) / tau))
    return ((x - rw) - glide, glide)


def check_share(share: Any, pos: str = "?") -> float:
    s = float(share)
    if not math.isfinite(s) or not (s > 0 and s < 1):
        raise ValueError(f"cannot calibrate {pos}: bench share {share!r} is not between 0 and 1 (exclusive)")
    return s


def solve_tier_prices(a_bench: float, b_bench: float, a_start: float, b_start: float,
                      pie: float, pos: str = "?", bench_share: float = DEFAULT_BENCH_SHARE) -> tuple[float, float]:
    share = check_share(bench_share, pos)
    starter_share = 1.0 - share
    if not (pie > 0):
        raise ValueError(f"cannot calibrate {pos}: non-positive pie {pie!r}")
    det = a_bench * b_start - a_start * b_bench
    if det == 0:
        raise ValueError(f"cannot calibrate {pos}: degenerate slice exposures")
    pb = (share * pie * b_start - b_bench * starter_share * pie) / det
    ps = (a_bench * starter_share * pie - share * pie * a_start) / det
    if not (pb > 0):
        raise ValueError(f"cannot calibrate {pos} at bench share {share}: bench rate {pb} not positive")
    if not (ps > pb):
        raise ValueError(
            f"cannot calibrate {pos} at bench share {share}: starter rate {ps} does not exceed "
            f"bench rate {pb} -- the economics break (bench slices would pay more than starter slices)")
    tol = 1e-9 * pie
    if abs(pb * a_bench + ps * b_bench - share * pie) > tol or \
       abs(pb * a_start + ps * b_start - starter_share * pie) > tol:
        raise ValueError(f"cannot calibrate {pos} at bench share {share}: solved rates miss the split")
    return pb, ps


def bench_mix_for_teams(teams: int) -> dict[str, int]:
    """Convention rule 1: D'Hondt bench allocation using market bench ratios.

    Replaces the legacy floor(BENCH_MIX_12 * teams/12 + 0.5) formula
    (JEG-561, part of JEG-556). Uses the convention module's bench_seats
    with the leg's own REF_SLOTS and DEFAULT_BENCH per team.
    """
    seats = _convention_bench_seats(REF_SLOTS, teams, DEFAULT_BENCH)
    return {p: seats[p] for p in POSITIONS}


def build_position_tiers(lists: dict[str, list[dict[str, Any]]], teams: int,
                         slots: dict[str, int], flex_count: int,
                         flex_eligible: list[str], bench_mix: dict[str, int],
                         positions: list[str] | None = None) -> dict[str, Any]:
    # positions defaults to the module POSITIONS (skill slots). Callers for
    # other position sets (e.g. the K/DST leg, JEG-211) pass their own list;
    # the tier economics are identical, only the iterated positions change.
    # Existing callers see byte-identical behavior (default None -> POSITIONS).
    _positions = POSITIONS if positions is None else positions
    by_pos: dict[str, list[dict[str, Any]]] = {}
    for pos in _positions:
        rows = [{"id": d["id"], "x": d["x"]} for d in lists.get(pos, [])
                if isinstance(d.get("x"), float) and math.isfinite(d["x"])]
        rows.sort(key=lambda d: (-d["x"], d["id"]))
        by_pos[pos] = rows
    dedicated: set[str] = set()
    starters: set[str] = set()
    for pos in _positions:
        for d in by_pos[pos][: teams * slots.get(pos, 0)]:
            dedicated.add(d["id"])
            starters.add(d["id"])
    flex_pool: list[dict[str, Any]] = []
    for pos in _positions:
        if pos not in flex_eligible:
            continue
        for d in by_pos[pos]:
            if d["id"] not in dedicated:
                flex_pool.append(d)
    flex_pool.sort(key=lambda d: (-d["x"], d["id"]))
    for d in flex_pool[: teams * flex_count]:
        starters.add(d["id"])
    rostered = set(starters)
    bench: set[str] = set()
    for pos in _positions:
        for d in [d for d in by_pos[pos] if d["id"] not in rostered][: bench_mix.get(pos, 0)]:
            rostered.add(d["id"])
            bench.add(d["id"])
    tiers: dict[str, Any] = {}
    for pos in _positions:
        lst = by_pos[pos]
        if not lst:
            tiers[pos] = None
            continue
        nxt = next((d for d in lst if d["id"] not in rostered), None)
        rw = nxt["x"] if nxt else 0.0
        s_projs = [d["x"] for d in lst if d["id"] in starters]
        b_projs = [d["x"] for d in lst if d["id"] not in starters]
        if not s_projs:
            rs = lst[0]["x"] + 1
        elif not b_projs:
            rs = lst[-1]["x"] - 1
        else:
            rs = (min(s_projs) + max(b_projs)) / 2
        if not (rs > rw):
            raise ValueError(f"buildPositionTiers: starter line {rs} must exceed waiver line {rw} at {pos}")
        tau = GLIDE_WIDTH_FRAC * (rs - rw)
        a_bench = b_bench = a_start = b_start = surplus = 0.0
        for d in lst:
            if not (d["x"] > rw):
                continue
            surplus += d["x"] - rw
            a, b = slice_exposures(d["x"], rw, rs, tau)
            if d["id"] in starters:
                a_start += a
                b_start += b
            else:
                a_bench += a
                b_bench += b
        tiers[pos] = {"rw": rw, "rs": rs, "tau": tau, "a_bench": a_bench,
                      "b_bench": b_bench, "a_start": a_start, "b_start": b_start,
                      "surplus": surplus}
    return {"tiers": tiers, "starters": starters, "bench": bench, "rostered": rostered}


def calibrate_position(tier: dict[str, Any] | None, pie: float,
                       bench_share: float = DEFAULT_BENCH_SHARE) -> dict[str, Any]:
    if tier is None:
        raise ValueError("cannot calibrate: missing tier (no players at this position)")
    if not (tier["surplus"] > 0):
        raise ValueError("cannot calibrate: position has no above-waiver surplus")
    if not (pie > 0):
        raise ValueError(f"cannot calibrate: non-positive pie {pie!r}")
    pb, ps = solve_tier_prices(tier["a_bench"], tier["b_bench"], tier["a_start"],
                               tier["b_start"], pie, "?", bench_share)
    return {**tier, "pb": pb, "ps": ps, "pie_used": pie, "bench_share_used": bench_share,
            "bench_raw": pb * tier["a_bench"] + ps * tier["b_bench"],
            "starter_raw": pb * tier["a_start"] + ps * tier["b_start"]}


# GAP-STEPUP-EDGE-PB0: when the requested bench share sits BELOW a position's
# feasible window, the share used is this far inside the window's lower edge,
# not the edge itself. At the edge the bench rate is exactly 0, so the whole
# position pie goes to starter slices and concentrates on the top outliers
# (8-team CBS ROS QB, 8fbddc7 pool: Josh Allen 30.6% of the QB pie at the
# edge, 28.1% at 0.18). One percentage point = the step the upward scan
# already uses; if the window is narrower, the step halves until it fits
# (8 tries), then falls back to the edge. Mirrored by
# twotier_reference.calibrate_position_feasible (the browser copy in
# curve-widget.js is retired, JEG-508).
STEP_INSIDE_WINDOW = 0.01

# JEG-1780 (Jeremy 2026-12-02, "Search down to ~0"): the downward search for
# the highest feasible share reaches FEASIBLE_SEARCH_FLOOR, not just 0.01. A
# position's window tops out at its bench players' share of the above-waiver
# surplus; the 2026-12-01 ESPN pull put standard 10-team TE at 0.0090 (five
# bench TEs within 0.1 ppg of the waiver line), below 0.01, so the leg
# raised. The first pass still bisects [0.01, requested] so every window
# that pass finds lands on the same share as before; only when it finds
# nothing does a second pass search [FEASIBLE_SEARCH_FLOOR, 0.01]. Mirrors
# twotier_reference.calibrate_position_feasible.
#
# JEG-1790: both passes are steered by feasible_window, the window computed
# in closed form (as spec_reference/twotier.py feasible_window does). The old
# bisection read every failure as "too high" and searched down, so a window
# that starts above a pass's first low midpoint (e.g. (0.006, 0.009) in the
# second pass) was missed and the leg raised. A midpoint at or below the
# window's lower edge now searches up. Every search the old bisection won
# never met such a midpoint, so it takes the same steps to the same share.
FEASIBLE_SEARCH_START = 0.01
FEASIBLE_SEARCH_FLOOR = 1e-4


def feasible_window(tier: dict[str, Any] | None) -> tuple[float, float] | None:
    """The open interval of bench shares where solve_tier_prices succeeds
    (bench rate > 0 and starter rate > bench rate), in closed form.

    Both rates are linear in the share s:
      pb(s) = pie * (s * b_start - (1 - s) * b_bench) / det
      ps(s) - pb(s) = pie * ((1 - s) * (a_bench + b_bench) - s * (a_start + b_start)) / det
    with det = a_bench * b_start - a_start * b_bench. So pb = 0 at
    b_bench / (b_bench + b_start) and ps = pb at the bench group's share of
    all exposure, (a_bench + b_bench) / total. Returns None when the tier is
    missing or degenerate or the window is empty.
    """
    try:
        ab, bb = float(tier["a_bench"]), float(tier["b_bench"])
        as_, bs = float(tier["a_start"]), float(tier["b_start"])
    except (TypeError, KeyError, ValueError):
        return None
    det = ab * bs - as_ * bb
    total = ab + bb + as_ + bs
    if det == 0 or not (bb + bs > 0) or not (total > 0):
        return None
    pb_zero = bb / (bb + bs)
    rates_equal = (ab + bb) / total
    lo, hi = (pb_zero, rates_equal) if det > 0 else (rates_equal, pb_zero)
    if not (lo < hi) or not all(map(math.isfinite, (lo, hi))):
        return None
    return lo, hi


def calibrate_feasible(tier: dict[str, Any] | None, pie: float,
                       bench_share: float) -> tuple[float, dict[str, Any], str | None]:
    """Calibrate at the requested share, or at the nearest feasible share.

    Returns (share_used, calibration, note); note is None when the requested
    share calibrated directly. The one rule every two-tier leg builder uses
    (ESPN, CBS ROS, Razzball), mirrored by twotier_reference:
      - bench rate not positive (request BELOW the window, JEG-74): scan up
        0.01 at a time to the first feasible share, bisect 15 times toward
        the window's lower edge, then step STEP_INSIDE_WINDOW inside it.
      - economics break (request ABOVE the window): 20 bisections on
        [0.01, requested] for the highest feasible share; if none, 20 more
        on [FEASIBLE_SEARCH_FLOOR, 0.01] (JEG-1780: windows topping out
        below 1%). feasible_window steers both: a midpoint at or below the
        window's lower edge searches up (JEG-1790).
    Anything else (degenerate exposures, non-positive pie) raises. When
    nothing is feasible down to FEASIBLE_SEARCH_FLOOR, the error names it.
    """
    try:
        return bench_share, calibrate_position(tier, pie, bench_share), None
    except ValueError as e:
        msg = str(e)
    if "not positive" in msg:
        lo = bench_share  # last infeasible
        hi = None         # first feasible
        s = bench_share
        while s < 0.99:
            s = min(0.99, s + 0.01)
            try:
                calibrate_position(tier, pie, s)
                hi = s
                break
            except ValueError:
                lo = s
        if hi is None:
            raise ValueError(msg)
        for _ in range(15):  # refine to ~0.0003 precision
            mid = (lo + hi) / 2
            try:
                calibrate_position(tier, pie, mid)
                hi = mid
            except ValueError:
                lo = mid
        # hi is now the window's lower edge (bench rate ~0): step inside.
        step = STEP_INSIDE_WINDOW
        chosen = None
        for _ in range(8):
            try:
                chosen = (hi + step, calibrate_position(tier, pie, hi + step))
                break
            except ValueError:
                step /= 2
        if chosen is None:
            chosen = (hi, calibrate_position(tier, pie, hi))
        share, cal = chosen
        return share, cal, (f"bench share {bench_share} below the feasible window; "
                            f"using {share:.3f} ({share - hi:.4f} inside its lower edge {hi:.4f})")
    if "economics break" in msg or "does not exceed" in msg:
        window = feasible_window(tier)
        window_lo = window[0] if window else None
        best = None
        for lo, hi in ((FEASIBLE_SEARCH_START, bench_share),
                       (FEASIBLE_SEARCH_FLOOR, FEASIBLE_SEARCH_START)):
            for _ in range(20):  # 20 iterations = high precision
                mid = (lo + hi) / 2
                try:
                    best = (mid, calibrate_position(tier, pie, mid))
                    lo = mid  # try higher
                except ValueError:
                    if window_lo is not None and mid <= window_lo:
                        lo = mid  # below the window: search up (JEG-1790)
                    else:
                        hi = mid  # above the window: try lower
            if best is not None:
                break
        if best is None:
            where = (f"computed window ({window[0]:.6g}, {window[1]:.6g})"
                     if window else "computed window empty")
            raise ValueError(
                f"{msg}; no feasible bench share found searching down from "
                f"{bench_share} to the search floor FEASIBLE_SEARCH_FLOOR="
                f"{FEASIBLE_SEARCH_FLOOR:g} ({where})")
        share, cal = best
        return share, cal, f"bench share {bench_share} infeasible, using {share:.3f}"
    raise ValueError(msg)


def price_for_projection(x: float, cal: dict[str, Any]) -> float:
    if not (x > cal["rw"]):
        return 0.0
    a, b = slice_exposures(x, cal["rw"], cal["rs"], cal["tau"])
    return cal["pb"] * a + cal["ps"] * b


# ---------------------------------------------------------------------------
# ESPN input: ROS components -> per-game, rescored per scoring.
# ---------------------------------------------------------------------------

def parse_float(raw: Any) -> float | None:
    try:
        value = float(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def load_espn_lists(csv_path: Path, scoring: str) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any], list[dict[str, Any]]]:
    """Return (lists, input_meta, review_rows).

    lists: {pos: [{id: player_norm, name, team, x: per-game}]}.
    Per-game = ROS components rescored per scoring / the team's games in
    ESPN's ROS window (pipelines/lib/games_remaining.py). A row with no team
    (free agent) divides by the window length: ESPN projects every week.
    Rescoring is arithmetic on ESPN components only (reception points are
    the only scoring difference): ppr = half_ppr + 0.5*receptions,
    standard = half_ppr - 0.5*receptions. ESPN-pure by construction.
    """
    if scoring not in ("standard", "half_ppr", "ppr"):
        raise SystemExit(f"Unknown scoring '{scoring}'")
    with csv_path.open(newline="", encoding="utf-8") as handle:
        raw_rows = list(csv.DictReader(handle))
    dates = {r.get("espn_snapshot_date") for r in raw_rows if r.get("espn_snapshot_date")}
    if len(dates) != 1:
        raise SystemExit(
            f"Fail closed: ESPN content vintage undeterminable "
            f"(espn_snapshot_date values: {sorted(dates)[:5]}).")
    vintage = next(iter(dates))
    window = window_from_rows(raw_rows)
    byes, _ = load_byes()
    window_len = window[1] - window[0] + 1
    lists: dict[str, list[dict[str, Any]]] = {pos: [] for pos in POSITIONS}
    review_rows: list[dict[str, Any]] = []
    for row in raw_rows:
        name = str(row.get("player") or "").strip()
        norm = str(row.get("player_norm") or "").strip()
        pos = str(row.get("pos") or "").strip()
        projected = str(row.get("has_espn_projection") or "").strip().lower() in ("true", "1", "yes")
        if not name or not projected:
            review_rows.append({"reason": "no_espn_projection", "player": name or None})
            continue
        # NOTE: the row's "eligible" flag intentionally does NOT gate pricing.
        # Ineligible (out/IR) players with a real ESPN row carry an explicit
        # zero, not missing data -- same rule as save_espn_cbs_references.py.
        # Their zeroed components flow through and price at 0.0; sending them
        # to review would silently drop a legitimate zero (e.g. De'Von Achane).
        if pos not in POSITIONS:
            review_rows.append({"reason": "non_skill_position", "player": name, "pos": pos})
            continue
        ros_half = parse_float(row.get("ros_half_ppr"))
        receptions = parse_float(row.get("r_receptions"))
        if ros_half is None or receptions is None:
            review_rows.append({"reason": "missing_components", "player": name})
            continue
        if scoring == "ppr":
            ros = ros_half + 0.5 * receptions
        elif scoring == "standard":
            ros = ros_half - 0.5 * receptions
        else:
            ros = ros_half
        team = str(row.get("team") or "").strip() or None
        # JEG-702 (Jeremy 2026-10-16, "Undo ESPN only"): per team game, the
        # team's games inside ESPN's ROS window (bye excluded), matching
        # bake_players.py. espn_projected_games no longer divides the rate.
        games = games_in_window(team, window, byes) if team else window_len
        if not games:
            review_rows.append({"reason": "unknown_team", "player": name, "team": team})
            continue
        lists[pos].append({
            "id": norm,
            "name": name,
            "team": team,
            "games": games,
            # JEG-1792: rank on the rate players.json publishes (bake_players
            # rounds espn_ppg to PPG_DECIMALS). Equal ROS totals can sum one
            # float ULP apart (13.59 + 0.5*1.4 vs 11.64 + 0.5*5.3, both 14.29);
            # unrounded, the leg broke that tie by noise while the browser saw
            # an exact tie and broke it by id, and the starter/bench split
            # disagreed (tests/test_ppg_tie_parity.py).
            "x": round(ros / games, PPG_DECIMALS),
        })
    meta = {"espn_snapshot_date": vintage, "csv_rows": len(raw_rows),
            "ros_weeks": f"{window[0]}-{window[1]}"}
    return lists, meta, review_rows


def load_pies(pies_path: Path, scoring: str, teams: int) -> tuple[dict[str, float], dict[str, Any]]:
    data = json.loads(pies_path.read_text(encoding="utf-8"))
    try:
        pies_raw = data["pies"][scoring][str(teams)]
    except KeyError:
        raise SystemExit(
            f"Fail closed: no ESPN-measured pies for scoring={scoring} teams={teams} "
            f"in {pies_path}. A guessed pie would silently re-weight every position.")
    pies = {pos: float(pies_raw[pos]) for pos in POSITIONS if pos in pies_raw}
    missing = [pos for pos in POSITIONS if pos not in pies]
    if missing:
        raise SystemExit(f"Fail closed: pies missing positions {missing} in {pies_path}")
    if any(not (v > 0) for v in pies.values()):
        raise SystemExit(f"Fail closed: non-positive pie in {pies_path}: {pies}")
    meta = {
        "pies_file": str(pies_path),
        "pies_sha256": sha256_file(pies_path),
        "pies_vintage": (data.get("meta") or {}).get("vintage", {}).get("skill", {}).get("espn_snapshot_date"),
        "pies_method": (data.get("meta") or {}).get("method"),
    }
    return pies, meta


def resolve_identities(lists: dict[str, list[dict[str, Any]]],
                       fixture_path: Path) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Attach canonical player_key to every leg row.

    Join: csv player_norm -> fixture player_keys (with the verified alias
    map). Unresolvable norms are excluded to review_rows, never guessed.
    """
    ident = FixtureIdentity.from_fixture(fixture_path)
    resolved: dict[str, list[dict[str, Any]]] = {pos: [] for pos in POSITIONS}
    review: list[dict[str, Any]] = []
    aliases_used: list[dict[str, Any]] = []
    for pos in POSITIONS:
        for d in lists[pos]:
            norm = d["id"]
            key, how, alias = ident.resolve(norm, pos)
            if key is None:
                review.append(identity_review_row(how, d["name"], norm, pos))
                continue
            if alias:
                aliases_used.append({"csv_norm": norm, "canonical_id": alias, "player_key": key})
            resolved[pos].append({**d, "player_key": key})
    drop_duplicate_keys(resolved, review, "name")
    return resolved, review, aliases_used


def calibrate_tiers(pool: dict[str, Any], bench_share: float) -> tuple[dict[str, Any], list[str]]:
    """Calibrate every position of a tier pool at the requested bench share,
    with the pipeline's feasible-share fallback (factored out of build_leg
    2026-10-08; its week-history caller, espn_legs_for_week, was retired
    by JEG-539)."""
    calibration: dict[str, Any] = {}
    calibration_notes = []  # Jeremy 2026-09-29: track per-position share adjustments
    for pos in POSITIONS:
        tier = pool["tiers"][pos]
        # Jeremy 2026-09-29: Use the surplus measured from current data, not a
        # stale pie file. The surplus IS the ESPN-measured pie for this dataset.
        # A static pie file goes stale when the player pool changes (e.g., 492
        # players -> 351 after IR moves), breaking calibration with "economics
        # break" errors. Measuring from current data keeps pies in sync.
        # The old pies[pos] file is kept for vintage reference only.
        pie = tier["surplus"] if tier else 0
        # Jeremy 2026-09-29: Use the feasible bench share per position. The
        # requested share (default 0.15) may be infeasible for thin positions
        # (e.g., TE after IR removals). Like the UI's bounded slider, we use
        # the highest feasible share <= requested. This is not a manual patch —
        # it's the same feasibility logic the UI applies.
        feasible_share, calibration[pos], note = calibrate_feasible(tier, pie, bench_share)
        if note:
            calibration_notes.append(f"{pos}: {note}")

    return calibration, calibration_notes


def build_leg(csv_path: Path, pies_path: Path, fixture_path: Path,
              scoring: str, teams: int, bench_share: float) -> dict[str, Any]:
    lists, csv_meta, csv_review = load_espn_lists(csv_path, scoring)
    pies, pies_meta = load_pies(pies_path, scoring, teams)
    resolved, id_review, aliases_used = resolve_identities(lists, fixture_path)
    review_rows = csv_review + id_review

    # JEG-67 (reverts JEG-52/JEG-60 pool cap): the cap was a value no-op.
    # Discrimination test (2026-10-02) proved it on real snapshots: capping
    # the pool at 3x starters changed ZERO of 252 shared Razzball values and
    # left calibration (rw/rs/pie/pb/ps) byte-identical in all 4 positions,
    # while dropping 217 players from leg outputs (469 -> 252). Mechanism:
    # the surplus sums only players above the waiver line, and the waiver
    # line is set by the fixed roster shape (starters + bench_mix), never by
    # pool depth -- deep tails below the line were never inflating anything.
    # The cap only destroyed coverage, so it is removed; every resolved
    # player is priced (tails below the waiver line price to exactly 0.0).

    # Tier pool keyed by canonical player_key (stable total order by key).
    pool_lists = {pos: [{"id": d["player_key"], "x": d["x"]} for d in resolved[pos]] for pos in POSITIONS}

    pool = build_position_tiers(pool_lists, teams, dict(REF_SLOTS), REF_FLEX_COUNT,
                                list(REF_FLEX_ELIGIBLE), bench_mix_for_teams(teams))
    calibration, calibration_notes = calibrate_tiers(pool, bench_share)

    # Full-precision raw values; the single 70/max multiplier applies BEFORE
    # any rounding (rounding is display-only and never enters this artifact).
    raw: dict[int, float] = {}
    for pos in POSITIONS:
        cal = calibration[pos]
        for d in resolved[pos]:
            raw[d["player_key"]] = price_for_projection(d["x"], cal)
    mx = max(raw.values()) if raw else 0.0
    if not (mx > 0):
        raise SystemExit("Fail closed: leg has no positive raw value; nothing to normalize.")
    scale = 70.0 / mx

    # 85/15 pie identity, verified pre-rounding (the locked guarantee).
    for pos in POSITIONS:
        cal = calibration[pos]
        # Use the actual pie and share from calibration, not the stale file
        pie = cal.get("pie_used", pies[pos])
        share_used = cal.get("bench_share_used", bench_share)
        if abs(cal["bench_raw"] - share_used * pie) > 1e-9 * pie or \
           abs(cal["starter_raw"] - (1 - share_used) * pie) > 1e-9 * pie:
            raise SystemExit(f"Fail closed: {pos} pie identity broken pre-rounding.")

    values = []
    for pos in POSITIONS:
        for d in resolved[pos]:
            key = d["player_key"]
            tier = "starter" if key in pool["starters"] else ("bench" if key in pool["bench"] else "waiver")
            values.append({
                "player_key": key,
                "player_norm": d["id"],
                "player": d["name"],
                "pos": pos,
                "team": d["team"],
                "ppg": d["x"],
                "tier": tier,
                "raw_value": raw[key],
                "value": raw[key] * scale,
            })
    values.sort(key=lambda v: (-v["value"], v["player_key"]))

    bake_id = (f"ddf-{csv_meta['espn_snapshot_date'].replace('-', '')}-espn-"
               f"{scoring}-{teams}t-{str(bench_share).replace('.', 'p')}")
    return {
        "schema": SCHEMA,
        "bake_id": bake_id,
        "generated_at": utc_now(),
        "inputs": {
            "espn_csv": str(csv_path),
            "espn_csv_sha256": sha256_file(csv_path),
            "espn_snapshot_date": csv_meta["espn_snapshot_date"],
            "espn_csv_rows": csv_meta["csv_rows"],
            "ros_weeks": csv_meta.get("ros_weeks"),
            "games_divisor": "per team: games inside ros_weeks (bye excluded)",
            "byes_sha256": sha256_file(BYES_PATH),
            "rescoring_note": ("per-game = ROS components rescored per scoring / the "
                               "team's games inside ESPN's ROS window (bye excluded). "
                               "Reception points are the only scoring "
                               "difference: ppr = half_ppr + 0.5*receptions, "
                               "standard = half_ppr - 0.5*receptions. Arithmetic on "
                               "ESPN components only; no expert blending."),
            **pies_meta,
            "scoring": scoring,
            "teams": teams,
            "bench_share": bench_share,
        },
        "reference_shape": {
            "slots": REF_SLOTS, "flex_count": REF_FLEX_COUNT,
            "flex_eligible": REF_FLEX_ELIGIBLE,
            "bench_mix": bench_mix_for_teams(teams),
        },
        "calibration": {
            pos: {
                "rw": c["rw"], "rs": c["rs"], "tau": c["tau"], "pie": c.get("pie_used", pies[pos]),
                "pb": c["pb"], "ps": c["ps"],
                "bench_share_used": c.get("bench_share_used", bench_share),
                "n_starters": sum(1 for d in resolved[pos] if d["player_key"] in pool["starters"]),
                "n_bench": sum(1 for d in resolved[pos] if d["player_key"] in pool["bench"]),
                "n_pool": len(resolved[pos]),
                "bench_raw": c["bench_raw"], "starter_raw": c["starter_raw"],
            } for pos, c in calibration.items()
        },
        "scale_70_over_max": scale,
        "max_raw_value": mx,
        "identity": {
            "aliases_used": aliases_used,
            "alias_note": ("Four CSV spellings verified as the same humans as "
                           "canonical chart names (2026-09-19 investigation, "
                           "re-confirmed vs Supabase players.full_name)."),
        },
        "values": values,
        "review_rows": review_rows,
        "summary": {
            "n_values": len(values),
            "n_review": len(review_rows),
            "n_starters": sum(1 for v in values if v["tier"] == "starter"),
            "n_bench": sum(1 for v in values if v["tier"] == "bench"),
            "n_waiver": sum(1 for v in values if v["tier"] == "waiver"),
            "calibration_notes": calibration_notes,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--pies", type=Path, default=DEFAULT_PIES)
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--scoring", default="ppr", help="standard | half_ppr | ppr")
    parser.add_argument("--teams", type=int, default=12)
    parser.add_argument("--bench-share", type=float, default=DEFAULT_BENCH_SHARE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    for path in (args.csv, args.pies, args.fixture):
        if not path.is_file():
            raise SystemExit(f"Input not found: {path}")

    leg = build_leg(args.csv, args.pies, args.fixture, args.scoring, args.teams, args.bench_share)
    out_dir = args.output_dir / leg["bake_id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "ddf_leg.json"
    leg = write_leg_json(out_path, leg)
    summary = leg["summary"]
    print(f"Built DDF leg {leg['bake_id']}: {summary['n_values']} values "
          f"({summary['n_starters']} starters / {summary['n_bench']} bench / "
          f"{summary['n_waiver']} waiver), {summary['n_review']} review -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
