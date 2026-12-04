"""Draft tool 2026 outcome test helper (JEG-1667): tools/draft_outcome.mjs.

realizedPoints sums one season's weeks 1..N for the players asked about and
scales to 17 games; weeks after N, other seasons and other players are left
out, and a player with no rows counts 0.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from tests import _render_env

ROOT = Path(__file__).resolve().parents[1]

CSV = """season,week,player_key,pos,team,std,half_ppr,ppr
2026,1,10,WR,CIN,10,12,14
2026,2,10,WR,CIN,5,6,7
2026,12,10,WR,CIN,50,50,50
2025,1,10,WR,CIN,99,99,99
2026,1,20,RB,DET,8,9,10
2026,1,30,RB,ATL,40,40,40"""


class RealizedPoints(unittest.TestCase):
    def test_weeks_scaled_to_17(self):
        node = shutil.which("node")
        if node is None:
            if _render_env.required():
                raise AssertionError("node is required (RENDER_TESTS_REQUIRED=1) but not installed")
            raise unittest.SkipTest("node not installed")
        js = ("import { realizedPoints } from './tools/draft_outcome.mjs';"
              f"process.stdout.write(JSON.stringify(realizedPoints({json.dumps(CSV)}, 'half_ppr', 2, new Set(['10','20','40']))));")
        out = json.loads(subprocess.run([node, "--input-type=module", "-e", js], capture_output=True, text=True,
                                        check=True, cwd=ROOT).stdout)
        self.assertAlmostEqual(out["10"], (12 + 6) * 17 / 2)
        self.assertAlmostEqual(out["20"], 9 * 17 / 2)
        self.assertEqual(out["40"], 0)
        self.assertNotIn("30", out)


class PreseasonSnapshot(unittest.TestCase):
    """Backtests and the outcome test price from the preseason snapshot
    (Opus review of f47cb6739: the newest FP snapshot is mid-season)."""

    def _check(self, rows, kind):
        node = shutil.which("node")
        if node is None:
            if _render_env.required():
                raise AssertionError("node is required (RENDER_TESTS_REQUIRED=1) but not installed")
            raise unittest.SkipTest("node not installed")
        js = ("import { checkSnapshot, PRESEASON } from './tools/draft_backtest.mjs';"
              f"let out; try {{ out = {{ok: true, note: checkSnapshot({json.dumps(rows)}, '{kind}')}}; }}"
              " catch (e) { out = {ok: false, error: e.message}; }"
              "out.preseason = PRESEASON; process.stdout.write(JSON.stringify(out));")
        return json.loads(subprocess.run([node, "--input-type=module", "-e", js], capture_output=True, text=True,
                                         check=True, cwd=ROOT).stdout)

    def test_dates_are_the_preseason_exports(self):
        self.assertEqual(self._check([], "fp")["preseason"], {"fp": "2026-09-11", "vegas": "2026-09-12"})

    def test_mid_season_projections_refused(self):
        out = self._check([{"key": 1, "snapshot_date": "2026-09-11"}, {"key": 2, "snapshot_date": "2026-10-05"}], "fp")
        self.assertFalse(out["ok"])
        self.assertIn("2026-10-05", out["error"])

    def test_preseason_rows_pass(self):
        self.assertEqual(self._check([{"key": 1, "snapshot_date": "2026-09-11"}], "fp"), {
            "ok": True, "note": None, "preseason": {"fp": "2026-09-11", "vegas": "2026-09-12"}})
        self.assertTrue(self._check([{"name": "x", "snapshot_date": "2026-09-12T00:00:00Z"}], "vegas")["ok"])

    def test_undated_rows_noted_not_refused(self):
        out = self._check([{"key": 1}], "fp")
        self.assertTrue(out["ok"])
        self.assertIn("assumed 2026-09-11", out["note"])


class UnreadSales(unittest.TestCase):
    """An unread sale is always unmatched, never looked up by name (Opus
    review of aa52d6dc6: a pasted name that fit two players was scored
    against whichever row the name map kept last)."""

    def test_unread_flag_skips_the_name_lookup(self):
        node = shutil.which("node")
        if node is None:
            if _render_env.required():
                raise AssertionError("node is required (RENDER_TESTS_REQUIRED=1) but not installed")
            raise unittest.SkipTest("node not installed")
        js = ("import { saleKey, normName } from './tools/draft_backtest.mjs';"
              "const m = new Map([[normName('Mike Williams'), '402']]);"
              "process.stdout.write(JSON.stringify([saleKey({name: 'Mike Williams'}, m) ?? null,"
              " saleKey({name: 'Mike Williams', unread: true}, m) ?? null]));")
        out = json.loads(subprocess.run([node, "--input-type=module", "-e", js], capture_output=True, text=True,
                                        check=True, cwd=ROOT).stdout)
        self.assertEqual(out, ["402", None])


if __name__ == "__main__":
    unittest.main()


class CommonSet(unittest.TestCase):
    """Every predictor is scored on one set (fourth review of 31faf01): anyone
    a predictor or the season priced above $1. Fifth review of 5cc769c: a
    player only ours or the platform priced, who busted, is in that set, so
    the miss counts (the market-only set left it out)."""

    def _errors(self, maps):
        node = shutil.which("node")
        if node is None:
            if _render_env.required():
                raise AssertionError("node is required (RENDER_TESTS_REQUIRED=1) but not installed")
            raise unittest.SkipTest("node not installed")
        players = {"a": {"pos": "WR"}, "b": {"pos": "WR"}, "c": {"pos": "RB"}, "d": {"pos": "RB"},
                   "e": {"pos": "TE"}, "f": {"pos": "TE"}}
        real = {"a": 30, "b": 1, "c": 12}
        js = ("import { errors } from './tools/draft_outcome.mjs';"
              f"process.stdout.write(JSON.stringify(errors({json.dumps(maps)}, {json.dumps(real)}, {json.dumps(players)}, 1)));")
        return json.loads(subprocess.run([node, "--input-type=module", "-e", js], capture_output=True, text=True,
                                         check=True, cwd=ROOT).stdout)

    def test_one_set_includes_busts_only_ours_or_platform_priced(self):
        # a, b: market; c: realized; d: only ours (busted, realized 0);
        # e: only the platform (busted); f: nobody above $1.
        r = self._errors({"ours": {"a": 28, "d": 30}, "market": {"a": 25, "b": 8}, "platform": {"e": 15}})
        self.assertEqual(r["n"], 5)
        for name in ("ours", "market", "platform"):
            self.assertEqual(r["byPredictor"][name]["ALL"]["n"], 5, name)
        # d's $29 miss counts against ours; e's $14 against the platform.
        self.assertEqual(r["byPredictor"]["ours"]["RB"], {"n": 2, "mae": (29 + 11) / 2, "bias": (29 - 11) / 2})
        self.assertEqual(r["byPredictor"]["platform"]["TE"], {"n": 1, "mae": 14, "bias": 14})
