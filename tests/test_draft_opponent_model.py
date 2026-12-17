"""Draft tool opponent model (JEG-1957, JEG-1940): the four flags per player
(Bid, Uncontested, Drain, Scarcity), room heat feeding pushFloors and
nominationPlays per player, and the 200 ms recompute gate with both on.

Decisions (Jeremy, 2026-12-14, on JEG-1668): O1 willingness = min(max bid,
inflated price x need), need 1 / 0.6 / 0; clearing = second-highest + $1.
O2 the price is the platform blended with the market.
"""
from __future__ import annotations

import json
import unittest

from tests.test_draft_strategy import _cjs
from tests.test_draft_tendencies import run as run_uso

# Hand-set tiers for the worked example (3 teams, $30): one player per tier
# per position except the RBs, where P7 and P10 share tier 1.
TIERS = {"P5": 1, "P12": 2, "P6": 1, "P9": 2, "P13": 3, "P7": 1, "P10": 1, "P8": 1, "P11": 2}


def flags(key, opts=""):
    return _cjs(f"E.opponentFlags(st(),'{key}',Object.assign({{tiers:{json.dumps(TIERS)}}},{opts or '{}'}))")


class FourFlags(unittest.TestCase):
    def test_qb_p5_one_rival_far_above_us(self):
        # Only C can roster a QB: willingness 19.75 (inflated market), w2 =
        # the $1 opener, clearing = min(19.75, 1 + 1) = 2. Our walk-away 9
        # (personal factor 0.8). Bid (research A: walk-away >= clearing + $2)
        # fires; against the cost to win (19.75 + 1) it does not.
        f = flags("P5")
        self.assertAlmostEqual(f["clearing"], 2)
        self.assertAlmostEqual(f["costToWin"], 20.75)
        self.assertEqual(f["walkAway"], 9)
        self.assertEqual(f["flags"], {"bid": True, "uncontested": True, "drain": False, "scarcity": False})
        self.assertFalse(flags("P5", "{bidAgainst:'costToWin'}")["flags"]["bid"])

    def test_rb_p7_two_needy_rivals_no_slot_for_us(self):
        # B (max 13) and C (max 27) both need an RB: willingness min(13,
        # 13.5) = 13 and 13.5. B cannot pay 13.5, so only C has the money:
        # Uncontested. Both are willing over our walk-away 0 (no RB slot):
        # Drain. Tier 1 has P7 and P10 left for 2 needy rivals: ratio 1.0,
        # no Scarcity.
        f = flags("P7")
        self.assertEqual((f["startingNeed"], f["startingNeedWithMoney"], f["willingOverWalkAway"]), (2, 1, 2))
        self.assertAlmostEqual(f["clearing"], 13.5)
        self.assertEqual(f["scarcity"], {"tier": 1, "left": 2, "needy": 2, "ratio": 1})
        self.assertEqual(f["flags"], {"bid": False, "uncontested": True, "drain": True, "scarcity": False})

    def test_scarcity_over_one_when_the_tier_thins(self):
        # P10 sold: tier 1 holds only P7 for 2 needy rivals.
        f = _cjs(f"E.opponentFlags(st({{available:Object.keys(W.players).filter(k=>k!=='P10')}}),'P7',{{tiers:{json.dumps(TIERS)}}})")
        self.assertEqual(f["scarcity"]["ratio"], 2)
        self.assertTrue(f["flags"]["scarcity"])

    def test_no_tiers_no_scarcity(self):
        f = _cjs("E.opponentFlags(st(),'P7')")
        self.assertIsNone(f["scarcity"])
        self.assertFalse(f["flags"]["scarcity"])

    def test_board_equals_one_by_one(self):
        r = _cjs(f"(()=>{{const t={json.dumps(TIERS)};const b=E.opponentBoard(st(),{{tiers:t}});"
                 "return Object.keys(W.players).every(k=>JSON.stringify(b[k])===JSON.stringify(E.opponentFlags(st(),k,{tiers:t})))})()")
        self.assertTrue(r)

    def test_platform_blend_sets_willingness(self):
        # O2: room price = inflated market x 0.5 + inflated platform x 0.5.
        # Platform = market + 4 for P5 only; both factors stay 1.25 (P5 is
        # in the valued pool either way, so each map inflates on its own).
        r = _cjs("(()=>{const pl=Object.assign({},market,{P5:20});const s=st({prices:{ours,market,platform:pl,source}});"
                 "const c=E.inflation(s,pl).factor;return [c,E.opponentModel(s,'P5').roomPrice]})()")
        platform_infl = 1 + 19 * r[0]
        self.assertAlmostEqual(r[1], 19.75 * 0.5 + platform_infl * 0.5)


