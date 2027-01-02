"""JEG-2394: the switched-off lineup adjustment (app/shared-value/lineup-restate.js) on made-up players.

These are the plan's sanity cases. No page may load the file until Jeremy has seen before and after numbers."""
from __future__ import annotations

import json
import subprocess
import unittest

from tests.draft_app_fixture import bundle
from tests.test_draft_new_card import LINEUP, ROOT
from tests.test_draft_two_qb_prices import node

CASES = {"same": {}, "same_shared": {"shared": True}, "same_14": {"teams": 14}, "two": {"slots": {"QB": 2}}, "two_shared": {"slots": {"QB": 2}, "shared": True},
         "superflex": {"slots": {"SUPERFLEX": 1}}, "two_sf": {"slots": {"QB": 2, "SUPERFLEX": 1}}, "three_8": {"slots": {"QB": 3}, "teams": 8}, "three_wr": {"slots": {"WR": 3}},
         "two_te": {"slots": {"TE": 2}}, "no_flex": {"slots": {"FLEX": 0}}, "no_qb": {"slots": {"QB": 0}},
         "rbwr": {"slots": {"FLEX": 0, "RBWR": 1}}, "two_8": {"slots": {"QB": 2}, "teams": 8}}
SKILL = ("QB", "RB", "WR", "TE")
MISSING = "1005"  # a QB the list leaves out


class LineupRestate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = node(["tests/lineup_restate.mjs"], json.dumps({"bundle": bundle(), "lineup": LINEUP, "cases": CASES, "drop": [MISSING]}))

    def prices(self, case):
        return self.out["cases"][case]["prices"]

    def above(self, prices, *positions):
        return sum(max(0, v - 1) for k, v in prices.items() if self.out["pos"][k] in positions)

    def test_the_lists_own_lineup_changes_nothing(self):
        for case in ("same", "same_shared", "same_14"):
            self.assertFalse(self.out["cases"][case]["changed"])
            self.assertEqual(self.prices(case), self.out["list"], case)

    def test_the_money_still_adds_up(self):
        for case in CASES:
            self.assertAlmostEqual(self.above(self.prices(case), *SKILL), self.above(self.out["list"], *SKILL), places=6, msg=case)

    def test_more_spots_raise_that_position(self):
        for case, pos in (("two", "QB"), ("two_8", "QB"), ("three_wr", "WR"), ("two_te", "TE")):
            self.assertGreater(self.above(self.prices(case), pos), self.above(self.out["list"], pos), case)
        self.assertGreater(self.above(self.prices("three_8"), "QB"), self.above(self.prices("two_8"), "QB"))
        # The made-up QBs fade so fast that RBs and WRs take its superflex spots, so no QB claim is made for "superflex".

    def test_a_position_nobody_starts_is_worth_the_least(self):
        self.assertLess(self.above(self.prices("no_qb"), "QB"), self.above(self.out["list"], "QB"))

    def test_the_lists_order_at_a_position_is_kept(self):
        listed = self.out["list"]
        for case in CASES:
            p = self.prices(case)
            for pos in SKILL:
                paid = sorted((k for k in listed if self.out["pos"][k] == pos and listed[k] > 1), key=lambda k: -listed[k])
                for hi, lo in zip(paid, paid[1:]):
                    self.assertGreaterEqual(p[hi], p[lo] - 1e-9, (case, hi, lo))

    def test_no_price_stays_no_price_and_nothing_breaks(self):
        for case in CASES:
            p = self.prices(case)
            self.assertNotIn(MISSING, p)
            for k, v in p.items():
                self.assertIsInstance(v, (int, float), (case, k))
                self.assertTrue(0 <= v < 200, (case, k, v))
                if self.out["pos"][k] in ("K", "DST"):
                    self.assertEqual(v, 1)

    def test_the_plain_shared_build_gives_the_same_answer(self):
        for k, v in self.prices("two").items():
            self.assertAlmostEqual(v, self.prices("two_shared")[k], places=6)

    def test_nothing_loads_it(self):
        hits = subprocess.run(["git", "grep", "-l", "-e", "lineup-restate", "-e", "LineupRestate", "--", "app", "pipelines", "supabase", "config", "Makefile"],
                              capture_output=True, text=True, cwd=ROOT).stdout.split()
        self.assertEqual([h for h in hits if h != "app/shared-value/lineup-restate.js"], [])


if __name__ == "__main__":
    unittest.main()
