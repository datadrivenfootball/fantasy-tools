"""JEG-1029: reference parity for the connector's analyses (risers_fallers, compare_trade by_source,
audit_values), offline: node and the built dist/, no browser, no network.

Two halves, both against pipelines/value_reference.py (written from the methodology, not from the
engine):

1. get-values' new blocks (supabase/functions/get-values/analysis.ts, run by the parity runner on the
   function's own pipeline.ts): include=series is the page's Player values rows (the reference's
   rows("indexed") with the three DDF Value versions), include=prior is the VP-8 prior week (the
   reference's prior_result(): the same league, included set and pie on Week N-1's inputs), and
   include=audit's diagnostics are the reference's diagnostics() (pie, included set, each source's
   position counts). To 1e-6.
2. The tools against the page modules: tests/node/connector_analyses_driver.mjs runs the tools on the
   edge blocks and the page's own movers.js / trade.js on the reference's rows and prior week; the
   answers must be the same (risers, fallers, counts, disagreements, every compare row and verdict).
   The audit tools are checked against audit-pie.js / audit-source.js on the same inspection; the
   reference side of the audit is the diagnostics comparison in 1.

Data (JEG-2272): all of it runs on a dist whose seven sources all serve the newest week with three weeks saved
(tests/_current_sources.py), because a late or held chart in the day's data has no column to compare.
test_late_and_held_sources_stay_out runs half 1 and the compare tool with two charts weeks late and a projection held,
with three charts weeks late (DDF Value on the projections), with most sources a week behind, and on the day's own data.

The page half (the live page's getPriorWeek, Compare rows and audit models against the edge runner) is
tests/test_connector_analyses_page.py, which needs a browser.

Discrimination: test_broken_variants_fail runs the same comparisons on deliberately broken inputs (the
prior week priced on Week N-2's inputs, the prior week equal to this week, a source dropped from the prior week,
the published charts read as Adjusted instead of Indexed, compare sides swapped); each must fail.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pipelines"))

from tests import _render_env  # noqa: E402
from tests._current_sources import DETAIL, current_dist  # noqa: E402
from tests._window_change import comparable_history  # noqa: E402
from tests.test_week_history import _fixture_today  # noqa: E402

RUNNER = ROOT / "tests" / "_edge_pipeline_runner.cjs"
DRIVER = ROOT / "tests" / "node" / "connector_analyses_driver.mjs"
NODE = ["node", "--experimental-strip-types", "--no-warnings"]
DIST = ROOT / "dist"
HISTORY = DIST / "assets" / "history"
SENTINELS = ROOT / "tests" / "fixtures" / "get_values_pairing_sentinels.json"

SETTINGS = [("ppr", 12, 0), ("half_ppr", 10, 1), ("standard", 14, 0)]
SERIES = ["ddf_value", "ddf_value_charts", "ddf_value_projections", "fantasycalc", "usatoday", "fantasypros", "cbs",
          "espn", "cbsros", "razzball"]
DDF = {"ddf_value": "blended", "ddf_value_charts": "charts", "ddf_value_projections": "projections"}
CHARTS = ["fantasycalc", "usatoday", "fantasypros", "cbs"]
TOL = 1e-6


def edited_history(tmp, edit, dist):
    """A copy of the built week history with its index edited (JEG-1390 sentinels): fixture_built_at replaces the
    build stamp; served_null sets that source's served week to null (no saved week matches what it serves)."""
    out = Path(tmp) / "history"
    shutil.copytree(comparable_history(dist), out)
    index = json.loads((out / "index.json").read_text(encoding="utf-8"))
    if "fixture_built_at" in edit:
        index["fixture_built_at"] = edit["fixture_built_at"]
    if "served_null" in edit:
        index["served"][edit["served_null"]]["week"] = None
    (out / "index.json").write_text(json.dumps(index), encoding="utf-8")
    return out


def data_day(dist):
    return _fixture_today(json.loads((dist / DETAIL).read_text(encoding="utf-8")))


