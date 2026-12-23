"""JEG-2081: pipelines/lib/projection_drops.py says a source left a player out only when its own lists show it."""
from __future__ import annotations

import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from pipelines.lib.projection_drops import (  # noqa: E402
    LIST_FLOOR, WHOLE_WINDOW, SavedList, genuinely_unlisted, list_is_whole, saved_lists)

HIM = 1
POS_OF = {k: "RB" for k in range(1, 21)} | {k: "WR" for k in range(101, 121)}
DAY = date(2026, 12, 10)


def make(with_him: str, *, size: int = 20, last: float = 0.0, sizes: dict | None = None) -> list[SavedList]:
    """One list per character of `with_him` ("1" lists him), of `size` running backs, the last one at `last`."""
    out = []
    for i, c in enumerate(with_him):
        n = (sizes or {}).get(i, size)
        rates = {k: last + (n - k) * 0.5 for k in range(2, n + 1)}
        if c == "1":
            rates[HIM] = 12.0
        out.append(SavedList(DAY + timedelta(days=i), rates))
    return out


def unlisted(lists: list[SavedList], **kw) -> bool:
    return genuinely_unlisted(lists, HIM, "RB", POS_OF, name="Bucky Irving", **kw)


class GenuinelyUnlisted(unittest.TestCase):
    def test_two_whole_lists_without_him(self):
        self.assertTrue(unlisted(make("1111100")))

    def test_a_player_the_source_never_listed(self):
        self.assertTrue(unlisted(make("0000000")))

    def test_one_list_without_him_is_not_enough(self):
        self.assertFalse(unlisted(make("1111110")))
        self.assertFalse(unlisted(make("1111101")))

    def test_a_listed_player_whose_number_did_not_read_is_listed(self):
        lists = make("1111100")
        lists[-1].rates[HIM] = None
        self.assertFalse(unlisted(lists))

    def test_held(self):
        self.assertFalse(unlisted(make("1111100"), held=True))

    def test_failed_match_by_surname(self):
        self.assertFalse(unlisted(make("1111100"), unmatched=["Mar Irving Jr."]))
        self.assertTrue(unlisted(make("1111100"), unmatched=["Someone Else"]))

    def test_failed_fetch(self):
        self.assertFalse(unlisted([]))
        self.assertFalse(unlisted(make("00")))                      # nothing earlier to compare with
        self.assertFalse(unlisted(make("1111100", sizes={6: 15})))  # the newest list is short
        self.assertFalse(unlisted(make("1111100", sizes={5: 15})))  # the one before it is short

    def test_a_cut_off_page(self):
        self.assertFalse(unlisted(make("1111100", last=2.67)))      # CBS's WR page: he may be below the cut
        self.assertTrue(unlisted(make("1111100", last=LIST_FLOOR)))

    def test_only_his_own_position_is_judged(self):
        lists = make("1111100")
        self.assertFalse(genuinely_unlisted(lists, 101, "WR", POS_OF))   # no WR on these lists at all
        for i, x in enumerate(lists):                                    # a short WR list does not touch an RB
            x.rates.update({k: 0.0 for k in range(101, 121 if i < 6 else 105)})
        self.assertTrue(unlisted(lists))
        self.assertFalse(genuinely_unlisted(lists, 120, "WR", POS_OF))


class Lists(unittest.TestCase):
    def test_whole_at_90_percent_of_the_five_before(self):
        self.assertTrue(list_is_whole(make("1" * 6, sizes={5: 18}), 5, "RB", POS_OF))
        self.assertFalse(list_is_whole(make("1" * 6, sizes={5: 17}), 5, "RB", POS_OF))
        old = {i: 10 for i in range(WHOLE_WINDOW)}   # ten earlier lists: only the last five count
        self.assertFalse(list_is_whole(make("1" * 11, sizes={**old, 10: 12}), 10, "RB", POS_OF))

    def test_a_re_saved_day_is_its_newest_save(self):
        row = {"cbs_snapshot_date": "2026-12-22", "per_game_half_ppr": "4.5"}
        rows = [{**row, "player_key": 1, "pulled_at": "2026-12-22T10:00:00+00:00"},
                {**row, "player_key": 2, "pulled_at": "2026-12-22T18:00:00+00:00"},
                {**row, "player_key": 3, "pulled_at": "2026-12-22T18:00:00+00:00", "per_game_half_ppr": None},
                {**row, "player_key": 1, "pulled_at": "2026-12-21T18:00:00+00:00", "cbs_snapshot_date": "2026-12-21"}]
        self.assertEqual(saved_lists(rows, "cbs_snapshot_date"),
                         [SavedList(date(2026, 12, 21), {1: 4.5}), SavedList(date(2026, 12, 22), {2: 4.5, 3: None})])


if __name__ == "__main__":
    unittest.main()
