"""The pie's total basis for the value pipeline (JEG-1745).

Jeremy, 2026-11-28: "engine fixed at $200 per team" (stage 1, opt-in); then
2026-12-09: "in a 12 team league, the whole pie is 12 x 200. In a 14 team
league 14 * 200. 8 team, 8 x 200." and "we just want to adjust scales". The
default pie is 200 x teams ("per_team"); 28 x teams x starting slots
("per_slot_28", the old OC-1 total) stays as an option to reproduce earlier
results.

What these tests hold:
- Default: the basis is per_team in the JS engine, the Python reference, the
  spec reference and the expected-starts model; a setting id without the key
  is unchanged, and per_slot_28 gets its own id.
- The clean-room reference, the Python reference and the JS engine reproduce
  tests/fixtures/value_pipeline_worked_example_per_team.json at the default,
  whose money leaves are the hand-checked base fixture's times 400 / 280 (the
  base fixture declares pie_basis "per_slot_28" so its hand-checked numbers
  stay reproducible). Nothing that is not money (allocation, weights,
  ranking) moves.
- Live data: every included source's Adjusted values and DDF Value sum to
  200 x teams at 8/10/12/14 teams in all three scorings, default and
  superflex rosters, and every value is the per_slot_28 value times one factor.
"""
from __future__ import annotations

import copy
import json
import math
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))

import expected_starts_model as esm  # noqa: E402
import value_reference as vr  # noqa: E402
from spec_reference import value_pipeline as vp  # noqa: E402
from spec_reference import worked_example as we  # noqa: E402

BASE = ROOT / "tests" / "fixtures" / "value_pipeline_worked_example.json"
PER_TEAM = ROOT / "tests" / "fixtures" / "value_pipeline_worked_example_per_team.json"
DRIVER = ROOT / "tests" / "value_pipeline_driver.js"
VALUE_MODEL = ROOT / "app" / "trade-value-chart" / "assets" / "value-model.js"
TOL = 1e-6
# Setting changes: OLD = the per_slot_28 option; DEFAULT drops the base
# fixture's explicit basis so the run takes the default.
OLD = {"pie_basis": "per_slot_28"}
DEFAULT = {"pie_basis": None}


def _base():
    return json.loads(BASE.read_text(encoding="utf-8"))


def _per_team():
    return json.loads(PER_TEAM.read_text(encoding="utf-8"))


def walk(expected, actual, path="", out=None):
    """Expected-led walk: every expected leaf must be in actual within TOL."""
    out = [] if out is None else out
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            out.append(f"{path}: expected an object, got {actual!r}")
            return out
        for k, v in expected.items():
            if k not in actual:
                out.append(f"{path}.{k}: missing")
            else:
                walk(v, actual[k], f"{path}.{k}", out)
    elif isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            out.append(f"{path}: list mismatch")
            return out
        for i, (e, a) in enumerate(zip(expected, actual)):
            walk(e, a, f"{path}[{i}]", out)
    elif isinstance(expected, bool) or expected is None or isinstance(expected, str):
        if expected != actual:
            out.append(f"{path}: {expected!r} != {actual!r}")
    elif isinstance(expected, (int, float)):
        if not isinstance(actual, (int, float)) or abs(expected - actual) > TOL:
            out.append(f"{path}: {expected} != {actual}")
    return out


def _spec_rows(res: dict) -> dict:
    """The clean-room result's rows keyed as strings (the fixture's keys)."""
    out = {}
    for k, r in res["rows"].items():
        row = {f: r[f] for f in ("adjusted", "vorp_vs_waivers", "indexed") if f in r}
        for f in ("ddf_blended", "ddf_charts", "ddf_projections"):
            if f in r:
                row[f] = r[f]
        out[str(k)] = row
    return out


def _numeric_leaves(x, path=""):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from _numeric_leaves(v, f"{path}/{k}")
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from _numeric_leaves(v, f"{path}[{i}]")
    elif isinstance(x, (int, float)) and not isinstance(x, bool):
        yield path, float(x)


