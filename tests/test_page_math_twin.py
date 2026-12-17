"""JEG-2002 (non-blocking, not in the gate registry): the page-level roster math in app/v2/finder.js against an
independent Python twin (tools/page_math_twin/twin.py) and a brute-force optimal lineup (optimal.py).

Checks, on the frozen league fixtures and 300 seeded random rosters (seed 2002):
- lineupValue: starter, bench and total value equal the twin's exact optimum; the greedy fill is never below the
  brute-force optimum in slots filled or starter value (FLEX and SUPERFLEX, the QB-eligible flex, included);
- rosterWorth (DDF Value and the Trade chart average): inside the twin's worth range over every optimal lineup;
- rosterChangePct and ddf-opportunity.js rosterImprovementPct: before, after, delta, pct, shown and band; the shown
  percent's 1e-9 truncation tolerance is reported apart, not as a mismatch;
- shownPct and pctBand at each band edge.
Discrimination: test_harness_catches_broken_builds runs the harness on mutated copies of finder.js.
Run: python3 -m unittest tests.test_page_math_twin   (full report: python3 -m tools.page_math_twin.compare --out r.json)
"""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from tools.page_math_twin import compare

ROOT = Path(__file__).resolve().parents[1]


def harness(finder_js=compare.FINDER_JS, n_random=300):
    R = compare.build(n_random, 2002)
    return compare.check(R, compare.run_js(R.cases, finder_js))


def mutated(tmp: Path, old: str, new: str) -> Path:
    src = (ROOT / "app/v2/finder.js").read_text()
    assert src.count(old) == 1, old
    (tmp / "v2").mkdir(parents=True)
    (tmp / "next").mkdir()
    (tmp / "v2" / "finder.js").write_text(src.replace(old, new))
    shutil.copy(ROOT / "app/v2/trade.js", tmp / "v2" / "trade.js")
    shutil.copy(ROOT / "app/next/ddf-opportunity.js", tmp / "next" / "ddf-opportunity.js")
    return tmp / "v2" / "finder.js"


class PageMathTwin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("node"):
            raise unittest.SkipTest("node is not installed")

    def test_js_matches_twin_and_greedy_is_optimal(self):
        r = harness()
        self.assertEqual(r["js_errors"], [], "finder.js threw")
        self.assertEqual(r["mismatches"], [], "finder.js disagrees with the Python twin")
        self.assertEqual(r["greedy_below_optimal"], [], "pickStarters is below the brute-force optimal lineup")
        self.assertGreater(r["brute_force_checked"], 300)

    def test_harness_catches_broken_builds(self):
        cases = {
            "superflex filled before flex": ('    fill("FLEX", FLEX_POS);\n    fill("SUPERFLEX", SUPERFLEX_POS);',
                                             '    fill("SUPERFLEX", SUPERFLEX_POS);\n    fill("FLEX", FLEX_POS);', "greedy_below_optimal"),
            "bench weight ignores position": ("const benchWeight = (weights, pos) => (weights && finite(weights[pos]) ? weights[pos] : ",
                                              "const benchWeight = (weights, pos) => (false ? weights[pos] : ", "mismatches"),
            "20-point base moved": ("const PCT_MIN_BASE = 20;", "const PCT_MIN_BASE = 10;", "mismatches"),
            "better band edge exclusive": ('if (p >= PCT_BANDS.better) return "better";', 'if (p > PCT_BANDS.better) return "better";', "mismatches"),
        }
        for name, (old, new, field) in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as d:
                r = harness(mutated(Path(d), old, new), n_random=150)
                self.assertTrue(r[field], f"{name}: the harness did not notice")


if __name__ == "__main__":
    unittest.main()
