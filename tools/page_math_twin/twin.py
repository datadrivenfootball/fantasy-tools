"""JEG-2002: an independent Python twin of the page-level roster math.

Written from the written rules, not from app/v2/finder.js:
  - docs/research/math-audit-inventory.md section B, rows 24, 25, 26 and 28;
  - docs/methodology.md ES-14 item 5 (the bench weight is the ES-14 readout per position, else its overall share);
  - the rule comments that carry Jeremy's decisions (JEG-890/JEG-1246 best lineup; JEG-1558 / JEG-1639 percent
    and bands; JEG-1081 "a player any compared chart does not price has no average").

Rules as implemented here:
  R1 Best lineup. Slots: QB, RB, WR, TE (dedicated), FLEX (RB/WR/TE), SUPERFLEX (QB/RB/WR/TE; the QB-eligible flex
     of JEG-1571 is this slot). A player without a finite value in the view is never a starter and is not counted.
     The lineup fills as many slots as the roster can, then maximizes the starters' total value. A slot nobody can
     fill stays empty. Other positions (K, DEF) never start.
  R2 Lineup value: starters' total, bench total (every other valued player), total = starters + bench.
  R3 Market value (chart_avg): the mean of the compared charts; null when any compared chart is missing.
  R4 Roster worth = starters in full + sum over bench of bench_weight(pos) x value; bench_weight(pos) = the readout
     for that position, else its overall share, else 0.
  R5 Roster-improvement % = 100 x (worth after - worth before) / worth before; a change under the even floor
     (0.05) counts as 0; null when worth before is under 20 points.
  R6 Shown percent: truncated toward zero to one decimal, never -0. Bands on the shown percent:
     better >= 1, unchanged in (-1, 1), slightly_worse in (-3, -1], clearly_worse <= -3, unsized when null.

The lineup is solved exactly, independent of any fill order: for each position, every starter count the slot
shape admits is tried, and a position's n starters are its n best players (players at one position are
interchangeable in every slot that admits the position). Ties between lineups of equal value are kept: the twin
reports the range of worth over every optimal lineup, so a tie is never reported as a mismatch.
"""
from __future__ import annotations

import math
from fractions import Fraction
from itertools import product

CORE = ("QB", "RB", "WR", "TE")
FLEX_ELIGIBLE = ("RB", "WR", "TE")
EVEN_FLOOR = 0.05
MIN_BASE = 20.0
DEFAULT_ANALYST_KEYS = ("cbs", "usatoday", "fantasypros")
MARKET_KEY = "chart_avg"
OUR_KEY = "ddf_value"