def assert_one_factor(case, default: dict, flag_on: dict, ratio: float, tol: float = 1e-9):
    """Every numeric leaf is either unchanged or the default times ratio."""
    a, b = dict(_numeric_leaves(default)), dict(_numeric_leaves(flag_on))
    case.assertEqual(set(a), set(b))
    moved = 0
    for path, x in a.items():
        y = b[path]
        if abs(x - y) <= tol:
            continue
        moved += 1
        case.assertAlmostEqual(y, x * ratio, delta=tol * max(1.0, abs(y)), msg=path)
    case.assertGreater(moved, 0)


class Defaults(unittest.TestCase):
    def test_default_basis_is_200_per_team(self):
        for teams in (8, 10, 12, 14):
            for sf in (0, 1):
                lg = vr.League(teams=teams, slots={"QB": 1, "RB": 2, "WR": 2, "TE": 1}, flex=1, superflex=sf)
                self.assertEqual(lg.pie_basis, "per_team")
                self.assertEqual(lg.pie, 200.0 * teams)
                s = vp.Setting(teams=teams, slots={"QB": 1, "RB": 2, "WR": 2, "TE": 1}, flex=1, superflex=sf)
                self.assertEqual(s.pie_basis, "per_team")
                self.assertEqual(s.pie(), 200.0 * teams)
            self.assertEqual(esm._pie(teams, 7), 200.0 * teams)
        self.assertEqual(vr.DEFAULT_PIE_BASIS, "per_team")
        self.assertEqual(vp.DEFAULT_PIE_BASIS, "per_team")
        self.assertEqual(esm.DEFAULT_PIE_BASIS, "per_team")
        self.assertEqual(vr.pie_total(10, 7, budget_per_team=150), 1500.0)

    def test_per_slot_28_option_keeps_the_old_pie(self):
        lg = vr.League(teams=12, slots={"QB": 1, "RB": 2, "WR": 2, "TE": 1}, flex=1, pie_basis="per_slot_28")
        self.assertEqual(lg.pie, 2352.0)
        self.assertEqual(vr.League(teams=12, slots={"QB": 1, "RB": 2, "WR": 2, "TE": 1}, flex=1,
                                   superflex=1, pie_basis="per_slot_28").pie, 2688.0)
        s = vp.Setting(teams=12, slots={"QB": 1, "RB": 2, "WR": 2, "TE": 1}, flex=1, pie_basis="per_slot_28")
        self.assertEqual(s.pie(), 2352.0)
        self.assertEqual(esm._pie(12, 7, "per_slot_28"), 2352.0)
        self.assertEqual(esm._pie(10, 8, "per_slot_28"), 2240.0)

    def test_unknown_basis_is_refused(self):
        with self.assertRaises(ValueError):
            vr.pie_total(12, 7, "per_roster")
        with self.assertRaises(ValueError):
            vp.Setting(teams=12, slots={"QB": 1}, pie_basis="per_roster").pie()
        with self.assertRaises(ValueError):
            esm._pie(12, 7, "per_roster")

    def test_setting_id_unchanged_without_the_key(self):
        spec = {"scoring": "ppr", "teams": 12, "superflex": 0}
        self.assertEqual(vr.setting_id(spec), "ppr/12/sf0")
        self.assertEqual(vr.setting_id({**spec, "pie_basis": "per_team"}), "ppr/12/sf0")
        self.assertEqual(vr.setting_id({**spec, "pie_basis": "per_team", "budget_per_team": 200}), "ppr/12/sf0")
        self.assertEqual(vr.setting_id({**spec, "pie_basis": "per_slot_28"}), "ppr/12/sf0/pie:per_slot_28")
        self.assertEqual(vr.setting_id({**spec, "pie_basis": "per_team", "budget_per_team": 150}),
                         "ppr/12/sf0/pie:per_team150")
        self.assertEqual(vr.setting_id({**spec, "budget_per_team": 150}), "ppr/12/sf0/pie:per_team150")


