"""JEG-2063: DDF Value falls back to the projections version under 2 current trade charts.

Jeremy, 2026-12-22: "At the end of the season when trade value charts have stopped publishing from third parties,
move to the projection source average based DDF value and note it on the site." Follow-up pick: "Under 2 charts".

A chart is current when it is in I for the displayed week view (the week rule already left out a chart on an older
week, JEG-1177) and is not hidden by a red hold (JEG-569 part 2). With fewer than MIN_CURRENT_CHARTS = 2, the blended
DDF Value is the projections version; with 2 or more it is the charts version, unchanged.

On the worked-example fixture (2 projections, 4 included charts) the three implementations, value-model.js under
node, pipelines/value_reference.py and the clean-room pipelines/spec_reference/value_pipeline.py, are run at 0, 1, 2,
3 and 4 current charts, with a red hold and with a chart on an older week, and must agree on the basis and on every
DDF Value. With 2 or more current charts the engine's whole result equals the pre-change engine's (BASE_COMMIT) byte
for byte, less the new ddfBasis key. The site notice comes from the engines' meta().ddfNotice (private and public)
and site.js shows it only while the basis is "projections".

No dist and no browser: node runs the sources directly.
"""
from __future__ import annotations

import copy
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
import value_reference as ref  # noqa: E402
import week_state  # noqa: E402
from spec_reference import value_pipeline as sp  # noqa: E402
from spec_reference import worked_example as we  # noqa: E402

VALUE_MODEL = REPO / "app" / "trade-value-chart" / "assets" / "value-model.js"
PRIVATE_ENGINE = REPO / "app" / "next" / "ddf-engine.js"
PUBLIC_ENGINE = REPO / "app" / "next" / "ddf-engine-public.js"
SITE_JS = REPO / "app" / "next" / "site.js"
FIXTURE = REPO / "tests" / "fixtures" / "value_pipeline_worked_example.json"
# The engine before JEG-2063 (origin/main when the branch was cut).
BASE_COMMIT = "8fbd6c867"
TOL = 1e-6
PROJS = ["p1", "p2"]
CHARTS = ["c1", "c2", "c4", "c5"]   # c3 is the fixture's held chart, never included here

# name -> (included, hidden, expected basis)
SCENARIOS = {
    "0 current": (PROJS, [], "projections"),
    "1 current": (PROJS + ["c1"], [], "projections"),
    "2 current": (PROJS + ["c1", "c2"], [], "charts"),
    "3 current": (PROJS + ["c1", "c2", "c4"], [], "charts"),
    "4 current": (PROJS + CHARTS, [], "charts"),
    "2 in I, 1 on a red hold": (PROJS + ["c1", "c2"], ["c2"], "projections"),
    "3 in I, 1 on a red hold": (PROJS + ["c1", "c2", "c4"], ["c4"], "charts"),
    "no current projection": (["c1"], [], "charts"),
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
  Object.entries(doc.inputs).forEach(([k, s]) => { sources[k] = {family: s.family, status: s.status, values: s.values, label: k}; });
  const res = VM.runValuePipeline({setting, players: doc.players, sources, included: c.included, hidden: c.hidden});
  const rows = {};
  Object.entries(res.rows).forEach(([k, r]) => {
    rows[k] = {blended: r.ddfByVersion.blended.value, charts: r.ddfByVersion.charts.value,
      projections: r.ddfByVersion.projections.value, sources: r.ddfByVersion.blended.sources};
  });
  out[name] = {basis: res.ddfBasis, diag: VM.valuePipelineDiagnostics(res).ddfBasis, rows,
    indexed: Object.fromEntries(Object.entries(res.indexed).map(([k, v]) => [k, v.factor]))};
}
out.MIN_CURRENT_CHARTS = VM.MIN_CURRENT_CHARTS;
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
    const input = () => {
      const sources = {};
      Object.entries(doc.inputs).forEach(([k, s]) => { sources[k] = {family: s.family, status: s.status, values: s.values, label: k}; });
      return {setting: Object.assign({}, doc.setting, flags), players: doc.players, sources, included: c.included, hidden: c.hidden};
    };
    const a = NEW.runValuePipeline(input()), b = BASE.runValuePipeline(input());
    const basis = a.ddfBasis;
    delete a.ddfBasis;
    // JEG-2081 (Jeremy, 2026-12-22, "Count it as 0") changed the projections version on purpose; the charts family
    // is held byte-equal here and against JEG-2081's own base in tests/test_jeg2081_proj_implied_zero.py.
    [a, b].forEach((res) => Object.values(res.rows).forEach((r) => { delete r.ddfByVersion.projections; }));
    const da = NEW.valuePipelineDiagnostics(a), db = BASE.valuePipelineDiagnostics(b);
    delete da.ddfBasis;
    out[name + " " + JSON.stringify(flags)] = {basis, same: JSON.stringify(a) === JSON.stringify(b),
      sameDiag: JSON.stringify(da) === JSON.stringify(db)};
  }
}
process.stdout.write(JSON.stringify(out));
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