def is_value(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def value_of(row: dict, key: str):
    v = (row.get("values") or {}).get(key)
    return v if is_value(v) else None


def with_market(rows: list[dict], chart_keys) -> list[dict]:
    """R3: add chart_avg = mean of chart_keys, None when any is missing (or no chart is compared)."""
    out = []
    for r in rows:
        vals = [value_of(r, k) for k in chart_keys]
        avg = sum(vals) / len(vals) if vals and all(v is not None for v in vals) else None
        out.append({**r, "values": {**(r.get("values") or {}), MARKET_KEY: avg}})
    return out


def feasible(counts: dict, shape: dict) -> bool:
    """Can counts[p] starters at each core position sit in the shape's slots? (Hall's condition on nested slots.)"""
    flex, sf = int(shape.get("FLEX") or 0), int(shape.get("SUPERFLEX") or 0)
    qb_extra = max(0, counts["QB"] - int(shape.get("QB") or 0))
    flex_extra = sum(max(0, counts[p] - int(shape.get(p) or 0)) for p in FLEX_ELIGIBLE)
    return qb_extra <= sf and qb_extra + flex_extra <= flex + sf


def _by_pos(rows, key):
    pools = {p: [] for p in CORE}
    for r in rows:
        v = value_of(r, key)
        if v is not None and r.get("pos") in pools:
            pools[r["pos"]].append(v)
    for p in CORE:
        pools[p].sort(reverse=True)
    return pools


def optimal_count_vectors(rows: list[dict], shape: dict, key: str):
    """Every starter-count vector that fills the most slots and has the highest starter value (exact)."""
    pools = _by_pos(rows, key)
    flex, sf = int(shape.get("FLEX") or 0), int(shape.get("SUPERFLEX") or 0)
    ranges = []
    for p in CORE:
        cap = int(shape.get(p) or 0) + sf + (flex if p in FLEX_ELIGIBLE else 0)
        ranges.append(range(0, min(cap, len(pools[p])) + 1))
    best, best_key = [], None
    for combo in product(*ranges):
        counts = dict(zip(CORE, combo))
        if not feasible(counts, shape):
            continue
        filled = sum(combo)
        value = sum(Fraction(v) for p in CORE for v in pools[p][:counts[p]])   # exact sums for the comparison
        k = (filled, value)
        if best_key is None or k > best_key:
            best, best_key = [counts], k
        elif k == best_key:
            best.append(counts)
    return best, pools


def bench_weight(weights: dict | None, pos: str) -> float:
    w = weights or {}
    if is_value(w.get(pos)):
        return w[pos]
    if is_value(w.get("overall")):
        return w["overall"]
    return 0.0


def lineup_value(rows: list[dict], shape: dict, key: str) -> dict:
    """R1/R2. starter_value is exact; total = every valued player's value."""
    vectors, pools = optimal_count_vectors(rows, shape, key)
    counts = vectors[0]
    starter = sum(sum(pools[p][:counts[p]]) for p in CORE)
    total = sum(v for r in rows if (v := value_of(r, key)) is not None)
    slots = sum(int(shape.get(s) or 0) for s in ("QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX"))
    return {"starterValue": starter, "benchValue": total - starter, "total": total, "counts": counts,
            "emptySlots": slots - sum(counts.values()), "ties": len(vectors)}


def roster_worth_range(rows: list[dict], shape: dict, key: str, weights: dict | None, chart_keys=None):
    """R4 over every optimal lineup: (min, max) worth. Equal unless a tie crosses positions with different weights."""
    k = key or OUR_KEY
    if k == MARKET_KEY:
        rows = with_market(rows, DEFAULT_ANALYST_KEYS if chart_keys is None else chart_keys)
    vectors, pools = optimal_count_vectors(rows, shape, k)
    other = [(r.get("pos"), v) for r in rows if (v := value_of(r, k)) is not None and r.get("pos") not in CORE]
    worths = []
    for counts in vectors:
        w = 0.0
        for p in CORE:
            w += sum(pools[p][:counts[p]])
            w += sum(bench_weight(weights, p) * v for v in pools[p][counts[p]:])
        w += sum(bench_weight(weights, pos) * v for pos, v in other)
        worths.append(w)
    return min(worths), max(worths)


def roster_worth(rows, shape, key, weights, chart_keys=None) -> float:
    return roster_worth_range(rows, shape, key, weights, chart_keys)[0]


def shown_pct(pct):
    """R6: truncate toward zero to one decimal, exactly (no float fudge)."""
    if pct is None or not is_value(pct):
        return None
    t = math.floor(Fraction(abs(pct)) * 10) / 10
    t = float(t)
    return 0.0 if t == 0 else (-t if pct < 0 else t)


def pct_band(pct) -> str:
    p = shown_pct(pct)
    if p is None:
        return "unsized"
    if p >= 1:
        return "better"
    if p > -1:
        return "unchanged"
    if p > -3:
        return "slightly_worse"
    return "clearly_worse"


def roster_change_pct(roster, leaving, arriving, shape, key, weights, chart_keys=None) -> dict:
    """R5. Returns before/after ranges and the percent from the low ends (and a flag when ties could move it)."""
    gone = {str(r["player_key"]) for r in (leaving or [])}
    base = list(roster or [])
    after_rows = [r for r in base if str(r["player_key"]) not in gone] + list(arriving or [])
    b_lo, b_hi = roster_worth_range(base, shape, key, weights, chart_keys)
    a_lo, a_hi = roster_worth_range(after_rows, shape, key, weights, chart_keys)
    before, after = b_lo, a_lo
    delta = after - before
    if abs(delta) < EVEN_FLOOR:
        delta = 0.0
    pct = 100 * delta / before if before >= MIN_BASE else None
    return {"before": before, "after": after, "before_range": (b_lo, b_hi), "after_range": (a_lo, a_hi),
            "delta": delta, "pct": pct, "shown": shown_pct(pct), "band": pct_band(pct),
            "tie_sensitive": b_lo != b_hi or a_lo != a_hi}
