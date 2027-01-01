"""JEG-2109: an exact tie on projected points is broken the same way by the page and by the Python reference.

In a rehearsal of Wed 2026-12-30, Greg Dulcich (7.46, 7.725, 7.0) and Michael Mayer (7.91, 7.075, 7.2) both totalled
exactly 22.185 projected PPR points a game, at the last tight end spot VP-2.4 fills in for a chart. The page adds left to
right, sees a tie and takes the lower player number, Dulcich. Python 3.12's built-in sum() carries the rounding error
along and got 22.185000000000002 for Mayer, so value_reference.py took Mayer: FantasyCalc's value for Dulcich was 0.09 on
the page and 0 in the check, and the strict check (validate-base) would have stopped the publish.

The engine (value-model.js under node) and the reference run the same league here, with the tie at that spot.

JEG-2255: the same for the trade charts' spread (ES-15.3 ranks players by their mean over the charts) and for the sums in
lib/fractional_seats.py and lib/roster_convention.py. `statistics.mean` is exact until one rounding at the end. Over two
charts that is the page's mean to the last bit; from three charts on it can differ, so the planted tie needs three.

Discrimination (python3.12): without value_reference.sum, test_the_tie_at_the_last_spot_goes_to_one_player and
test_many_ties_order_alike fail. With `statistics` back in chart_sigma, test_a_chart_tie_at_the_band_edge_goes_to_one_player
and test_chart_spread_is_the_pages_to_the_last_bit fail. With the built-in sum() back in either lib file, its test in
SeatSums fails. Before Python 3.12 the two sums are the same, and only the `statistics` cases can fail.
"""
from __future__ import annotations

import itertools
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))

import value_reference as R  # noqa: E402
from lib import fractional_seats as FS, roster_convention as RC  # noqa: E402

VALUE_MODEL = ROOT / "app" / "trade-value-chart" / "assets" / "value-model.js"
DRIVER = ROOT / "tests" / "value_pipeline_driver.js"
PROJECTIONS = ("espn", "cbsros", "razzball")
DULCICH, MAYER = 890, 1382
TIE = {DULCICH: (7.46, 7.725, 7.0), MAYER: (7.91, 7.075, 7.2)}
# Two teams, one tight end each and no bench: two rostered, so VP-2.4 fills in three. The chart lists the two best and
# three below the tie, never the tied players.
OTHERS = {1: (12.0, 12.5, 12.2), 2: (10.0, 10.5, 10.2), 11: (5.0, 5.2, 5.1), 12: (4.0, 4.2, 4.1), 13: (3.0, 3.2, 3.1)}
CHART = {"fantasycalc": {1: 40.0, 2: 30.0, 11: 9.0, 12: 6.0, 13: 3.0}}
SETTING = {"teams": 2, "slots": {"QB": 0, "RB": 0, "WR": 0, "TE": 1}, "flex": 0, "superflex": 0, "bench_per_team": 0,
           "bench_share": 0.15, "flex_eligible": ["RB", "WR", "TE"]}
ASSETS = VALUE_MODEL.parent
# Three charts with the same total, so one common scale. 890 and 1382 both total 73.7, with different spreads. Three teams,
# one tight end each: the spread is the median over ranks 2 and 3, and the tie is at ranks 3 and 4. Page order of charts.
CHARTS = {"fantasycalc": {1: 60.0, 2: 45.0, 890: 23.9, 1382: 29.7, 11: 10.0, 12: 6.0},
          "usatoday": {1: 65.0, 2: 47.0, 890: 26.2, 1382: 20.4, 11: 11.0, 12: 5.0},
          "cbs": {1: 65.4, 2: 46.0, 890: 23.6, 1382: 23.6, 11: 10.5, 12: 5.5}}
CHART_POINTS = {1: (12.0, 12.5, 12.2), 2: (10.0, 10.5, 10.2), 890: (8.1, 8.3, 8.2), 1382: (7.9, 7.7, 7.8),
                11: (5.0, 5.2, 5.1), 12: (4.0, 4.2, 4.1)}
LINEUP = {"bye": 0.08, "projection_confidence": 1.5,
          "positions": {p: {"m": 0.15, "sigma_rel": 0.3, "sigma_floor": 0.65} for p in R.POSITIONS}}


def projections(points: dict) -> dict:
    return {src: {i: v[n] for i, v in points.items()} for n, src in enumerate(PROJECTIONS)}


