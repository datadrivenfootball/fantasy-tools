"""JEG-2190: a low Razzball number counts like any other (Jeremy, 2026-12-30, "B": change the 60% cutoff).

The real bake runs on the seven players of tests/test_jeg2098_hold_published.py, three of whom the old rule held:
  the bake      holds nobody, and prices the three on their own Razzball number
  the leg, the pulse   follow it, and keep an older bake's holds until the next bake, so the chart, the table and the
                pulse never disagree in between
  the engines   read "nobody held" as known. A player Razzball does not list still counts 0 (JEG-2081); a bake from
                before the field, and a saved week without a list, stay unknown (skipped)
Turning the hold back on (the old ratio) must give the old holds: tests/_razzball_hold.py and its users.

No dist, no browser, no network. About 2 s.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "pipelines"), str(REPO / "pipelines" / "lib"), str(REPO / "tests")]

import bake_players  # noqa: E402
import build_razzball_ddf_leg as leg  # noqa: E402
import value_reference as ref  # noqa: E402
from _razzball_hold import hold_on  # noqa: E402
from spec_reference import pipeline_live as live  # noqa: E402
from test_jeg1830_source_basis import SCORINGS, bake_rows  # noqa: E402
from tests import test_jeg2081_proj_implied_zero as implied  # noqa: E402
from tests import test_jeg2098_hold_published as published  # noqa: E402
from tests.test_jeg2063_ddf_projection_fallback import _node  # noqa: E402

PLAYERS, OLD_HOLDS, PULSE = published.PLAYERS, published.WANT, published.PULSE
UNLISTED = implied.HELD_ROW   # a well-valued player of the worked example, taken off p2's list
PAGE = r"""
const fs = require("fs");
const [model, widget, product, rowsJson] = process.argv.slice(1);
const V = require(model), rows = JSON.parse(rowsJson);
// The page copies each player into its own row: the field as those two files copy it.
const copied = [widget, product].map((f) => new Function("player", "return {" + /^\s*(rz_held: [^\n]*?),/m.exec(fs.readFileSync(f, "utf8"))[1] + "}"));
process.stdout.write(JSON.stringify([V.projectionHolds("razzball", rows),
  ...copied.map((of) => V.projectionHolds("razzball", rows.map((p) => ({player_key: p.player_key, ...of(p)}))))]));
"""


def js_holds(rows: list) -> list:
    """[raw rows (get-values), curve-widget.js's rows, product-data.js's rows]"""
    assets = REPO / "app" / "trade-value-chart" / "assets"
    out = subprocess.run([_node(), "-e", PAGE, *(str(assets / n) for n in ("value-model.js", "curve-widget.js", "product-data.js")),
                          json.dumps(rows)], capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise AssertionError(out.stderr[-1500:])
    return json.loads(out.stdout)


def reference_holds(rows: list):
    """Through the reference's own loader, which copies the rows too."""
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "players.json").write_text(json.dumps({"players": [{"pos": "WR", **r} for r in rows]}), encoding="utf-8")
        (Path(d) / "chart.json").write_text(json.dumps({"player_keys": {}, "sources": {}}), encoding="utf-8")
        return ref.projection_holds("razzball", ref.Inputs.load(Path(d) / "chart.json", Path(d) / "players.json").players)


