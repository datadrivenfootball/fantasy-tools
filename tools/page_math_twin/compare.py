"""JEG-2002: compare app/v2/finder.js page math against the Python twin and the brute-force optimal lineup.

usage: python3 -m tools.page_math_twin.compare [--random N] [--seed S] [--out report.json]

Inputs (read-only):
  - the frozen league fixtures tests/fixtures/league/fixture-*.json (JEG-1021), with per-player values taken from
    data/fixtures/current/compare_data.json full-PPR legs: ddf_value <- monday, cbs <- espn, usatoday <- pm,
    fantasypros <- ecr. The page math does not care where a value came from; these give real magnitudes, gaps
    and missing charts;
  - randomized small rosters (fixed seed): K and DEF rows, negative, zero, missing and tied values, random slot
    shapes with FLEX 0-2 and SUPERFLEX 0-2 (the QB-eligible flex), random bench weights;
  - hand-built boundary cases for the percent floor, the 20-point base and the band edges.
Output: a JSON report with every mismatch and every greedy-below-optimal case, and a one-line summary on stdout.
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from tools.page_math_twin import twin
from tools.page_math_twin.optimal import MAX_PLAYERS, brute_force

ROOT = Path(__file__).resolve().parents[2]
FINDER_JS = ROOT / "app" / "v2" / "finder.js"
BRIDGE = Path(__file__).with_name("js_bridge.cjs")
LEAGUES = ["fixture-2team", "fixture-4team", "fixture-20team", "fixture-partial"]
CHART_MAP = {"cbs": "espn", "usatoday": "pm", "fantasypros": "ecr"}
TOL = 1e-9
SHAPES = {
    "default": {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 0},
    "superflex": {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 1},
    "two_qb": {"QB": 2, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 0},
    "wide_flex": {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "FLEX": 2, "SUPERFLEX": 1},
}
WEIGHTS = {
    "none": {},
    "flat": {"overall": 0.083},
    "by_pos": {"QB": 0.03, "RB": 0.14, "WR": 0.09, "TE": 0.05, "overall": 0.083},
    "full": {"overall": 1.0},
}


def run_js(cases, finder_js=FINDER_JS):
    if not shutil.which("node"):
        raise RuntimeError("node is not installed")
    with tempfile.TemporaryDirectory() as d:
        cin, cout = Path(d) / "cases.json", Path(d) / "out.json"
        cin.write_text(json.dumps(cases))
        subprocess.run(["node", str(BRIDGE), str(finder_js), str(cin), str(cout)], check=True)
        return {r["id"]: r for r in json.loads(cout.read_text())}


def close(a, b, tol=TOL):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


# ---------- inputs
def league_rows():
    legs = {str(p["player_key"]): p for p in json.loads((ROOT / "data/fixtures/current/compare_data.json").read_text())["players"]}
    def leg(p, name):
        v = (p.get(name) or {}).get("full") if p else None
        return v if twin.is_value(v) else None
    out = {}
    for name in LEAGUES:
        lg = json.loads((ROOT / f"tests/fixtures/league/{name}.json").read_text())
        teams = []
        for ti, t in enumerate(lg["teams"]):
            rows = []
            for j, pl in enumerate(t["players"]):
                key = str(pl.get("key") or f"{name}-t{ti}-p{j}")
                src = legs.get(key)
                values = {"ddf_value": leg(src, "monday")}
                values.update({ck: leg(src, lk) for ck, lk in CHART_MAP.items()})
                rows.append({"player_key": key, "pos": pl.get("pos"), "name": pl.get("name"),
                             "values": {k: v for k, v in values.items() if v is not None}})
            teams.append(rows)
        out[name] = teams
    return out


def random_roster(rng, prefix, n):
    rows = []
    for i in range(n):
        pos = rng.choices(["QB", "RB", "WR", "TE", "K", "DEF"], [3, 5, 5, 3, 1, 1])[0]
        r = rng.random()
        if r < 0.03:
            v = "12.5"                                  # a string is not a value (never a starter, never 0)
        elif r < 0.06:
            v = None                                    # unvalued
        elif r < 0.12:
            v = round(rng.uniform(-3, 0), 1)            # negative (below the waiver line)
        elif r < 0.30:
            v = float(rng.choice([4, 6, 8, 10]))        # ties
        else:
            v = round(rng.uniform(0, 40), 2)
        charts = {}
        for ck in CHART_MAP:
            if rng.random() > 0.15 and isinstance(v, float):
                charts[ck] = round(max(-5.0, v + rng.uniform(-6, 6)), 2)
        values = {"ddf_value": v, **charts} if v is not None else charts
        if v == "12.5":
            values = {"ddf_value": v}
        rows.append({"player_key": f"{prefix}{i:02d}", "pos": pos, "values": values})
    return rows


def random_shape(rng):
    return {"QB": rng.choice([1, 1, 1, 2]), "RB": rng.choice([1, 2, 2, 3]), "WR": rng.choice([1, 2, 2, 3]),
            "TE": rng.choice([0, 1, 1]), "FLEX": rng.choice([0, 1, 1, 2]), "SUPERFLEX": rng.choice([0, 0, 1, 2])}


def random_weights(rng):
    kind = rng.choice(["none", "flat", "by_pos", "full", "partial"])
    if kind == "partial":
        return {p: round(rng.uniform(0, 0.4), 3) for p in rng.sample(twin.CORE, 2)} | {"overall": round(rng.uniform(0, 0.3), 3)}
    if kind == "by_pos":
        return {p: round(rng.uniform(0, 0.4), 3) for p in twin.CORE} | {"overall": 0.1}
    return WEIGHTS[kind]


# ---------- case building
class Run:
    def __init__(self):
        self.cases, self.meta = [], {}

    def add(self, kind, fn, args, module=None, **meta):
        cid = len(self.cases)
        self.cases.append({"id": cid, "fn": fn, "args": args, **({"module": module} if module else {})})
        self.meta[cid] = {"kind": kind, "fn": fn, "args": args, **meta}
        return cid


def build(n_random, seed):
    R = Run()
    for lg, teams in league_rows().items():
        for ti, rows in enumerate(teams):
            for sname, shape in SHAPES.items():
                R.add("league", "lineupValue", [rows, shape, "ddf_value"], league=lg, team=ti, shape_name=sname)
                for wname, w in WEIGHTS.items():
                    for key in ("ddf_value", "chart_avg"):
                        R.add("league", "rosterWorth", [rows, {"shape": shape, "weights": w}, key],
                              league=lg, team=ti, shape_name=sname, weights_name=wname)
        # trades: each team's i-th valued player for the next team's i-th, default shape, two weight sets
        for ti in range(len(teams)):
            a, b = teams[ti], teams[(ti + 1) % len(teams)]
            if not a or not b or a is b:
                continue
            for i in range(0, min(len(a), len(b)), 3):
                for wname in ("by_pos", "flat"):
                    for key in ("ddf_value", "chart_avg"):
                        R.add("league", "rosterChangePct",
                              [a, [a[i]], [b[i]], {"shape": SHAPES["superflex" if i % 2 else "default"], "weights": WEIGHTS[wname]}, key],
                              league=lg, team=ti, trade=(a[i]["player_key"], b[i]["player_key"]), weights_name=wname)
    rng = random.Random(seed)
    for k in range(n_random):
        rows = random_roster(rng, f"r{k}x", rng.randint(4, 14))
        shape, w = random_shape(rng), random_weights(rng)
        R.add("random", "lineupValue", [rows, shape, "ddf_value"], seed_index=k)
        for key in ("ddf_value", "chart_avg"):
            R.add("random", "rosterWorth", [rows, {"shape": shape, "weights": w}, key], seed_index=k)
        other = random_roster(rng, f"o{k}x", rng.randint(2, 6))
        leaving = rng.sample(rows, rng.randint(0, min(2, len(rows))))
        arriving = rng.sample(other, rng.randint(0, 2))
        ctx = {"shape": shape, "weights": w}
        ck = rng.choice([None, None, ["cbs", "usatoday"], ["cbs", "usatoday", "fantasypros"], ["fantasypros"], []])
        if ck is not None:
            ctx["chartKeys"] = ck
        for key in ("ddf_value", "chart_avg"):
            R.add("random", "rosterChangePct", [rows, leaving, arriving, ctx, key], seed_index=k)
        if k % 4 == 0:
            side = rng.choice(["sender", "partner"])
            trade = {"mine": rows, "theirs": other, "give": leaving, "receive": arriving} if side == "sender" else \
                    {"mine": other, "theirs": rows, "give": arriving, "receive": leaving}
            R.add("random", "rosterImprovementPct", [trade, side, ctx], module="opportunity", seed_index=k)
    for pct in boundary_pcts():
        R.add("boundary", "shownPct", [pct])
        R.add("boundary", "pctBand", [pct])
    for case in boundary_rosters():
        R.add("boundary", "rosterChangePct", case)
    return R


def boundary_pcts():
    out = []
    for edge in (1, -1, -3, 0, 0.1, -0.1, 2.3, -2.9):
        for eps in (0, 1e-12, 1e-10, 1e-8, 1e-6, 1e-3):
            out += [edge + eps, edge - eps]
    return out + [0.29999999999999993, 1.0000000000000002 - 2e-16, 0.6999999999999998, 99.99999999999999]


def boundary_rosters():
    shape = {"QB": 1, "RB": 0, "WR": 0, "TE": 0, "FLEX": 0, "SUPERFLEX": 0}
    q = lambda key, v: {"player_key": key, "pos": "QB", "values": {"ddf_value": v}}
    cases = []
    for base in (19.999999, 20.0, 20.000001):
        for nxt in (base + 0.049999, base + 0.05, base + 0.050001, base * 1.01, base * 0.99, base * 0.97):
            cases.append([[q("a", base)], [q("a", base)], [q("b", nxt)], {"shape": shape, "weights": {}}, "ddf_value"])
    for base in (100.0, 30.0, 70.0):
        for target in (1.0, -1.0, -3.0, 0.3, 0.7):
            nxt = base * (1 + target / 100)
            cases.append([[q("a", base)], [q("a", base)], [q("b", nxt)], {"shape": shape, "weights": {}}, "ddf_value"])
    return cases


# ---------- checking
def twin_for(meta):
    fn, a = meta["fn"], meta["args"]
    if fn == "lineupValue":
        return twin.lineup_value(a[0], a[1], a[2])
    if fn == "rosterWorth":
        ctx = a[1]
        return twin.roster_worth_range(a[0], ctx["shape"], a[2], ctx.get("weights"), ctx.get("chartKeys"))
    if fn == "rosterChangePct":
        ctx = a[3]
        return twin.roster_change_pct(a[0], a[1], a[2], ctx["shape"], a[4], ctx.get("weights"), ctx.get("chartKeys"))
    if fn == "rosterImprovementPct":
        trade, side, ctx = a
        partner = side == "partner"
        key = (ctx.get("partnerKey") or twin.MARKET_KEY) if partner else (ctx.get("senderKey") or twin.OUR_KEY)
        roster = trade["theirs"] if partner else trade["mine"]
        leaving, arriving = (trade["receive"], trade["give"]) if partner else (trade["give"], trade["receive"])
        return twin.roster_change_pct(roster, leaving, arriving, ctx["shape"], key, ctx.get("weights"), ctx.get("chartKeys"))
    if fn == "shownPct":
        return twin.shown_pct(a[0])
    if fn == "pctBand":
        return twin.pct_band(a[0])
    raise ValueError(fn)


def js_shown_for(pct):
    """The JS shown percent for a pctBand case, recomputed with the page's own tolerance (for classification only)."""
    import math
    t = math.floor(abs(pct) * 10 + 1e-9) / 10
    return 0 if t == 0 else (-t if pct < 0 else t)