def run_js(scenarios: dict, model: Path = VALUE_MODEL) -> dict:
    proc = subprocess.run([_node(), "-e", JS_RUN, str(model), str(FIXTURE), _cases(scenarios)],
                          capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


def run_ref(included: list, hidden: list) -> dict:
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    s = fx["setting"]
    league = ref.League(teams=s["teams"], slots=dict(s["slots"]), flex=s["flex"], superflex=s["superflex"],
                        bench=s["bench_per_team"], bench_share=s["bench_share"],
                        flex_eligible=tuple(s["flex_eligible"]), seat_sigma=s.get("seat_sigma"),
                        pie_basis=s.get("pie_basis") or ref.DEFAULT_PIE_BASIS)
    sources = {k: ref.SourceInput(k, v["family"], {int(i): float(x) for i, x in v["values"].items()})
               for k, v in fx["inputs"].items()}
    pos_of = {int(i): p["pos"] for i, p in fx["players"].items()}
    res = ref.run_pipeline(league, sources, pos_of, included, hidden=set(hidden), promotion_model=False,
                           flex_bench_seats=False)
    return {"basis": res["ddf_basis"],
            "rows": {str(k): {"blended": r["ddf"]["blended"]["value"], "charts": r["ddf"]["charts"]["value"],
                              "projections": r["ddf"]["projections"]["value"],
                              "sources": r["ddf"]["blended"]["sources"]} for k, r in res["rows"].items()}}


def run_spec(included: list, hidden: list) -> dict:
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    inp = we.fixture_inputs(fx)
    setting = sp.Setting.from_fixture(copy.deepcopy(fx["setting"]))
    res = sp.run_week(setting, inp["pos_of"], inp["sources"], included, names=inp["names"], hidden=hidden,
                      promotion_model=False, flex_bench_seats=False)
    return {"basis": res["ddf_basis"],
            "rows": {str(k): {"blended": r["ddf_blended"]["value"], "charts": r["ddf_charts"]["value"],
                              "projections": r["ddf_projections"]["value"],
                              "sources": r["ddf_blended"]["sources"]} for k, r in res["rows"].items()}}


def _close(a, b, tol=TOL) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol


class SwitchRule(unittest.TestCase):
    """0, 1, 2, 3 and 4 current charts; a red hold does not count; all three implementations agree."""

    @classmethod
    def setUpClass(cls):
        cls.js = run_js(SCENARIOS)
        cls.ref = {n: run_ref(inc, hid) for n, (inc, hid, _b) in SCENARIOS.items()}
        cls.spec = {n: run_spec(inc, hid) for n, (inc, hid, _b) in SCENARIOS.items()}

    def test_one_constant(self):
        self.assertEqual(self.js["MIN_CURRENT_CHARTS"], 2)
        self.assertEqual(ref.MIN_CURRENT_CHARTS, 2)
        self.assertEqual(sp.MIN_CURRENT_CHARTS, 2)

    def test_basis(self):
        for name, (_inc, _hid, want) in SCENARIOS.items():
            with self.subTest(name):
                self.assertEqual(self.js[name]["basis"], want)
                self.assertEqual(self.js[name]["diag"], want)   # diagnostics carry it (value_check, explainer)
                self.assertEqual(self.ref[name]["basis"], want)
                self.assertEqual(self.spec[name]["basis"], want)

    def test_parity(self):
        for name in SCENARIOS:
            js, rf, spc = self.js[name]["rows"], self.ref[name]["rows"], self.spec[name]["rows"]
            with self.subTest(name):
                self.assertEqual(set(js), set(rf))
                self.assertEqual(set(js), set(spc))
                bad = [(k, v) for k in js for v in ("blended", "charts", "projections")
                       if not (_close(js[k][v], rf[k][v]) and _close(js[k][v], spc[k][v]))]
                self.assertEqual(bad[:10], [], f"{len(bad)} values differ")
                for k in js:
                    self.assertEqual(sorted(js[k]["sources"]), sorted(rf[k]["sources"]), k)
                    self.assertEqual(sorted(js[k]["sources"]), sorted(spc[k]["sources"]), k)

    def test_fallback_is_the_projections_version(self):
        for name, (_inc, hid, want) in SCENARIOS.items():
            for impl in ("js", "ref", "spec"):
                rows = getattr(self, impl)[name]["rows"]
                with self.subTest(name=name, impl=impl):
                    priced = [r for r in rows.values() if r["blended"] is not None]
                    self.assertGreater(len(priced), 10)   # never blank
                    for r in rows.values():
                        other = r["projections"] if want == "projections" else r["charts"]
                        self.assertEqual(r["blended"], other)   # exactly the version, not a near copy
                        fam = PROJS if want == "projections" else CHARTS
                        self.assertTrue(set(r["sources"]) <= set(fam) - set(hid), r["sources"])

    def test_discrimination(self):
        # The switch really moves DDF Value: at 1 current chart the chart version differs from the projections one.
        rows = self.js["1 current"]["rows"]
        moved = [k for k, r in rows.items() if r["charts"] is not None and r["projections"] is not None
                 and abs(r["charts"] - r["projections"]) > 0.5]
        self.assertGreater(len(moved), 5)

    def test_indexed_follows_the_displayed_value(self):
        # Indexed rescales each chart to the displayed DDF Value (VP-6.4): on the fallback its factor is the total
        # projections-based DDF Value over the chart's listed players / their total native value.
        natives = json.loads(FIXTURE.read_text(encoding="utf-8"))["inputs"]["c1"]["values"]
        rows = self.js["1 current"]["rows"]
        listed = [k for k in natives if rows.get(k, {}).get("blended") is not None]
        want = sum(rows[k]["blended"] for k in listed) / sum(natives[k] for k in listed)
        self.assertAlmostEqual(self.js["1 current"]["indexed"]["c1"], want, places=9)


class StaleWeekChart(unittest.TestCase):
    """A chart on an older week is not in the week view (JEG-1177), so it does not count. The scenario is today's:
    the projections and FantasyCalc (c1) on week 16, CBS (c2) on 13, USA Today and FantasyPros (c4, c5) on 12."""

    def view(self, weeks: dict) -> list:
        state = week_state.week_state([{"source": k, "week": w} for k, w in weeks.items()])
        js = subprocess.run([_node(), "-e", "const VM=require(process.argv[1]);process.stdout.write(JSON.stringify("
                             "VM.weekState(JSON.parse(process.argv[2]))))", str(VALUE_MODEL),
                             json.dumps([{"source": k, "week": w} for k, w in weeks.items()])],
                            capture_output=True, text=True, timeout=60)
        self.assertEqual(js.returncode, 0, js.stderr[-800:])
        jstate = json.loads(js.stdout)
        self.assertEqual(jstate["default_week"], state["default_week"])
        sources = state["views"][str(state["default_week"])]["sources"]
        self.assertEqual(sorted(jstate["views"][str(jstate["default_week"])]["sources"]), sorted(sources))
        return [k for k in PROJS + CHARTS if k in sources]

    def test_lagging_charts_do_not_count(self):
        inc = self.view({"p1": 16, "p2": 16, "c1": 16, "c2": 13, "c4": 12, "c5": 12})
        self.assertEqual(inc, PROJS + ["c1"])
        sc = {"today": (inc, [], "projections")}
        self.assertEqual(run_js(sc)["today"]["basis"], "projections")
        self.assertEqual(run_ref(inc, [])["basis"], "projections")
        self.assertEqual(run_spec(inc, [])["basis"], "projections")

    def test_a_chart_one_week_behind_still_counts(self):
        # A chart serving the view's week (or later) is in the view: c2 on 15 is current in the week-15 view.
        inc = self.view({"p1": 16, "p2": 16, "c1": 16, "c2": 15, "c4": 12, "c5": 12})
        self.assertEqual(inc, PROJS + ["c1", "c2"])
        self.assertEqual(run_ref(inc, [])["basis"], "charts")
        self.assertEqual(run_spec(inc, [])["basis"], "charts")


class SwitchesBackAndChartsUnchanged(unittest.TestCase):
    """Week by week: 4 current (charts), 1 current (projections), 2 current again (charts, on its own). With 2 or
    more current the engine's result equals the pre-change engine's byte for byte (less ddfBasis)."""

    WEEKS = {"week A, 4 current": (PROJS + CHARTS, [], "charts"),
             "week B, 1 current": (PROJS + ["c1"], [], "projections"),
             "week C, 2 current again": (PROJS + ["c1", "c4"], [], "charts")}

    def test_switches_back(self):
        js = run_js(self.WEEKS)
        self.assertEqual([js[w]["basis"] for w in self.WEEKS], [b for _i, _h, b in self.WEEKS.values()])
        for w, (inc, hid, want) in self.WEEKS.items():
            with self.subTest(w):
                self.assertEqual(run_ref(inc, hid)["basis"], want)
                self.assertEqual(run_spec(inc, hid)["basis"], want)
                for r in js[w]["rows"].values():
                    self.assertEqual(r["blended"], r["charts"] if want == "charts" else r["projections"])

    def test_charts_math_byte_unchanged(self):
        _node()
        base = subprocess.run(["git", "-C", str(REPO), "show", f"{BASE_COMMIT}:app/trade-value-chart/assets/value-model.js"],
                              capture_output=True, text=True)
        if base.returncode != 0:
            self.skipTest(f"base commit {BASE_COMMIT} not in this clone")
        cases = {n: sc for n, sc in {**SCENARIOS, **self.WEEKS}.items() if sc[2] == "charts"}
        with tempfile.TemporaryDirectory() as tmp:
            base_path = Path(tmp) / "value-model-base.js"
            base_path.write_text(base.stdout, encoding="utf-8")
            proc = subprocess.run([_node(), "-e", JS_BASE_EQUAL, str(VALUE_MODEL), str(base_path), str(FIXTURE),
                                   _cases(cases)], capture_output=True, text=True, timeout=180)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        got = json.loads(proc.stdout)
        self.assertEqual(len(got), 2 * len(cases))
        for name, r in got.items():
            with self.subTest(name):
                self.assertEqual(r["basis"], "charts")
                self.assertTrue(r["same"], "result differs from the pre-change engine")
                self.assertTrue(r["sameDiag"], "diagnostics differ from the pre-change engine")

    def test_fallback_differs_from_base(self):
        # Discrimination for the byte check: on the fallback the result is not the pre-change engine's.
        js_now = run_js({"1": SCENARIOS["1 current"]})["1"]["rows"]
        self.assertTrue(any(r["blended"] != r["charts"] for r in js_now.values() if r["charts"] is not None))


ENGINE_META = r"""
const fs = require("fs"), vm = require("vm");
const [enginePath, statesJson] = process.argv.slice(1);
const states = JSON.parse(statesJson);
const store = () => { const m = new Map(); return {getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k)}; };
(async () => {
  const out = [];
  for (const st of states) {
    const ctx = {console: {log() {}, error() {}, warn() {}}, Promise, Map, Set, JSON, Math, Object, Number, String, Array, Error, Date,
      isFinite, URLSearchParams, setTimeout, clearTimeout, localStorage: store(), sessionStorage: store(),
      location: {hash: "", pathname: "/values.html", search: ""}, history: {state: null, replaceState() {}},
      document: {addEventListener() {}, querySelector() { return null; }, getElementById() { return null; }},
      addEventListener() {}, dispatchEvent() { return true; }, CustomEvent: class {}};
    ctx.window = ctx;
    ctx.TradeValueCurveControls = {isReady: () => true, getWeekState: () => st, getReferenceWeek: () => 16,
      getBasis: () => st._basis || null};
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(enginePath, "utf8"), ctx, {filename: "ddf-engine.js"});
    await new Promise((r) => setTimeout(r, 30));
    out.push(ctx.DDF.engine.meta());
  }
  process.stdout.write(JSON.stringify(out));
})();
"""

PUBLIC_META = r"""
const fs = require("fs"), path = require("path"), vm = require("vm");
const [enginePath, dataDir] = process.argv.slice(1);
const store = () => { const m = new Map(); return {getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k)}; };
(async () => {
  const ctx = {console, Promise, Map, Set, JSON, Math, Object, Number, String, Array, Error, Date, isFinite, URLSearchParams, setTimeout,
    localStorage: store(), sessionStorage: store(), location: {hash: "", pathname: "/values.html", search: ""},
    history: {state: null, replaceState() {}},
    document: {addEventListener() {}, documentElement: {setAttribute() {}}},
    CustomEvent: class { constructor(t, i) { this.type = t; this.detail = i && i.detail; } }, dispatchEvent() { return true; }, addEventListener() {},
    fetch: (url) => Promise.resolve().then(() => {
      const file = path.join(dataDir, String(url).slice(dataDir.length + 1));
      if (!String(url).startsWith(dataDir + "/") || !fs.existsSync(file)) return {ok: false, status: 404, json: async () => null};
      return {ok: true, status: 200, json: async () => JSON.parse(fs.readFileSync(file, "utf8"))};
    })};
  ctx.window = ctx;
  ctx.DDF_PUBLIC_DATA = dataDir + "/";
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(enginePath, "utf8"), ctx, {filename: "ddf-engine-public.js"});
  await ctx.DDF.engine.ready;
  process.stdout.write(JSON.stringify(ctx.DDF.engine.meta()));
})().catch((e) => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""

SITE_SYNC = r"""
const fs = require("fs"), vm = require("vm");
const [sitePath, noticesJson] = process.argv.slice(1);
const src = fs.readFileSync(sitePath, "utf8");
const start = src.indexOf("/* ===== DDF Value basis notice (JEG-2063");
if (start < 0) throw new Error("notice block not found in site.js");
const block = src.slice(start);
const out = [];
for (const notice of JSON.parse(noticesJson)) {
  const els = [{tagName: "P", textContent: "", hidden: true}, {tagName: "SPAN", textContent: "", hidden: true}];
  const ctx = {Array, document: {readyState: "complete", querySelector: () => els[0], querySelectorAll: () => els,
    addEventListener() {}}, addEventListener() {}};
  ctx.window = ctx;
  ctx.DDF = {engine: {meta: () => ({ddfNotice: notice}), ready: {then(f) { f(); }}, on() {}}};
  vm.createContext(ctx);
  vm.runInContext(block, ctx);
  out.push(els.map((e) => ({text: e.textContent, hidden: e.hidden})));
}
process.stdout.write(JSON.stringify(out));
"""


class SiteNotice(unittest.TestCase):
    """The notice shows only during the fallback; the public one names no source."""

    def test_private_engine_meta(self):
        states = [{"week": 16, "ddf_basis": "projections", "_basis": {"isDefault": True}},
                  {"week": 16, "ddf_basis": "charts"}, {"week": 16},
                  # A reader's own basis wins over the fallback, so no notice (review of #2723).
                  {"week": 16, "ddf_basis": "projections", "_basis": {"isDefault": False}}]
        proc = subprocess.run([_node(), "-e", ENGINE_META, str(PRIVATE_ENGINE), json.dumps(states)],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        on, off, unknown, reader = json.loads(proc.stdout)
        self.assertEqual((reader["ddfBasis"], reader["ddfNotice"]), ("projections", None))
        self.assertEqual(on["ddfBasis"], "projections")
        # JEG-2102 (Jeremy, 2026-12-23): the "right now" wording; tests/test_jeg2102_basis_text.py owns the full set.
        self.assertIn("is based on projections right now", on["ddfNotice"])
        self.assertIn("Too few trade charts are still publishing", on["ddfNotice"])
        self.assertEqual((off["ddfBasis"], off["ddfNotice"]), ("charts", None))
        self.assertEqual((unknown["ddfBasis"], unknown["ddfNotice"]), (None, None))
        self.assertEqual(on["week"], 16)

    def _public_meta(self, basis: str) -> dict:
        cell = "ppr-12-sf0-q1w2f1-b7"
        alloc = {p: {"direct": 1, "flex": 0, "superflex": 0, "bench": 1, "lineup": 1, "rostered": 2}
                 for p in ("QB", "RB", "WR", "TE")}
        docs = {
            "grid.json": {"v": 1, "build": "t", "as_of": "2026-12-22T12:00:00+00:00", "week": 16, "prior_week": 15,
                          "held": False, "stamp": None, "cells": [cell], "mkt_basis": "projections",
                          "notice": "Market Consensus now averages projection-based values.", "ddf_basis": basis},
            "players.json": {"v": 1, "build": "t", "fields": ["key", "name", "pos", "team"],
                             "rows": [[1, "Player One", "WR", "DET"]]},
            f"{cell}.json": {"v": 1, "cell": cell, "build": "t", "as_of": "2026-12-22T12:00:00+00:00", "week": 16,
                             "fields": ["key", "ddf", "tier", "prior", "agr", "mkt", "vaw", "sd", "low", "mkt_sd"],
                             "alloc": alloc, "bench_share": {"QB": 1.0, "RB": 1.0, "WR": 1.0, "TE": 1.0, "overall": 1.0},
                             "rows": [[1, 40.0, "starter", 39.0, "m", 41.0, 38.0, 1.0, 0, 1.0]]},
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, doc in docs.items():
                (Path(tmp) / name).write_text(json.dumps(doc), encoding="utf-8")
            proc = subprocess.run([_node(), "-e", PUBLIC_META, str(PUBLIC_ENGINE), tmp],
                                  capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        return json.loads(proc.stdout)

    def test_public_engine_meta(self):
        on, off = self._public_meta("projections"), self._public_meta("charts")
        self.assertEqual(on["ddfBasis"], "projections")
        self.assertTrue(on["ddfNotice"])
        self.assertEqual((off["ddfBasis"], off["ddfNotice"]), ("charts", None))
        self.public_notice = on["ddfNotice"]
        import public_privacy as pp
        text = on["ddfNotice"]
        self.assertIsNone(pp.BANNED_RE.search(text), text)
        self.assertIsNone(pp.PLATFORM_RE.search(text), text)
        self.assertNotIn("chart", text.lower())
        self.assertEqual(pp.banned_findings("notice", text), [])

    def test_site_js_shows_it_only_during_the_fallback(self):
        text = "DDF Value is using the projection-source average this week."
        proc = subprocess.run([_node(), "-e", SITE_SYNC, str(SITE_JS), json.dumps([text, None])],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        on, off = json.loads(proc.stdout)
        self.assertEqual(on, [{"text": text, "hidden": False}, {"text": " " + text, "hidden": False}])
        self.assertEqual(off, [{"text": "", "hidden": True}, {"text": "", "hidden": True}])

    def test_explainer_does_not_contradict_itself(self):
        # Review of #2723, reworded in JEG-2110 (Jeremy, 2026-12-29): the page says it falls back, and never that it does not.
        text = (REPO / "app" / "values-explainer" / "template.html").read_text(encoding="utf-8")
        self.assertIn("With fewer than two current trade charts, DDF Value is the average of the projections until two charts "
                      "publish again. With no current projection either, it stays on the charts, and with none of those it is "
                      "blank.", text)
        self.assertNotIn("never a projection fallback", text)
        self.assertNotIn("That holds while two or more trade charts are current", text)

    def test_public_cells_must_share_the_grid_basis(self):
        src = (REPO / "pipelines" / "answer_tables.cjs").read_text(encoding="utf-8")
        self.assertIn("publicTable(loaded, parseCell(id), today, withPrior, gridBasis)", src)
        self.assertIn("!== expectDdfBasis", src)

    def test_pages_carry_the_hook_hidden(self):
        # Additions only: one hidden hook on Values (under the intro) and in Learn's DDF Value term; Full value logic
        # prints the sentence from its own ddfBasis.
        values = (REPO / "app" / "next" / "values.html").read_text(encoding="utf-8")
        self.assertEqual(values.count('<p class="notice" data-ddf-basis-notice hidden></p>'), 1)
        learn = (REPO / "app" / "next" / "learn.html").read_text(encoding="utf-8")
        term = learn[learn.index('id="g-ddf-value"'):]
        term = term[:term.index("</dd>")]
        self.assertIn("<span data-ddf-basis-notice hidden></span>", term)
        explainer = (REPO / "app" / "values-explainer" / "template.html").read_text(encoding="utf-8")
        self.assertIn('VP.ddfBasis === "projections"', explainer)
        builder = (REPO / "pipelines" / "build_values_explainer.py").read_text(encoding="utf-8")
        self.assertIn('"ddfBasis"', builder)


if __name__ == "__main__":
    unittest.main()


class UnpricedPlayerZero(unittest.TestCase):
    """Review of #2723: a search-only player shows DDF Value 0, not blank, while DDF Value is on the projections."""

    def test_projection_zero_follows_the_basis(self):
        src = (REPO / "app" / "trade-value-chart" / "assets" / "curve-widget.js").read_text(encoding="utf-8")
        self.assertIn('(familyOf(source) === "projection" && pipeline?.ddfBasis === "projections")', src)
