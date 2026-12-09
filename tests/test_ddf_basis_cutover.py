"""JEG-1886: the projections cutover of DDF Value, off by default.

Jeremy, 2026-12-09 06:02 CT: "If the publishers stopped publishing, we should
cutover ddf to run off of the projections sources and put an announcement on
the page so folks know that".

On the worked example (two projections, five charts): with the cutover on,
the blended DDF Value equals the projections version in the browser
engine, the Python reference and the spec reference, and they agree; with it off (or absent),
the blended value is still the charts' mean (JEG-1073). The config ships off,
the published block says "charts", and the announcement goes only on engine
pages and only while the cutover is on.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "tests"))

import ddf_basis  # noqa: E402
from spec_reference import value_pipeline as vp  # noqa: E402
from spec_reference import worked_example as we  # noqa: E402
import value_reference as ref  # noqa: E402
from test_value_reference_worked_example import load, league_of, sources_of  # noqa: E402

ENGINE = ROOT / "app" / "trade-value-chart" / "assets" / "value-model.js"
TOL = 1e-6

ENGINE_RUN = r"""
const VM = require(process.argv[1]);
const doc = JSON.parse(require("fs").readFileSync(0, "utf8"));
const sources = {};
Object.entries(doc.fx.inputs).forEach(([k, s]) => {
  sources[k] = {family: s.family, status: s.status, values: s.values, label: k};
});
const included = Object.keys(sources).filter(k => sources[k].status === "included");
const input = {setting: doc.fx.setting, players: doc.fx.players, sources, included};
if (doc.basis !== null) input.ddfBasis = doc.basis;
const r = VM.runValuePipeline(input);
const rows = {};
Object.entries(r.rows).forEach(([k, row]) => {
  rows[k] = {blended: row.ddfByVersion.blended.value, charts: row.ddfByVersion.charts.value,
             projections: row.ddfByVersion.projections.value};
});
process.stdout.write(JSON.stringify({ddfBasis: r.ddfBasis === undefined ? null : r.ddfBasis, rows,
                                     ranking: r.defaultRanking.map(Number)}));
