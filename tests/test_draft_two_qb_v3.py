"""JEG-2394 version 3: the corrected list, then the two-QB step; the new-auction split and the marks. Made-up data, nothing ships here."""
from __future__ import annotations

import unittest

from tests.test_draft_two_qb_prices import node


class BothSteps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = node(["tests/draft_two_qb_v3.mjs"])

    def test_one_qb_leagues_are_not_moved_by_the_two_qb_step(self):
        for league in ("oneQb", "oneQbOther"):
            with self.subTest(league):
                self.assertEqual(self.out[league]["same"], [True, True])
                self.assertTrue(self.out[league]["qbKept"])

    def test_the_list_step_still_helps_running_backs_after_the_two_qb_step(self):
        for league in ("superflex", "two"):
            with self.subTest(league):
                r = self.out[league]
                self.assertEqual(r["same"], [False, False])
                today, fixed, step, both = r["rb"]
                self.assertGreater(fixed, today)
                self.assertGreater(both, step)
                self.assertGreater(r["qb"][3], r["qb"][0])
                self.assertAlmostEqual(r["qb"][3] / r["qb"][2], 1, delta=0.03)  # the list step leaves quarterbacks to the second step

    def test_the_lists_money_and_order_hold(self):
        for league in ("oneQb", "superflex", "two"):
            with self.subTest(league):
                for total in self.out[league]["total"]:
                    self.assertAlmostEqual(total, self.out[league]["total"][0], places=6)
                self.assertEqual(self.out[league]["flips"], 0)

    def test_the_room_check_sees_a_moved_dollar(self):
        self.assertLess(self.out["checked"]["money"], 0.005)
        self.assertEqual(self.out["checked"]["bid"], 0)
        self.assertAlmostEqual(self.out["broken"]["money"], 1, places=6)

    def test_split(self):
        o = self.out
        self.assertEqual([o["lastRun"], o["oddLeague"], o["halfRoom"]], ["linked", "linked", "half"])
        self.assertEqual(o["mixed"], 0)
        self.assertTrue(o["onlyNew"] and o["repeat"])
        self.assertEqual(o["count"], 61)
        self.assertGreater(o["sets"]["test"], o["sets"]["reserved"])
        self.assertGreater(o["sets"]["reserved"], 0)

    def test_only_the_test_set_opens_and_only_from_the_split_file(self):
        self.assertEqual(self.out["refused"], [True, True, True])
        self.assertTrue(self.out["wrongFile"])
        self.assertEqual(self.out["got"], self.out["sets"]["test"])

    def test_marks(self):
        self.assertEqual(self.out["good"], {"verdict": "pass", "not": [], "marks": 13})
        self.assertEqual(self.out["rbWorse"]["verdict"], "fail")
        self.assertIn("3 RB no worse: missed", self.out["rbWorse"]["not"])
        self.assertEqual(self.out["list"], ["pass", "unclear"])
        self.assertEqual(self.out["power"], [{"pass": 10}, {"fail": 10}, {"fail": 10}])

    def test_an_empty_mark_or_too_few_groups_is_unclear(self):
        self.assertEqual(self.out["noTe"]["verdict"], "unclear")
        self.assertEqual(self.out["noTe"]["not"], ["3 TE no worse: unclear", "4 TE no worse, 2023 to 2026: unclear"])
        self.assertEqual([self.out["onlyBefore"]["verdict"], len(self.out["onlyBefore"]["not"])], ["unclear", 6])
        self.assertEqual([self.out["few"]["verdict"], len(self.out["few"]["not"])], ["unclear", 10])

    def test_every_check_that_nothing_else_moved_counts(self):
        names = {"money": "5 total money the same", "bid": "5 Bid to the same", "oneMoved": "5 one-QB leagues not moved by the two-QB step"}
        for case, name in names.items():
            with self.subTest(case):
                self.assertEqual([self.out[case]["verdict"], self.out[case]["not"]], ["fail", [name + ": missed"]])
        self.assertEqual(self.out["unchecked"]["verdict"], "fail")
        self.assertEqual(self.out["oneEmpty"]["verdict"], "unclear")


if __name__ == "__main__":
    unittest.main()
