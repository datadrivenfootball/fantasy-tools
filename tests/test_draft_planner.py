"""The roster planner's breakeven as a simulator bid rule (JEG-2288)."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = """
import { simulate, POLICIES } from './tools/draft_sim.mjs';
import { createRequire } from 'node:module';
import { bestPlan, createPlanner, openings } from './tools/draft_planner.mjs';
const pool = rows => ({ n: rows.length, pos: rows.map(r => r[0]), val: rows.map(r => r[1]), cost: rows.map(r => r[2]) });
// Every way to fill the slots within budget, for a small pool.
function brute(p, slots, budget, w) {
  let best = -Infinity;
  const go = (i, used, spent, value) => {
    if (spent > budget) return;
    if (i === slots.length) { best = Math.max(best, value); return; }
    for (let k = 0; k < p.n; k += 1) {
      const s = slots[i], q = p.pos[k];
      if (used.has(k) || !(s === 'BN' || s === q || (s === 'FLEX' && q !== 'QB'))) continue;
      used.add(k); go(i + 1, used, spent + p.cost[k], value + (s === 'BN' ? w : 1) * p.val[k]); used.delete(k);
    }
  };
  go(0, new Set(), 0, 0);
  return best;
}
const small = pool([['RB', 40, 38], ['RB', 30, 22], ['RB', 12, 10], ['WR', 35, 36], ['WR', 28, 20], ['WR', 9, 8], ['QB', 10, 6], ['QB', 4, 2], ['RB', 0, 1], ['WR', 0, 1], ['QB', 0, 1]]);
const open = { QB: 1, RB: 1, WR: 1, TE: 0, FLEX: 1, BN: 1 };
const plans = [60, 80, 200].map(b => { const x = bestPlan(small, open, b, -1, 1);
  return { budget: b, spent: x.spent, value: x.value, n: x.picks.length, best: brute(small, ['QB', 'RB', 'WR', 'FLEX', 'BN'], b, 1) }; });
const broke = bestPlan(small, open, 4, -1, 1).fits;
// One RB and no WR in the pool: the WR seat costs $1 and is worth nothing.
const lone = pool([['RB', 50, 1]]), thin = [10, 2, 1].map(b => { const x = bestPlan(lone, { RB: 1, WR: 1 }, b, -1, 1); return [x.fits, x.spent, x.fits ? x.value : null]; });

const players = {}, ours = {}, market = {}, platform = {}, values = {};
let n = 0;
for (const [pos, count, top] of [['QB', 30, 40], ['RB', 70, 60], ['WR', 90, 58], ['TE', 45, 35]]) {
  for (let i = 0; i < count; i += 1) {
    const k = String(1000 + (n += 1)), v = Math.max(0, top * Math.pow(0.93, i) - 1);
    players[k] = { pos, name: pos + i };
    if (v > 0.5) { ours[k] = 1 + v; market[k] = 1 + v * (i % 3 ? 1.05 : 0.9); platform[k] = market[k]; values[k] = v; }
  }
}
const pos = Object.fromEntries(Object.entries(players).map(([k, p]) => [k, p.pos]));
const prices = { players, ours, market, platform, values, source: Object.fromEntries(Object.keys(ours).map(k => [k, 'proj'])) };
// RB/WR and WR/TE slots. Nobody is bought yet, then a WR is: he can sit in either, so an RB or a TE can still start.
const two = { RBWR: 1, WRTE: 1 }, key = o => [o.RBWR, o.WRTE, o.FLEX].join('');
const seats = [[], ['WR'], ['RB'], ['TE'], ['WR', 'RB'], ['RB', 'RB']].map(s => openings(two, s).map(key).sort());
const three = openings({ RB: 1, RBWR: 1, WRTE: 1, FLEX: 1 }, ['RB', 'RB', 'WR']).map(key).sort();
const flexBid = (vals, k, starting, slotsOpen) => {
  const at = { w: 'WR', r: 'RB', t: 'TE', w2: 'WR' }, only = Object.fromEntries(Object.keys(vals).map(x => [x, at[x]]));
  const px = { players: Object.fromEntries(Object.entries(only).map(([x, p]) => [x, { pos: p, name: x }])), ours: vals, market: vals, platform: vals, values: vals, source: Object.fromEntries(Object.keys(vals).map(x => [x, 'proj'])) };
  return createPlanner(px, only).breakeven({ league: { teams: 2, budget: 200, minBid: 1, slots: two }, me: 0, pos: only, prices: px, available: Object.keys(vals),
    teams: [{ id: 0, budgetLeft: 200, open: slotsOpen, starting, starts: { RB: true, WR: true, TE: true } }, { id: 1, budgetLeft: 60, open: { ...two }, starts: { RB: true, WR: true, TE: true } }] }, k);
};
const flex = { seats, three, wr: flexBid({ w: 30, r: 50, t: 1 }, 'w', [], { ...two }), second: flexBid({ r: 50, w2: 20, t: 1 }, 'w2', ['WR'], { RBWR: 0, WRTE: 1 }) };
const heat = createPlanner(prices, pos);
const before = heat.heat('RB', 1);
const slots = { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, BN: 5 };
const state = { league: { teams: 12, budget: 198, minBid: 1, slots }, me: 0, pos, prices, available: Object.keys(players),
  teams: Array.from({ length: 12 }, (_, id) => ({ id, budgetLeft: 198, open: { ...slots } })) };
