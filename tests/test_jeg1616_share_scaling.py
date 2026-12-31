"""JEG-1616 (option B, Jeremy 2026-12-24): a reader's position shares set the charts' split W as they are, and scale the
projections' own split W_proj by the same change (share / W's own share, renormalized to 1) instead of replacing it.

Before, any custom share put the projections on the charts' split. While DDF Value runs on the projections (JEG-2063) a
0.1-point edit of RB moved the top RB from 75.2 to 59.0 (full PPR, 12 teams, 2026-12-24).

- Python reference: W equals the shares; W_proj equals its own split scaled and renormalized; W's own shares change
  nothing; a 0.1-point edit moves no W_proj group by more than 0.005; raising a position raises it and lowers the rest.
- The clean-room spec reference and the engine (built dist) equal the Python reference with shares set, on 1QB and
  superflex: both weight sets, DDF Value and DDF Projections.
- Learn > How we get our numbers derives the engine's own weight for a chart and for a projection with shares set, and
  its printed formula for the projection gives that weight.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
RUNNER = ["node", "--experimental-strip-types", "--no-warnings", str(ROOT / "tests" / "_edge_pipeline_runner.cjs")]
TOL = 1e-6
SHARES = {"QB": 0.12, "RB": 0.35, "WR": 0.40, "TE": 0.13}
SETTINGS = [("ppr", 12, 0), ("half_ppr", 12, 1), ("standard", 10, 0)]
import value_reference as vr  # noqa: E402


def totals(w):
    return {p: w[f"{p}|starter"] + w[f"{p}|bench"] for p in vr.POSITIONS}


def edited(base, pos, step):
    """base with one share moved by step and the rest giving it up in proportion (the page's setter)."""
    want = base[pos] + step
    return {p: want if p == pos else v * (1 - want) / (1 - base[pos]) for p, v in base.items()}


class ShareScaling(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tests import _render_env
        from tests.test_week_history import _fixture_today
        _render_env.ensure_built()
        os.environ.pop("DDF_VALUE_SPLIT", None)
        cls.today = _fixture_today()
        cls.inp = vr.Inputs.load(today=date.fromisoformat(cls.today))

    def weights(self, setting, shares=None):
        res = vr.Setting(self.inp, *setting, position_shares=shares).result()
        return res["ddf_weights"], res["ddf_weights_projections"]

    def test_one_allocation_formula(self):
        # The rule itself, on one ddf_weights call (a league's weights are the mean over its allocations).
        def source(family, w):
            return {"family": family, "weights": w, "positions": {p: {"method": "x"} for p in vr.POSITIONS},
                    "starter_mix": {p: 0.25 for p in vr.POSITIONS}, "bench_mix": {p: 0.25 for p in vr.POSITIONS}}
        chart = dict(zip(vr.GROUPS, (0.06, 0.02, 0.30, 0.10, 0.32, 0.10, 0.08, 0.02)))
        proj = dict(zip(vr.GROUPS, (0.05, 0.01, 0.40, 0.14, 0.24, 0.08, 0.06, 0.02)))
        det = {"c": source("chart", chart), "p": source("projection", proj)}
        league = vr.Setting(self.inp, "ppr", 12, position_shares=SHARES).league
        w = vr.ddf_weights(league, det, ["c", "p"], computed_share=True)
        wp = vr.ddf_weights(league, det, ["c", "p"], computed_share=True, family="projection",
                            reader_base=w["weights_before_shares"])["weights"]
        own = totals(w["weights_before_shares"])
        raw = {g: proj[g] * SHARES[g[:2]] / own[g[:2]] for g in vr.GROUPS}
        for g in vr.GROUPS:
            self.assertAlmostEqual(wp[g], raw[g] / sum(raw.values()), places=12, msg=g)
        for p in vr.POSITIONS:
            self.assertAlmostEqual(totals(w["weights"])[p], SHARES[p], places=12)

    def test_small_edit_is_a_small_change_in_the_right_direction(self):
        for setting in SETTINGS:
            w, wp = self.weights(setting)
            own, before = totals(w), totals(wp)
            self.assertGreater(max(abs(own[p] - before[p]) for p in own), 0.02, "the two splits must differ to test this")
            for pos in vr.POSITIONS:
                with self.subTest(setting=setting, pos=pos):
                    _w, tiny = self.weights(setting, edited(own, pos, 0.001))
                    self.assertAlmostEqual(sum(tiny.values()), 1.0, places=9)
                    self.assertLess(max(abs(tiny[g] - wp[g]) for g in wp), 0.005)
                    after_w, after = self.weights(setting, edited(own, pos, 0.05))
                    self.assertAlmostEqual(totals(after_w)[pos], own[pos] + 0.05, places=9)
                    self.assertGreater(totals(after)[pos], before[pos])
                    for other in set(vr.POSITIONS) - {pos}:
                        self.assertLess(totals(after)[other], before[other], other)

    def compare(self, got, want, label):
        bad = [k for k in set(got) | set(want) if abs((got.get(k) or 0) - (want.get(k) or 0)) > TOL]
        self.assertGreater(len(want), 50)
        self.assertEqual(bad[:10], [], f"{label}: {len(bad)} players differ")

    def test_spec_reference_equals_reference_with_shares(self):
        from spec_reference import pipeline_live as pl
        from spec_reference import value_pipeline as sp
        data, cfg = pl.load(pl.default_paths()), pl.lineup_config()
        lineup = sp.resolve_lineup(cfg) if cfg else None
        for sc, t, sf in SETTINGS:
            with self.subTest(setting=(sc, t, sf)):
                spec = pl.run_setting(data, sc, t, sf, {}, lineup, setting_extra={"position_shares": SHARES})
                st = vr.Setting(self.inp, sc, t, sf, position_shares=SHARES)
                res = st.result()
                if sorted(spec["included"]) != sorted(res["included"]):
                    self.skipTest("the two references include different sources this week (JEG-1569's test covers that)")
                for g, v in res["ddf_weights"].items():
                    self.assertAlmostEqual(spec["ddf_weights"][g], v, places=12, msg=g)
                rows = st.rows("adj")
                for key in ("ddf_value", "ddf_value_projections"):
                    self.compare({str(k): v for k, v in spec["values"]["adjusted"][key].items()},
                                 {str(k): v.get(key) for k, v in rows.items()}, key)

    def test_engine_equals_reference_with_shares(self):
        env = {k: v for k, v in os.environ.items() if k != "DDF_VALUE_SPLIT"}
        env["TRADE_VALUE_TODAY"] = self.today

        def edge(league, *extra):
            out = subprocess.run(RUNNER + ["--league", json.dumps(league), "--dist", str(ROOT / "dist"), *extra],
                                 capture_output=True, text=True, timeout=180, env=env)
            self.assertEqual(out.returncode, 0, out.stderr[-800:])
            return json.loads(out.stdout)

        for sc, t, sf in SETTINGS:
            with self.subTest(setting=(sc, t, sf)):
                league = {"scoring": sc, "teams": t, "shares": SHARES, **({"roster": {"SUPERFLEX": 1}} if sf else {})}
                st = vr.Setting(self.inp, sc, t, sf, position_shares=SHARES, hist=vr.History(vr.HISTORY))
                res, got = st.result(), edge(league, "--dump-weights", "1")
                for key in ("ddf_weights", "ddf_weights_projections"):
                    for g, v in res[key].items():
                        self.assertAlmostEqual(got[key][g], v, places=9, msg=f"{key} {g}")
                self.compare({str(k): v for k, v in edge(league).items()},
                             {str(k): v.get("ddf_value") for k, v in st.rows("adj").items()}, "ddf_value")

    def test_learn_page_derives_the_engine_weight(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            from tests import _render_env
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        from tests import _render_env
        from tests._dist_server import serve
        read = """(shares) => { const C = window.TradeValueCurveControls, L = window.DDFLearnEngine;
          C.setPositionWeights(shares); const snap = L.snapshot(), ins = snap.inspection, out = [];
          ['fantasycalc', 'espn'].forEach(s => ['QB', 'RB', 'WR', 'TE'].forEach(pos => {
            const k = Object.keys(ins.players[s] || {}).find(k => ins.players[s][k].pos === pos), w = k && L.worked(snap, s, k);
            if (w) out.push({s, pos, start: w.starterWeightInputs, fill: w.fillInWeightInputs}); }));
          C.setPositionWeights(null); return out; }"""
        with serve() as base, sync_playwright() as pw:
            browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable(pw))
            page = browser.new_page()
            page.goto(base + "/learn.html#numbers/pie?scoring=ppr&teams=12", wait_until="load", timeout=60000)
            page.wait_for_function("() => window.DDFNumbers && DDFNumbers.snapshot() && document.getElementById('nx-loading').hidden", timeout=60000)
            got = page.evaluate(read, SHARES)
            browser.close()
        self.assertEqual({(g["s"], g["pos"]) for g in got}, {(s, p) for s in ("fantasycalc", "espn") for p in vr.POSITIONS})
        for g in got:
            for role in ("start", "fill"):
                w = g[role]
                with self.subTest(source=g["s"], pos=g["pos"], role=role):
                    self.assertTrue(w["verified"], w)
                    self.assertAlmostEqual(w["shares"]["share"], SHARES[g["pos"]], places=6)
                    if g["s"] == "espn":
                        sh = w["shares"]
                        self.assertAlmostEqual(w["base"] * sh["share"] / sh["chartShare"] / sh["scaledSum"], w["weight"], delta=5e-4)
                    else:
                        self.assertIsNone(w["shares"]["chartShare"])


if __name__ == "__main__":
    unittest.main()
