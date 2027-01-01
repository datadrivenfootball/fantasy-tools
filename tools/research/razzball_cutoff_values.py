"""JEG-2190: DDF Value on a committed build under each of the five rules in razzball_cutoff_backtest.py (its --values).

Each rule becomes the Razzball rate the engine would read, so nothing in the engine changes. The fade is baked as the
rate that gives the same three-way average as the weight, the only way to do it without weights in every engine copy.
"""
from __future__ import annotations

import copy
import json
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import razzball_hold_compare as hold

NAMED = ("CeeDee Lamb", "Bijan Robinson", "D'Andre Swift", "Carnell Tate", "Josh Allen", "Matthew Stafford", "Sam Darnold",
         "Jameis Winston")


def faded_rate(e, c, r, w, s):
    """The rate x with mean(refs + [x]) == (sum(refs) + w r) / (n + w)."""
    refs = [d[s] for d in (e, c) if d]
    return (len(refs) + 1) * (sum(refs) + w * r[s]) / (len(refs) + w) - sum(refs)


def run(rev, saves, bt):
    doc = json.loads(hold.show(rev, f"{hold.CURRENT}/players.json"))
    meta = doc["meta"]
    built_at = json.loads(hold.show(rev, f"{hold.CURRENT}/comparison-sources-data.json"))["built_at"]
    saved = hold.razzball_rows(meta["rz_snapshot"], built_at)
    by_player, latest = defaultdict(list), {}
    for r in saves["razzball"]:
        by_player[r["player_key"]].append(r)
        latest[r["player_key"]] = r
    now, week = datetime.now(timezone.utc), int(meta["ros_weeks"].split("-")[0])
    print(f"{rev}: ESPN {meta['espn_snapshot']}, CBS {meta['cbsros_snapshot']}, Razzball {meta['rz_snapshot']}, Week {week}")
    used, info = {rule: {} for rule in bt.RULES}, {}
    for p in doc["players"]:
        k = p["player_key"]
        r = p.get("rz_ppg") or (saved.get(k) if p.get("rz_held") else None)
        if not r:
            continue
        e, c = p.get("espn_ppg"), p.get("cbsros_ppg")
        snaps = bt.num(latest[k]["snaps"]) if k in latest else None
        usual = bt.usual_snaps(by_player, k, week, now, meta["rz_snapshot"])
        if bool(bt.bake_players.razzball_outlier_reason(r, e, c)) != bool(p.get("rz_held")):
            raise SystemExit(f"{p['name']}: the rule does not reproduce the build")
        for rule in bt.RULES:
            out = {}
            for s in bt.SCORINGS:
                x, w = bt.treated(rule, e, c, r, snaps, usual, s)
                out[s] = faded_rate(e, c, r, w, s) if rule == "fade" and w < 1 else x
            used[rule][k] = None if rule == "drop" and p.get("rz_held") else {s: round(v, 6) for s, v in out.items()}
        m = bt.mean_ref(e, c, "ppr")
        info[k] = (r["ppr"], m, snaps, usual, latest[k]["health"] if k in latest else None)
    name = {p["player_key"]: p["name"] for p in doc["players"]}
    key = {p["name"]: p["player_key"] for p in doc["players"]}
    print("\nNAMED: Razzball, ESPN/CBS mean, share, projected snaps / usual snaps, health")
    for n in NAMED:
        r, m, snaps, usual, health = info[key[n]]
        print(f"  {n}: {r:.1f}, {m:.1f}, {r / m:.0%}, {snaps:.1f} / {usual if usual is None else round(usual, 1)}, {health or 'healthy'}")
    result = {}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "comparison-sources-data.json").write_bytes(hold.show(rev, f"{hold.CURRENT}/comparison-sources-data.json"))
        for path in hold.subprocess.run(["git", "-C", str(hold.REPO), "ls-tree", "--name-only", rev, "data/history/"],
                                        check=True, capture_output=True, text=True).stdout.split():
            if path.endswith(".json"):
                (folder / Path(path).name).write_bytes(hold.show(rev, path))
        for scoring in ("ppr", "half_ppr"):
            for rule in bt.RULES:
                rows = copy.deepcopy(doc["players"])
                for p in rows:
                    if p["player_key"] in used[rule]:
                        p.pop("rz_ppg", None)
                        x = used[rule][p["player_key"]]
                        if x:
                            p.pop("rz_held", None)
                            p["rz_ppg"] = x
                if not any(p.get("rz_held") for p in rows):    # no held row at all reads as "holds unknown"
                    rows.append({"player_key": 0, "name": "none held", "pos": "WR", "team": "", "rz_held": "marker"})
                (folder / "p.json").write_text(json.dumps({**doc, "players": rows}))
                result[scoring, rule], inputs, wk, _ = hold.values(folder, folder / "p.json", scoring, False)
            base = result[scoring, "drop"]
            print(f"\nDDF VALUE, {scoring}, 12 teams, Week {wk}, inputs {[i for i in inputs if hold.ref.FAMILY[i] == 'projection']}")
            for n in NAMED:
                print(f"  {n:17}" + "".join(f"{rule} {result[scoring, rule].get(key[n], 0):5.1f}   " for rule in bt.RULES))
            for rule in bt.RULES[1:]:
                v = result[scoring, rule]
                gap = {i: v.get(i, 0) - base.get(i, 0) for i in v.keys() | base.keys() if i}
                moved = sorted((i for i in gap if abs(gap[i]) >= 1), key=lambda i: -abs(gap[i]))
                print(f"  {rule}: {len(moved)} move by 1 or more: "
                      + "; ".join(f"{name[i]} {base.get(i, 0):.1f} to {v.get(i, 0):.1f}" for i in moved))
    return 0
