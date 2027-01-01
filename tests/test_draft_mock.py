"""Simulated rivals the page can run (JEG-2365): app/draft/draft-mock.js.

The rivals moved out of tools/draft_sim.mjs with no change to what they do, so
the simulator's output is compared with hashes recorded before the move. The
module's own drafts are checked in tests/draft_mock_drafts.mjs.
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from tests import _render_env

ROOT = Path(__file__).resolve().parents[1]

# Recorded 2026-12-31 from tools/draft_sim.mjs at f6c429521, before the rivals
# moved. A planned change to the rivals, the engine's prices or our bid rules
# changes these: print new ones with `node tests/draft_mock_sim.mjs` and say in
# the PR why they moved.
BEFORE = {
    "policies": "6c78fa9ace2844a2",
    "seeds": "807896151e3ca426",
    "even": "a0391999aaf46a94",
    "old": "e805f93d843ee718",
    "dollarNoise": "cec09f2890802ff9",
    "keepers": "e7f5930890b29f2c",
    "planner": "f685973749b4ec08",
    "options": "a82089a5197c0aab",
    "narrow": "187fdf596f01f34f",
    "narrowKeepers": "c037b30fc0afbb62",
    "narrowPlanner": "b9ae9c2c04f08241",
    "tenTeams": "77abb3164fc5983d",
    "swappedEngine": "9426fecf85cf3feb",
}


def run(name):
    node = shutil.which("node")
    if node is None:
        if _render_env.required():
            raise AssertionError("node is required (RENDER_TESTS_REQUIRED=1) but not installed")
        raise unittest.SkipTest("node not installed")
    res = subprocess.run([node, str(ROOT / "tests" / name)], capture_output=True, text=True, cwd=ROOT)
    if res.returncode:
        raise AssertionError(res.stderr[-3000:])
    return json.loads(res.stdout)


class DraftMock(unittest.TestCase):
    maxDiff = None

    def test_the_simulator_gives_the_same_drafts_as_before_the_move(self):
        self.assertEqual(run("draft_mock_sim.mjs"), BEFORE)

    def test_drafts_through_the_module_alone(self):
        got = run("draft_mock_drafts.mjs")
        self.assertEqual(len(got), 13)
        for name, result in got.items():
            with self.subTest(check=name):
                self.assertEqual(result, "ok")


if __name__ == "__main__":
    unittest.main()