class FixtureIsDerivedFromTheBase(unittest.TestCase):
    """The flag-on fixture is the base fixture scaled, not a pipeline run."""

    def test_rebuild_matches_committed(self):
        sys.path.insert(0, str(ROOT / "tests"))
        import build_per_team_worked_example as b
        self.assertEqual(json.loads(json.dumps(b.build(_base()))), _per_team())

    def test_base_fixture_declares_the_old_basis(self):
        self.assertEqual(_base()["setting"]["pie_basis"], "per_slot_28")
        self.assertEqual(_base()["expected"]["pie"], 280.0)

    def test_scale_and_pie(self):
        fx = _per_team()
        self.assertEqual(fx["expected"]["pie"], 400.0)
        self.assertAlmostEqual(fx["scale"], 400.0 / 280.0, places=15)
        self.assertEqual(len(fx["expected"]["rows"]), 30)


class SpecReferenceDefault(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base, cls.fx = _base(), _per_team()
        cls.default = we.run_fixture(cls.base)   # the base fixture's per_slot_28
        cls.on = we.run_fixture(cls.base, DEFAULT)
        cls.explicit = we.run_fixture(cls.base, cls.fx["setting_change"])

    def test_default_equals_explicit_per_team(self):
        self.assertEqual(self.on["pie"], 400.0)
        self.assertEqual(walk(self.explicit, self.on, "default"), [])

    def test_reproduces_the_per_team_fixture(self):
        exp = self.fx["expected"]
        problems = walk({"pie": exp["pie"], "group_budgets": exp["group_budgets"]}, self.on, "on")
        walk(exp["rows"], _spec_rows(self.on), "on.rows", problems)
        for src, ix in exp["indexed"].items():
            walk({k: ix[k] for k in ("factor", "ddf_total")}, self.on["indexed"][src], f"on.indexed.{src}", problems)
        walk(self.fx["unchanged"], self.on, "on", problems)
        self.assertEqual(problems, [], "\n".join(problems[:40]))

    def test_per_slot_28_run_does_not_match_the_per_team_fixture(self):
        problems = walk(self.fx["expected"]["rows"], _spec_rows(self.default), "default.rows")
        self.assertGreater(len(problems), 100)

    def test_every_included_source_totals_the_per_team_pie(self):
        for s in self.on["included"]:
            players = self.on["sources"][s]["players"].values()
            self.assertAlmostEqual(sum(p["adjusted"] for p in players), 400.0, 9, s)
            self.assertAlmostEqual(sum(p["vorp_display"] for p in players), 400.0, 9, s)

    def test_one_factor_over_the_whole_result(self):
        assert_one_factor(self, self.default, self.on, 400.0 / 280.0)

    def test_expected_starts_and_fractional_variants_are_one_factor(self):
        inp = we.fixture_inputs(self.base)
        for name in ("variant_expected_starts", "variant_expected_starts_override", "variant_fractional_seats"):
            var = self.base[name]
            runs = []
            for extra in (OLD, DEFAULT):
                s = copy.deepcopy(self.base["setting"])
                s.update(var.get("setting_change") or {})
                s.update(extra)
                runs.append(vp.run_week(vp.Setting.from_fixture(s), inp["pos_of"], inp["sources"],
                                        inp["included"], names=inp["names"], lineup=var.get("lineup")))
            ratio = runs[1]["pie"] / runs[0]["pie"]
            self.assertEqual(runs[1]["pie"], 200.0 * self.base["setting"]["teams"], name)
            assert_one_factor(self, runs[0], runs[1], ratio)


class PythonReferenceDefault(unittest.TestCase):
    def _run(self, fx, **league_kw):
        s = fx["setting"]
        league = vr.League(teams=s["teams"], slots=dict(s["slots"]), flex=s["flex"], superflex=s["superflex"],
                           bench=s["bench_per_team"], bench_share=s["bench_share"],
                           flex_eligible=tuple(s["flex_eligible"]), seat_sigma=s.get("seat_sigma"), **league_kw)
        sources = {k: vr.SourceInput(k, v["family"], {int(i): float(x) for i, x in v["values"].items()})
                   for k, v in fx["inputs"].items()}
        pos_of = {int(i): p["pos"] for i, p in fx["players"].items()}
        included = [k for k, v in fx["inputs"].items() if v["status"] == "included"]
        return vr.run_pipeline(league, sources, pos_of, included)

    def test_reproduces_the_per_team_fixture(self):
        base, fx = _base(), _per_team()
        on = self._run(base)   # League's default basis
        self.assertEqual(on["pie"], 400.0)
        problems = []
        for key, row in fx["expected"]["rows"].items():
            r = on["rows"][int(key)]
            walk(row["adjusted"], r["adjusted"], f"rows.{key}.adjusted", problems)
            for f, name in (("ddf_blended", "blended"), ("ddf_charts", "charts"), ("ddf_projections", "projections")):
                walk(row[f]["value"], r["ddf"][name]["value"], f"rows.{key}.{f}", problems)
        self.assertEqual(problems, [], "\n".join(problems[:40]))

    def test_one_factor_against_per_slot_28(self):
        base = _base()
        old, on = self._run(base, **OLD), self._run(base)
        self.assertEqual(old["pie"], 280.0)
        assert_one_factor(self, old, on, 400.0 / 280.0)


class EngineDefault(unittest.TestCase):
    """The JS engine's default is the per-team total (setting.pie_basis
    absent); setting.pie_basis "per_slot_28" and input.pie (the driver's
    --pie) still work."""

    @classmethod
    def setUpClass(cls):
        node = shutil.which("node")
        if node is None:
            raise unittest.SkipTest("node not installed")
        cls.node = node
        cls.base, cls.fx = _base(), _per_team()

    def run_engine(self, *extra):
        cmd = [self.node, str(DRIVER), str(VALUE_MODEL), str(BASE), "--no-promotion-model",
               "--flex-bench-seats", *extra]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        return json.loads(proc.stdout)

    def test_reproduces_the_per_team_fixture(self):
        on = self.run_engine("--setting", json.dumps(DEFAULT))
        exp = self.fx["expected"]
        problems = walk({"pie": exp["pie"], "group_budgets": exp["group_budgets"], "indexed": exp["indexed"],
                         "rows": exp["rows"]}, on, "engine")
        walk(self.fx["unchanged"], on, "engine", problems)
        self.assertEqual(problems, [], "\n".join(problems[:40]))

    def test_explicit_pie_and_basis_options(self):
        self.assertEqual(self.run_engine()["pie"], 280.0)   # the base fixture's per_slot_28
        self.assertEqual(self.run_engine("--setting", json.dumps({"pie_basis": "per_team"}))["pie"], 400.0)
        self.assertEqual(self.run_engine("--setting", json.dumps({"budget_per_team": 150, "pie_basis": None}))
                         ["pie"], 300.0)
        self.assertEqual(self.run_engine("--pie", "123")["pie"], 123.0)

    def test_a_null_budget_is_the_default_in_the_js_engine_and_the_spec_reference(self):
        null = {**DEFAULT, "budget_per_team": None}
        self.assertEqual(self.run_engine("--setting", json.dumps(null))["pie"], 400.0)
        setting = {**copy.deepcopy(self.base["setting"]), **null}
        self.assertEqual(vp.Setting.from_fixture(setting).pie(), 400.0)

    def test_matches_the_python_references_on_the_variants(self):
        inp = we.fixture_inputs(self.base)
        for name in ("variant_expected_starts", "variant_fractional_seats"):
            var = self.base[name]
            s = copy.deepcopy(self.base["setting"])
            s.update(var.get("setting_change") or {})
            s.update(DEFAULT)
            ref = vp.run_week(vp.Setting.from_fixture(s), inp["pos_of"], inp["sources"], inp["included"],
                              names=inp["names"], lineup=var.get("lineup"))
            eng = self.run_engine("--variant", name, "--setting", json.dumps(DEFAULT))
            self.assertEqual(eng["pie"], ref["pie"], name)
            problems = walk(_spec_rows(ref), {k: {f: v for f, v in r.items()} for k, r in eng["rows"].items()},
                            f"{name}.rows")
            self.assertEqual(problems, [], f"{name}\n" + "\n".join(problems[:40]))


class LiveDefault(unittest.TestCase):
    """The committed snapshot at every team count and scoring, at the default."""

    @classmethod
    def setUpClass(cls):
        cls.inp = vr.Inputs.load(vr.FIXTURE, vr.PLAYERS)
        # The built history (make sync) gives a prior week; absent, VP-8 is skipped.
        cls.hist = vr.History(vr.HISTORY) if (vr.HISTORY / "index.json").exists() else None

    def _pair(self, scoring, teams, sf):
        out = []
        for kw in (OLD, {}):
            s = vr.Setting(self.inp, scoring, teams, sf, hist=self.hist, **kw)
            out.append((s, s.result(), s.state()))
        return out

    def test_a_null_budget_is_the_default_in_the_python_reference(self):
        spec = {"scoring": "ppr", "teams": 12, "superflex": 0}
        null = vr.compute(self.inp, {**spec, "budget_per_team": None}, views=("indexed",))
        self.assertEqual(null["views"], vr.compute(self.inp, spec, views=("indexed",))["views"])

    def test_every_source_and_ddf_sum_to_budget_times_teams(self):
        for sf in (0, 1):
            for scoring in vr.SCORINGS:
                for teams in (8, 10, 12, 14):
                    (_, d, _), (s, r, st) = self._pair(scoring, teams, sf)
                    tag = f"{scoring}/{teams}/sf{sf}"
                    target = 200.0 * teams
                    self.assertEqual(r["pie"], target, tag)
                    for src in st["included"]:
                        tot = math.fsum(row["adjusted"].get(src) or 0.0 for row in r["rows"].values())
                        self.assertAlmostEqual(tot, target, 6, f"{tag} {src}")
                    # On the projections basis (JEG-2063) a projection held for a player is skipped, not
                    # counted 0 (JEG-2081), so his mean runs over fewer sources and the plain total sits a
                    # little above the pie. Putting each skipped source back as 0 gives the pie exactly.
                    used = [row["ddf"]["blended"] for row in r["rows"].values()
                            if row["ddf"]["blended"]["value"] is not None]
                    full = max(len(d_["sources"]) for d_ in used) if r["ddf_basis"] == "projections" else None
                    ddf = math.fsum(d_["value"] * (len(d_["sources"]) / full if full else 1.0) for d_ in used)
                    self.assertAlmostEqual(ddf, target, 6, tag)
                    ratio = target / d["pie"]
                    for key, row in r["rows"].items():
                        base = d["rows"][key]
                        for src, v in row["adjusted"].items():
                            if v is not None:
                                self.assertAlmostEqual(v, base["adjusted"][src] * ratio, 9, f"{tag} {key} {src}")
                        b, v = base["ddf"]["blended"]["value"], row["ddf"]["blended"]["value"]
                        self.assertEqual(b is None, v is None)
                        if v is not None:
                            self.assertAlmostEqual(v, b * ratio, 9, f"{tag} {key}")
                    # VP-8: the prior week runs on the same League, so the same pie.
                    prior = s.prior_result()
                    if prior is not None:
                        self.assertEqual(prior["pie"], target, tag)

    def test_compute_reads_the_basis_from_the_setting_spec(self):
        spec = {"scoring": "ppr", "teams": 12, "superflex": 1}
        out = vr.compute(self.inp, spec, views=("indexed",))
        self.assertEqual(out["pipeline"]["pie"], 2400.0)
        self.assertEqual(vr.compute(self.inp, {**spec, "pie_basis": "per_slot_28"}, views=("indexed",))
                         ["pipeline"]["pie"], 2688.0)


if __name__ == "__main__":
    unittest.main()
