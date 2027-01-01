#!/usr/bin/env python3
"""JEG-2190: five ways to treat a low Razzball number, scored on 2026 Weeks 5 to 16. Reads only; writes to --out.

    python tools/research/razzball_cutoff_backtest.py --check          # line up and check the data, print no score
    python tools/research/razzball_cutoff_backtest.py --out DIR        # the test
    python tools/research/razzball_cutoff_backtest.py --values         # DDF Value on the build at --rev under each rule

FIXED BEFORE ANY SCORE WAS SEEN (2026-12-30; the brief on JEG-2190 fixes 1 to 4, the test and the pick).
E, C, R = ESPN, CBS and Razzball points per game. M = the mean of the ESPN and CBS rates above 0. Full PPR decides.
  1 drop      today: R is dropped when it is under 60% of M in any scoring where M is 3 or more.
  2 count     R always counts.
  3 floor     R counts, never lower than 60% of M (per scoring, no minimum M: a minimum would be a new jump).
  4 fade      R's weight is 1 at 75% of M and above, 0 at 50% and below, a straight line between (per scoring).
  5 snaps     R x (usual snaps / projected snaps) when projected is below usual.
              Usual: for each of the 4 content weeks before this one, the player's last save of that week pulled before
              this week's first kickoff; the median of their pg_snaps. One such week is enough.
              Cap: the factor is at most 2 (one of two games missed), and the corrected number is never above M (or
              above R itself when R is already higher). No usual figure (a backup newly listed): R counts as it is.
              A player whose projected snaps are at or above his usual (a backup newly starting) is not corrected.
              QBs follow the same rule.
The average = the mean of the counted projections (weighted by 4's weight).

CASES: a player-week with ESPN or CBS, and Razzball, whose team plays that week. ESPN is the last players.json committed
before the week's first kickoff (the schedule's, so Wednesday in Week 12). Razzball and CBS are the last Supabase save
pulled before it, or that build's own number when the build read a newer save (a later pull of the same page date
overwrites the row). ESPN and CBS are put on today's bases: total / the team's games left (JEG-702, JEG-2192).
TRUTH: his full-PPR points that week, 0 when he has no line. Second: his points per game played from that week to 16.
DECIDES: M of 8+ and R under 80% of M. Squared error of the average, with a 95% interval on the difference from rule 1
that resamples whole players.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import random
import re
import statistics
import subprocess
import sys
import tempfile
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "pipelines"), str(REPO / "pipelines" / "lib"), str(REPO / "tools" / "research")]
import bake_players  # noqa: E402

bake_players.RZ_OUTLIER_RATIO = 0.60   # the hold these numbers are about; off in the bake since JEG-2190
import cbsros_games  # noqa: E402
from games_remaining import canonical_team, load_byes  # noqa: E402
from timestamps import parse_iso_timestamp  # noqa: E402

PLAYERS = "data/fixtures/current/players.json"
SCORINGS = ("standard", "half_ppr", "ppr")
RULES = ("drop", "count", "floor", "fade", "snaps")
WEEKS = range(5, 17)
FLOOR, FADE_LO, FADE_HI, SNAP_CAP, USUAL_WEEKS = 0.60, 0.50, 0.75, 2.0, 4
MIN_REF, LOW = 8.0, 0.80
DRAWS = 10000
FULL_SAVE = 300    # rows; a whole Razzball save has 550 or more, a CBS one about 365


def git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], check=True, capture_output=True).stdout


def rest(table, query):
    page = (REPO / "app/draft/draft-data.js").read_text(encoding="utf-8")
    url, key = re.search(r'url: "(https://[^"]+)"', page)[1], re.search(r'key: "(sb_publishable_[^"]+)"', page)[1]
    out = []
    while True:
        req = urllib.request.Request(f"{url}/rest/v1/{table}?{query}",
                                     headers={"apikey": key, "Range": f"{len(out)}-{len(out) + 999}"})
        with urllib.request.urlopen(req, timeout=60) as res:
            rows = json.load(res)
        out += rows
        if len(rows) < 1000:
            return out


def when(text):
    return parse_iso_timestamp(text)


def num(v):
    return None if v is None else float(v)


def load_saves(cache):
    """Every Razzball and CBS save of 2026 and the schedule, cached as one file."""
    if cache.exists():
        return json.loads(cache.read_text())
    pg = "per_game_standard,per_game_half_ppr,per_game_ppr"
    doc = {
        "razzball": rest("razzball_projections", f"select=player_key,pos,health,games_reported,{pg},snaps:raw_stats->>pg_snaps,"
                         "date:razzball_snapshot_date,week,pulled_at&season=eq.2026&order=razzball_snapshot_date,player_key"),
        "cbs": rest("cbs_ros_projections", f"select=player_key,gp,{pg},ros_standard,ros_half_ppr,ros_ppr,"
                    "date:cbs_snapshot_date,week,pulled_at&season=eq.2026&order=cbs_snapshot_date,player_key"),
        "games": rest("games", "select=week,starts_at&season=eq.2026&order=starts_at,id"),
    }
    cache.write_text(json.dumps(doc))
    return doc


def rates(row):
    return {s: num(row[f"per_game_{s}"]) for s in SCORINGS}


def last_before(rows, kickoff):
    """{player_key: row}: the newest date whose save still stands as pulled before kickoff. A later pull of the same page
    date overwrites its rows, so a date with only a few rows left from before kickoff is not a save."""
    ok = [r for r in rows if when(r["pulled_at"]) < kickoff]
    left = Counter(r["date"] for r in ok)
    newest = max(d for d, n in left.items() if n >= FULL_SAVE)
    return newest, {r["player_key"]: r for r in ok if r["date"] == newest}


def usual_snaps(by_player, key, week, kickoff, before):
    """The median of his last saved pg_snaps in each of the 4 weeks before `week`, or None."""
    last = {}
    for r in by_player.get(key, ()):          # in date order
        if week - USUAL_WEEKS <= r["week"] < week and r["date"] < before and when(r["pulled_at"]) < kickoff and r["snaps"]:
            last[r["week"]] = float(r["snaps"])
    return statistics.median(last.values()) if last else None


def mean_ref(e, c, s):
    refs = [d[s] for d in (e, c) if d and d.get(s) and d[s] > 0]
    return sum(refs) / len(refs) if refs else None


def treated(rule, e, c, r, snaps, usual, s="ppr"):
    """(Razzball's number as the rule uses it, its weight)."""
    m = mean_ref(e, c, s)
    if m is None:
        return r[s], 1.0
    if rule == "drop":
        return r[s], 0.0 if bake_players.razzball_outlier_reason(r, e, c) else 1.0
    if rule == "floor":
        return max(r[s], FLOOR * m), 1.0
    if rule == "fade":
        return r[s], min(1.0, max(0.0, (r[s] / m - FADE_LO) / (FADE_HI - FADE_LO)))
    if rule == "snaps" and usual and snaps is not None and snaps < usual:
        factor = min(SNAP_CAP, usual / snaps) if snaps > 0 else SNAP_CAP
        return max(r[s], min(m, r[s] * factor)), 1.0
    return r[s], 1.0


def average(rule, e, c, r, snaps, usual, s="ppr"):
    x, w = treated(rule, e, c, r, snaps, usual, s)
    others = [d[s] for d in (e, c) if d]
    return (sum(others) + w * x) / (len(others) + w)


def build_cases(saves, notes):
    byes = load_byes()[0]
    razz_by_player = defaultdict(list)
    for r in saves["razzball"]:
        razz_by_player[r["player_key"]].append(r)
    commits = [line.split() for line in git("log", "origin/main", "--format=%h %cI", "--", PLAYERS).decode().splitlines()]
    actual = {}
    for r in csv.DictReader(io.StringIO(git("show", "origin/main:data/inputs/weekly_actuals_2024_2026.csv").decode())):
        if r["season"] == "2026":
            actual[int(r["player_key"]), int(r["week"])] = float(r["ppr"])
    cases = []
    for week in WEEKS:
        kickoff = min(when(g["starts_at"]) for g in saves["games"] if g["week"] == week)
        commit, at = max(((h, t) for h, t in commits if when(t) < kickoff), key=lambda x: when(x[1]))
        doc = json.loads(git("show", f"{commit}:{PLAYERS}"))
        rz_date, razz = last_before(saves["razzball"], kickoff)
        cbs_date, cbs = last_before(saves["cbs"], kickoff)
        rows = {p["player_key"]: p for p in doc["players"] if p.get("pos") in ("QB", "RB", "WR", "TE")}
        team = {k: p.get("team") for k, p in rows.items()}
        spread = cbsros_games.spread_players(
            {k: rates(r) for k, r in cbs.items()},
            {k: {"gp": r["gp"], "ros": {s: num(r[f"ros_{s}"]) for s in SCORINGS}} for k, r in cbs.items()},
            team, cbs_date, byes)[0]
        built = doc["meta"]["rz_snapshot"]
        newer = {r["player_key"]: r for r in saves["razzball"] if r["date"] == built} if built > rz_date else {}
        count = Counter()
        for k, p in rows.items():
            t = canonical_team(p.get("team"))
            e = {s: p["espn_ros"][s] / p["games_remaining"] for s in SCORINGS} \
                if p.get("espn_ppg") and p.get("games_remaining") else None
            c = spread.get(k)
            row, source = razz.get(k), "save"
            if newer:
                own, now = p.get("rz_ppg"), newer.get(k)
                if own:
                    same = now and all(abs(rates(now)[s] - own[s]) < 0.051 for s in SCORINGS)
                    row, source = {**(now if same else row or {}), **{f"per_game_{s}": own[s] for s in SCORINGS}}, "build"
                    count["build number, snaps from " + ("its own save" if same else "an older save")] += 1
                elif p.get("rz_held") and now:
                    said = re.match(r"razzball (\w+) ([\d.]+) ppg", p["rz_held"])
                    if abs(rates(now)[said[1]] - float(said[2])) < 0.051:
                        row, source = now, "build"
                        count["held in the build, number from its save"] += 1
                    else:
                        count["held in the build, its save since overwritten: older save"] += 1
            if not row or not (e or c) or row.get("per_game_ppr") is None:
                continue
            if t not in byes:
                count["no team, left out"] += 1
                continue
            if byes[t] == week:
                count["bye, left out"] += 1
                continue
            r, snaps = rates(row), num(row.get("snaps"))
            m = mean_ref(e, c, "ppr")
            if m is None:
                count["ESPN and CBS both 0, left out"] += 1
                continue
            later = [actual[k, w] for w in range(week, 17) if (k, w) in actual]
            cases.append({
                "week": week, "key": k, "name": p["name"], "pos": p["pos"], "team": t, "e": e, "c": c, "r": r,
                "snaps": snaps, "usual": usual_snaps(razz_by_player, k, week, kickoff, max(rz_date, built)),
                "health": row.get("health"), "m": m, "ratio": r["ppr"] / m, "played": (k, week) in actual,
                "truth": actual.get((k, week), 0.0), "later": statistics.mean(later) if later else None,
                "ever": any((k, w) in actual for w in range(1, 17)),
                "held": bool(bake_players.razzball_outlier_reason(r, e, c)), "built_held": bool(p.get("rz_held")),
                "cbs_asbuilt": p.get("cbsros_ppg"), "rz_built": p.get("rz_ppg")})
        notes.append(f"Week {week}: first kickoff {kickoff:%m-%d %H:%M}Z; build {commit} {at[5:16]}; ESPN "
                     f"{doc['meta']['espn_snapshot'][5:]}, CBS {cbs_date[5:]}, Razzball {max(rz_date, built if newer else '')[5:]}; "
                     f"{sum(x['week'] == week for x in cases)} cases; {dict(count)}")
    return cases


def score(cases, target="truth"):
    """Each rule's averages and squared errors, and the 95% interval of each pair's difference in mean squared error."""
    y = [x[target] for x in cases]
    pred = {r: [average(r, x["e"], x["c"], x["r"], x["snaps"], x["usual"]) for x in cases] for r in RULES}
    sq = {r: [(p - t) ** 2 for p, t in zip(pred[r], y)] for r in RULES}
    keys = sorted({x["key"] for x in cases})
    size = Counter(x["key"] for x in cases)
    total = {r: Counter() for r in RULES}
    for i, x in enumerate(cases):
        for r in RULES:
            total[r][x["key"]] += sq[r][i]
    rng, draws = random.Random(2190), defaultdict(list)
    for _ in range(DRAWS):
        pick = rng.choices(keys, k=len(keys))
        n = sum(size[k] for k in pick)
        mean = {r: sum(total[r][k] for k in pick) / n for r in RULES}
        for a in RULES:
            for b in RULES:
                draws[a, b].append(mean[a] - mean[b])
    diff = {}
    for (a, b), d in draws.items():
        d.sort()
        diff[a, b] = (statistics.mean(sq[a]) - statistics.mean(sq[b]), d[int(0.025 * DRAWS)], d[int(0.975 * DRAWS)])
    return pred, sq, y, diff, len(keys)


def table(title, cases, target="truth"):
    cases = [x for x in cases if x[target] is not None]
    if len(cases) < 5:
        print(f"\n{title}: {len(cases)} cases, too few")
        return
    pred, sq, y, diff, n = score(cases, target)
    print(f"\n{title}: {len(cases)} player-weeks, {n} players, played {sum(x['played'] for x in cases)}, mean actual {statistics.mean(y):.2f}")
    for r in RULES:
        moved = sum(abs(p - q) > 0.005 for p, q in zip(pred[r], pred["drop"]))
        line = f"  {r:6} changes {moved:4}  sq err {statistics.mean(sq[r]):7.2f}  bias {statistics.mean(pred[r]) - statistics.mean(y):+.2f}"
        if r != "drop":
            line += "  vs today {:+.2f} ({:+.2f} to {:+.2f})".format(*diff[r, "drop"])
        print(line)
    best = min(RULES[1:], key=lambda r: statistics.mean(sq[r]))
    print(f"  against {best}: " + "; ".join("{} {:+.2f} ({:+.2f} to {:+.2f})".format(r, *diff[r, best]) for r in RULES if r != best))


def jumps(cases):
    """The largest move of the average when one source moves by 1% (each way, on every case), as points and as a share."""
    out = {}
    for rule in RULES:
        big = (0.0, 0.0, "")
        for x in cases:
            a = average(rule, x["e"], x["c"], x["r"], x["snaps"], x["usual"])
            for name in ("e", "c", "r"):
                for f in (0.99, 1.01):
                    if x[name]:
                        y = {**x, name: {s: v * f for s, v in x[name].items()}}
                        b = average(rule, y["e"], y["c"], y["r"], y["snaps"], y["usual"])
                        big = max(big, (abs(b - a), abs(b - a) / a if a else 0.0, f"{x['name']} Week {x['week']}, {name} x{f}"))
        sweep = max(abs(average(rule, *([{s: 20.0 for s in SCORINGS}] * 2), {s: 20.0 * (i + 1) / 1000 for s in SCORINGS}, 30, 50)
                        - average(rule, *([{s: 20.0 for s in SCORINGS}] * 2), {s: 20.0 * i / 1000 for s in SCORINGS}, 30, 50))
                    for i in range(200, 1200)) / 20.0
        out[rule] = big
        print(f"  {rule:6} largest move on a case {big[0]:.2f} points, {big[1]:.1%} of his average ({big[2]}); "
              f"sweeping Razzball by 0.1% of a 20-point mean: {sweep:.2%} of it")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--values", action="store_true")
    ap.add_argument("--rev", default="origin/main")
    ap.add_argument("--out", type=Path, default=Path(tempfile.gettempdir()) / "jeg-2190")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    saves = load_saves(args.out / "saves.json")
    if args.values:
        import razzball_cutoff_values
        return razzball_cutoff_values.run(args.rev, saves, sys.modules[__name__])
    notes = []
    cases = build_cases(saves, notes)
    (args.out / "cases.json").write_text(json.dumps(cases))
    print("\n".join(notes))
    deciding = [x for x in cases if x["m"] >= MIN_REF and x["ratio"] < LOW]
    if args.check:
        print(f"\n{len(cases)} cases, {len(deciding)} in the deciding group ({len({x['key'] for x in deciding})} players)")
        print("deciding by week", dict(Counter(x["week"] for x in deciding)), "by position", dict(Counter(x["pos"] for x in deciding)))
        print("sources in the deciding group", dict(Counter(("E" if x["e"] else "") + ("C" if x["c"] else "") for x in deciding)))
        print("no line that week:", sum(not x["played"] for x in deciding), "of", len(deciding), "; no line all season:",
              sorted({x["name"] for x in deciding if not x["ever"]}))
        print("no usual snaps:", sum(x["usual"] is None for x in deciding), "; projected under 90% of usual:",
              sum(bool(x["usual"] and x["snaps"] is not None and x["snaps"] < 0.9 * x["usual"]) for x in deciding))
        print("held by today's rule:", sum(x["held"] for x in deciding), "; the builds held", sum(x["built_held"] for x in deciding))
        gap = [abs(x["r"]["ppr"] - x["rz_built"]["ppr"]) for x in cases if x["rz_built"]]
        print(f"Razzball number equals the build's in {sum(g < 0.051 for g in gap)} of {len(gap)}")
        return 0
    print("\nLARGEST MOVE FOR A 1% CHANGE IN ONE SOURCE")
    jumps([x for x in cases if x["m"] >= MIN_REF])
    table("DECIDES. ESPN/CBS mean 8+, Razzball under 80% of it", deciding)
    table("Same group, points per game played from that week to 16", deciding, "later")
    table("Every case with a mean of 8+", [x for x in cases if x["m"] >= MIN_REF])
    print("\n---- describing the result, not deciding it ----")
    for pos in ("QB", "RB", "WR", "TE"):
        table(f"Deciding, {pos}", [x for x in deciding if x["pos"] == pos])
    table("Deciding, he played", [x for x in deciding if x["played"]])
    table("Deciding, Weeks 5 to 10", [x for x in deciding if x["week"] <= 10])
    table("Deciding, Weeks 11 to 16", [x for x in deciding if x["week"] > 10])
    table("Deciding, without Week 6 (ESPN and CBS saves 3 days old)", [x for x in deciding if x["week"] != 6])
    cut = [x for x in deciding if x["usual"] and x["snaps"] is not None and x["snaps"] < 0.9 * x["usual"]]
    table("Deciding, projected snaps under 90% of usual", cut)
    table("Deciding, snaps steady", [x for x in deciding if x not in cut])
    table("Held by today's rule", [x for x in deciding if x["held"]])
    table("60% to 80%, counted by today's rule", [x for x in deciding if not x["held"]])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