def run_node(*args: str) -> dict:
    node = shutil.which("node")
    if node is None:
        if os.environ.get("RENDER_TESTS_REQUIRED") == "1":
            raise AssertionError("node is required (RENDER_TESTS_REQUIRED=1)")
        raise unittest.SkipTest("node not found")
    out = subprocess.run([node, *args], capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise AssertionError(out.stderr[-2000:])
    return json.loads(out.stdout)


def engine(points: dict, charts: dict, teams: int = 2, lineup: dict | None = None) -> dict:
    inputs = {k: {"family": "projection", "status": "included", "values": v} for k, v in projections(points).items()}
    inputs.update({k: {"family": "chart", "status": "included", "values": v} for k, v in charts.items()})
    doc = {"setting": {**SETTING, "teams": teams}, "players": {i: {"pos": "TE", "name": str(i)} for i in points},
           "inputs": inputs, "included": [*PROJECTIONS, *charts], "es": {"lineup": lineup}}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "league.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        return run_node(str(DRIVER), str(VALUE_MODEL), str(path), *(["--variant", "es"] if lineup else []))


def reference(points: dict, charts: dict, teams: int = 2, lineup: dict | None = None) -> dict:
    league = R.League(teams=teams, slots=dict(SETTING["slots"]), flex=0, superflex=0, bench=0,
                      bench_share=SETTING["bench_share"], flex_eligible=tuple(SETTING["flex_eligible"]))
    sources = {k: R.SourceInput(k, "projection", dict(v)) for k, v in projections(points).items()}
    sources.update({k: R.SourceInput(k, "chart", dict(charts[k])) for k in R.SOURCES if k in charts})
    return R.run_pipeline(league, sources, {i: "TE" for i in points}, [k for k in R.SOURCES if k in sources], lineup=lineup)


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

    def assert_chart_values_match(self, page: dict, check: dict, charts: dict):
        self.assertEqual(check["chart_sigma"]["TE"]["sigma_rel"], page["chart_sigma"]["TE"])
        for k in charts:
            for i in CHART_POINTS:
                self.assertAlmostEqual(check["sources"][k]["players"][i]["adjusted"],
                                       page["sources"][k]["players"][str(i)]["adjusted"], places=9, msg=f"{k} {i}")

    def check_chart_tie(self, charts: dict):
        """The band is player 2 and, of the tied two, the lower number. Mayer's own spread is over three times as wide."""
        def rel(i):
            xs = [v[i] for v in charts.values()]
            return statistics.stdev(xs) / statistics.mean(xs)
        page = engine(CHART_POINTS, charts, teams=3, lineup=LINEUP)
        self.assertAlmostEqual(page["chart_sigma"]["TE"], (rel(2) + rel(DULCICH)) / 2, places=9)
        self.assertGreater(rel(MAYER), 3 * rel(DULCICH))
        self.assert_chart_values_match(page, reference(CHART_POINTS, charts, teams=3, lineup=LINEUP), charts)

    def test_a_chart_tie_at_the_band_edge_goes_to_one_player(self):
        self.check_chart_tie(CHARTS)

    def test_a_chart_tie_over_two_charts_goes_to_one_player(self):
        """Two live charts, tied at 50.1. Passed before JEG-2255 too: a mean of two rounds the same either way."""
        self.check_chart_tie({k: CHARTS[k] for k in ("fantasycalc", "usatoday")})

    def test_chart_spread_is_the_pages_to_the_last_bit(self):
        """Random values on two to four charts, in the page's chart order on one side and the reference's on the other."""
        rng, page_order = random.Random(2255), ("fantasycalc", "usatoday", "fantasypros", "cbs")
        for trial in range(12):
            charts = {k: {i: round(x * rng.uniform(0.7, 1.3), 1) for i, x in CHARTS["cbs"].items()}
                      for k in page_order[:2 + trial % 3]}
            page = engine(CHART_POINTS, charts, teams=3, lineup=LINEUP)
            self.assert_chart_values_match(page, reference(CHART_POINTS, charts, teams=3, lineup=LINEUP), charts)


SUMS_JS = """
const F = require(process.argv[1] + "/fractional-seats.js");
const {RosterConvention: C} = require(process.argv[1] + "/roster-convention.js");
const d = JSON.parse(process.argv[2]);
process.stdout.write(JSON.stringify({
  decompose: d.fracs.map(f => F.decompose(f)), expected: d.mixes.map(m => F.expectedCounts(m)),
  band: d.bands.map(v => C.waiverBandLine(v, 5))}));
"""


class SeatSums(unittest.TestCase):
    """JEG-2255: lib/fractional_seats.py and lib/roster_convention.py on the same bits as their page files. (soft_select and
    allocation_mix also go through an error function that differs in the last bit, so they are checked on `sum` itself.)"""

    @classmethod
    def setUpClass(cls):
        rng = random.Random(2255)
        cls.fracs = []
        for _ in range(200):
            a, b, c = (rng.uniform(0.0, 9.0) for _ in range(3))
            cls.fracs.append({"QB": a, "RB": b, "WR": c, "TE": 40.0 - a - b - c})
        fields = ("dedicated", "superflex", "flex", "bench", "starters", "rostered")
        cls.mixes = [[[rng.random() / 7, {p: {f: rng.randrange(1, 60) for f in fields} for p in R.POSITIONS}]
                      for _ in range(7)] for _ in range(20)]
        cls.bands = [sorted((round(rng.uniform(3.0, 9.0), 3) for _ in range(12)), reverse=True) for _ in range(200)]
        cls.page = run_node("-e", SUMS_JS, str(ASSETS), json.dumps({"fracs": cls.fracs, "mixes": cls.mixes, "bands": cls.bands}))

    def test_fractional_seats(self):
        self.assertEqual([[[w, a] for w, a in FS.decompose(f)] for f in self.fracs], self.page["decompose"])
        self.assertEqual([FS.expected_counts(m) for m in self.mixes], self.page["expected"])
        for v in TIE.values():
            self.assertEqual(FS.sum(v), (v[0] + v[1]) + v[2])

    def test_waiver_band(self):
        self.assertEqual([RC.waiver_band_line(v, 5) for v in self.bands], self.page["band"])


if __name__ == "__main__":
    unittest.main()
