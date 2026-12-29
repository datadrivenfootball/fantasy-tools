#!/usr/bin/env python3
"""JEG-2098: whose Razzball number is held back, and DDF Value, when the 60% rule compares with ESPN's published rate
instead of ESPN per game played.

    python tools/research/razzball_hold_compare.py [--rev origin/main] [--out compare.json]

Reads the build committed at --rev (players.json, the chart sections, the week history) and Razzball's saves from
Supabase, and only reads. Every Razzball number a player's row does not show because it is held comes from the save that
build used. The old rule is recomputed first and must hold exactly the players the build holds, or this stops.

"As served" is the build's own week view: a projection still on an earlier week is left out of DDF Value. "If counted"
serves Razzball for the week shown with the numbers it has now. Once Razzball posts that week the two are one case.

It needs a build from before the change was merged: a later one no longer carries the old rate (espn_hold_ppg).
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "pipelines"))

import bake_players  # noqa: E402
import value_reference as ref  # noqa: E402

CURRENT = "data/fixtures/current"
STORED = {"standard": "per_game_standard", "half_ppr": "per_game_half_ppr", "ppr": "per_game_ppr"}
SAVE_DAYS = 7      # a kept player's last row is at most 3 days older than the save (JEG-2174)


def show(rev, path):
    return subprocess.run(["git", "-C", str(REPO), "show", f"{rev}:{path}"], check=True, capture_output=True).stdout


def razzball_rows(vintage, built_at):
    """{player_key: rates}: each player's newest row the build could have read, with the public read-only key."""
    page = (REPO / "app/draft/draft-data.js").read_text(encoding="utf-8")
    url, key = re.search(r'url: "(https://[^"]+)"', page)[1], re.search(r'key: "(sb_publishable_[^"]+)"', page)[1]
    since = (date.fromisoformat(vintage) - timedelta(days=SAVE_DAYS)).isoformat()
    query = (f"{url}/rest/v1/razzball_projections?select=player_key,razzball_snapshot_date,pulled_at,"
             f"{','.join(STORED.values())}&razzball_snapshot_date=gte.{since}&razzball_snapshot_date=lte.{vintage}"
             "&order=razzball_snapshot_date.desc,pulled_at.desc,player_key")
    out, start = {}, 0
    while True:
        req = urllib.request.Request(query, headers={"apikey": key, "Range": f"{start}-{start + 999}"})
        with urllib.request.urlopen(req, timeout=60) as res:
            rows = json.load(res)
        for r in rows:
            if r["pulled_at"] <= built_at:
                out.setdefault(r["player_key"], {s: r[c] for s, c in STORED.items()})
        if len(rows) < 1000:
            return out
        start += 1000


