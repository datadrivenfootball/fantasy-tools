"""The roster planner's number on the draft board (JEG-2288).

Jeremy, 2027-01-01, "A": show it beside Bid to and switch nothing yet. Node checks that the board asks the tested
planner the question the simulator asks it; the render checks that the card shows it and nothing else moves."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from tests.draft_app_fixture import bundle
from tests.test_draft_new_card import LINEUP, ROOT, NewCardPage as _Page, preview_script

JS = """
const fs = require('fs'), D = './app/draft/draft-', assert = require('assert');
const E = require(D + 'engine.js'), C = require(D + 'core.js'), M = require(D + 'mock.js'), P = require(D + 'plan.js');
const { bundle, lineup } = JSON.parse(fs.readFileSync(0, 'utf8'));
const league = over => { const l = C.defaultLeague(); Object.assign(l.slots, over); return l; };
const setup = (slots, keepers) => { const s = C.newState(league(slots)); s.picks = keepers.map(k => C.makePick(k[0], k[1], k[2], false, true));
  return { s: C.normalizeState(s), model: C.buildModel(bundle, s.league, s.overrides, lineup) }; };
// A mock draft by the simulator's rivals, mirrored sale by sale on the board. At each stop, the simulator's planner
// (its own records, its own state) and the board's must give the same bid for the same players.
function mirror(slots, stops, keepers = []) {
  const { s, model } = setup(slots, keepers), skill = Object.keys(model.pos).filter(k => ['QB', 'RB', 'WR', 'TE'].includes(model.pos[k]));
  const pos = Object.fromEntries(skill.map(k => [k, model.pos[k]]));
  let st = M.start({ league: model.league, prices: model.prices, pos, me: 0, seed: 5, available: skill,
    keepers: keepers.map(k => ({ key: k[0], team: k[1], price: k[2] })) });
  const sim = P.createPlanner(model.prices, pos, { benchWeight: 0.35 }), out = [];
  while (st.nominator != null) {
    if (stops.includes(st.sales.length)) {
      const der = C.derive(s, model), before = JSON.stringify(s), cache = E.boardCache(st);
      const ask = st.available.slice(0, 3).concat(st.available[40]).filter(k => k && M.canBid(st, 0, k));
      out.push(ask.map(k => [sim.breakeven(st, k, cache), P.forBoard(s, model, der, k), C.board(s, model).rows[k].buyLimit]));
      assert.equal(JSON.stringify(s), before);
    }
    const k = M.nominationDraw(st, st.nominator), bid = M.canBid(st, 0, k) ? Math.min(E.maxBid(st.teams[0], st.league), C.board(s, model).rows[k].buyLimit) : 0;
    const sale = M.auction(st, k, bid);
    const price = Math.max(1, Math.round(sale.price));
    sim.record(st, k, price, E.boardCache(st));
    st = M.record(st, { ...sale, price });
    s.picks.push(C.makePick(k, sale.winner, price));
  }
  return out;
}
const star = (() => { const { model } = setup({}, []); return model.order.filter(k => ['RB', 'WR'].includes(model.pos[k])); })();
// The tested planner reads rival prices that move with the money left, not the board's held ones (JEG-2311).
{ const { s, model } = setup({}, []), der = C.derive(s, model); assert(C.engineState(s, model, der).heldFactors); assert(!P.planState(s, model, der).heldFactors); }
const plain = mirror({}, [0, 1, 30, 90, 140]), kept = mirror({}, [0, 25], [[star[1], 0, 30], [star[2], 3, 41]]);
const narrow = mirror({ FLEX: 0, RBWR: 1, WRTE: 1 }, [0, 40, 100]);
// Undo, or a changed sale, must not leave an old expected price behind.
const { s, model } = setup({}, []), at = k => P.forBoard(s, model, C.derive(s, model), k);
const fresh = at(star[5]); s.picks.push([star[0], 1, 90], [star[1], 2, 88], [star[2], 3, 85]); const hot = at(star[5]);
s.picks = []; const undone = at(star[5]);
const no = {}; const q = model.order.find(k => model.pos[k] === 'K');
no.k = at(q); no.sf = P.covers({ ...model.league, slots: { ...model.league.slots, SUPERFLEX: 1 } }, 'RB'); no.qb2 = P.covers({ ...model.league, slots: { ...model.league.slots, QB: 2 } }, 'RB'); no.qb1 = P.covers({ ...model.league, slots: { ...model.league.slots, QB: 1 } }, 'RB'); no.min = P.covers({ ...model.league, minBid: 2 }, 'RB');
// A full roster, and a team with no money for the spots it has left.
const full = setup({}, []), fs2 = full.s; star.slice(10, 26).forEach(k => fs2.picks.push([k, 0, 1]));
no.full = P.forBoard(fs2, full.model, C.derive(fs2, full.model), star[5]);
const poor = setup({}, []); poor.s.picks.push([star[0], 0, 197]);
no.poor = P.forBoard(poor.s, poor.model, C.derive(poor.s, poor.model), star[5]);
process.stdout.write(JSON.stringify({ plain, kept, narrow, fresh, hot, undone, no }));
"""


class PlannerOnTheBoard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        node = shutil.which("node")
        if not node:
            raise unittest.SkipTest("node not found")
        res = subprocess.run([node, "-e", JS], input=json.dumps({"bundle": bundle(), "lineup": LINEUP}), capture_output=True, text=True, cwd=ROOT)
        if res.returncode:
            raise AssertionError(res.stderr)
        cls.d = json.loads(res.stdout)

    def test_the_board_gives_the_simulators_own_bid(self):
        asked = 0
        for name in ("plain", "kept", "narrow"):
            for i, stop in enumerate(self.d[name]):
                for sim, board, _limit in stop:
                    asked += 1
                    self.assertEqual(sim, board, f"{name}, stop {i}")
        self.assertGreater(asked, 25)

    def test_it_is_not_just_bid_to(self):
        self.assertTrue(any(board != limit for stop in self.d["plain"] for _s, board, limit in stop))

    def test_undo_forgets_the_sale(self):
        self.assertNotEqual(self.d["fresh"], self.d["hot"])
        self.assertEqual(self.d["fresh"], self.d["undone"])

    def test_no_number_where_it_has_no_answer(self):
        self.assertEqual(self.d["no"], {"k": None, "sf": False, "qb2": False, "qb1": True, "min": False, "full": 0, "poor": 0})


class PlannerLine(_Page):
    READY = "() => /\\$|no answer/.test(document.querySelector('#plan-v').textContent)"

    def up(self, page):
        page.keyboard.press("ArrowDown")
        page.wait_for_function(self.READY)
        return page.inner_text("#plan")

    def test_the_card_shows_it_and_bid_to_stays_the_limit(self):
        page = self.open()
        self.assertRegex(self.up(page), r"^Roster planner i? ?\$\d+, (\$\d+ (above|below)|same as) Bid to$")
        plan, limit = page.evaluate("() => [DraftApp.app.plan.value, DraftApp.app.calc.rows[DraftApp.app.sel].buyLimit]")
        self.assertIsInstance(plan, int)
        self.assertEqual(page.inner_text("#block .dl.buy b"), "$%d" % limit)
        self.assertIn("Stop here", page.inner_text("#block .stp"))
        without = self.open(query="?beta=none")  # the switch that turns the rival model off turns this off
        without.keyboard.press("ArrowDown")
        self.assertIsNone(without.query_selector("#plan"))
        self.assertEqual(without.evaluate("DraftApp.app.calc.rows[DraftApp.app.sel].buyLimit"), limit)
        self.assertEqual(self.errors, [])

    def test_it_follows_the_player_and_the_sales(self):
        page = self.open()
        self.up(page)
        first = page.evaluate("DraftApp.app.plan.key")
        page.evaluate("() => { DraftApp.setBid('60'); DraftApp.sell(1); }")
        self.up(page)
        self.assertNotEqual(page.evaluate("DraftApp.app.plan.key"), first)
        self.assertTrue(page.evaluate("DraftApp.app.plan.calc === DraftApp.app.calc"))
        page.click("#plan .i")
        self.assertIn("Bid to is still your limit", page.inner_text("body"))
        self.assertEqual(self.errors, [])

    def test_kickers_have_no_line_and_a_phone_has_no_overflow(self):
        page = self.open(width=320, height=700)
        page.evaluate("() => DraftApp.app.calc.derived.available.length")
        k = page.evaluate("() => DraftApp.app.calc.derived.available.find(k => DraftApp.app.model.pos[k] === 'K')")
        page.evaluate("k => DraftApp.select(k, false)", k)
        self.assertIsNone(page.query_selector("#plan"))
        page.evaluate("() => DraftApp.select(DraftApp.app.calc.derived.available[0], false)")
        page.wait_for_function(self.READY)
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)
        self.assertEqual(self.errors, [])


# The inherited card tests already run in their own suite.
for _name in [n for n in dir(_Page) if n.startswith("test_")]:
    setattr(PlannerLine, _name, None)
del _Page

if __name__ == "__main__":
    unittest.main()
