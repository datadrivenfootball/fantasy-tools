"""JEG-2081: DDF Value's projection average counts an unlisted projection as 0, as charts do.

Jeremy, 2026-12-22, asked "Should DDF Value's projection average also count an unlisted projection as 0?": "Count it
as 0 (Recommended)". In the projections version (and so the blended one in a JEG-2063 projections week) a current, not
hidden projection that prices the player's position but does not list him counts 0, the implied 0 a chart already
gets (VP-6.2). "Prices the position" is the charts' test: the source lists at least one player there (method is not
"no_players"). The row's own value for that source stays null.

A projection that has a number for him which we hold back (Razzball's rz_held, JEG-555, JEG-611: "never filled, never
zero") is not unlisted: it is skipped, out of the sum and the count. Each projection source says which in `held`
(value-model.js projectionHolds, tested in tests/test_jeg1992_vaw_basis.py); held null = unknown = skipped.

On the worked-example fixture (p2 does not list player 207) the three implementations, value-model.js under node,
pipelines/value_reference.py and pipelines/spec_reference/value_pipeline.py, must agree on the projections version's
value and sources, and a variant where p2 lists no TE checks that a source not pricing a position is still left out.
Against BASE_COMMIT (#2725's head, before this change) every result field but the projections version is byte-equal in
a charts week: the charts family does not move. In a projections week the blended version moves, and so do Indexed
(VP-6.4) and the bench-share readout (ES-14), which are read off it.

No dist and no browser: node runs the sources directly.
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "pipelines"))

import value_reference as ref  # noqa: E402
from spec_reference import value_pipeline as sp  # noqa: E402
from spec_reference import worked_example as we  # noqa: E402
from tests.test_jeg2063_ddf_projection_fallback import _node  # noqa: E402

VALUE_MODEL = REPO / "app" / "trade-value-chart" / "assets" / "value-model.js"
FIXTURE = REPO / "tests" / "fixtures" / "value_pipeline_worked_example.json"
# The engine before JEG-2081: #2725's head (claude/jeg-2079-vaw-held-charts) when the branch was cut.
BASE_COMMIT = "475330a98"
TOL = 1e-9
PROJS = ["p1", "p2"]
SHARES = ("QB", "RB", "WR", "TE", "overall")
CHARTS = ["c1", "c2", "c4", "c5"]
UNLISTED = "207"   # the fixture's one player p2 does not list

# name -> (included, hidden)
SCENARIOS = {
    "0 current": (PROJS, []),
    "1 current": (PROJS + ["c1"], []),
    "2 current": (PROJS + ["c1", "c2"], []),
    "4 current": (PROJS + CHARTS, []),
    "1 current, p2 on a red hold": (PROJS + ["c1"], ["p2"]),
    "3 in I, 1 on a red hold": (PROJS + ["c1", "c2", "c4"], ["c4"]),
}

JS_RUN = r"""
const fs = require("fs");
const [modelPath, fixturePath, casesJson] = process.argv.slice(1);
const VM = require(modelPath);
const doc = JSON.parse(fs.readFileSync(fixturePath, "utf8"));
const cases = JSON.parse(casesJson);
const setting = Object.assign({}, doc.setting, {promotion_model: false, flex_bench_seats: false});
const out = {};
for (const [name, c] of Object.entries(cases)) {
  const sources = {};
  Object.entries(doc.inputs).forEach(([k, s]) => { sources[k] = {family: s.family, status: s.status, values: s.values, label: k, held: s.held}; });
  const res = VM.runValuePipeline({setting, players: doc.players, sources, included: c.included, hidden: c.hidden,
    compositeInputs: c.selection});
  const rows = {};
  Object.entries(res.rows).forEach(([k, r]) => {
    const v = r.ddfByVersion;
    rows[k] = {pos: r.pos, adjusted: r.adjusted, projections: [v.projections.value, v.projections.sources],
      charts: [v.charts.value, v.charts.sources], blended: [v.blended.value, v.blended.sources]};
  });
  const share = {};
  ["QB", "RB", "WR", "TE", "overall"].forEach((p) => { share[p] = res.benchShare ? res.benchShare[p] : null; });
  const indexed = {};
  Object.entries(res.indexed).forEach(([k, x]) => { indexed[k] = [x.factor, x.ddfTotal, x.nativeTotal]; });
  out[name] = {basis: res.ddfBasis, rows, share, indexed};
}
process.stdout.write(JSON.stringify(out));
"""

JS_BASE_EQUAL = r"""
const fs = require("fs");
const [newPath, basePath, fixturePath, casesJson] = process.argv.slice(1);
const NEW = require(newPath), BASE = require(basePath);
const doc = JSON.parse(fs.readFileSync(fixturePath, "utf8"));
const cases = JSON.parse(casesJson);
const out = {};
for (const [name, c] of Object.entries(cases)) {
  for (const flags of [{promotion_model: false, flex_bench_seats: false}, {}]) {
    for (const basisConfig of [null, {mode: "blend", weights: {p1: 60, p2: 40, c1: 50}}]) {
      const input = () => {
        const sources = {};
        Object.entries(doc.inputs).forEach(([k, s]) => { sources[k] = {family: s.family, status: s.status, values: s.values, label: k,
          held: s.family === "projection" ? [] : undefined}; });
        return {setting: Object.assign({}, doc.setting, flags), players: doc.players, sources, included: c.included,
          hidden: c.hidden, basisConfig};
      };
      const a = NEW.runValuePipeline(input()), b = BASE.runValuePipeline(input());
      // Every field that differs, as a path with player, source and position keys starred.
      const moved = new Set();
      const walk = (x, y, path) => {
        if (JSON.stringify(x) === JSON.stringify(y)) return;
        if (x && y && typeof x === "object" && typeof y === "object" && !Array.isArray(x)) {
          new Set([...Object.keys(x), ...Object.keys(y)]).forEach((k) => walk(x[k], y[k],
            path.concat(/^\d+$/.test(k) || doc.inputs[k] ? "*" : k)));
        } else moved.add(path.join("."));
      };
      walk(a, b, []);
      out[name + " " + JSON.stringify(flags) + " " + JSON.stringify(basisConfig)] = {basis: a.ddfBasis, custom: !!basisConfig,
        moved: [...moved].sort(), charts: c.included.some((k) => doc.inputs[k].family === "chart")};
    }
  }
}
process.stdout.write(JSON.stringify(out));
"""


def _cases(scenarios: dict) -> str:
    """name -> (included, hidden[, selection])"""
    return json.dumps({n: {"included": s[0], "hidden": s[1], "selection": s[2] if len(s) > 2 else None}
                       for n, s in scenarios.items()})


HELD_ROW = "202"   # p2's list drops him in the held scenarios, next to UNLISTED


def _fixture(no_te_for: str | None = None, p2_held=(), drop=(), third: bool = False) -> dict:
    """The worked example with both projections' holds given: p1's none, p2's = p2_held (None = unknown). drop: more
    players p2 does not list. third: a projection p3 (no holds) that lists p1's players but HELD_ROW."""
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    fx["inputs"]["p1"]["held"] = []
    fx["inputs"]["p2"]["held"] = None if p2_held is None else [int(k) for k in p2_held]
    for k in drop:
        del fx["inputs"]["p2"]["values"][k]
    if third:
        vals = {k: v for k, v in fx["inputs"]["p1"]["values"].items() if k != HELD_ROW}
        fx["inputs"]["p3"] = {"family": "projection", "status": "included", "held": [], "values": vals}
    if no_te_for:
        vals = fx["inputs"][no_te_for]["values"]
        for k in [k for k in vals if fx["players"][k]["pos"] == "TE"]:
            del vals[k]
    return fx