def tolerance_class(js_shown, pct):
    """The page truncates |pct| x 10 + 1e-9 (finder.js shownPct): a percent within 1e-10 points below a tenth shows
    the tenth. The written rule says plain truncation. Return True when that tolerance alone explains js_shown."""
    if pct is None or js_shown is None:
        return False
    nudged = abs(js_shown_for(pct))
    exact = twin.shown_pct(abs(pct))
    return nudged == abs(js_shown) and exact != abs(js_shown) and abs(nudged - exact) <= 0.1 + 1e-12


def check(R, js):
    mismatches, gaps, worth_gaps, ties, js_errors = [], [], [], 0, []
    tolerance, tie_spread = [], []
    brute_checked = 0
    for cid, meta in R.meta.items():
        res = js[cid]
        if "error" in res:
            js_errors.append({"id": cid, "fn": meta["fn"], "error": res["error"]})
            continue
        got, want = res["out"], twin_for(meta)
        fn = meta["fn"]
        tag = {k: v for k, v in meta.items() if k not in ("args",)}
        if fn == "lineupValue":
            for f in ("starterValue", "benchValue", "total"):
                if not close(got[f], want[f]):
                    mismatches.append({**tag, "field": f, "js": got[f], "twin": want[f], "args": meta["args"]})
            js_filled = sum(len(v) for v in got["slots"].values())
            shape = meta["args"][1]
            rows = meta["args"][0]
            valued = [r for r in rows if twin.value_of(r, "ddf_value") is not None]
            if len(valued) <= MAX_PLAYERS:
                brute_checked += 1
                bf = brute_force(rows, shape, "ddf_value")
                weights = {}
                if js_filled < bf["filled"] or got["starterValue"] < bf["starterValue"] - 1e-9 * max(1, abs(bf["starterValue"])):
                    gaps.append({**tag, "js_filled": js_filled, "opt_filled": bf["filled"], "js_starter": got["starterValue"],
                                 "opt_starter": bf["starterValue"], "gap": bf["starterValue"] - got["starterValue"],
                                 "opt_starters": bf["starters"], "args": meta["args"]})
                if not close(bf["starterValue"], want["starterValue"]) or bf["filled"] != sum(want["counts"].values()):
                    mismatches.append({**tag, "field": "twin_vs_bruteforce", "twin": want["starterValue"], "brute": bf["starterValue"], "args": meta["args"]})
        elif fn == "rosterWorth":
            lo, hi = want
            if lo != hi:
                ties += 1
                tie_spread.append(hi - lo)
            if not (lo - TOL * max(1, abs(lo)) <= got <= hi + TOL * max(1, abs(hi))):
                mismatches.append({**tag, "field": "worth", "js": got, "twin_range": [lo, hi], "args": meta["args"]})
            # informational: the lineup that maximizes worth (bench weights differ by position) vs the best lineup
            ctx, key = meta["args"][1], meta["args"][2]
            rows = meta["args"][0] if key == "ddf_value" else twin.with_market(meta["args"][0], ctx.get("chartKeys") or twin.DEFAULT_ANALYST_KEYS)
            valued = [r for r in rows if twin.value_of(r, key) is not None]
            if len(valued) <= MAX_PLAYERS and all(r.get("pos") in twin.CORE for r in valued):
                bf = brute_force(rows, ctx["shape"], key, ctx.get("weights"))
                if bf["worthOptimal"] > got + 1e-9 * max(1, abs(got)):
                    worth_gaps.append({**tag, "js_worth": got, "worth_optimal": bf["worthOptimal"], "gap": bf["worthOptimal"] - got,
                                       "worth_optimal_starters": bf["worthStarters"], "args": meta["args"]})
        elif fn in ("rosterChangePct", "rosterImprovementPct"):
            if want["tie_sensitive"]:
                ties += 1
                lo_b, hi_b = want["before_range"]
                if not (lo_b - 1e-9 <= got["before"] <= hi_b + 1e-9):
                    mismatches.append({**tag, "field": "before", "js": got["before"], "twin_range": [lo_b, hi_b], "args": meta["args"]})
                continue
            for f in ("before", "after", "delta", "pct"):
                if not close(got[f], want[f]):
                    mismatches.append({**tag, "field": f, "js": got[f], "twin": want[f], "args": meta["args"]})
            for f in ("shown", "band"):
                if got[f] != want[f] and not (f == "shown" and close(got[f], want[f], 1e-12)):
                    row = {**tag, "field": f, "js": got[f], "twin": want[f], "pct": want["pct"], "args": meta["args"]}
                    (tolerance if tolerance_class(got["shown"], want["pct"]) else mismatches).append(row)
        else:
            if got != want and not (isinstance(got, float) and close(got, want, 1e-12)):
                pct = meta["args"][0]
                js_shown = got if fn == "shownPct" else js_shown_for(pct)
                row = {**tag, "js": got, "twin": want, "pct": pct}
                (tolerance if tolerance_class(js_shown, pct) else mismatches).append(row)
    return {"cases": len(R.cases), "brute_force_checked": brute_checked, "tie_sensitive": ties,
            "tie_spread_max": max(tie_spread, default=0.0), "float_tolerance": tolerance,
            "mismatches": mismatches, "greedy_below_optimal": gaps, "worth_optimal_gaps": worth_gaps, "js_errors": js_errors}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--random", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=2002)
    ap.add_argument("--out", default=None)
    ap.add_argument("--finder", default=str(FINDER_JS))
    a = ap.parse_args(argv)
    R = build(a.random, a.seed)
    report = check(R, run_js(R.cases, a.finder))
    report["seed"], report["random"] = a.seed, a.random
    if a.out:
        Path(a.out).write_text(json.dumps(report, indent=1, default=str))
    by_field = {}
    for m in report["mismatches"]:
        k = f'{m["kind"]}:{m["fn"]}:{m.get("field", "-")}'
        by_field[k] = by_field.get(k, 0) + 1
    print(json.dumps({"cases": report["cases"], "brute_force_checked": report["brute_force_checked"],
                      "tie_sensitive": report["tie_sensitive"], "tie_spread_max": round(report["tie_spread_max"], 6),
                      "mismatches": len(report["mismatches"]), "by_field": by_field,
                      "float_tolerance": len(report["float_tolerance"]),
                      "greedy_below_optimal": len(report["greedy_below_optimal"]),
                      "worth_optimal_gaps": len(report["worth_optimal_gaps"]), "js_errors": len(report["js_errors"])}))
    return report


if __name__ == "__main__":
    main()
    sys.exit(0)
