"""Buy-limit options (JEG-2287): upgrades over a starter, bench-consistent budget. Off by default."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = """
const E = require('./app/draft/draft-engine.js');
const league = { teams: 2, budget: 100, minBid: 1, slots: { QB: 1, RB: 1, WR: 1, TE: 0, FLEX: 1, K: 0, DST: 0, BN: 2 } };
const pos = { r30: 'RB', w20: 'WR', f10: 'RB', r40: 'RB', r25: 'RB', w8: 'WR', q15: 'QB', k: 'K' };
const ours = { r30: 30, w20: 20, f10: 10, r40: 40, r25: 25, w8: 8, q15: 15 };
const source = Object.fromEntries(Object.keys(ours).map(k => [k, 'proj']));
const st = o => ({ league, me: 0, ourFactor: 'room', pos, prices: { ours, source }, available: ['r40', 'r25', 'w8', 'q15'],
  myRoster: ['r30', 'w20', 'f10', 'k'],
  teams: [{ id: 0, budgetLeft: 90, open: { QB: 1, BN: 2 } }, { id: 1, budgetLeft: 90, open: { QB: 1, RB: 1, WR: 1, FLEX: 1, BN: 2 } }], ...o });
const rows = o => Object.fromEntries(E.board(st(o)).rows.map(r => [r.key, r]));
const f = E.inflation(st(), ours).factor, infl = k => E.inflatedPrice(ours[k], f, 1);
const personal = o => E.inflation(st(o), ours).personalFactor;
process.stdout.write(JSON.stringify({ f, infl: Object.fromEntries(Object.keys(ours).map(k => [k, infl(k)])),
  off: rows(), noRoster: rows({ myRoster: undefined }), on: rows({ upgradeRule: true }), w25: rows({ upgradeRule: true, benchWeight: 0.25 }),
  empty: rows({ upgradeRule: true, myRoster: [] }), p0: personal(), p1: personal({ budgetRule: 'need' }), p2: personal({ budgetRule: 'need', benchWeight: 0.25 }) }));
"""


class UpgradeValue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        node = shutil.which("node")
        if not node:
            raise unittest.SkipTest("node not found")
        cls.d = json.loads(subprocess.run([node, "-e", JS], capture_output=True, text=True, check=True, cwd=ROOT).stdout)

    def test_off_by_default_and_roster_alone_changes_nothing(self):
        self.assertEqual(self.d["off"], self.d["noRoster"])
        self.assertAlmostEqual(self.d["off"]["r40"]["rosterValue"], 0.5 * self.d["infl"]["r40"])

    def test_an_upgrade_is_worth_what_he_adds_and_the_benched_starter_takes_the_bench_share(self):
        p = self.d["infl"]
        for key in ("r40", "r25"):  # both push the $10 RB out of FLEX
            self.assertAlmostEqual(self.d["on"][key]["rosterValue"], p[key] - 0.5 * p["f10"])
            self.assertAlmostEqual(self.d["w25"][key]["rosterValue"], p[key] - 0.75 * p["f10"])
            self.assertLessEqual(self.d["on"][key]["buyLimit"], self.d["on"][key]["walkAway"])

    def test_no_upgrade_and_open_slots_are_unchanged(self):
        self.assertAlmostEqual(self.d["on"]["w8"]["rosterValue"], self.d["off"]["w8"]["rosterValue"])
        self.assertEqual(self.d["on"]["q15"], self.d["off"]["q15"])

    def test_need_budget_counts_bench_at_the_bench_share(self):
        # Pool above $1: 39, 24, 14, 7. Five open starting slots league-wide take
        # them all, we hold one; no bench value is left. Surplus 90 - 3.
        self.assertAlmostEqual(self.d["p0"], 87 / (84 * 3 / 9))
        self.assertAlmostEqual(self.d["p1"], 87 / (84 * 1 / 5))
        self.assertAlmostEqual(self.d["p2"], self.d["p1"])


if __name__ == "__main__":
    unittest.main()
