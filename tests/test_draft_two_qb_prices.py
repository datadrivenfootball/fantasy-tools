"""JEG-2394: Should sell stays at one-QB prices when a league starts two QBs. Research only, nothing ships here.

`FaultToday` records the fault as it is. Whoever fixes it should expect these to fail, and replace them.
Every player, rank and dollar below is made up. Real-list run: see tests/draft_two_qb_prices.mjs."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest

from tests.draft_app_fixture import bundle
from tests.test_draft_new_card import LINEUP, ROOT


def node(args: list[str], payload: str | None = None) -> dict:
    exe = shutil.which("node")
    if exe is None:
        if os.environ.get("RENDER_TESTS_REQUIRED") == "1":
            raise AssertionError("node is required but not installed")
        raise unittest.SkipTest("node not installed")
    res = subprocess.run([exe, *args], input=payload, capture_output=True, text=True, cwd=ROOT)
    assert res.returncode == 0, res.stderr[-2000:]
    return json.loads(res.stdout)


def superflex_lists(b: dict) -> dict:
    """A made-up superflex list: the one-QB dollars dealt out again with QBs moved up the order."""
    skill = [p for p in b["players"] if p["pos"] in ("QB", "RB", "WR", "TE")]
    dollars = sorted((p["espn"]["PPR"] for p in skill), reverse=True)
    up = {p["key"]: p["ecr"]["HALF"]["rank"] * (0.3 if p["pos"] == "QB" else 1) for p in skill}
    order = sorted(skill, key=lambda p: (up[p["key"]], p["key"]))
    return {p["key"]: {"ecr": i + 1, "dollars": dollars[i]} for i, p in enumerate(order)}


class TwoQbPrices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        b = bundle()
        cls.out = node(["tests/draft_two_qb_prices.mjs"], json.dumps({"bundle": b, "lineup": LINEUP, "lists": superflex_lists(b)}))

    def qbs(self, shape: str, field: str, n: int = 24) -> float:
        return sum(sorted((r[field] or 0 for r in self.out[shape].values() if r["pos"] == "QB"), reverse=True)[:n])


class FaultToday(TwoQbPrices):
    def test_both_room_lists_ignore_qb_spots(self):
        for shape in ("two", "superflex"):
            for key, row in self.out[shape].items():
                for field in ("market", "platform"):
                    self.assertEqual(row[field], self.out["one"][key][field], (shape, key, field))

    def test_should_sell_stays_while_bid_to_rises(self):
        for shape in ("two", "superflex"):
            for key, row in self.out[shape].items():
                self.assertLess(abs(row["sell"] - self.out["one"][key]["sell"]), 1, (shape, key))
        # Two QB spots only: the made-up QBs fade so fast that RBs and WRs take many of its superflex spots.
        # On the real lists of 2026-12-31 the two shapes give the same Bid to.
        self.assertGreater(self.qbs("two", "bid"), 1.5 * self.qbs("one", "bid"))

    def test_the_pull_drops_espn_superflex_dollars(self):
        rank = {"STANDARD": {"rank": 9, "auctionValue": 5}, "PPR": {"rank": 9, "auctionValue": 7}, "SUPERFLEX": {"rank": 1, "auctionValue": 41}}
        doc = {"players": [{"player": {"id": i, "fullName": f"Player {i}", "defaultPositionId": 1, "proTeamId": 1, "draftRanksByRankType": rank}} for i in range(160)]}
        js = ("import {parseEspn} from './supabase/functions/draft-pull/parse.js';import fs from 'node:fs';"
              "const r=parseEspn(JSON.parse(fs.readFileSync(0,'utf8'))).rows;"
              "process.stdout.write(JSON.stringify({scoring:[...new Set(r.map(x=>x.scoring))],dollars:[...new Set(r.map(x=>x.dollars))]}))")
        self.assertEqual(node(["--input-type=module", "-e", js], json.dumps(doc)), {"scoring": ["STD", "PPR"], "dollars": [5, 7]})


class SuperflexListsReachShouldSell(TwoQbPrices):
    def test_the_same_functions_raise_qbs_and_leave_bid_to_alone(self):
        for shape in ("two", "superflex"):
            self.assertGreater(self.qbs(shape + "_lists", "sell"), 1.5 * self.qbs(shape, "sell"), shape)
            for key, row in self.out[shape + "_lists"].items():
                self.assertEqual(row["bid"], self.out[shape][key]["bid"], (shape, key))


del TwoQbPrices

if __name__ == "__main__":
    unittest.main()
