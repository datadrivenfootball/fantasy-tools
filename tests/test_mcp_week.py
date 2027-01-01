"""JEG-1179: get-values and the MCP tools price the site's default week, or the week asked for.

* tests/node/get_values_week_check.mjs runs the deployed get-values handler (index.ts) on the built
  dist/: the default week and its missing_sources, an explicit week, the error for a week with no
  published sources, the JEG-1157 gap (the calendar a week ahead of every chart), synthetic week
  transitions (no carry-forward), and values equal to the parity runner's for the same week. The transitions
  run on a dist whose sources all serve one week (tests/_current_sources.py), so no day's data can stop them
  (JEG-2272); test_a_wrong_week_rule_fails breaks the site's week rule four ways and the check must fail on each.
* tests/node/mcp_week_check.mjs checks the MCP side with a stub get-values: every pricing tool takes
  `week`, read_state honours `wk=` from a site link, results carry week / sources_included /
  missing_sources, and get-values' week error reaches the caller.

Page parity for the same week is tests/test_endpoint_parity.py (test_week_parity, needs Chromium).
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests import _render_env
from tests._current_sources import current_dist

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
NODE = ["node", "--experimental-strip-types", "--no-warnings"]


@unittest.skipIf(shutil.which("node") is None, "node not installed")
class WeekTests(unittest.TestCase):
    def test_mcp_tools_week(self):
        out = subprocess.run(NODE + [str(ROOT / "tests/node/mcp_week_check.mjs")],
                             capture_output=True, text=True, timeout=120, cwd=str(ROOT))
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertTrue(out.stdout.strip().endswith("ok"))

    def get_values_week(self, dist, current):
        return subprocess.run(NODE + [str(ROOT / "tests/node/get_values_week_check.mjs"), str(dist), str(current)],
                              capture_output=True, text=True, timeout=600, cwd=str(ROOT))

    def test_get_values_week(self):
        _render_env.ensure_built()
        out = self.get_values_week(DIST, current_dist(DIST))
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertTrue(out.stdout.strip().endswith("ok"))

    def test_a_wrong_week_rule_fails(self):
        _render_env.ensure_built()
        good = current_dist(DIST)
        rule = "2 * onNewest.length > total ? newest : previous"
        model = (good / "assets/value-model.js").read_text(encoding="utf-8")
        self.assertEqual(model.count(rule), 1, "the site's week rule moved: update this test")
        for name, wrong in {"always the newest week": "newest", "always the week before": "previous",
                            "half is enough": rule.replace(">", ">="),
                            "late sources not counted": rule.replace(
                                "total", "rows.filter(function (r) { return r.week >= previous; }).length")}.items():
            with self.subTest(rule=name), tempfile.TemporaryDirectory() as tmp:
                broken = Path(tmp) / "dist"
                shutil.copytree(good, broken, symlinks=True)
                (broken / "assets/value-model.js").unlink()     # a link to the real file
                (broken / "assets/value-model.js").write_text(model.replace(rule, wrong), encoding="utf-8")
                out = self.get_values_week(DIST, broken)
                self.assertNotEqual(out.returncode, 0, f"the check did not catch: {name}")
                self.assertRegex(out.stderr, "AssertionError|ERR_ASSERTION")


if __name__ == "__main__":
    unittest.main()
