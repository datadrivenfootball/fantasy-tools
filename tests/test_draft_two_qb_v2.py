"""JEG-2394: version 2 of the two-QB adjustment on made-up players, and its scoring on made-up rooms. Research only, nothing ships here."""
from __future__ import annotations

import unittest

from tests.test_draft_two_qb_prices import node


class TwoQbVersion2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = node(["tests/draft_two_qb_v2.mjs"])

    def test_one_qb_leagues_keep_the_list_whatever_their_other_settings(self):
        for got in self.out["oneQb"]:
            self.assertFalse(got["changed"])
            self.assertTrue(got["same"])
        self.assertEqual([{"bid": 0, "sell": 0}], self.out["oneRoom"])

    def test_qbs_rise_and_the_money_still_adds_up(self):
        total = sum(self.out["oneQb"][0]["money"].values())
        for name in ("superflex", "two", "deep", "bonus"):
            got = self.out[name]
            self.assertGreater(got["money"]["QB"], 2 * self.out["oneQb"][0]["money"]["QB"])
            self.assertAlmostEqual(total, sum(got["money"].values()), places=6)
            self.assertEqual(0, got["flips"], name)

    def test_a_superflex_spot_never_makes_qbs_worth_more_than_a_second_qb_spot(self):
        self.assertLessEqual(self.out["superflex"]["money"]["QB"], self.out["two"]["money"]["QB"] + 1e-9)

    def test_deep_benches_flatten_prices_and_a_bonus_lifts_tight_ends(self):
        self.assertLess(self.out["deep"]["top"], self.out["superflex"]["top"])
        self.assertGreater(self.out["bonus"]["money"]["TE"], 1.2 * self.out["superflex"]["money"]["TE"])

    def test_the_marks_find_a_known_answer(self):
        self.assertEqual({"met"}, set(self.out["v2Rooms"]["marks"].values()))
        today = self.out["todayRooms"]["marks"]
        self.assertEqual("missed", today["1 QB error $0.50 lower"])
        self.assertEqual("missed", today["4 QB better, superflex rooms"])

    def test_bid_to_never_moves(self):
        self.assertEqual({0}, {m["bid"] for m in self.out["v2Rooms"]["moved"]})

    def test_a_list_from_the_day_of_the_auction_or_later_is_not_used(self):
        self.assertEqual(["2024-08-02", None], self.out["list"])


if __name__ == "__main__":
    unittest.main()
