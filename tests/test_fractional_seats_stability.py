"""JEG-1335: fractional flex everywhere, fractional bench with no league loaded
(Jeremy, 2026-10-30, option A of JEG-1333).

Under the hard VP-2.2 rule a fringe player crossing a flex or bench cutoff
moves a whole seat at once, and other players' DDF Values jump with it (up to
3.8 on the Charlotte shape). With the seat mix (value_reference.allocation_mix,
SEAT_SIGMA = 0.75) a 1 PPG change in one projection source for one fringe
player moves no other player by more than 1.0 DDF Value.

For each of the 12 settings (3 scorings x 8/10/12/14 teams) plus the USO and
Charlotte roster shapes, the fringe is the last starter and first non-starter
of each flex position and the last rostered and first waiver player of each
position. Each fringe player's first projection source with a value is moved
by -1 and +1 PPG, the whole pipeline is rerun with the allocation free, and
every other player's blended DDF Value is compared with the base run.

test_hard_rule_fails_the_bound is the negative control: a synthetic Charlotte
shape puts RB31 just above WR28 at the flex cutoff. Moving only RB31's ESPN
projection by -1 PPG transfers a whole flex seat under sigma 0 and breaks the
same bound. The fractional rule must smooth that exact crossing too. These
controls do not depend on which players happen to be near today's cutoffs.

JEG-1620: the bound is about seats. A player no chart lists gets a chart
estimate only inside the fill set (the top rostered + 1 by mean PPG at his
position, VP-2.4), and Jeremy kept that step (JEG-1336 option A, 2026-10-29:
about 0 to 1.4 to 1.95 as he enters or leaves). When the moved fringe player
swaps places with such a player at the fill cutoff, that player's own step is
the accepted JEG-1336 step, not a seat move: Week 10 standard/14, Lan Larison
ESPN -1 put Hunter Luepke (no chart lists him) into the fill set, 0.24 to 1.53,
with the allocation unchanged. Those players are held to FILL_STEP_BOUND
instead; every other player keeps the 1.0 bound.

JEG-1700 (Jeremy, 2026-11-25: "check it is expected, then pin the test's
data"): the test reads a pinned input snapshot, not the live fixture. On the
Week 12 rollover build (b4c6ab75d) Charlotte failed at 1.07: Darren Waller's
ESPN -1 PPG (mean 6.29 -> 5.96) dropped him just under AJ Barner (5.98) at the
TE fill cutoff; Barner entered the fill set (VP-2.4) with a CBS chart estimate
of 4.0, ranked 13th next to Tyler Warren (12th, CBS native 5.0), so Warren's
CBS lineup share fell 0.81 -> 0.66 and his DDF Value 5.71 -> 4.63. The seat
mix was unchanged, the move is a step (0 at -0.75 PPG, -1.07 at -1.00), and
it is the accepted JEG-1336 fill-set step passed on through the CBS chart, not
a seat move or an engine fault. Whether such a step happens depends on which
players sit at that week's fill cutoff, so on live data the test flipped with
the week. The snapshot is the Week 11 build (main f5c86ad5b, every source on
Week 11) read as of PINNED_TODAY; its worst move is 0.41 at Charlotte (324 espn
-1 moved 3593). Refresh it only on purpose and record why here.

Heavy (about two minutes on four cores); runs in test-core (shard 2).
"""
from __future__ import annotations

import gzip
import os
import sys
import tempfile
import unittest
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
for p in (REPO, REPO / "pipelines", REPO / "pipelines" / "lib"):
    sys.path.insert(0, str(p))

import value_reference as VR  # noqa: E402

BOUND = 1.0   # largest DDF Value move allowed for any other player
PPG_STEP = 1.0
FILL_STEP_BOUND = 2.0   # JEG-1336: a fill-set step is about 1.4 to 1.95 (docs/research/jeg1336-fill-in.md)

# The two real leagues' roster shapes (as in tests/test_fractional_seats.py).
LEAGUES = {
    "uso": {"scoring": "half_ppr", "teams": 12, "slots": {"QB": 1, "RB": 2, "WR": 3, "TE": 1},
            "flex": 1, "bench": 5},
    "charlotte": {"scoring": "half_ppr", "teams": 12, "slots": {"QB": 1, "RB": 2, "WR": 2, "TE": 1},
                  "flex": 1, "bench": 6},
}
SETTINGS = [f"{sc}/{t}" for sc in VR.SCORINGS for t in VR.TEAM_COUNTS] + list(LEAGUES)

PINNED = REPO / "tests" / "fixtures" / "fractional_seats_stability"
PINNED_TODAY = date(2026, 11, 23)   # a day the Week 11 snapshot is current

_INPUTS = None


