"""JEG-2109: an exact tie on projected points is broken the same way by the page and by the Python reference.

In a rehearsal of Wed 2026-12-30, Greg Dulcich (7.46, 7.725, 7.0) and Michael Mayer (7.91, 7.075, 7.2) both totalled
exactly 22.185 projected PPR points a game, at the last tight end spot VP-2.4 fills in for a chart. The page adds left to
right, sees a tie and takes the lower player number, Dulcich. Python 3.12's built-in sum() carries the rounding error
along and got 22.185000000000002 for Mayer, so value_reference.py took Mayer: FantasyCalc's value for Dulcich was 0.09 on
the page and 0 in the check, and the strict check (validate-base) would have stopped the publish.

The engine (value-model.js under node) and the reference run the same league here, with the tie at that spot.

Discrimination (python3.12): without value_reference.sum, test_the_tie_at_the_last_spot_goes_to_one_player and
test_many_ties_order_alike fail. Before Python 3.12 the two sums are the same and nothing can fail.
"""
from __future__ import annotations

import itertools
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))

import value_reference as R  # noqa: E402

VALUE_MODEL = ROOT / "app" / "trade-value-chart" / "assets" / "value-model.js"
DRIVER = ROOT / "tests" / "value_pipeline_driver.js"
PROJECTIONS = ("espn", "cbsros", "razzball")
DULCICH, MAYER = 890, 2000
TIE = {DULCICH: (7.46, 7.725, 7.0), MAYER: (7.91, 7.075, 7.2)}
# Two teams, one tight end each and no bench: two rostered, so VP-2.4 fills in three. The chart lists the two best and
# three below the tie, never the tied players.
OTHERS = {1: (12.0, 12.5, 12.2), 2: (10.0, 10.5, 10.2), 11: (5.0, 5.2, 5.1), 12: (4.0, 4.2, 4.1), 13: (3.0, 3.2, 3.1)}
CHART = {1: 40.0, 2: 30.0, 11: 9.0, 12: 6.0, 13: 3.0}
SETTING = {"teams": 2, "slots": {"QB": 0, "RB": 0, "WR": 0, "TE": 1}, "flex": 0, "superflex": 0, "bench_per_team": 0,
           "bench_share": 0.15, "flex_eligible": ["RB", "WR", "TE"]}


def projections(points: dict) -> dict:
    return {src: {i: v[n] for i, v in points.items()} for n, src in enumerate(PROJECTIONS)}


def engine(points: dict, chart: dict) -> dict:
    node = shutil.which("node")
    if node is None:
        if os.environ.get("RENDER_TESTS_REQUIRED") == "1":
            raise AssertionError("node is required (RENDER_TESTS_REQUIRED=1)")
        raise unittest.SkipTest("node not found")
    inputs = {k: {"family": "projection", "status": "included", "values": v} for k, v in projections(points).items()}
    inputs["fantasycalc"] = {"family": "chart", "status": "included", "values": chart}
    doc = {"setting": SETTING, "players": {i: {"pos": "TE", "name": str(i)} for i in points}, "inputs": inputs,
           "included": [*PROJECTIONS, "fantasycalc"]}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "league.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        out = subprocess.run([node, str(DRIVER), str(VALUE_MODEL), str(path)], capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise AssertionError(out.stderr[-2000:])
    return json.loads(out.stdout)


def reference(points: dict, chart: dict) -> dict:
    league = R.League(teams=SETTING["teams"], slots=dict(SETTING["slots"]), flex=0, superflex=0, bench=0,
                      bench_share=SETTING["bench_share"], flex_eligible=tuple(SETTING["flex_eligible"]))
    sources = {k: R.SourceInput(k, "projection", dict(v)) for k, v in projections(points).items()}
    sources["fantasycalc"] = R.SourceInput("fantasycalc", "chart", dict(chart))
    return R.run_pipeline(league, sources, {i: "TE" for i in points}, list(sources))


def ties(count: int) -> list:
    """`count` groups of players whose decimals add to the same total, in a different order or split."""
    rng, out = random.Random(2109), []
    while len(out) < count:
        a = [rng.randrange(3000, 9000) for _ in range(3)]      # thousandths of a point
        d = rng.randrange(5, 900, 5)
        out.append([tuple(x / 1000 for x in v) for v in (a, [a[0] + d, a[1] - d, a[2]], [a[0], a[1] + d, a[2] - d])])
    return out


class ValueReferenceTies(unittest.TestCase):
    def test_the_tie_at_the_last_spot_goes_to_one_player(self):
        points = {**OTHERS, **TIE}
        page, check = engine(points, CHART), reference(points, CHART)
        self.assertEqual(page["fill_sets"]["TE"], [1, 2, DULCICH])
        self.assertEqual(check["fill_sets"]["TE"], page["fill_sets"]["TE"])
        for i in TIE:
            self.assertAlmostEqual(check["rows"][i]["indexed"]["fantasycalc"],
                                   page["rows"][str(i)]["indexed"]["fantasycalc"], places=9, msg=str(i))
        self.assertGreater(check["rows"][DULCICH]["indexed"]["fantasycalc"], 1)
        self.assertEqual(check["rows"][MAYER]["indexed"]["fantasycalc"], 0)

    def test_many_ties_order_alike(self):
        """Every player on the same bits as the page, so every tie, order and cut is the page's."""
        points = {**OTHERS}
        for n, v in enumerate(itertools.chain.from_iterable(ties(200))):
            points[1000 + n] = v
        page, check = engine(points, CHART)["mean_ppg"], reference(points, CHART)["mean_ppg"]
        self.assertEqual({int(i): x for i, x in page.items()}, check)

    def test_sum_is_left_to_right(self):
        for v in TIE.values():
            self.assertEqual(R.sum(v), (v[0] + v[1]) + v[2])
        self.assertEqual(R.sum([]), 0)
        self.assertEqual(R.sum(x for x in (1, 2)), 3)


if __name__ == "__main__":
    unittest.main()
