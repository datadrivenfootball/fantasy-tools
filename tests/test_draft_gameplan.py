"""The Game plan's logic (JEG-2303): app/draft/draft-gameplan.js.

Each test runs one check in tests/draft_gameplan_checks.js. The draft checks
replay whole seeded auctions against DraftMock's rivals and hold the plan to its
rules before every sale: inside the budget, every spot filled, nobody twice, and
the same Should sell and Bid to as the board.
"""
import json
import shutil
import subprocess
import unittest

from tests.draft_app_fixture import bundle
from tests.test_draft_new_card import LINEUP, ROOT


class GamePlan(unittest.TestCase):
    def check(self, name):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not found")
        res = subprocess.run([node, "tests/draft_gameplan_checks.js", name], input=json.dumps({"bundle": bundle(), "lineup": LINEUP}),
                             capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(res.returncode, 0, res.stderr[-3000:])


for _name in ("standard", "keepers", "narrow", "narrowKeepers", "noBench", "tenTeams", "undo", "nothingSold", "planner", "facts", "leanNeedsASpot",
              "notAvailable", "lastDollars", "tooDearTogether", "keptKicker", "heat", "browser", "unpricedPlayers"):
    setattr(GamePlan, f"test_{_name}", lambda self, name=_name: self.check(name))

if __name__ == "__main__":
    unittest.main()