def _pinned_inputs():
    """VR.Inputs from the pinned snapshot (gzipped fixture and players.json), as of PINNED_TODAY."""
    # Inputs.load reads both files into memory, so the folder can go as soon as it returns (JEG-2106).
    with tempfile.TemporaryDirectory(prefix="fractional-seats-") as tmp:
        paths = {}
        for name in ("comparison-sources-data.json", "players.json"):
            paths[name] = Path(tmp) / name
            paths[name].write_bytes(gzip.decompress((PINNED / f"{name}.gz").read_bytes()))
        return VR.Inputs.load(fixture=paths["comparison-sources-data.json"], players=paths["players.json"],
                              today=PINNED_TODAY)


def _setting(inp, name):
    if name in LEAGUES:
        lg = LEAGUES[name]
        s = VR.Setting(inp, lg["scoring"], lg["teams"])
        s.shape = {**s.shape, **lg["slots"], "FLEX": lg["flex"], "BENCH": lg["bench"]}
        s.league = VR.League(teams=s.teams, slots={p: s.shape[p] for p in VR.POSITIONS}, flex=s.shape["FLEX"],
                             superflex=s.shape["SUPERFLEX"], bench=s.shape["BENCH"],
                             bench_share=s.league.bench_share)
        return s, lg["scoring"]
    sc, t = name.split("/")
    return VR.Setting(inp, sc, int(t)), sc


def _values(inp, name):
    s, sc = _setting(inp, name)
    r = s.result()
    return {i: row["ddf"]["blended"]["value"] for i, row in r["rows"].items()}, r, sc


def _fringe(r):
    m, alloc = r["mean_ppg"], r["allocation"]
    pos_of = {i: row["pos"] for i, row in r["rows"].items()}
    keys = []
    for kind in ("flex", "bench"):
        for p in VR.POSITIONS:
            if kind == "flex" and p not in VR.FLEX_ELIGIBLE:
                continue
            order = sorted((i for i in m if pos_of.get(i) == p), key=lambda i: (-m[i], i))
            cut = alloc[p]["starters"] if kind == "flex" else alloc[p]["rostered"]
            keys += [k for k in order[max(0, cut - 1):cut + 1] if k not in keys]
    return keys


def _fill_weight(r) -> dict:
    """{player: share of the allocation mix whose fill set holds him} (VP-2.4 fill set per vertex)."""
    pos_of = {i: row["pos"] for i, row in r["rows"].items()}
    m = r["mean_ppg"]
    rank = {}
    for p in VR.POSITIONS:
        for n, i in enumerate(sorted((i for i in m if pos_of.get(i) == p), key=lambda i: (-m[i], i))):
            rank[i] = n
    mix = r.get("allocation_mix") or [{"weight": 1.0, "allocation": r["allocation"]}]
    return {i: sum(v["weight"] for v in mix if rank[i] <= v["allocation"][pos_of[i]]["rostered"])
            for i in rank}


def _imputed(r) -> set:
    """Players some chart prices only by estimate in this run."""
    return {i for src in (r.get("sources") or {}).values() if src.get("family") == "chart"
            for i, pl in (src.get("players") or {}).items() if isinstance(pl, dict) and pl.get("imputed")}


def worst_move(name: str, sigma: float) -> tuple[float, str, int, float, str]:
    """(largest other-player move, what moved it, runs, largest fill-set step, what moved it) for one setting.
    A fill-set step is a player some chart only estimates whose fill-set share changed (JEG-1336)."""
    global _INPUTS
    if _INPUTS is None:
        _INPUTS = _pinned_inputs()
    inp = _INPUTS
    saved = VR.SEAT_SIGMA
    VR.SEAT_SIGMA = sigma
    try:
        base, r0, sc = _values(inp, name)
        fill0, imp0 = _fill_weight(r0), _imputed(r0)
        worst, why, runs = 0.0, "", 0
        fill_worst, fill_why = 0.0, ""
        for k in _fringe(r0):
            src = next((s for s in VR.PROJECTIONS
                        if VR._finite((inp.players[k].get(VR.PPG_FIELD[s]) or {}).get(sc))), None)
            if src is None:
                continue
            rec = inp.players[k][VR.PPG_FIELD[src]]
            old = rec[sc]
            for d in (-PPG_STEP, PPG_STEP):
                rec[sc] = max(0.0, old + d)
                try:
                    v, r1, _ = _values(inp, name)
                finally:
                    rec[sc] = old
                runs += 1
                fill1, imputed = _fill_weight(r1), imp0 | _imputed(r1)
                for i, b in base.items():
                    if i == k or b is None or v.get(i) is None:
                        continue
                    mv = abs(v[i] - b)
                    if i in imputed and abs(fill1.get(i, 0.0) - fill0.get(i, 0.0)) > 1e-9:
                        if mv > fill_worst:
                            fill_worst, fill_why = mv, f"{k} {src} {d:+.0f} moved {i} across the fill cutoff"
                    elif mv > worst:
                        worst, why = mv, f"{k} {src} {d:+.0f} moved {i}"
        return worst, why, runs, fill_worst, fill_why
    finally:
        VR.SEAT_SIGMA = saved


