"""JEG-2394: the scoring of real two-QB auctions finds a known answer in made-up rooms. Research only, nothing ships here."""
from __future__ import annotations

import unittest

from tests.test_draft_two_qb_prices import node


class TwoQbScore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = node(["tests/draft_two_qb_score.mjs"])

    def test_rooms_that_pay_superflex_prices_pick_the_swap(self):
        got = self.out["swapRooms"]
        self.assertTrue(all(got["swap"]["met"].values()))
        self.assertFalse(got["swap"]["failed"])
        self.assertEqual([6, 6], [k["n"] for k in got["swap"]["kinds"]])
        self.assertLess(got["qb"]["swap"], got["qb"]["today"] / 4)

    def test_rooms_that_pay_one_qb_prices_fail_both(self):
        got = self.out["todayRooms"]
        self.assertTrue(got["swap"]["failed"] and got["method"]["failed"])
        self.assertLess(got["qb"]["today"], 1.5)

    def test_bid_to_never_moves_and_one_qb_rooms_keep_should_sell(self):
        for bid, _ in self.out["swapRooms"]["moved"]:
            self.assertEqual({"method": 0, "swap": 0}, bid)
        self.assertEqual([[{"method": 0, "swap": 0}, {"method": 0, "swap": 0}]], self.out["oneQb"]["moved"])

    def test_a_player_with_no_match_is_counted_not_scored(self):
        self.assertEqual(1, self.out["ghost"]["lost"])
        self.assertEqual(167, self.out["ghost"]["rows"])

    def test_misses_are_in_200_dollar_money(self):
        plain, double = self.out["double"]
        self.assertAlmostEqual(plain, double, delta=1)

    def test_each_reason_an_auction_is_left_out(self):
        self.assertEqual([None, "after the season started", "budget", "defensive players", "extreme scoring", "no RB, WR or TE spot",
                          "a team left half its money"], self.out["reasons"])

    def test_linked_auctions_share_a_group(self):
        a, b, c = self.out["groups"]
        self.assertEqual(a["same"], b["same"])
        self.assertEqual(a["linked"], b["linked"])
        self.assertNotEqual(a["linked"], c["linked"])


if __name__ == "__main__":
    unittest.main()