def run_edge(setting, dist, mutate=None, drop_entry=None, history=None):
    """dist: the build to read, always named by the caller (the real one or a current_dist()).
    drop_entry: (week, source), that week's saved entry for that source left out of the history.
    history: an edited_history() directory whose index replaces dist's. Both sides read two comparable weeks
    (tests/_window_change.py): the blank of a recorded window change is tests.test_jeg2109_week17_cap's check."""
    scoring, teams, sf = setting
    args = NODE + [str(RUNNER), "--scoring", scoring, "--teams", str(teams), "--superflex", str(sf),
                   "--dist", str(dist), "--include", "series,prior,audit"]
    if mutate:
        args += ["--mutate", mutate]
    args += ["--history-index", str(Path(history or comparable_history(dist)) / "index.json")]
    if drop_entry:
        args += ["--drop-entry", f"{drop_entry[0]}:{drop_entry[1]}"]
    env = {**os.environ, "TRADE_VALUE_TODAY": data_day(dist)}
    out = subprocess.run(args, capture_output=True, text=True, timeout=120, env=env)
    if out.returncode != 0:
        raise RuntimeError(f"edge runner failed: {out.stderr}")
    return json.loads(out.stdout)


def run_reference(setting, dist, drop_entry=None, history=None):
    """The reference's page rows (Indexed tab), its prior week per series, and its diagnostics.
    dist, drop_entry, history: as run_edge's. A held source is priced but not shown, so it is left out here."""
    import value_reference as ref
    inp = ref.Inputs.load(dist / DETAIL, today=date.fromisoformat(data_day(dist)))
    hist = ref.History(Path(history or comparable_history(dist)))
    if drop_entry:
        week, key = drop_entry
        del hist.week_doc(week)["sources"][key]
    # current_dist() takes the day's exclusions out, so the reference must not read them back from the repo.
    div = ref.load_divergence_exclusions(week=ref.freshness(inp)["current_week"]) if dist == DIST else set()
    scoring, teams, sf = setting
    out = ref.compute(inp, {"scoring": scoring, "teams": teams, "superflex": sf}, views=("indexed",), hist=hist,
                      divergence_exclusions=div)
    s = ref.Setting(inp, scoring, teams, sf, hist=hist, divergence_exclusions=div)
    prior_rows = (s.prior_result() or {}).get("rows") or {}
    st = s.state()
    shown = [key for key in SERIES if key not in st["hidden"]]
    rows = {str(k): {key: v.get(key) for key in shown} for k, v in out["views"]["indexed"].items()}
    prior = {}
    for key in DDF:
        entry = out["prior"]["indexed"][key]
        prior[key] = ({"available": True, "values": {str(k): v for k, v in entry["values"].items()},
                       "currentValues": {str(k): v for k, v in entry["currentValues"].items()},
                       "currentWeek": entry["currentWeek"], "priorWeek": entry["priorWeek"]}
                      if entry["available"] else {"available": False, "reason": "no prior week"})
    week = st["current_week"]
    for key in SERIES:
        if key in DDF:
            continue
        field = "indexed" if key in CHARTS else "adjusted"
        values = {str(k): r[field].get(key) for k, r in prior_rows.items()
                  if key in shown and r[field].get(key) is not None}
        if (hist.served(key) or {}).get("week") != week:
            values = {}     # a source's own change is against the week before the one IT serves, so not in this view
        prior[key] = ({"available": True, "values": values, "currentWeek": week, "priorWeek": week - 1}
                      if values else {"available": False, "reason": "no prior week" if week is None
                                                  else f"not priced in Week {week - 1}"})
    return {"rows": rows, "prior": prior, "diagnostics": out["pipeline"], "week": week,
            "included": list(st["included"])}


def run_driver(edge, reference, setting, swap=False):
    with tempfile.TemporaryDirectory() as tmp:
        e, r = Path(tmp) / "edge.json", Path(tmp) / "ref.json"
        e.write_text(json.dumps(edge), encoding="utf-8")
        r.write_text(json.dumps({"rows": reference["rows"], "prior": reference["prior"]}), encoding="utf-8")
        scoring, teams, sf = setting
        args = NODE + [str(DRIVER), "--edge", str(e), "--reference", str(r), "--scoring", scoring,
                       "--teams", str(teams), "--superflex", str(sf)] + (["--swap", "1"] if swap else [])
        out = subprocess.run(args, capture_output=True, text=True, timeout=120)
        if out.returncode != 0:
            raise RuntimeError(f"analyses driver failed: {out.stderr}")
        return json.loads(out.stdout)


def value_diffs(got: dict, want: dict, label: str) -> list[str]:
    """Players where two {player_key: value} maps disagree (a value on one side only counts)."""
    bad = []
    for k in sorted(set(got) | set(want)):
        a, b = got.get(k), want.get(k)
        if a is None and b is None:
            continue
        if a is None or b is None or abs(a - b) > TOL:
            bad.append(f"{label} {k}: edge {a}, reference {b}")
    return bad