class AlwaysCounts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = bake_rows(PLAYERS)
        cls.rows = {k: rows[k] for k in PLAYERS}
        with hold_on():
            rows = bake_rows(PLAYERS)
        cls.old = {k: rows[k] for k in PLAYERS}
        cls.stored = [published.razzball_row(k) for k in PLAYERS]

    def test_the_bake_holds_nobody(self):
        self.assertEqual(OLD_HOLDS, {k for k, r in self.old.items() if r.get("rz_held")})    # the rule would hold three
        for k, row in self.rows.items():
            self.assertEqual(dict(zip(SCORINGS, PLAYERS[k]["razzball"])), row["rz_ppg"], row["name"])
            self.assertIsNone(row["rz_held"])
            self.assertTrue(row["rz_complete"])

    def test_nothing_else_on_a_row_moves(self):
        rest = lambda row: {f: v for f, v in row.items() if f != "delta_rz_espn_ppg_demeaned"}   # against his position's mean
        for k in set(PLAYERS) - OLD_HOLDS:
            self.assertEqual(rest(self.old[k]), rest(self.rows[k]))
        for k in OLD_HOLDS:
            for field in ("espn_ppg", "espn_ros", "cbsros_ppg"):
                self.assertEqual(self.old[k].get(field), self.rows[k].get(field), (k, field))

    def test_a_negative_rate_is_no_hold(self):
        flat = lambda v: dict.fromkeys(SCORINGS, v)
        self.assertIsNone(bake_players.razzball_outlier_reason(flat(-0.2), flat(9.0), flat(9.0)))

    def test_the_leg_and_the_pulse_follow_the_players_file(self):
        """An older bake's holds stand until the next bake: the leg can be rebuilt without one."""
        for rows, want in ((self.rows, set()), (self.old, OLD_HOLDS)):
            self.assertEqual(want, {r["player_key"] for r in self.stored if leg.hold_reason(r, rows[r["player_key"]])})
            self.assertEqual(want, set(PULSE.chart_drops(self.stored, refs=rows)))

    def test_the_chart_is_never_a_fault_before_or_after_the_bake(self):
        lag = published.FirstRebuilds()
        lag.slug = {k: p["name"].lower() for k, p in PLAYERS.items()}
        for rows, on_chart in ((self.old, set(PLAYERS) - OLD_HOLDS), (self.rows, set(PLAYERS))):
            chart, held = lag.chart(rows)
            self.assertEqual(on_chart, set(PLAYERS) - held)
            result = lag.pulse(chart, rows)
            self.assertNotEqual("red", result["status"], result["summary"])


class NobodyHeldIsKnown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.new = list(bake_rows(PLAYERS).values())
        with hold_on():
            cls.held = list(bake_rows(PLAYERS).values())
        cls.before_the_field = [{k: v for k, v in r.items() if k != "rz_held"} for r in cls.new]

    def test_every_engine_reads_it_the_same(self):
        for name, rows, want in (("this bake", self.new, []), ("a bake with holds", self.held, sorted(OLD_HOLDS)),
                                 ("a bake before the field", self.before_the_field, None)):
            with self.subTest(name):
                got = [*js_holds(rows), reference_holds(rows), live.projection_holds({"players": rows}, "razzball")]
                self.assertEqual([want] * 5, [None if g is None else sorted(g) for g in got])

    def test_a_saved_week_stays_unknown_without_its_list(self):
        self.assertIsNone(ref.projection_holds("razzball", None))
        self.assertIsNone(ref.saved_week_holds("razzball", None))

    def test_an_unlisted_player_counts_0(self):
        """The worked example, p2 as Razzball: its holds are what each engine reads from the bake's own rows."""
        def value(held, engine):
            fx = implied._fixture(p2_held=held, drop=[UNLISTED])
            if engine == "js":
                return implied.run_js({"x": (implied.PROJS, [])}, fx)["x"]["rows"][UNLISTED]["projections"]
            return {"ref": implied.run_ref, "spec": implied.run_spec}[engine](fx, implied.PROJS, [])["rows"][UNLISTED]["projections"]
        reads = {"js": lambda rows: js_holds(rows)[1], "ref": reference_holds,
                 "spec": lambda rows: live.projection_holds({"players": rows}, "razzball")}
        for engine, holds in reads.items():
            with self.subTest(engine):
                counted, sources = value(holds(self.new), engine)
                skipped, alone = value(holds(self.before_the_field), engine)
                self.assertEqual((["p1", "p2"], ["p1"]), (sources, alone))
                self.assertGreater(skipped, 1)
                self.assertAlmostEqual(skipped / 2, counted, places=9)


if __name__ == "__main__":
    unittest.main()