"""


def engine(fx, basis):
    proc = subprocess.run(["node", "-e", ENGINE_RUN, str(ENGINE)], input=json.dumps({"fx": fx, "basis": basis}),
                          capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


def reference(fx, basis):
    league = league_of(fx)
    if basis is not None:
        league.ddf_basis = basis
    pos_of = {int(i): p["pos"] for i, p in fx["players"].items()}
    included = [k for k, v in fx["inputs"].items() if v["status"] == "included"]
    res = ref.run_pipeline(league, sources_of(fx), pos_of, included)
    rows = {str(i): {name: r["ddf"][name]["value"] for name in ("blended", "charts", "projections")}
            for i, r in res["rows"].items()}
    return {"rows": rows, "ranking": list(res["default_ranking"])}


def spec(fx, basis):
    setting = vp.Setting.from_fixture(dict(fx["setting"]))
    if basis is not None:
        setting.ddf_basis = basis
    inp = we.fixture_inputs(fx)
    res = vp.run_week(setting, inp["pos_of"], inp["sources"], inp["included"], names=inp["names"])
    return {str(k): {"blended": r["ddf_blended"]["value"], "projections": r["ddf_projections"]["value"],
                     "charts": r["ddf_charts"]["value"]} for k, r in res["rows"].items()}


def close(a, b):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= TOL


class CutoverValues(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if shutil.which("node") is None:
            raise unittest.SkipTest("node not installed")
        cls.fx = load()

    def test_cutover_blended_is_the_projections_version_in_engine_and_reference(self):
        eng, py = engine(self.fx, "projections"), reference(self.fx, "projections")
        self.assertEqual(eng["ddfBasis"], "projections")
        moved = 0
        for key, row in eng["rows"].items():
            self.assertTrue(close(row["blended"], row["projections"]), (key, row))
            self.assertTrue(close(row["blended"], py["rows"][key]["blended"]), (key, row, py["rows"][key]))
            self.assertTrue(close(py["rows"][key]["blended"], py["rows"][key]["projections"]), key)
            if not close(row["blended"], row["charts"]):
                moved += 1
        self.assertGreater(moved, 0, "the cutover must change the blended value on this example")
        self.assertEqual(eng["ranking"], py["ranking"])
        sp = spec(self.fx, "projections")
        for key, row in eng["rows"].items():
            self.assertTrue(close(row["blended"], sp[key]["blended"]), (key, row, sp[key]))

    def test_off_or_absent_keeps_the_charts(self):
        for basis in (None, "charts", "something else"):
            eng = engine(self.fx, basis)
            self.assertIsNone(eng["ddfBasis"])
            for key, row in eng["rows"].items():
                self.assertTrue(close(row["blended"], row["charts"]), (basis, key, row))
        py = reference(self.fx, None)
        for key, row in py["rows"].items():
            self.assertTrue(close(row["blended"], row["charts"]), key)
        for key, row in spec(self.fx, None).items():
            self.assertTrue(close(row["blended"], row["charts"]), key)

    def test_reference_reads_the_published_block(self):
        inp = ref.Inputs({"sources": {}, "ddf_basis": {"basis": "projections"}}, {}, {}, None)
        self.assertEqual(inp.ddf_basis, "projections")
        inp = ref.Inputs({"sources": {}, "ddf_basis": {"basis": "charts"}}, {}, {}, None)
        self.assertEqual(inp.ddf_basis, "charts")


class CutoverConfig(unittest.TestCase):
    def test_shipped_config_is_off(self):
        cfg = ddf_basis.load_config()
        self.assertIs(cfg["projections_cutover"], False, "turn on only with Jeremy's yes")
        self.assertEqual(ddf_basis.published_block(cfg),
                         {"basis": "charts", "stopped_publishers": [], "headline": None, "announcement": None})

    def test_cutover_needs_named_publishers_and_text(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            path.write_text(json.dumps({"projections_cutover": True, "stopped_publishers": [], "announcement": "x"}))
            with self.assertRaises(ValueError):
                ddf_basis.load_config(path)
            path.write_text(json.dumps({"projections_cutover": True, "stopped_publishers": ["espn"],
                                        "headline": "h", "announcement": "x"}))
            with self.assertRaises(ValueError):
                ddf_basis.load_config(path)
            path.write_text(json.dumps({"projections_cutover": True, "stopped_publishers": ["usatoday"],
                                        "announcement": "x"}))
            with self.assertRaises(ValueError):
                ddf_basis.load_config(path)

    def test_announcement_names_each_stopped_publisher(self):
        cfg = ddf_basis.load_config()
        labels = {"fantasypros": "FantasyPros", "usatoday": "USA Today", "cbs": "CBS", "fantasycalc": "FantasyCalc"}
        for key in cfg["stopped_publishers"]:
            self.assertIn(labels[key], cfg["announcement"])


class CutoverNotice(unittest.TestCase):
    ENGINE_PAGE = '<html><head></head><body class="x"><script src="assets/curve-widget.js?v=1" defer></script></body></html>'
    OTHER_PAGE = "<html><head></head><body><p>Learn</p></body></html>"

    def test_notice_on_engine_pages_only_and_removed_when_off(self):
        on = {"projections_cutover": True, "stopped_publishers": ["usatoday"], "headline": "Switched.",
              "announcement": "USA Today <stopped>."}
        off = {**on, "projections_cutover": False}
        with tempfile.TemporaryDirectory() as d:
            dist = Path(d)
            (dist / "values.html").write_text(self.ENGINE_PAGE)
            (dist / "about.html").write_text(self.OTHER_PAGE)
            self.assertEqual(ddf_basis.apply_notice(dist, on), ["values.html"])
            page = (dist / "values.html").read_text()
            self.assertIn('<body class="x"><div class="ddf-basis-notice" role="status"', page)
            self.assertIn("<strong", page)
            self.assertIn("Switched.</strong> USA Today &lt;stopped&gt;.", page)
            self.assertEqual(ddf_basis.apply_notice(dist, on), [], "applying twice adds one notice")
            self.assertEqual(page.count("ddf-basis-notice"), 1)
            self.assertEqual((dist / "about.html").read_text(), self.OTHER_PAGE)
            self.assertEqual(ddf_basis.apply_notice(dist, off), ["values.html"])
            self.assertEqual((dist / "values.html").read_text(), self.ENGINE_PAGE)


if __name__ == "__main__":
    unittest.main()