def _boundary_crossing(sigma):
    """Fixed inputs, before/after a -1 PPG ESPN change to synthetic RB31.

    Each position has 80 players, declining 0.3 PPG per rank to a 0.1 floor.
    RB31 (key 231)
    starts at 14.0 mean PPG, just above WR28 (key 328) at 13.9. One source
    dropping by 1.0 moves RB31's three-source mean to 13 2/3, transferring
    a flex seat from RB to WR under the hard rule. The chart stays fixed.
    """
    pos_of, points = {}, {}
    tops = {"QB": 26, "RB": 23, "WR": 22, "TE": 18}
    for j, p in enumerate(VR.POSITIONS, 1):
        for rank in range(80):
            key = j * 100 + rank + 1
            pos_of[key] = p
            points[key] = max(0.1, tops[p] - 0.3 * rank)
    lg = LEAGUES["charlotte"]
    league = VR.League(teams=lg["teams"], slots=dict(lg["slots"]),
                       flex=lg["flex"], bench=lg["bench"])
    lineup = VR.resolve_lineup(VR.load_lineup_config())
    runs = []
    for delta in (0.0, -PPG_STEP):
        sources = {s: VR.SourceInput(s, "projection", dict(points)) for s in VR.PROJECTIONS}
        sources["espn"].values[231] += delta
        sources["cbs"] = VR.SourceInput("cbs", "chart", {i: 3 * v for i, v in points.items()})
        runs.append(VR.run_pipeline(league, sources, pos_of, list(sources),
                                    lineup=lineup, seat_sigma=sigma))
    return runs


def _other_player_moves(before, after):
    return {i: abs(after["rows"][i]["ddf"]["blended"]["value"] - row["ddf"]["blended"]["value"])
            for i, row in before["rows"].items() if i != 231
            and row["ddf"]["blended"]["value"] is not None
            and after["rows"][i]["ddf"]["blended"]["value"] is not None}


class FractionalSeatStability(unittest.TestCase):
    def test_the_pinned_snapshot_prices_players(self):
        # Guards the pin: a snapshot read on a day it is stale prices nobody, and then
        # every move is 0 and the bound passes on nothing.
        values, _r, _sc = _values(_pinned_inputs(), "charlotte")
        self.assertGreater(sum(v is not None for v in values.values()), 500)

    def test_no_other_player_moves_more_than_one(self):
        workers = max(1, min(len(SETTINGS), os.cpu_count() or 1))
        with ProcessPoolExecutor(max_workers=workers) as ex:
            out = dict(zip(SETTINGS, ex.map(worst_move, SETTINGS, [VR.SEAT_SIGMA] * len(SETTINGS))))
        bad = {n: o[:3] for n, o in out.items() if o[0] > BOUND}
        fill_bad = {n: o[3:] for n, o in out.items() if o[3] > FILL_STEP_BOUND}
        for n, (w, why, runs, _fw, _fwhy) in out.items():
            self.assertGreater(runs, 0, f"{n}: no fringe player had a projection to move")
        self.assertEqual(bad, {}, "a 1 PPG one-source change moved another player by more than "
                                  f"{BOUND} DDF Value: {bad}")
        self.assertEqual(fill_bad, {}, "a fill-set step (JEG-1336) went past "
                                       f"{FILL_STEP_BOUND} DDF Value: {fill_bad}")

    def test_hard_rule_fails_the_bound(self):
        before, after = _boundary_crossing(0.0)
        self.assertGreater(before["mean_ppg"][231], before["mean_ppg"][328])
        self.assertLess(after["mean_ppg"][231], after["mean_ppg"][328])
        self.assertEqual([r["allocation"]["RB"]["flex"] for r in (before, after)], [7, 6])
        self.assertEqual([r["allocation"]["WR"]["flex"] for r in (before, after)], [3, 4])
        moves = _other_player_moves(before, after)
        self.assertEqual(len(moves), 319, "the control must price every unchanged player")
        self.assertGreater(max(moves.values()), BOUND,
                           "the hard rule should break the bound at the fixed flex crossing")

    def test_fractional_rule_smooths_known_crossing(self):
        before, after = _boundary_crossing(VR.SEAT_SIGMA)
        moves = _other_player_moves(before, after)
        self.assertEqual(len(moves), 319, "the control must price every unchanged player")
        self.assertGreater(max(moves.values()), 0.0, "the perturbation must affect other players")
        self.assertLessEqual(max(moves.values()), BOUND,
                             "fractional seats must smooth the same crossing that breaks the hard rule")


if __name__ == "__main__":
    unittest.main()
