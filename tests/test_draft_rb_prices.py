"""JEG-2412: prices handed out by position, the auction split and the marks, on made-up players and rooms. Research only, nothing ships here."""
from __future__ import annotations

import subprocess
import unittest

from tests.test_draft_new_card import ROOT
from tests.test_draft_two_qb_prices import node


class RunningBackPrices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = node(["tests/draft_rb_prices.mjs"])

    def test_each_position_keeps_the_sites_prices_in_the_lists_order(self):
        self.assertEqual(self.out["ladder"], {"r2": 50, "r1": 30, "w1": 48, "w2": 28, "w3": 10, "q1": 12})

    def test_linked_rooms_stay_in_one_set_and_the_split_repeats(self):
        self.assertEqual(self.out["broken"], 0)
        self.assertTrue(self.out["people"])
        self.assertTrue(self.out["league"])
        self.assertEqual(self.out["split"], self.out["again"])
        design, test, reserved = self.out["counts"]
        self.assertEqual(design + test + reserved, 80)
        self.assertGreater(test, reserved)

    def test_the_reserved_set_is_refused(self):
        self.assertTrue(self.out["refused"])
        self.assertEqual(self.out["got"], self.out["counts"][1])

    def test_a_superflex_only_room_is_not_a_one_qb_room(self):
        self.assertFalse(self.out["twoQb"])

    def test_marks_see_a_gain_and_a_loss(self):
        self.assertEqual(set(self.out["marks"].values()), {"met"})
        self.assertEqual(self.out["worse"]["3 TE no worse"], "missed")
        self.assertAlmostEqual(self.out["interval"]["at"], -3)

    def test_nothing_on_the_site_loads_it(self):
        hit = subprocess.run(["git", "grep", "-l", "position-prices"], capture_output=True, text=True, cwd=ROOT).stdout.split()
        self.assertEqual([f for f in hit if not f.startswith(("docs/", "tests/", "tools/"))], [])


if __name__ == "__main__":
    unittest.main()
