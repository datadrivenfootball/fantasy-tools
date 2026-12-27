"""JEG-1905: the public engine adapter equals the private engine, and the public data this build writes passes its allowlist.

1. tests/node/public_engine_parity_check.cjs (node, no browser; spec section 8 test_public_engine_parity): at the default
   cell and 2 others, app/next/ddf-engine-public.js gives every priced player the private engine's DDF Value, tier and
   prior-week DDF Value (exactly: full precision, Q8 A); its API surface equals the contract list; off-grid settings go to
   the server hook with the working state (Q2 A); trade Agreement comes from the hook only. Two broken adapters (a
   mis-mapped cell id, DDF Value at 1 dp) must fail the same parity check.
2. pipelines/answer_tables.cjs --profile public --prior 1 on sample cells of this build passes
   public_data_schema.check_data_dir with every table fingerprinted against this build's source bundle, and leaves
   the answers tables as they were (Q4 A: one pipeline path, answers output unchanged).
3. The adapter is never in the private build: not in build_root_pages.ROOT_FILES, not under dist/next/.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests import _render_env
from tests._window_change import comparable_dist, recorded
from tests.test_week_history import FIXTURE_ASSET, H, recorded_window_change, reference_setting

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
NODE = ["node", "--experimental-strip-types", "--no-warnings"]
CHECK = ROOT / "tests" / "node" / "public_engine_parity_check.cjs"
TABLES = ROOT / "pipelines" / "answer_tables.cjs"
SAMPLE_CELLS = ["ppr-12-sf0-q1w2f1-b7", "half_ppr-10-sf2-q2w3f2-b5", "standard-14-sf1-q1w3f1-b10",
                "ppr-8-sf0-q2w2f2-b6", "standard-12-sf0-q1w3f1-b7"]
sys.path.insert(0, str(ROOT / "pipelines"))


def setUpModule():
    _render_env.ensure_built()


def need_node():
    if shutil.which("node") is None or subprocess.run([*NODE, "-e", "1"], capture_output=True).returncode:
        raise _render_env.unavailable("node with --experimental-strip-types is not available")


def pinned_env() -> dict:
    from tests.test_week_history import _fixture_today
    return {**os.environ, "TRADE_VALUE_TODAY": _fixture_today()}


class PublicEngineParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        need_node()

    def check(self, dist):
        proc = subprocess.run([*NODE, str(CHECK), "--dist", str(dist)], capture_output=True, text=True, timeout=600,
                              env=pinned_env())
        report = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.stdout.strip() else {"failures": [proc.stderr[-1500:]]}
        self.assertEqual([], report["failures"])
        self.assertEqual(0, proc.returncode)
        self.assertTrue(all(n > 0 for n in report["mutants"].values()), report["mutants"])
        return report

    def test_adapter_equals_private_engine_rows(self):
        report = self.check(DIST)
        # JEG-2109: with a recorded window change both sides show no change, for the same reason (checked there); the
        # prior-week values are then compared on the same data without the record.
        if recorded(DIST) and not any(report["with_prior"].values()):
            with comparable_dist(DIST) as dist:
                report = self.check(dist)
        self.assertTrue(all(report["with_prior"].values()), report["with_prior"])

    def test_a_recorded_window_change_blanks_both_the_same(self):
        with comparable_dist(DIST) as dist:
            path = dist / "assets" / "history" / "index.json"
            index = json.loads(path.read_text(encoding="utf-8"))
            # The week the page opens on, from the Python reference (JEG-2116): not the newest one served. While half the
            # sources or fewer are on the newest week, the default view is the week before.
            week = reference_setting(dist / FIXTURE_ASSET, path.parent).week_view()["week"]
            index["window_changes"] = {str(week): {p: {"from": 18, "to": 17} for p in H.PROJECTION_FIELDS}}
            path.write_text(json.dumps(index), encoding="utf-8")
            with_prior = set(self.check(dist)["with_prior"].values())
            # A new week can open with one trade chart: no projection counts in it yet, so nothing is blanked.
            if recorded_window_change(index, week):
                self.assertEqual({0}, with_prior)
            else:
                self.assertNotIn(0, with_prior)


class PublicDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        need_node()

    def test_sample_cells_pass_the_allowlist_with_fingerprints(self):
        from answers_privacy import source_columns
        from public_data_schema import check_data_dir
        bundle = json.loads((DIST / "assets" / "comparison-sources-data.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp, comparable_dist(DIST) as dist:   # the --prior pass needs a prior week
            subprocess.run([*NODE, str(TABLES), "--profile", "public", "--prior", "1", "--dist", str(dist), "--out", tmp,
                            "--cells", ",".join(SAMPLE_CELLS)], check=True, capture_output=True, timeout=300, env=pinned_env())
            self.assertEqual(sorted([*SAMPLE_CELLS, "grid", "players"]), sorted(p.stem for p in Path(tmp).iterdir()))
            self.assertEqual([], check_data_dir(Path(tmp), source_columns(bundle)))
            cell = json.loads((Path(tmp) / f"{SAMPLE_CELLS[0]}.json").read_text())
            self.assertTrue(any(r[3] is not None for r in cell["rows"]), "the --prior pass priced no prior week")
            grid = json.loads((Path(tmp) / "grid.json").read_text())
            basis = json.loads((ROOT / "config" / "public_build" / "market_basis.json").read_text())
            self.assertEqual((basis["basis"], basis["notice"]), (grid["mkt_basis"], grid["notice"]))
            mkt = cell["fields"].index("mkt")
            # Two open projections or more in the week shown, by the Python reference, or no Market Consensus for anybody
            # (JEG-2116: FantasyCalc on Week 18 while every projection is still on 16).
            state = reference_setting(dist / FIXTURE_ASSET, dist / "assets" / "history").state()
            projections = [k for k in state["included"] if k in H.PROJECTION_FIELDS and k not in state["hidden"]]
            self.assertEqual(len(projections) >= 2, any(r[mkt] is not None for r in cell["rows"]), projections)

    def test_answers_profile_unchanged(self):
        answers = DIST / "answers" / "data" / f"{SAMPLE_CELLS[0]}.json"
        if not answers.exists():
            self.skipTest("dist/answers is not built")
        out = subprocess.run([*NODE, str(TABLES), "--dist", str(DIST), "--print-cell", SAMPLE_CELLS[0]],
                             check=True, capture_output=True, text=True, timeout=120).stdout   # the sync's own clock
        self.assertEqual(answers.read_text(encoding="utf-8"), out)


class PrivateBuildTest(unittest.TestCase):
    def test_adapter_is_not_published_privately(self):
        from build_root_pages import ROOT_FILES
        self.assertNotIn("ddf-engine-public.js", ROOT_FILES)
        self.assertFalse((DIST / "ddf-engine-public.js").exists())
        self.assertFalse((DIST / "next" / "ddf-engine-public.js").exists())
        self.assertTrue((ROOT / "app" / "next" / "ddf-engine-public.js").exists())


if __name__ == "__main__":
    unittest.main()
