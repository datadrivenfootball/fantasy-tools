"""JEG-2412 version 2: quarterbacks keep today's price, the rest go by position; the new-auction split and the marks. Made-up data, nothing ships here."""
from __future__ import annotations

import unittest

from tests.test_draft_two_qb_prices import node


class QuarterbacksKept(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = node(["tests/draft_rb_prices_v2.mjs"])

    def test_quarterbacks_keep_todays_price_and_the_same_dollars_are_dealt(self):
        today, new = self.out["today"], self.out["next"]
        self.assertEqual([today["q1"], today["q2"]], [new["q1"], new["q2"]])
        self.assertEqual(sorted(today.values()), sorted(new.values()))
        self.assertTrue(self.out["qb"])

    def test_the_rest_line_up_by_the_sites_price_for_their_place(self):
        # Site prices for each place: r2 50, w1 48, r1 44, w2 28, r3 20, w3 10, t1 9. Quarterbacks hold 44 and 9.
        self.assertEqual(self.out["next"], {"q1": 44, "q2": 9, "r2": 50, "w1": 48, "r1": 28, "w2": 20, "r3": 12, "w3": 10, "t1": 6})

    def test_keeping_every_position_changes_nothing(self):
        self.assertTrue(self.out["sameBack"])

    def test_rooms_linked_to_a_used_one_are_left_out(self):
        self.assertEqual(*self.out["lastRun"])
        self.assertEqual(*self.out["oddLeague"])
        self.assertEqual(self.out["broken"], 0)
        self.assertTrue(self.out["onlyNew"])
        self.assertTrue(self.out["repeat"])
        self.assertEqual(self.out["count"], 61)
        self.assertGreater(self.out["test"], self.out["reserved"])
        self.assertGreater(self.out["reserved"], 0)

    def test_only_the_test_set_opens_and_only_from_the_split_file(self):
        self.assertTrue(self.out["refused"])
        self.assertTrue(self.out["wrongFile"])
        self.assertEqual(self.out["got"], self.out["test"])

    def test_marks(self):
        self.assertEqual(self.out["good"]["verdict"], "pass")
        self.assertEqual(self.out["small"]["verdict"], "fail")
        self.assertEqual(self.out["small"]["marks"]["6 TE no worse, bench 5 or fewer"], "missed")
        self.assertEqual(self.out["small"]["marks"]["5 TE no worse, bench 6 to 9"], "met")
        self.assertEqual(self.out["flat"]["verdict"], "fail")
        self.assertEqual(self.out["power"], [{"pass": 10}, {"fail": 10}])


if __name__ == "__main__":
    unittest.main()
