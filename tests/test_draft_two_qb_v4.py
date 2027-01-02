"""JEG-2394 version 4: the two-QB step on DDF Value itself, who counts as linked, and the marks. Made-up data, nothing ships here."""
from __future__ import annotations

import subprocess
import unittest

from tests.test_draft_two_qb_prices import ROOT, node


class TwoQbStepOnDdfValue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = node(["tests/draft_two_qb_v4.mjs"])

    def test_one_qb_leagues_are_not_moved(self):
        for league in ("oneQb", "oneQbOther"):
            self.assertEqual(self.out[league]["same"], [True, True], league)

    def test_money_and_order_hold(self):
        for league in ("oneQb", "superflex", "two", "bonus", "narrow"):
            with self.subTest(league):
                for total in self.out[league]["total"]:
                    self.assertAlmostEqual(total, self.out[league]["total"][0], places=6)
                self.assertEqual(self.out[league]["flips"], 0)

    def test_the_curve_is_the_sites_own_ddf_value(self):
        self.assertLess(self.out["asSite"], 1e-9)
        self.assertAlmostEqual(self.out["superflex"]["share"][2], self.out["ddf"], delta=0.005)

    def test_it_is_steeper_than_version_3_and_gives_quarterbacks_less(self):
        for league in ("superflex", "two", "narrow"):
            with self.subTest(league):
                r = self.out[league]
                self.assertLess(r["share"][0], r["share"][2])
                self.assertLess(r["share"][2], r["share"][1])
                self.assertGreater(r["top"][2], r["top"][1])
                self.assertLess(r["middle"][2], r["middle"][1])

    def test_a_tight_end_bonus_still_raises_tight_ends(self):
        self.assertGreater(self.out["bonus"]["te"], self.out["superflex"]["te"] * 1.05)

    def test_the_room_check_sees_a_moved_dollar(self):
        self.assertLess(self.out["checked"]["money"], 0.005)
        self.assertEqual(self.out["checked"]["bid"], 0)
        self.assertAlmostEqual(self.out["broken"]["money"], 1, places=6)

    def test_who_may_be_used(self):
        s = self.out["sets"]
        self.assertEqual([s["n0"], s["n6"]], ["linked", "linked"])  # a shared person, a shared odd scoring
        self.assertEqual(s["n5"], "unknown")  # nobody could say who drafted there
        self.assertEqual([s["r0"], s["x0"]], ["test", "out"])  # version 3's reserve may be used, its linked rooms may not
        self.assertEqual([s["n7"], s["n8"], s["n9"]], ["out", "out", "out"])  # half PPR, one QB, July
        self.assertEqual(s["n4"], "test")
        self.assertEqual(self.out["chain"], [True, False])
        # Two test rooms that meet only in a shut room are still one group (Codex, PR 2975).
        self.assertEqual(self.out["hub"], ["linked", "test", "test", True])
        self.assertEqual(self.out["refused"], [True, True])
        self.assertTrue(self.out["wrongFile"])
        self.assertEqual(len(self.out["got"]), sum(v == "test" for v in s.values()))

    def test_marks(self):
        o = self.out
        self.assertEqual(o["good"], {"verdict": "pass", "not": [], "marks": 17})
        self.assertIn("3 QBs 7 to 20, average miss within $3: missed", o["asV3"]["not"])
        self.assertIn("4 RB no worse: missed", o["rbWorse"]["not"])
        for bad in ("money", "bid", "unchecked", "oneMoved"):
            self.assertEqual(o[bad]["verdict"], "fail", bad)
        for thin in ("noTe", "noTop", "few", "oneEmpty"):
            self.assertEqual(o[thin]["verdict"], "unclear", thin)
        self.assertEqual(o["better"], "pass")
        self.assertEqual(o["power"], [{"pass": 10}, {"fail": 10}, {"fail": 10}])

    def test_no_page_loads_it(self):
        hits = subprocess.run(["git", "grep", "--untracked", "-l", "-e", "ddf-value-places", "-e", "DdfValuePlaces", "--", "app", "pipelines", "supabase", "config", "Makefile"],
                              capture_output=True, text=True, cwd=ROOT).stdout.split()
        self.assertEqual(sorted(h for h in hits if not h.startswith("app/shared-value/")), [])


if __name__ == "__main__":
    unittest.main()