def values(folder, players, scoring, counted):
    inp = ref.Inputs.load(folder / "comparison-sources-data.json", players)
    hist = ref.History(folder)
    setting = ref.Setting(inp, scoring, 12, hist=hist)
    view = setting.week_view()
    if view is None:
        raise SystemExit("the week history is not of this build; pick another --rev")
    served = hist.index["served"]["razzball"]
    already = served["week"] == view["week"]
    if counted and not already:
        served.update(week=view["week"], version="snapshot")
        setting = ref.Setting(inp, scoring, 12, hist=hist)
    result = setting.result()
    if result["ddf_basis"] != "projections":
        print(f"note: DDF Value is on {result['ddf_basis']} here, not on the projections")
    rows = {i: r["ddf"]["blended"]["value"] or 0.0 for i, r in result["rows"].items()}
    return rows, setting.state()["included"], view["week"], already


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rev", default="origin/main")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    doc = json.loads(show(args.rev, f"{CURRENT}/players.json"))
    meta, players = doc["meta"], doc["players"]
    if not any(p.get("espn_hold_ppg") for p in players):
        raise SystemExit(f"{args.rev} was built after JEG-2098: it no longer carries the old rate. Pick an older --rev.")
    built_at = json.loads(show(args.rev, f"{CURRENT}/comparison-sources-data.json"))["built_at"]
    saved = razzball_rows(meta["rz_snapshot"], built_at)
    commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", args.rev],
                            check=True, capture_output=True, text=True).stdout.strip()
    print(f"{args.rev} {commit}: ESPN {meta['espn_snapshot']} (Weeks {meta['ros_weeks']}), "
          f"CBS {meta['cbsros_snapshot']}, Razzball {meta['rz_snapshot']}")

    new_players, moved, still, wrong, no_reference = [], [], [], [], []
    for p in players:
        q = copy.deepcopy(p)
        new_players.append(q)
        q.pop("espn_hold_ppg", None)
        rates = p.get("rz_ppg") or (saved.get(p["player_key"]) if p.get("rz_held") else None)
        if p.get("rz_held") and rates is None:
            raise SystemExit(f"{p['name']} is held and has no saved Razzball row")
        if not rates:
            continue
        old, new = (bake_players.razzball_outlier_reason(rates, bake_players.hold_espn_ppg(r), r.get("cbsros_ppg"))
                    for r in (p, q))
        if old != p.get("rz_held"):
            wrong.append((p["name"], old, p.get("rz_held")))
        if not p.get("espn_ppg") and not p.get("cbsros_ppg"):
            no_reference.append(p["name"])
        if old and new:
            still.append(p["name"])
        elif old or new:
            moved.append({"key": p["player_key"], "name": p["name"], "pos": p["pos"], "team": p.get("team"),
                          "now": "released" if old else "newly held", "razzball": rates,
                          "espn_played": p.get("espn_hold_ppg"), "espn_published": p.get("espn_ppg"),
                          "cbs": p.get("cbsros_ppg"), "why": old or new})
        q.pop("rz_held", None)
        q.pop("rz_ppg", None)
        q["rz_held" if new else "rz_ppg"] = new or rates
    if wrong:
        raise SystemExit(f"the old rule does not reproduce the build's held players: {wrong}")

    both = [p for p in players if p.get("espn_hold_ppg")]
    differ = [p for p in both if p["espn_hold_ppg"] != p.get("espn_ppg")]
    print(f"ESPN's two rates differ for {len(differ)} of {len(both)} players; no published rate at all: "
          f"{', '.join(p['name'] for p in both if not p.get('espn_ppg')) or 'nobody'}")
    print(f"held now {len(still) + sum(m['now'] == 'released' for m in moved)}; held under both rates ({len(still)}): "
          + ", ".join(sorted(still)))
    for m in moved:
        print(f"{m['now'].upper()}: {m['name']} {m['pos']} {m['team']}: Razzball {m['razzball']}, ESPN per game played "
              f"{m['espn_played']}, ESPN published {m['espn_published']}, CBS {m['cbs']}. Held because: {m['why']}")
    told = {n: next((p for p in players if p["name"] == n), {})
            for n in ("Bucky Irving", "Colston Loveland", "K.J. Osborn")}
    for name, p in told.items():
        state = "held" if p.get("rz_held") else "counted" if p.get("rz_ppg") else "no Razzball number"
        print(f"told to Jeremy, {name}: {state} under the old rule"
              + ("; neither ESPN nor CBS has a number to compare with" if name in no_reference else ""))

    names = {p["player_key"]: f"{p['name']} {p['pos']}" for p in players}
    tables = {}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "old.json").write_bytes(show(args.rev, f"{CURRENT}/players.json"))
        (folder / "new.json").write_text(json.dumps({**doc, "players": new_players}), encoding="utf-8")
        (folder / "comparison-sources-data.json").write_bytes(show(args.rev, f"{CURRENT}/comparison-sources-data.json"))
        for path in subprocess.run(["git", "-C", str(REPO), "ls-tree", "--name-only", args.rev, "data/history/"],
                                   check=True, capture_output=True, text=True).stdout.split():
            if path.endswith(".json"):
                (folder / Path(path).name).write_bytes(show(args.rev, path))
        for scoring in ("ppr", "half_ppr"):
            for counted in (False, True):
                old, inputs, week, already = values(folder, folder / "old.json", scoring, counted)
                new = values(folder, folder / "new.json", scoring, counted)[0]
                if counted and already:
                    continue
                case = f"{scoring}, " + ("if Razzball counted" if counted else "as served")
                gap = {i: new.get(i, 0.0) - old.get(i, 0.0) for i in old.keys() | new.keys()}
                by_move = sorted(gap, key=lambda i: -abs(gap[i]))
                line = lambda i: f"{names[i]} {old.get(i, 0.0):.2f} -> {new.get(i, 0.0):.2f}"  # noqa: E731
                top = set(sorted(old, key=lambda i: -old[i])[:80])
                big = [line(i) for i in by_move if abs(gap[i]) >= 0.5]
                tables[case] = big
                print(f"\nDDF Value, {case}: Week {week}, averages {[k for k in inputs if ref.FAMILY[k] == 'projection']}")
                print(f"  moving 0.5 or more ({len(big)}): " + ("; ".join(big) or "nobody"))
                largest = [line(i) for i in by_move if i in top and gap[i]][:6]
                print("  largest in the top 80: " + ("; ".join(largest) or "none"))
                print("  released or newly held: " + "; ".join(line(m["key"]) for m in moved if m["key"] in gap))
    if args.out:
        args.out.write_text(json.dumps({"rev": commit, "still_held": still, "moved": moved, "values": tables}, indent=1),
                            encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