def block_errors(edge: dict, reference: dict) -> list[str]:
    """Half 1: get-values' series, prior and audit blocks against the reference."""
    errors = []
    for key in SERIES:
        got = {k: v[key] for k, v in edge["series"].items() if key in v}
        want = {k: v[key] for k, v in reference["rows"].items() if v.get(key) is not None}
        errors += value_diffs(got, want, f"series {key}")
    prior = edge["prior"]
    if reference["week"] is None:
        # No served week (JEG-1390's other-build history): no pair to label, so the prior week is unavailable.
        if prior["available"]:
            errors.append(f"prior available {prior['prior_week']}->{prior['current_week']}, reference has no week")
    elif prior["current_week"] != reference["week"] or prior["prior_week"] != reference["week"] - 1:
        errors.append(f"prior pair {prior['prior_week']}->{prior['current_week']}, reference week {reference['week']}")
    for key in SERIES:
        # A source this week does not price or show has no entry in the block: nothing to compare, on both sides.
        got, want = prior["series"].get(key, {"available": False}), reference["prior"][key]
        if got["available"] != want["available"]:
            errors.append(f"prior {key}: available {got['available']} vs {want['available']}")
            continue
        if got["available"]:
            errors += value_diffs(got["values"], want["values"], f"prior {key}")
    diag, want = edge["audit"]["valuePipeline"], reference["diagnostics"]
    if abs(diag["pie"] - want["pie"]) > TOL:
        errors.append(f"pie {diag['pie']} vs {want['pie']}")
    if sorted(diag["included"]) != sorted(want["included"]):
        errors.append(f"included {diag['included']} vs {want['included']}")
    for src, s in want["sources"].items():
        if src not in diag["sources"]:      # left out of this week: right only when the reference lists nobody for it
            if any(p["listed"] for p in s["positions"].values()):
                errors.append(f"audit {src}: missing, the reference lists players")
            continue
        for pos, p in s["positions"].items():
            g = (diag["sources"][src].get("positions") or {}).get(pos) or {}
            for f in ("listed", "starters", "rostered", "nEstimated"):
                if g.get(f) != p[f]:
                    errors.append(f"audit {src} {pos} {f}: edge {g.get(f)}, reference {p[f]}")
    return errors


def tool_errors(out: dict) -> list[str]:
    """Half 2: each tool's answer against the page module run on the reference (or the same inspection)."""
    errors = []
    for part in ("risers", "compare", "health", "source", "disagreements", "empty"):
        if out["tools"].get(part) != out["page"].get(part):
            if isinstance(out["tools"].get(part), dict):
                for k in sorted(set(out["tools"][part]) | set(out["page"][part])):
                    if out["tools"][part].get(k) != out["page"][part].get(k):
                        errors.append(f"{part} {k}: tool {json.dumps(out['tools'][part].get(k))[:300]} "
                                      f"page {json.dumps(out['page'][part].get(k))[:300]}")
            else:
                errors.append(f"{part}: tool {json.dumps(out['tools'][part])[:300]} page {json.dumps(out['page'][part])[:300]}")
    return errors


class ConnectorAnalysesParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # dist/ and its week history from the committed fixtures (make sync), as the parity tests build it.
        _render_env.ensure_built()
        if not HISTORY.joinpath("index.json").exists():
            raise AssertionError("make sync wrote no week history to dist/assets/history")
        cls.dist = current_dist(DIST)
        cls.cases = {s: (run_edge(s, cls.dist), run_reference(s, cls.dist)) for s in SETTINGS}

    def test_blocks_match_reference(self):
        for setting, (edge, reference) in self.cases.items():
            with self.subTest(setting=setting):
                self.assertGreater(len(edge["series"]), 500)
                self.assertEqual(sorted(edge["prior"]["series"]), sorted(SERIES), "every source is compared")
                self.assertTrue(edge["prior"]["available"], edge["prior"]["reason"])
                self.assertGreater(len(edge["prior"]["series"]["ddf_value"]["values"]), 500)
                errors = block_errors(edge, reference)
                self.assertEqual(errors, [], f"{len(errors)} mismatches: {errors[:10]}")

    def test_tools_match_page_modules(self):
        for setting, (edge, reference) in self.cases.items():
            with self.subTest(setting=setting):
                out = run_driver(edge, reference, setting)
                ddf = out["tools"]["risers"]["ddf_value"]
                self.assertTrue(ddf["available"])
                self.assertGreater(ddf["counts"]["risers"] + ddf["counts"]["fallers"], 10)
                self.assertTrue(out["tools"]["disagreements"]["available"])
                self.assertGreaterEqual(len(out["tools"]["compare"]), 3)
                self.assertTrue(all(r["net"] is not None for r in out["tools"]["compare"][0]["rows"]))
                self.assertTrue(out["tools"]["health"])
                # JEG-1309: a source with no values has null totals and the page's line, never totals of 0.
                for src, e in out["tools"]["empty"].items():
                    self.assertEqual(e["totals"], {"published": None, "indexed": None, "adjusted": None}, src)
                    self.assertFalse(e["available"], src)
                errors = tool_errors(out)
                self.assertEqual(errors, [], f"{len(errors)} mismatches: {errors[:5]}")

    def test_late_and_held_sources_stay_out(self):
        every, charts_late = set(SERIES), ("usatoday", "fantasypros", "cbs")
        behind = ("espn", "razzball", "usatoday", "cbs")
        # out: sources with no column this week. unpaired: shown, but serving a later week than the one priced.
        for name, dist, out, unpaired in (
                ("two charts weeks late, a projection held",
                 current_dist(DIST, {"usatoday": 3, "cbs": 3}, ("razzball",)), {"usatoday", "cbs", "razzball"}, set()),
                ("three charts weeks late", current_dist(DIST, dict.fromkeys(charts_late, 3)), {*charts_late}, set()),
                ("most sources a week behind", current_dist(DIST, dict.fromkeys(behind, 1)), set(),
                 every - {*DDF, *behind}),
                ("the day's own data", DIST, None, None)):
            for setting in SETTINGS:
                with self.subTest(data=name, setting=setting):
                    edge, reference = run_edge(setting, dist), run_reference(setting, dist)
                    errors = block_errors(edge, reference)
                    self.assertEqual(errors, [], f"{len(errors)} mismatches: {errors[:10]}")
                    # Not tool_errors: for a source with no values the driver reports page totals of 0, and the page
                    # shows a line instead.
                    tools = run_driver(edge, reference, setting)
                    compare = tools["tools"]["compare"]
                    self.assertGreaterEqual(len(compare), 3)
                    self.assertEqual(compare, tools["page"]["compare"])
                    if out is None:
                        continue
                    for trade in compare:       # a source with no column has an empty net, never 0
                        nets = {row["series"]: row["net"] for row in trade["rows"]}
                        self.assertEqual({key: net for key, net in nets.items() if key in out}, dict.fromkeys(out & {*CHARTS}))
                    if name == "three charts weeks late":   # one current chart: DDF Value is the projections' (JEG-2063)
                        ddf, projections = ({k: v[key] for k, v in edge["series"].items() if key in v}
                                            for key in ("ddf_value", "ddf_value_projections"))
                        self.assertEqual(value_diffs(ddf, projections, "DDF Value on the projections"), [])
                    prior = edge["prior"]["series"]
                    self.assertEqual(set(prior), every - out)
                    self.assertEqual({key for key in prior if prior[key]["available"]}, every - out - unpaired)
                    # The check is not blind to a source that should have stayed out: one shown anyway is an error.
                    for key in out | unpaired:
                        leaked = copy.deepcopy(edge)
                        leaked["prior"]["series"][key] = leaked["prior"]["series"]["ddf_value"]
                        self.assertIn(f"prior {key}: available True vs False", block_errors(leaked, reference))

    def test_unpaired_source_prior_pairs_on_included_set(self):
        # JEG-1029 review (P2): an included source with no Week N-1 snapshot. VP-1.2: I is the sources
        # with one, this week is run on I and the prior week on I, so the Δ is over one source set. The
        # current side must be the run on I, not get-values' full run (Codex: +5.9 for Josh Allen).
        setting = SETTINGS[0]
        week = self.cases[setting][1]["week"]
        drop = (week - 1, "fantasycalc")
        edge, reference = run_edge(setting, self.dist, drop_entry=drop), run_reference(setting, self.dist, drop_entry=drop)
        self.assertNotIn("fantasycalc", reference["included"])
        self.assertGreater(len(reference["included"]), 1)
        prior = edge["prior"]
        self.assertTrue(prior["available"], prior["reason"])
        self.assertEqual((prior["current_week"], prior["prior_week"]), (week, week - 1))
        self.assertFalse(prior["series"]["fantasycalc"]["available"])
        errors = []
        for key in SERIES:
            got, want = prior["series"][key], reference["prior"][key]
            if key == "fantasycalc":
                continue
            self.assertEqual(got["available"], want["available"], key)
            if not got["available"]:
                continue
            errors += value_diffs(got["values"], want["values"], f"prior {key}")
            # This week's side: the reference's rows, which are the run on I. Since JEG-1385 get-values'
            # own run is on I, so a series without current_values is read from the series block.
            now = {k: v[key] for k, v in reference["rows"].items() if v.get(key) is not None}
            current = got.get("current_values")
            if current is None:
                current = {k: v[key] for k, v in edge["series"].items() if key in v}
            errors += value_diffs(current, now, f"current {key}")
            if key in DDF:
                errors += value_diffs(got["current_values"], want["currentValues"], f"currentValues {key}")
        self.assertEqual(errors, [], f"{len(errors)} mismatches: {errors[:10]}")
        # risers_fallers on these blocks is the page's movers.js on the reference's pair.
        out = run_driver(edge, reference, setting)
        self.assertEqual(out["tools"]["risers"], out["page"]["risers"])

    def test_unpaired_source_prices_this_week_on_included_set(self):
        # JEG-1385: VP-1.2 applies to get-values' own run, not only the prior block. With one included
        # source's Week N-1 entry left out, this week is priced on the sources that have it: the values
        # answer, the series, the prior week and the audit (pie, included set, positions) match the
        # reference, and the source is shown but not counted. On main get-values priced on every source.
        # JEG-1390: another build's history pairs nothing, and a source with no served week never pairs.
        rows = json.loads(SENTINELS.read_text(encoding="utf-8"))["rows"]
        self.assertGreaterEqual(len(rows), 5)
        for row in rows:
            setting, src, unpaired = tuple(row["setting"]), row["drop_source"], row["expect_unpaired"]
            with self.subTest(sentinel=row["id"]), tempfile.TemporaryDirectory() as tmp:
                history = edited_history(tmp, row["index_edit"], self.dist) if row.get("index_edit") else None
                week = run_reference(setting, self.dist)["week"]
                drop = (week - 1, src)
                edge = run_edge(setting, self.dist, drop_entry=drop, history=history)
                reference = run_reference(setting, self.dist, drop_entry=drop, history=history)
                included = edge["audit"]["valuePipeline"]["included"]
                self.assertGreater(len(reference["included"]), 1)
                for key in unpaired:
                    self.assertNotIn(key, reference["included"])
                    self.assertNotIn(key, included)
                    self.assertIn(key, edge["audit"]["players"], "an unpaired source is shown, never dropped")
                    reason = {e["key"]: e["reason"] for e in edge["audit"]["excluded"]}.get(key, "")
                    self.assertTrue(reason.startswith("no prior week: "), f"{key}: {reason!r}")
                if not unpaired:
                    self.assertIn(src, reference["included"])
                    self.assertIn(src, included)
                errors = block_errors(edge, reference)
                want = {k: v["ddf_value"] for k, v in reference["rows"].items() if v.get("ddf_value") is not None}
                errors += value_diffs(edge["values"], want, "values")
                self.assertEqual(errors, [], f"{len(errors)} mismatches: {errors[:10]}")

    def test_broken_variants_fail(self):
        setting = SETTINGS[0]
        edge, reference = self.cases[setting]

        def same_week(e):
            for key, entry in e["prior"]["series"].items():
                if entry["available"]:
                    entry["values"] = {k: v[key] for k, v in e["series"].items() if key in v}

        def drop_source(e):
            e["prior"]["series"]["fantasycalc"] = {"available": False, "reason": "dropped"}

        def adjusted_charts(e):
            for k, v in e["series"].items():
                for key in CHARTS:
                    if key in v and e["audit"]["rows"][k]["adjusted"].get(key) is not None:
                        v[key] = e["audit"]["rows"][k]["adjusted"][key]

        broken = {"prior week from Week N-2": run_edge(setting, self.dist, mutate="two-weeks-back")}
        for name, fn in {"prior week equals this week": same_week, "a source dropped from the prior week": drop_source,
                         "charts read as Adjusted": adjusted_charts}.items():
            e = copy.deepcopy(edge)
            fn(e)
            broken[name] = e
        for name, e in broken.items():
            with self.subTest(variant=name):
                self.assertNotEqual(block_errors(e, reference), [], f"the block check did not catch: {name}")
        # The tool half on its own: a tool reading broken blocks no longer matches the page on the reference.
        for name in ("prior week equals this week", "charts read as Adjusted"):
            with self.subTest(variant=f"tool on {name}"):
                self.assertNotEqual(tool_errors(run_driver(broken[name], reference, setting)), [])
        with self.subTest(variant="compare sides swapped"):
            out = run_driver(edge, reference, setting, swap=True)
            self.assertNotEqual(out["tools"]["compare"], out["page"]["compare"])


if __name__ == "__main__":
    unittest.main()