heat.record(state, '1031', 100);
const league = { teams: 12, budget: 200, minBid: 1, slots: { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, K: 1, DST: 1, BN: 5 } };
// The bench share the engine is told while a planner drafts: none, whatever the planner's own is.
const ENGINE = createRequire(import.meta.url)(process.cwd() + '/app/draft/draft-engine.js'), told = new Set(), floors = ENGINE.pushFloors;
ENGINE.pushFloors = (st, ...rest) => { told.add(String(st.benchWeight)); return floors(st, ...rest); };
const drafts = [];
for (const benchWeight of [1, 0.5]) for (const truth of [false, true]) for (const draft of [0, 1]) {
  const r = simulate({ prices, league, policy: { name: 'p', rule: 'plan', factor: 'personal', benchWeight }, draft, seed: 7, truth });
  const mine = r.saleLog.filter(s => s.mine);
  drafts.push({ filled: r.filled, players: mine.length, spent: mine.reduce((t, s) => t + s.price, 0), least: Math.min(...mine.map(s => s.price)) });
}
process.stdout.write(JSON.stringify({ flex, plans, broke, thin, before, after: [heat.heat('RB', 1), heat.heat('WR', 1)], drafts, told: [...told],
  policies: POLICIES.map(p => p.rule) }));
"""


class RosterPlanner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        node = shutil.which("node")
        if not node:
            raise unittest.SkipTest("node not found")
        res = subprocess.run([node, "--input-type=module", "-e", JS], capture_output=True, text=True, check=True, cwd=ROOT)
        cls.d = json.loads(res.stdout)

    def test_plan_fits_the_budget_and_is_close_to_the_true_best(self):
        for p in self.d["plans"]:
            with self.subTest(budget=p["budget"]):
                self.assertEqual(p["n"], 5)
                self.assertLessEqual(p["spent"], p["budget"])
                self.assertLessEqual(p["value"], p["best"] + 1e-9)
                self.assertGreaterEqual(p["value"], 0.9 * p["best"])
        self.assertFalse(self.d["broke"])  # $4 cannot fill five slots
        self.assertEqual(self.d["thin"], [[True, 2, 50], [True, 2, 50], [False, 2, None]])

    def test_rb_wr_and_wr_te_slots_are_tried_every_way(self):
        f = self.d["flex"]
        self.assertEqual(f["seats"], [["110"], ["010", "100"], ["010"], ["100"], ["000"], []])
        self.assertEqual(f["three"], ["001", "010", "100"])
        self.assertEqual(f["wr"], 60)  # to the rival's limit: the RB can still start beside him. Once $0
        self.assertEqual(f["second"], 0)  # the WR already bought moves over, so the last seat is for the better RB. Once $60

    def test_room_heat_follows_what_the_room_pays_at_that_position(self):
        self.assertEqual(self.d["before"], 1)
        rb, wr = self.d["after"]
        self.assertGreater(rb, 1)
        self.assertEqual(wr, 1)

    def test_drafts_stay_in_budget_and_fill_every_slot(self):
        self.assertEqual(len(self.d["drafts"]), 8)
        for i, r in enumerate(self.d["drafts"]):
            with self.subTest(draft=i):
                self.assertTrue(r["filled"])
                self.assertEqual(r["players"], 13)
                self.assertLessEqual(r["spent"], 198)  # $200 less $1 each for K and DEF
                self.assertGreaterEqual(r["least"], 1)

    def test_the_planners_bench_weight_stays_out_of_the_engine(self):
        # It once leaked in and moved the prices the planner plans on.
        self.assertEqual(self.d["told"], ["undefined"])

    def test_the_planner_is_not_one_of_the_default_policies(self):
        self.assertNotIn("plan", self.d["policies"])


if __name__ == "__main__":
    unittest.main()