class HeatFeedsOpponentPaths(unittest.TestCase):
    """JEG-1940: tendencyFor(key) gives each player his own hook."""

    def test_no_hook_is_byte_identical(self):
        r = _cjs("(()=>{const ks=Object.keys(W.players);const none={tendencyFor:()=>undefined};"
                 "return [JSON.stringify(ks.map(k=>E.pushFloors(st(),k)))===JSON.stringify(ks.map(k=>E.pushFloors(st(),k,none))),"
                 "JSON.stringify(E.nominationPlays(st(),{limit:9}))===JSON.stringify(E.nominationPlays(st(),Object.assign({limit:9},none)))]})()")
        self.assertEqual(r, [True, True])

    def test_hot_room_moves_rule_c_not_rule_b(self):
        # A room running 1.5x hot on P6 alone: C pushes further, B and the
        # buy limit (visible board numbers) do not move.
        r = _cjs("(()=>{const hot={tendencyFor:k=>k==='P6'?(()=>1.5):undefined};"
                 "return ['P6','P9'].map(k=>[E.pushFloors(st(),k).pushFloor,E.pushFloors(st(),k,hot).pushFloor,E.pushFloors(st(),k).buyLimit,E.pushFloors(st(),k,hot).buyLimit])})()")
        (p6_cold, p6_hot, bl6, bl6h), (p9_cold, p9_hot, _, _) = r
        self.assertEqual((p6_cold["C"], p6_hot["C"]), (9, 11))
        self.assertEqual(p6_cold["B"], p6_hot["B"])
        self.assertEqual(bl6, bl6h)
        self.assertEqual(p9_cold, p9_hot)  # the hook is per player

    def test_per_player_hook_beats_a_single_tendency(self):
        r = _cjs("[E.opponentModel(st(),'P5',{tendency:()=>2,tendencyFor:()=>undefined}).w1,"
                 "E.opponentModel(st(),'P5',{tendency:()=>2}).w1]")
        self.assertAlmostEqual(r[0], 19.75)
        self.assertAlmostEqual(r[1], 27)  # 39.5 capped at C's max bid

    def test_real_heat_changes_c_or_a_play_and_never_board_numbers(self):
        r = run_uso("""
const st = C.newState(C.defaultLeague()); st.tend = [uso.draft];
const h = T.heat(st, model, C);
const d = C.derive(st, model), es = C.engineState(st, model, d);
const hot = { tendencyFor: k => T.hookFor(h, k) };
const none = { tendencyFor: k => T.hookFor(null, k) };
const keys = d.available.slice(0, 150);
let cChanged = 0, visibleChanged = 0, noneChanged = 0;
keys.forEach(k => {
  const a = E.pushFloors(es, k), b = E.pushFloors(es, k, hot), c = E.pushFloors(es, k, none);
  if (a.pushFloor.C !== b.pushFloor.C || a.classification !== b.classification) cChanged += 1;
  if (a.pushFloor.B !== b.pushFloor.B || a.buyLimit !== b.buyLimit || a.walkAway !== b.walkAway) visibleChanged += 1;
  if (JSON.stringify(a) !== JSON.stringify(c)) noneChanged += 1;
});
const plays = JSON.stringify(E.nominationPlays(es, {})), playsHot = JSON.stringify(E.nominationPlays(es, hot));
const playsNone = JSON.stringify(E.nominationPlays(es, none));
return { cChanged, visibleChanged, noneChanged, playsDiffer: plays !== playsHot, playsNoneSame: plays === playsNone };
""")
        self.assertGreater(r["cChanged"], 0)
        self.assertEqual(r["visibleChanged"], 0)
        self.assertEqual(r["noneChanged"], 0)
        self.assertTrue(r["playsNoneSame"])
        self.assertTrue(r["playsDiffer"])  # USO heat reorders the opening plays


class RecomputeSpeed(unittest.TestCase):
    def test_a_sale_recomputes_flags_plays_and_heat_under_200_ms(self):
        # Every sale: the board, room heat, the four flags for every player
        # and the nomination plays, with past auctions loaded (worst case).
        r = run_uso("""
const st = C.newState(C.defaultLeague()); st.tend = [uso.draft];
const times = [];
for (let i = 0; i < 120; i += 1) {
  const k = C.derive(st, model).available[0];
  st.picks.push([k, i % 12, Math.max(1, Math.round(model.prices.market[k] || 1))]);
  const t = performance.now();
  const b = C.board(st, model);
  const h = T.heat(st, model, C);
  const es = C.engineState(st, model, b.derived);
  const opts = { tiers: model.tiers, tendencyFor: k => T.hookFor(h, k) };
  E.opponentBoard(es, opts);
  E.nominationPlays(es, opts);
  times.push(performance.now() - t);
}
return { max: Math.max(...times), players: model.order.length };
""")
        self.assertGreater(r["players"], 250)
        self.assertLess(r["max"], 200, "slowest recompute %.1f ms" % r["max"])


if __name__ == "__main__":
    unittest.main()
