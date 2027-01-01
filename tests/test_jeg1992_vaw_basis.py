"""JEG-1992: Value above waivers follows DDF Value's basis, and the public data check fits lines.

Jeremy, 2026-12-22, asked "Should that column [Value above waivers] also switch to the projections?": "Yes, use
projections too (Recommended)". While 2 or more trade charts are current, Value above waivers is unchanged (the charts'
VORP average); while fewer are (JEG-2063's fallback, the pipeline's ddfBasis "projections"), it averages the VORP of
the projections version's own inputs: the current, not hidden, projection sources that price the player.

1. Basis: on the worked-example fixture (sources renamed to the site's keys, and only the week view's sources passed,
   as the week rule does) the public twin (answer_tables.cjs valueAboveWaivers), the private engine (ddf-engine.js
   record(), run in a vm on the model's rows) and the Python reference (value_reference.value_above_waivers on
   run_pipeline's rows) agree at 0, 1, 2 and 3 current charts, with a red hold and with a hidden projection. With 2 or
   more current charts and nothing held both JS engines equal the pre-change engines (BASE_COMMIT) byte for byte.
   JEG-2079 (Jeremy, 2026-12-22, "Leave them out"): in a 2+ chart week a held chart is left out, as DDF Value does.
   Under 2 inputs it is null (lead's pick 2026-12-22, the Market Consensus rule of Jeremy 2026-12-11).
2. Fingerprint (JEG-1992 option A): public_data_schema.linear_fit_findings flags a derived column that is a near-exact
   per-position linear transform of one source column (R^2 >= 0.9999). On the tracked source fixture it catches a
   scaled FantasyCalc column and a single projection's VORP, and passes a 3-source projection average.

No dist and no browser: node runs the sources directly. About 3 s.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "pipelines"))

from tests import _render_env  # noqa: E402
import public_data_schema as pds  # noqa: E402
import value_reference as ref  # noqa: E402
from answers_privacy import source_columns  # noqa: E402

VALUE_MODEL = REPO / "app" / "trade-value-chart" / "assets" / "value-model.js"
TABLES = REPO / "pipelines" / "answer_tables.cjs"
PRIVATE_ENGINE = REPO / "app" / "next" / "ddf-engine.js"
FIXTURE = REPO / "tests" / "fixtures" / "value_pipeline_worked_example.json"
BUNDLE = REPO / "data" / "fixtures" / "current" / "comparison-sources-data.json"
PLAYERS = REPO / "data" / "fixtures" / "current" / "players.json"
# The engines before JEG-1992: #2723's head (JEG-2063), which this branch stacks on.
BASE_COMMIT = "95fe81f83"
TOL = 1e-6
# The fixture's sources under the site's keys (value-model.js and the reference do not price by name; the two JS
# engines pick the four charts by name). c3 is the fixture's held chart, never in the week view here.
RENAME = {"p1": "espn", "p2": "razzball", "c1": "fantasycalc", "c2": "cbs", "c4": "usatoday", "c5": "fantasypros"}
PROJS = ["espn", "razzball"]
CHARTS = ["usatoday", "fantasycalc", "fantasypros", "cbs"]   # answer_tables.cjs CHART_KEYS order
PIE = 28.0 * 12 * 9

# name -> (week view's sources = included, hidden, expected basis)
SCENARIOS = {
    "0 current": (PROJS, [], "projections"),
    "1 current": (PROJS + ["fantasycalc"], [], "projections"),
    "2 current": (PROJS + ["fantasycalc", "cbs"], [], "charts"),
    "3 current": (PROJS + ["fantasycalc", "cbs", "usatoday"], [], "charts"),
    "4 current": (PROJS + CHARTS, [], "charts"),
    "2 in view, 1 on a red hold": (PROJS + ["fantasycalc", "cbs"], ["cbs"], "projections"),
    "3 in view, 1 on a red hold": (PROJS + ["fantasycalc", "cbs", "usatoday"], ["usatoday"], "charts"),
    "4 in view, 1 on a red hold": (PROJS + CHARTS, ["cbs"], "charts"),
    "1 current, a projection on a red hold": (PROJS + ["fantasycalc"], ["razzball"], "projections"),
    "1 current projection, no chart": (["espn"], [], "projections"),
}
# 2+ chart weeks with a chart on a red hold (JEG-2079) -> the held chart.
HELD = {"3 in view, 1 on a red hold": "usatoday", "4 in view, 1 on a red hold": "cbs"}
# Scenarios where Value above waivers has 1 input at most on every row.
ONE_INPUT = ("1 current, a projection on a red hold", "1 current projection, no chart")

# Runs the model once per case, then both JS engines on its rows. argv: model, answer_tables (or ""), engine, fixture,
# cases, base answer_tables source file (or ""). The private engine runs in a vm on fake controls: getAllRows (the
# page rows) and getInspection (the model's rows and diagnostics), as on the site.
JS_RUN = r"""
const fs = require("fs"), vm = require("vm");
const [modelPath, tablesPath, enginePath, fixturePath, casesJson, baseTablesPath] = process.argv.slice(1);
const VM = require(modelPath);
const rename = JSON.parse(process.env.RENAME);
const doc = JSON.parse(fs.readFileSync(fixturePath, "utf8"));
const cases = JSON.parse(casesJson);
let vaw;
if (baseTablesPath) {
  // The pre-change public twin: its own valueAboveWaivers, CHART_KEYS, finite and mean, cut from the file.
  const src = fs.readFileSync(baseTablesPath, "utf8");
  const grab = (re) => { const m = src.match(re); if (!m) throw new Error("not in base answer_tables: " + re); return m[0]; };
  const code = [grab(/^const CHART_KEYS = .*$/m), grab(/^const finite = .*$/m), grab(/^const mean = .*$/m),
    grab(/^function valueAboveWaivers\(r\) \{[\s\S]*?\n\}/m), "valueAboveWaivers"].join("\n");
  vaw = vm.runInNewContext(code, {Number});
} else {
  vaw = require(tablesPath).valueAboveWaivers;
}
const store = () => { const m = new Map(); return {getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k)}; };
(async () => {
  const out = {};
  for (const [name, c] of Object.entries(cases)) {
    const sources = {};
    Object.entries(doc.inputs).forEach(([k, s]) => {
      const key = rename[k] || k;
      if (c.included.includes(key)) sources[key] = {family: s.family, status: "included", values: s.values, label: key,
        ...(s.family === "projection" ? {held: "held" in s ? s.held : []} : {})};
    });
    const res = VM.runValuePipeline({setting: Object.assign({}, doc.setting, {promotion_model: false, flex_bench_seats: false}),
      players: doc.players, sources, included: c.included, hidden: c.hidden});
    const diag = VM.valuePipelineDiagnostics(res);
    const rows = Object.entries(res.rows).map(([k, r]) => ({player_key: Number(k), name: r.name || k, pos: r.pos, team: "",
      values: {ddf_value: r.ddfByVersion.blended.value}, estimated: {}}));
    const ctx = {console: {log() {}, error() {}, warn() {}}, Promise, Map, Set, JSON, Math, Object, Number, String, Array, Error, Date,
      isFinite, URLSearchParams, setTimeout, clearTimeout, localStorage: store(), sessionStorage: store(),
      location: {hash: "", pathname: "/values.html", search: ""}, history: {state: null, replaceState() {}},
      document: {addEventListener() {}, querySelector() { return null; }, getElementById() { return null; }},
      addEventListener() {}, dispatchEvent() { return true; }, CustomEvent: class {}};
    ctx.window = ctx;
    ctx.TradeValueCurveControls = {isReady: () => true, getAllRows: () => rows,
      getInspection: () => ({rows: JSON.parse(JSON.stringify(res.rows)), valuePipeline: diag}),
      getWeekState: () => ({week: 16, ddf_basis: res.ddfBasis}), getReferenceWeek: () => 16, getBasis: () => null};
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(enginePath, "utf8"), ctx, {filename: "ddf-engine.js"});
    await new Promise((r) => setTimeout(r, 10));
    const engine = {};
    ctx.DDF.engine.players().forEach((p) => { engine[p.key] = [p.vaw, p.vawN]; });
    const tables = {}, model = {};
    Object.entries(res.rows).forEach(([k, r]) => {
      tables[k] = baseTablesPath ? vaw(r) : vaw(r, res.ddfBasis);
      model[k] = {vorp: r.vorp, pos: r.pos, projections: r.ddfByVersion.projections.sources,
        blended: r.ddfByVersion.blended.sources, implied: r.impliedZero || [], charts: r.ddfByVersion.charts.sources};
    });
    out[name] = {basis: res.ddfBasis, tables, engine, model};
  }
  process.stdout.write(JSON.stringify(out));
})().catch((e) => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""


def _node() -> str:
    node = shutil.which("node")
    if node is None:
        if _render_env.required():
            raise AssertionError("node is required (RENDER_TESTS_REQUIRED=1) but not installed")
        raise unittest.SkipTest("node not installed")
    return node


def _cases(scenarios: dict) -> str:
    return json.dumps({n: {"included": inc, "hidden": hid} for n, (inc, hid, _b) in scenarios.items()})


def run_js(scenarios: dict, engine: Path = PRIVATE_ENGINE, base_tables: Path | None = None,
           fixture: Path = FIXTURE) -> dict:
    proc = subprocess.run([_node(), "--experimental-strip-types", "--no-warnings", "-e", JS_RUN, str(VALUE_MODEL),
                           str(TABLES), str(engine), str(fixture), _cases(scenarios), str(base_tables or "")],
                          capture_output=True, text=True, timeout=120, env={"RENAME": json.dumps(RENAME),
                                                                            "PATH": "/usr/bin:/bin"})
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


def run_ref(included: list, hidden: list, fixture: Path = FIXTURE) -> dict:
    fx = json.loads(fixture.read_text(encoding="utf-8"))
    s = fx["setting"]
    league = ref.League(teams=s["teams"], slots=dict(s["slots"]), flex=s["flex"], superflex=s["superflex"],
                        bench=s["bench_per_team"], bench_share=s["bench_share"],
                        flex_eligible=tuple(s["flex_eligible"]), seat_sigma=s.get("seat_sigma"),
                        pie_basis=s.get("pie_basis") or ref.DEFAULT_PIE_BASIS)
    sources = {}
    for k, v in fx["inputs"].items():
        key = RENAME.get(k, k)
        if key in included:
            sources[key] = ref.SourceInput(key, v["family"], {int(i): float(x) for i, x in v["values"].items()},
                                           held=_held(v))
    pos_of = {int(i): p["pos"] for i, p in fx["players"].items()}
    res = ref.run_pipeline(league, sources, pos_of, included, hidden=set(hidden), promotion_model=False,
                           flex_bench_seats=False)
    return {"basis": res["ddf_basis"], "implied": {str(k): r["implied_zero"] for k, r in res["rows"].items()},
            "vaw": {str(k): ref.value_above_waivers(r, res["ddf_basis"]) for k, r in res["rows"].items()}}


def _held(src: dict):
    """A projection's holds: the fixture's own `held` (None = unknown) when it has one, else known and empty."""
    if src["family"] != "projection":
        return None
    held = src.get("held", [])
    return None if held is None else frozenset(held)


def _close(a, b, tol=TOL) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol


def _mean(vals):
    """Left to right, as the engines add (Python's sum() compensates, so it can differ in the last bit)."""
    total = 0.0
    for v in vals:
        total += v
    return total / len(vals) if vals else None


class FollowsTheBasis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = run_js(SCENARIOS)
        cls.ref = {n: run_ref(inc, hid) for n, (inc, hid, _b) in SCENARIOS.items()}

    def test_basis(self):
        for name, (_inc, _hid, want) in SCENARIOS.items():
            with self.subTest(name):
                self.assertEqual(self.js[name]["basis"], want)
                self.assertEqual(self.ref[name]["basis"], want)

    def test_family(self):
        # Charts: the mean VORP of the charts DDF Value's charts version averages. Projections: every current, not
        # hidden projection that prices his position, a missing VORP counted 0 (projections are never missing); since
        # JEG-2081 that is exactly DDF Value's projections version's sources (every fixture projection prices every
        # position).
        for name, (_inc, hid, want) in SCENARIOS.items():
            with self.subTest(name):
                priced = 0
                for k, m in self.js[name]["model"].items():
                    if want == "projections":
                        self.assertEqual(m["projections"], m["blended"], k)   # DDF Value's own inputs
                        self.assertTrue(set(m["projections"]) <= set(PROJS) - set(hid), m["projections"])
                        keys = [p for p in PROJS if p in _inc and p not in hid]
                        self.assertEqual(m["projections"], keys, k)   # JEG-2081: DDF Value's own set
                        self.assertTrue(set(m["implied"]) <= set(keys))
                        vals = [m["vorp"][s] if isinstance(m["vorp"].get(s), (int, float)) else 0.0 for s in keys]
                    else:
                        keys = [c for c in CHARTS if c not in hid]   # JEG-2079: held charts left out
                        vals = [m["vorp"][s] for s in keys if isinstance(m["vorp"].get(s), (int, float))]
                    self.assertEqual(self.js[name]["tables"][k], _mean(vals) if len(vals) >= 2 else None, k)
                    priced += self.js[name]["tables"][k] is not None
                if name in ONE_INPUT:
                    self.assertEqual(priced, 0)   # one source's column never ships
                else:
                    self.assertGreater(priced, 10)   # never blank for everyone

    def test_parity_two_engines_and_reference(self):
        for name in SCENARIOS:
            js, rf = self.js[name], self.ref[name]["vaw"]
            with self.subTest(name):
                self.assertEqual(set(js["tables"]), set(rf))
                for k, v in js["tables"].items():
                    self.assertTrue(_close(v, rf[k]), (k, v, rf[k]))
                    if k in js["engine"]:
                        e = js["engine"][k][0]
                        if js["basis"] == "projections":
                            self.assertEqual(e, v, k)   # same inputs, same order: equal, not just close
                        else:
                            self.assertTrue(_close(e, v, 1e-9), (k, e, v))
                self.assertGreater(len(js["engine"]), 10)

    def test_the_single_chart_fingerprint_is_gone(self):
        # At 1 current chart the old column was that chart's VORP on every row; now it is the projections'.
        m = self.js["1 current"]["model"]
        t = self.js["1 current"]["tables"]
        same = [k for k in t if t[k] and t[k] == m[k]["vorp"].get("fantasycalc")]
        moved = [k for k in t if t[k] is not None and isinstance(m[k]["vorp"].get("fantasycalc"), (int, float))
                 and abs(t[k] - m[k]["vorp"]["fantasycalc"]) > 0.5]
        self.assertLess(len(same), 3, same)
        self.assertGreater(len(moved), 5)

    def test_hidden_projection_left_out(self):
        m = self.js["1 current, a projection on a red hold"]["model"]
        for r in m.values():
            self.assertNotIn("razzball", r["projections"])

    def test_one_current_projection_is_null(self):
        # Lead's pick, 2026-12-22 (the Market Consensus rule, Jeremy 2026-12-11): under 2 inputs Value above waivers
        # is null in both engines and the reference, so a 1-projection fallback week ships no single source's VORP.
        for name in ONE_INPUT:
            js, rf = self.js[name], self.ref[name]["vaw"]
            with self.subTest(name):
                self.assertEqual(js["basis"], "projections")
                self.assertTrue(any(isinstance(r["vorp"].get("espn"), (int, float)) and r["vorp"]["espn"] > 0
                                    for r in js["model"].values()))   # there was a value to leak
                self.assertTrue(all(v is None for v in js["tables"].values()))
                self.assertTrue(all(v[0] is None for v in js["engine"].values()))
                self.assertTrue(all(v[1] <= 1 for v in js["engine"].values()))
                self.assertTrue(all(v is None for v in rf.values()))

    def test_two_current_projections(self):
        # 2 current projections price every position: each row has 2 inputs, and a projection whose list does not
        # reach him counts 0, so a row only one of them lists is that VORP / 2, not null (projections never missing).
        name = "0 current"
        js, rf = self.js[name], self.ref[name]
        self.assertEqual({k: m["implied"] for k, m in js["model"].items()}, rf["implied"])
        self.assertTrue(all(v is not None for v in rf["vaw"].values()))
        one = 0
        for k, m in js["model"].items():
            self.assertEqual(m["projections"], PROJS, k)   # JEG-2081: both count, a missing one as 0
            listed = [s for s in PROJS if isinstance(m["vorp"].get(s), (int, float))]
            vals = [m["vorp"][s] if s in listed else 0.0 for s in PROJS]
            self.assertEqual(js["tables"][k], _mean(vals), k)
            if len(listed) == 1:
                one += 1
                self.assertIsNotNone(js["tables"][k])
        self.assertGreater(one, 0)   # rows the old per-row rule made null
        self.assertTrue(all(v is not None for v in js["tables"].values()))

    def test_held_chart_left_out(self):
        # JEG-2079 (Jeremy, 2026-12-22, "Leave them out"): in a 2+ chart week a chart on a red hold is left out of
        # Value above waivers, the same set DDF Value's charts version averages, in all three implementations.
        for name, held in HELD.items():
            js, rf = self.js[name], self.ref[name]["vaw"]
            m, t = js["model"], js["tables"]
            with self.subTest(name):
                self.assertEqual(js["basis"], "charts")
                moved = 0
                for k in t:
                    used = [c for c in CHARTS if c in m[k]["charts"]]
                    self.assertNotIn(held, used)
                    vals = [m[k]["vorp"][c] for c in used]
                    self.assertEqual(t[k], _mean(vals) if len(vals) >= 2 else None, k)
                    self.assertTrue(_close(rf[k], t[k]), (k, rf[k], t[k]))
                    if k in js["engine"]:
                        self.assertTrue(_close(js["engine"][k][0], t[k], 1e-9), k)
                    held_v = m[k]["vorp"].get(held)
                    with_held = vals + [held_v] if isinstance(held_v, (int, float)) else vals
                    moved += t[k] is not None and len(with_held) > len(vals) and abs(_mean(with_held) - t[k]) > 1e-9
                self.assertGreater(moved, 5)   # the held chart's VORP really moved the old figure

HELD_KEY = "207"      # p2 (Razzball) does not list him; p1 (ESPN) does
UNLISTED_KEY = "202"  # dropped from Razzball in the held scenarios, not held


def held_fixture(tmp: Path, held, three: bool = False) -> Path:
    """The worked example with Razzball's holds = `held` (None = unknown) and UNLISTED_KEY dropped from Razzball.
    three: adds CBS rest of season (ESPN's list less HELD_KEY, no holds)."""
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    fx["inputs"]["p2"]["values"].pop(UNLISTED_KEY)
    fx["inputs"]["p2"]["held"] = held
    if three:
        vals = {k: v for k, v in fx["inputs"]["p1"]["values"].items() if k != HELD_KEY}
        fx["inputs"]["cbsros"] = {"family": "projection", "status": "included", "values": vals}
    path = tmp / "fixture.json"
    path.write_text(json.dumps(fx), encoding="utf-8")
    return path


class HeldIsSkippedUnlistedIsZero(unittest.TestCase):
    """A projection that does not list a player counts 0 for him; one that lists him but whose number we hold back
    (Razzball's rz_held, JEG-555, JEG-611) is skipped; unknown holds skip too."""

    def run_both(self, held, three=False) -> tuple[dict, dict]:
        inc = ["espn", "cbsros", "razzball"] if three else list(PROJS)
        with tempfile.TemporaryDirectory() as tmp:
            path = held_fixture(Path(tmp), held, three)
            js = run_js({"x": (inc, [], "projections")}, fixture=path)["x"]
            rf = run_ref(inc, [], path)
        self.assertEqual({k: m["implied"] for k, m in js["model"].items()}, rf["implied"])
        for k, v in js["tables"].items():
            self.assertTrue(_close(v, rf["vaw"][k]), (k, v, rf["vaw"][k]))
            if k in js["engine"]:
                self.assertEqual(js["engine"][k][0], v, k)
        return js["tables"], js["model"]

    def test_held_skipped_and_unlisted_zero(self):
        t, m = self.run_both([int(HELD_KEY)])
        self.assertIsNone(t[HELD_KEY])                  # 1 input left: ESPN's column never ships alone
        self.assertEqual(m[HELD_KEY]["implied"], [])
        self.assertEqual(m[UNLISTED_KEY]["implied"], ["razzball"])
        self.assertGreater(m[UNLISTED_KEY]["vorp"]["espn"], 0)
        self.assertEqual(t[UNLISTED_KEY], m[UNLISTED_KEY]["vorp"]["espn"] / 2)

    def test_held_and_unlisted_on_one_player(self):
        # Held by Razzball, unlisted by CBS, listed by ESPN: ESPN's VORP and one 0, over 2.
        t, m = self.run_both([int(HELD_KEY)], three=True)
        self.assertEqual(m[HELD_KEY]["implied"], ["cbsros"])
        self.assertEqual(t[HELD_KEY], (m[HELD_KEY]["vorp"]["espn"] + 0) / 2)

    def test_unknown_holds_skip(self):
        t, m = self.run_both(None)
        for k in (HELD_KEY, UNLISTED_KEY):
            self.assertEqual(m[k]["implied"], [])
            self.assertIsNone(t[k])


class HoldSignal(unittest.TestCase):
    """projectionHolds: the bake's rz_held rows, the same in value-model.js, get-values and the reference."""

    ROWS = [{"player_key": 1, "rz_held": "razzball ppr 1.0 ppg is 10%"}, {"player_key": 2, "rz_ppg": {"ppr": 4.0}}]

    def test_the_rule(self):
        code = ("const V=require(process.argv[1]);const R=JSON.parse(process.argv[2]);const none=[{player_key:2}],nobody=[{player_key:2,rz_held:null}];"
                "process.stdout.write(JSON.stringify([['espn',R],['espn',null],['cbsros',null],['razzball',R],"
                "['razzball',none],['razzball',nobody],['razzball',null],['new',R]].map(a=>V.projectionHolds(...a))));")
        proc = subprocess.run([_node(), "-e", code, str(VALUE_MODEL), json.dumps(self.ROWS)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr[-800:])
        self.assertEqual(json.loads(proc.stdout), [[], [], [], [1], None, [], None, None])
        rows = {r["player_key"]: r for r in self.ROWS}
        got = [ref.projection_holds("espn", rows), ref.projection_holds("cbsros", None),
               ref.projection_holds("razzball", rows), ref.projection_holds("razzball", {2: {}}),
               ref.projection_holds("razzball", {2: {"rz_held": None}}),
               ref.projection_holds("razzball", None), ref.projection_holds("new", rows)]
        self.assertEqual(got, [frozenset(), frozenset(), frozenset({1}), None, frozenset(), None, None])

    def test_the_bake_carries_it_and_held_means_no_rate(self):
        players = json.loads(PLAYERS.read_text(encoding="utf-8"))["players"]
        held = [p for p in players if p.get("rz_held")]    # nobody since JEG-2190; an older bake still names its own
        self.assertTrue(any("rz_held" in p for p in players))
        self.assertTrue(all(not p.get("rz_ppg") for p in held))
        inp = ref.Inputs.load(BUNDLE, PLAYERS)
        self.assertEqual(ref.projection_holds("razzball", inp.players),
                         {p["player_key"] for p in held if p["player_key"] in inp.players})

    def test_get_values_passes_it_and_a_saved_week_does_not(self):
        code = ("const P=require(process.argv[1]);const V=require(process.argv[2]);const R=JSON.parse(process.argv[3]);"
                "const b={ValueModel:V,players:R};const old={ValueModel:{},players:R};"
                "process.stdout.write(JSON.stringify([P.projectionHolds(b,'razzball',R),P.projectionHolds(b,'razzball',null),"
                "P.projectionHolds(b,'espn',null),P.projectionHolds(old,'espn',R),"
                "P.projectionHolds(b,'razzball',[{player_key:2,rz_held:null}])]));")
        proc = subprocess.run([_node(), "--experimental-strip-types", "--no-warnings", "-e", code,
                               str(REPO / "supabase" / "functions" / "get-values" / "pipeline.ts"), str(VALUE_MODEL),
                               json.dumps(self.ROWS)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr[-800:])
        self.assertEqual(json.loads(proc.stdout), [[1], None, [], None, []])

    def test_the_page_passes_it(self):
        widget = (VALUE_MODEL.parent / "curve-widget.js").read_text(encoding="utf-8")
        self.assertIn("rz_held: player.rz_held,", (VALUE_MODEL.parent / "product-data.js").read_text(encoding="utf-8"))
        self.assertIn("rz_held: player.rz_held,", widget)
        self.assertNotIn("rz_held: player.rz_held ||", widget)    # would read an older bake as "nobody held"
        self.assertIn("values.held = ValueModel.projectionHolds(key, [...canonicalByKey.values()]);", widget)
        self.assertIn("sources[key].held = natives.held || ValueModel.projectionHolds(key, null);", widget)


class ChartsPathByteUnchanged(unittest.TestCase):
    """With 2 or more current charts both JS engines give the pre-change engines' Value above waivers byte for byte;
    on the fallback they do not (discrimination)."""

    @classmethod
    def setUpClass(cls):
        _node()
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        cls.paths = {}
        for rel, name in (("pipelines/answer_tables.cjs", "answer_tables.base.cjs"),
                          ("app/next/ddf-engine.js", "ddf-engine.base.js")):
            base = subprocess.run(["git", "-C", str(REPO), "show", f"{BASE_COMMIT}:{rel}"],
                                  capture_output=True, text=True)
            if base.returncode != 0:
                raise unittest.SkipTest(f"base commit {BASE_COMMIT} not in this clone")
            (tmp / name).write_text(base.stdout, encoding="utf-8")
            cls.paths[rel] = tmp / name
        cls.now = run_js(SCENARIOS)
        cls.base = run_js(SCENARIOS, engine=cls.paths["app/next/ddf-engine.js"],
                          base_tables=cls.paths["pipelines/answer_tables.cjs"])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_charts_basis_byte_equal(self):
        # Nothing held: byte-equal (JEG-2079 moves only a week with a held chart, below).
        cases = [n for n, sc in SCENARIOS.items() if sc[2] == "charts" and not sc[1]]
        self.assertEqual(len(cases), 3)
        for name in cases:
            with self.subTest(name):
                self.assertEqual(json.dumps(self.now[name]["tables"]), json.dumps(self.base[name]["tables"]))
                self.assertEqual(json.dumps(self.now[name]["engine"], sort_keys=True),
                                 json.dumps(self.base[name]["engine"], sort_keys=True))

    def test_held_chart_week_differs_from_base(self):
        for name in HELD:
            with self.subTest(name):
                self.assertNotEqual(json.dumps(self.now[name]["tables"]), json.dumps(self.base[name]["tables"]))
                self.assertNotEqual(json.dumps(self.now[name]["engine"], sort_keys=True),
                                    json.dumps(self.base[name]["engine"], sort_keys=True))

    def test_fallback_differs_from_base(self):
        for name in ("0 current", "1 current"):
            with self.subTest(name):
                self.assertNotEqual(json.dumps(self.now[name]["tables"]), json.dumps(self.base[name]["tables"]))
                self.assertNotEqual(json.dumps(self.now[name]["engine"], sort_keys=True),
                                    json.dumps(self.base[name]["engine"], sort_keys=True))
        # The pre-change column at 0 current charts was null for everyone (the fingerprint report's first case).
        self.assertTrue(all(v is None for v in self.base["0 current"]["tables"].values()))


def _fixture_columns():
    bundle = json.loads(BUNDLE.read_text(encoding="utf-8"))
    players = json.loads(PLAYERS.read_text(encoding="utf-8"))["players"]
    pos_of = {p["player_key"]: p["pos"] for p in players if p.get("pos") in ("QB", "RB", "WR", "TE")}
    keys = bundle["player_keys"]

    def native(src, combo):
        vals = bundle["sources"][src]["combos"][combo]["native"]
        return {int(keys[n]): float(v) for n, v in vals.items() if n in keys and int(keys[n]) in pos_of}
    return bundle, pos_of, native


def _vorp(col: dict, pos_of: dict, rostered: dict) -> dict:
    """max(0, value - waiver line) x one factor (the column sums to the pie of a 12-team, 9-starter league,
    28 x 12 x 9), the line = the value at the position's rostered count: the shape of a source's value above
    waivers (VP-5.6)."""
    out = {}
    for pos, n in rostered.items():
        vals = sorted((v for k, v in col.items() if pos_of[k] == pos), reverse=True)
        line = vals[min(n, len(vals) - 1)]
        for k, v in col.items():
            if pos_of[k] == pos:
                out[k] = max(0.0, v - line)
    total = sum(out.values())
    return {k: v * PIE / total for k, v in out.items()}


class LinearFitFingerprint(unittest.TestCase):
    ROSTERED = {"QB": 20, "RB": 50, "WR": 60, "TE": 18}

    @classmethod
    def setUpClass(cls):
        cls.bundle, cls.pos_of, native = _fixture_columns()
        cls.columns = source_columns(cls.bundle)
        cls.raw = source_columns(cls.bundle, digits=None)
        cls.fc = _vorp(native("fantasycalc", "full_12_qb1"), cls.pos_of, cls.ROSTERED)
        cls.projs = [_vorp(native(s, "full_12"), cls.pos_of, cls.ROSTERED) for s in ("espn", "cbsros", "razzball")]

    def table(self, vaw: dict) -> dict:
        keys = sorted(vaw, key=lambda k: -vaw[k])
        rows = [[k, 50.0 - i * 0.1, "bench", None, "m", None, round(vaw[k], 1), None, 0, None]
                for i, k in enumerate(keys)]
        return {"rows": rows}

    def findings(self, vaw: dict, columns=None) -> list[str]:
        return pds.linear_fit_findings("cell.json", self.table(vaw), columns or self.raw, self.pos_of)

    def test_catches_a_scaled_fantasycalc_column(self):
        found = self.findings(self.fc)
        self.assertTrue(found)
        self.assertTrue(all("column vaw" in f and "fantasycalc" in f for f in found), found)
        self.assertGreaterEqual(len({f.split(" at ")[1].split()[0] for f in found}), 3)   # QB, RB, WR (and TE)
        # The 1-dp exact-match test misses it: a factor and an offset is all it takes.
        doc = {"rows": self.table(self.fc)["rows"]}
        self.assertEqual([], pds.fingerprint_findings("cell.json", doc, self.columns))

    def test_catches_a_single_projection(self):
        found = self.findings(self.projs[0])
        self.assertTrue(any("espn" in f for f in found), found)

    def test_passes_a_three_projection_average(self):
        keys = set().union(*self.projs)
        avg = {}
        for k in keys:
            vals = [p[k] for p in self.projs if k in p]
            avg[k] = sum(vals) / len(vals)
        self.assertEqual([], self.findings(avg))
        self.assertEqual([], self.findings(avg, self.columns))

    def tables_vaw(self, projs: list[dict]) -> dict:
        """answer_tables.cjs valueAboveWaivers on the projections basis, over rows whose inputs are these sources'
        VORP; ddfByVersion.projections.sources is every source pricing his position (JEG-2081)."""
        names = ["espn", "cbsros", "razzball"][:len(projs)]
        rows = {}
        for k in set().union(*projs):
            vorp = {n: p[k] for n, p in zip(names, projs) if k in p}
            priced = [n for n, p in zip(names, projs) if any(self.pos_of[j] == self.pos_of[k] for j in p)]
            rows[k] = {"pos": self.pos_of[k], "vorp": vorp, "ddfByVersion": {"projections": {"sources": priced}}}
        code = ("const T=require(process.argv[1]);const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));"
                "const out={};for(const [k,r] of Object.entries(rows))out[k]=T.valueAboveWaivers(r,'projections');"
                "process.stdout.write(JSON.stringify(out));")
        proc = subprocess.run([_node(), "--experimental-strip-types", "--no-warnings", "-e", code, str(TABLES)],
                              input=json.dumps(rows), capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr[-1500:])
        return {int(k): v for k, v in json.loads(proc.stdout).items() if v is not None}

    def test_one_current_projection_ships_null_and_passes(self):
        one = self.tables_vaw(self.projs[:1])
        self.assertEqual(one, {})   # null on every row
        self.assertTrue(self.findings(self.projs[0]))   # what it would have shipped fails the check
        self.assertEqual([], self.findings(one))

    def test_two_current_projections_pass(self):
        two = self.tables_vaw(self.projs[:2])
        self.assertGreater(len(two), 100)
        self.assertEqual([], self.findings(two))
        self.assertEqual([], self.findings(two, self.columns))

    def test_check_data_dir_runs_it(self):
        # check_data_dir reads positions from players.json and fits the cells with the full-precision columns.
        def write(tmp: Path, vaw: dict):
            doc = self.table(vaw)
            keys = [r[0] for r in doc["rows"]]
            cell = "ppr-12-sf0-q1w2f1-b7"
            alloc = {p: {f: 1.0 for f in pds.ALLOC_FIELDS} for p in pds.ALLOC_POSITIONS}
            files = {
                "grid": {"v": 1, "build": "b", "as_of": "2026-12-22T00:00:00+00:00", "week": 16, "prior_week": 15,
                         "held": False, "stamp": None, "cells": [cell], "mkt_basis": "projections", "notice": None,
                         "ddf_basis": "projections", "prior_note": None},
                "players": {"v": 1, "build": "b", "fields": pds.PLAYER_FIELDS,
                            "rows": [[k, f"P{k}", self.pos_of[k], "", None] for k in keys]},
                cell: {"v": 1, "cell": cell, "build": "b", "as_of": "2026-12-22T00:00:00+00:00", "week": 16,
                       "fields": pds.ROW_FIELDS, "alloc": alloc,
                       "bench_share": {k: 1.0 for k in pds.BENCH_SHARE_KEYS}, "rows": doc["rows"]},
            }
            for name, d in files.items():
                (tmp / f"{name}.json").write_text(json.dumps(d), encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp), self.fc)
            found = pds.check_data_dir(Path(tmp), self.columns, raw_columns=self.raw)
            self.assertTrue(any("linear transform" in f and "fantasycalc" in f for f in found), found)
            self.assertEqual([], pds.check_data_dir(Path(tmp), self.columns, fingerprint_every=0, raw_columns=self.raw))
        with tempfile.TemporaryDirectory() as tmp:
            keys = set().union(*self.projs)
            write(Path(tmp), {k: sum(p[k] for p in self.projs if k in p) / sum(1 for p in self.projs if k in p)
                              for k in keys})
            self.assertEqual([], pds.check_data_dir(Path(tmp), self.columns, raw_columns=self.raw))


class CopySaysSo(unittest.TestCase):
    """Additions only: one sentence on Learn, the Values info note and the Values option note; no source named."""
    SENTENCE = ("It follows DDF Value’s basis: in a week when DDF Value averages the projection-based values, "
                "so does this.")

    def test_sentence_present(self):
        for rel in ("app/next/learn.html", "app/next/values.html", "app/next/values-chart.js"):
            with self.subTest(rel):
                self.assertEqual((REPO / rel).read_text(encoding="utf-8").count(self.SENTENCE), 1)

    def test_names_no_source(self):
        import public_privacy as pp
        self.assertIsNone(pds.SOURCE_RE.search(self.SENTENCE))
        self.assertIsNone(pp.BANNED_RE.search(self.SENTENCE))

    def test_public_string_table_still_matches(self):
        # strings.json pins each find's count per shipped file; the sentence sits outside every find it touches.
        table = json.loads((REPO / "config" / "public_build" / "strings.json").read_text(encoding="utf-8"))
        for rel in ("app/next/learn.html", "app/next/values.html", "app/next/values-chart.js"):
            now = (REPO / rel).read_text(encoding="utf-8")
            before = now.replace(" " + self.SENTENCE, "")
            for e in table["entries"]:
                if isinstance(e.get("find"), str):
                    with self.subTest(rel=rel, entry=e["id"]):
                        self.assertEqual(now.count(e["find"]), before.count(e["find"]))
        ids = {e["id"] for e in table["entries"]}
        self.assertIn("values.vaw.na.title", ids)
        self.assertTrue({"learn.gl.value-above-waivers", "values.vaw.note.charts"} <= ids)

    def test_tooltip_on_the_projections_basis(self):
        # Additions only: the charts-basis tip is untouched; the projections-basis one is private-fenced, so the public
        # text (and its strings.json swap to "Not available this week") is the same as before.
        import build_public_site as bps
        src = (REPO / "app" / "next" / "values-chart.js").read_text(encoding="utf-8")
        private, public = bps.apply_fences(src, public=False), bps.apply_fences(src, public=True)
        old = ' title="No trade chart prices this player"'
        new = ' title="No source prices this player"'
        self.assertEqual(private.count(f"(vawProj?'{new}':'{old}')"), 1)
        self.assertEqual(public.count(f"'{old}'"), 1)
        self.assertNotIn(new, public)
        self.assertNotIn("vawProj", public)


if __name__ == "__main__":
    unittest.main()
