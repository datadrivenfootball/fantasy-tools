"""Our team against the room, and bid levels, in the draft simulator (JEG-2284)."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = """
import { simulate, starterValue, POLICIES } from './tools/draft_sim.mjs';
const players = {}, ours = {}, market = {}, platform = {}, values = {};
let n = 0;
for (const [pos, count, top] of [['QB', 30, 40], ['RB', 70, 60], ['WR', 90, 58], ['TE', 45, 35]]) {
  for (let i = 0; i < count; i += 1) {
    const k = String(1000 + (n += 1)), v = Math.max(0, top * Math.pow(0.93, i) - 1);
    players[k] = { pos, name: pos + i };
    if (v > 0.5) { ours[k] = 1 + v; market[k] = 1 + v * (i % 3 ? 1.05 : 0.9); platform[k] = market[k]; values[k] = v; }
  }
}
const league = { teams: 12, budget: 200, minBid: 1, slots: { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, K: 1, DST: 1, BN: 5 } };
const prices = { players, ours, market, platform, values, source: Object.fromEntries(Object.keys(ours).map(k => [k, 'proj'])) };
const pos = Object.fromEntries(Object.entries(players).map(([k, p]) => [k, p.pos]));
const B = POLICIES.find(p => p.name === 'B');
const run = (scale, truth) => simulate({ prices, league, policy: scale == null ? B : { ...B, scale }, draft: 0, seed: 7, truth: !!truth });
const spent = r => r.saleLog.filter(s => s.mine).reduce((t, s) => t + s.price, 0);
const plain = run(), t = run(null, true);
process.stdout.write(JSON.stringify({ plain, one: run(1), truth: { room: t.room, me: t.me, starterTruth: t.starterTruth },
  mineFromSales: starterValue(plain.saleLog.filter(s => s.mine).map(s => s.key), pos, values),
  levels: [0.5, 1, 5].map(x => { const r = run(x); return { scale: x, spent: spent(r), unspent: r.unspent, filled: r.filled }; }) }));
"""


class RoomAndBidLevel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        node = shutil.which("node")
        if not node:
            raise unittest.SkipTest("node not found")
        res = subprocess.run([node, "--input-type=module", "-e", JS], capture_output=True, text=True, check=True, cwd=ROOT)
        cls.d = json.loads(res.stdout)

    def test_scale_one_changes_nothing(self):
        self.assertEqual(self.d["one"], self.d["plain"])

    def test_room_holds_every_team_and_our_row_is_our_roster(self):
        plain, truth = self.d["plain"], self.d["truth"]
        self.assertEqual(len(plain["room"]), 12)
        self.assertAlmostEqual(plain["room"][plain["me"]]["ours"], self.d["mineFromSales"])
        self.assertAlmostEqual(truth["room"][truth["me"]]["truth"], truth["starterTruth"])
        self.assertGreater(len({round(t["ours"], 6) for t in plain["room"]}), 6)

    def test_a_lower_level_spends_less_and_a_high_one_stays_in_budget(self):
        low, one, high = self.d["levels"]
        self.assertLess(low["spent"], one["spent"])
        for level in (low, one, high):
            with self.subTest(scale=level["scale"]):
                self.assertTrue(level["filled"])  # the $1 kept for each open slot survives any level
                self.assertGreaterEqual(level["unspent"], 0)


if __name__ == "__main__":
    unittest.main()