def run_js(scenarios: dict, fx: dict) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "fixture.json"
        path.write_text(json.dumps(fx), encoding="utf-8")
        proc = subprocess.run([_node(), "-e", JS_RUN, str(VALUE_MODEL), str(path), _cases(scenarios)],
                              capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


def run_ref(fx: dict, included: list, hidden: list) -> dict:
    s = fx["setting"]
    league = ref.League(teams=s["teams"], slots=dict(s["slots"]), flex=s["flex"], superflex=s["superflex"],
                        bench=s["bench_per_team"], bench_share=s["bench_share"],
                        flex_eligible=tuple(s["flex_eligible"]), seat_sigma=s.get("seat_sigma"),
                        pie_basis=s.get("pie_basis") or ref.DEFAULT_PIE_BASIS)
    sources = {k: ref.SourceInput(k, v["family"], {int(i): float(x) for i, x in v["values"].items()},
                                  held=None if v.get("held") is None else frozenset(v["held"]))
               for k, v in fx["inputs"].items()}
    pos_of = {int(i): p["pos"] for i, p in fx["players"].items()}
    res = ref.run_pipeline(league, sources, pos_of, included, hidden=set(hidden), promotion_model=False,
                           flex_bench_seats=False)
    return {"basis": res["ddf_basis"],
            "share": {p: (res["bench_share_readout"] or {}).get(p) for p in SHARES},
            "indexed": {s: [x["factor"], x["ddf_total"], x["native_total"]] for s, x in res["indexed"].items()},
            "rows": {str(k): {v: [r["ddf"][v]["value"], r["ddf"][v]["sources"]]
                              for v in ("projections", "charts", "blended")} for k, r in res["rows"].items()}}


def run_spec(fx: dict, included: list, hidden: list) -> dict:
    inp = we.fixture_inputs(fx)
    for k, v in fx["inputs"].items():
        inp["sources"][k]["held"] = v.get("held")
    setting = sp.Setting.from_fixture(copy.deepcopy(fx["setting"]))
    res = sp.run_week(setting, inp["pos_of"], inp["sources"], included, names=inp["names"], hidden=hidden,
                      promotion_model=False, flex_bench_seats=False)
    return {"basis": res["ddf_basis"],
            "share": {p: (res["bench_share_readout"] or {}).get(p) for p in SHARES},
            "indexed": {s: [x["factor"], x["ddf_total"], x["native_total"]] for s, x in res["indexed"].items()},
            "rows": {str(k): {v: [r["ddf_" + v]["value"], r["ddf_" + v]["sources"]]
                              for v in ("projections", "charts", "blended")} for k, r in res["rows"].items()}}


def _close(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= TOL * max(1.0, abs(a), abs(b))


class ParityAndRule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fx = _fixture()
        cls.fx_no_te = _fixture(no_te_for="p2")
        cls.js = run_js(SCENARIOS, cls.fx)
        cls.js_no_te = run_js(SCENARIOS, cls.fx_no_te)

    def _three_way(self, js: dict, fx: dict, scenarios: dict = SCENARIOS):
        for name, (inc, hid) in scenarios.items():
            rf, spc = run_ref(fx, inc, hid), run_spec(fx, inc, hid)
            with self.subTest(name):
                self.assertEqual(js[name]["basis"], rf["basis"])
                self.assertEqual(js[name]["basis"], spc["basis"])
                self.assertEqual(set(js[name]["rows"]), set(rf["rows"]))
                self.assertEqual(set(js[name]["rows"]), set(spc["rows"]))
                for other in (rf, spc):   # VP-6.4 and ES-14 are read off DDF Value, implied zeros and holds included
                    for p in SHARES:
                        self.assertTrue(_close(js[name]["share"][p], other["share"][p]),
                                        (name, p, js[name]["share"][p], other["share"][p]))
                    self.assertEqual(set(js[name]["indexed"]), set(other["indexed"]))
                    for s, x in js[name]["indexed"].items():
                        for mine, theirs in zip(x, other["indexed"][s]):
                            self.assertTrue(_close(mine, theirs), (name, s, x, other["indexed"][s]))
                for k, row in js[name]["rows"].items():
                    for version in ("projections", "charts", "blended"):
                        jv, js_src = row[version]
                        for other in (rf["rows"][k][version], spc["rows"][k][version]):
                            self.assertEqual(js_src, other[1], (name, k, version))
                            self.assertTrue(_close(jv, other[0]), (name, k, version, jv, other[0]))

    def test_three_implementations_agree(self):
        self._three_way(self.js, self.fx)

    def test_three_implementations_agree_when_a_projection_prices_no_te(self):
        self._three_way(self.js_no_te, self.fx_no_te)

    def test_unlisted_projection_counts_zero(self):
        for name in ("0 current", "1 current", "4 current"):
            row = self.js[name]["rows"][UNLISTED]
            with self.subTest(name):
                self.assertIsNone(row["adjusted"]["p2"])   # the row value stays null (VP-6.2)
                value, used = row["projections"]
                self.assertEqual(used, PROJS)
                self.assertEqual(value, (row["adjusted"]["p1"] + 0) / 2)
                if self.js[name]["basis"] == "projections":
                    self.assertEqual(row["blended"], row["projections"])

    def test_every_row_counts_every_pricing_projection(self):
        for name, (inc, hid) in SCENARIOS.items():
            want = [p for p in PROJS if p in inc and p not in hid]
            with self.subTest(name):
                for k, row in self.js[name]["rows"].items():
                    self.assertEqual(row["projections"][1], want, k)

    def test_indexed_and_bench_share_count_the_zero(self):
        # p2 also does not list HELD_ROW, whom p1 prices above 0. Unlisted: his DDF Value halves, so does his part of
        # the Indexed total. Held (or unknown): p2 is skipped and the total is larger. All three agree each time.
        sc = {"1 current": SCENARIOS["1 current"]}
        total = {}
        for label, held in (("unlisted", ()), ("held", [HELD_ROW]), ("unknown", None)):
            fx = _fixture(p2_held=held, drop=[HELD_ROW])
            js = run_js(sc, fx)
            self._three_way(js, fx, sc)
            total[label] = js["1 current"]["indexed"]["c1"][1]
            rows, listed = js["1 current"]["rows"], fx["inputs"]["c1"]["values"]
            self.assertTrue(_close(total[label], sum(rows[k]["blended"][0] for k in listed if k in rows)), label)
        p1 = js["1 current"]["rows"][HELD_ROW]["adjusted"]["p1"]
        self.assertGreater(p1, 0)
        self.assertIn(HELD_ROW, fx["inputs"]["c1"]["values"])
        self.assertTrue(_close(total["held"] - total["unlisted"], p1 / 2))
        self.assertEqual(total["held"], total["unknown"])

    def test_indexed_basis_ignores_the_selection(self):
        # VP-6.4: a blend selection that leaves p2 out does not change the basis, p2's implied zeros included.
        fx = _fixture(drop=[HELD_ROW])
        inc, hid = SCENARIOS["1 current"]
        plain = run_js({"x": (inc, hid)}, fx)["x"]
        picked = run_js({"x": (inc, hid, ["p1", "c1"])}, fx)["x"]
        self.assertEqual(plain["indexed"], picked["indexed"])
        self.assertEqual(plain["share"], picked["share"])
        self.assertNotEqual(plain["rows"][HELD_ROW]["blended"], picked["rows"][HELD_ROW]["blended"])

    def test_hidden_projection_does_not_count(self):
        row = self.js["1 current, p2 on a red hold"]["rows"][UNLISTED]
        self.assertEqual(row["projections"][1], ["p1"])
        self.assertEqual(row["projections"][0], row["adjusted"]["p1"])

    def test_a_projection_that_prices_no_te_is_left_out(self):
        for name, (inc, hid) in SCENARIOS.items():
            want = [p for p in PROJS if p in inc and p not in hid]
            with self.subTest(name):
                tes = [r for r in self.js_no_te[name]["rows"].values() if r["pos"] == "TE"]
                self.assertTrue(tes)
                for r in tes:
                    self.assertEqual(r["projections"][1], [p for p in want if p != "p2"])
                    self.assertIsNone(r["adjusted"]["p2"])
                others = [r for r in self.js_no_te[name]["rows"].values() if r["pos"] != "TE"]
                self.assertTrue(all(r["projections"][1] == want for r in others))


class HeldIsSkipped(ParityAndRule):
    """Held, unlisted and both on one player, on every scenario, in the three implementations."""

    @classmethod
    def setUpClass(cls):
        cls.fx = _fixture(p2_held=[HELD_ROW], drop=[HELD_ROW])
        cls.js = run_js(SCENARIOS, cls.fx)

    test_three_implementations_agree_when_a_projection_prices_no_te = None
    test_every_row_counts_every_pricing_projection = None
    test_a_projection_that_prices_no_te_is_left_out = None

    def test_held_projection_is_skipped(self):
        for name in ("0 current", "1 current", "4 current"):
            row = self.js[name]["rows"][HELD_ROW]
            with self.subTest(name):
                self.assertIsNone(row["adjusted"]["p2"])
                self.assertGreater(row["adjusted"]["p1"], 0)
                self.assertEqual(row["projections"], [row["adjusted"]["p1"], ["p1"]])

    def test_held_and_unlisted_on_one_player(self):
        # p2 holds him, p3 does not list him, p1 does: p1 and one 0, over 2.
        fx = _fixture(p2_held=[HELD_ROW], drop=[HELD_ROW], third=True)
        sc = {"0 current": (PROJS + ["p3"], []), "1 current": (PROJS + ["p3", "c1"], [])}
        js = run_js(sc, fx)
        self._three_way(js, fx, sc)
        for name in sc:
            row = js[name]["rows"][HELD_ROW]
            self.assertEqual(row["projections"], [(row["adjusted"]["p1"] + 0) / 2, ["p1", "p3"]])
            self.assertEqual(js[name]["rows"][UNLISTED]["projections"][1], ["p1", "p2", "p3"])   # p2's 0

    def test_unknown_holds_skip(self):
        fx = _fixture(p2_held=None, drop=[HELD_ROW])
        js = run_js(SCENARIOS, fx)
        self._three_way(js, fx)
        for k in (HELD_ROW, UNLISTED):
            row = js["0 current"]["rows"][k]
            self.assertEqual(row["projections"], [row["adjusted"]["p1"], ["p1"]])


class ChartsFamilyByteUnchanged(unittest.TestCase):
    def test_against_base(self):
        _node()
        base = subprocess.run(["git", "-C", str(REPO), "show", f"{BASE_COMMIT}:app/trade-value-chart/assets/value-model.js"],
                              capture_output=True, text=True)
        if base.returncode != 0:
            self.skipTest(f"base commit {BASE_COMMIT} not in this clone")
        with tempfile.TemporaryDirectory() as tmp:
            base_path, fx_path = Path(tmp) / "value-model-base.js", Path(tmp) / "fixture.json"
            base_path.write_text(base.stdout, encoding="utf-8")
            fx_path.write_text(json.dumps(_fixture(drop=[HELD_ROW])), encoding="utf-8")
            proc = subprocess.run([_node(), "-e", JS_BASE_EQUAL, str(VALUE_MODEL), str(base_path), str(fx_path),
                                   _cases(SCENARIOS)], capture_output=True, text=True, timeout=180)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        got = json.loads(proc.stdout)
        self.assertEqual(len(got), 4 * len(SCENARIOS))
        indexed = 0
        for name, r in got.items():
            with self.subTest(name):
                outside = [m for m in r["moved"] if not m.startswith("rows.*.ddfByVersion.projections.")]
                if r["basis"] == "charts" or r["custom"]:
                    self.assertEqual(outside, [])   # the charts family and a reader's basis: nothing else moves
                    continue
                if "p2 on a red hold" in name:
                    self.assertEqual(outside, [])   # the one projection with an unlisted player is hidden
                    continue
                # Until 2026-12-23 this test also required Indexed and the bench-share readout not to move here. That
                # was wrong: in a projections week DDF Value is the projections version, and both are read off DDF
                # Value (VP-6.4, ES-14), so they must move with it or Indexed no longer sums to DDF Value.
                follows = ("rows.*.ddfByVersion.blended.", "rows.*.indexed.", "indexed.", "sources.*.indexedFactor",
                           "benchShare.", "rows.*.tier", "defaultRanking")
                self.assertEqual([m for m in outside if not m.startswith(follows)], [])
                self.assertIn("benchShare.overall", outside)
                if r["charts"]:
                    self.assertIn("indexed.*.factor", outside)
                    indexed += 1
        self.assertGreater(indexed, 0)


if __name__ == "__main__":
    unittest.main()
