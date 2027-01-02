"""Draft tool opponent model (JEG-1957, JEG-1940): the four flags per player
(Bid, Uncontested, Drain, Scarcity) and the cheap-room note, room heat feeding pushFloors and
nominationPlays per player, and the 200 ms recompute gate with both on.

Decisions (Jeremy, 2026-12-14, on JEG-1668): O1 willingness = min(max bid,
inflated price x need), need 1 / 0.6 / 0; clearing = second-highest + $1.
O2 the price is the platform blended with the market. Bid (Jeremy,
2026-12-17, option C): walk-away >= cost to win (top rival's limit + $1) +
$2; cheapRoom carries the clearing price when walk-away >= clearing + $2.
"""
from __future__ import annotations

import hashlib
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
        # (personal factor 0.8). Bid compares with the cost to win, 19.75 +
        # 1 = 20.75 (Jeremy 2026-12-17, option C): no Bid. The room is still
        # cheap: walk-away 9 >= clearing 2 + $2, so cheapRoom carries $2.
        f = flags("P5")
        self.assertAlmostEqual(f["clearing"], 2)
        self.assertAlmostEqual(f["costToWin"], 20.75)
        self.assertEqual(f["walkAway"], 9)
        self.assertEqual(f["flags"], {"bid": False, "uncontested": True, "drain": False, "scarcity": False})
        self.assertEqual(f["cheapRoom"], 2)

    def test_bid_is_cost_to_win_only(self):
        # The bidAgainst switch is gone: passing it changes nothing.
        self.assertEqual(flags("P5", "{bidAgainst:'clearing'}"), flags("P5"))

    def test_bid_and_cheap_room_rules_on_every_player(self):
        # Bid iff walk-away >= cost to win + $2; cheapRoom = clearing iff
        # walk-away >= clearing + $2. Clearing never exceeds the cost to
        # win, so Bid always comes with a cheap room.
        r = _cjs(f"E.opponentBoard(st(),{{tiers:{json.dumps(TIERS)}}})")
        seen = {"bid": 0, "cheapOnly": 0, "neither": 0}
        for k, f in r.items():
            wa, ctw = f["walkAway"], f["costToWin"]
            clearing = 1 if f["clearing"] is None else f["clearing"]
            self.assertEqual(f["flags"]["bid"], wa >= 1 and wa >= ctw + 2 - 1e-9, k)
            self.assertEqual(f["cheapRoom"], clearing if wa >= clearing + 2 - 1e-9 else None, k)
            if f["flags"]["bid"]:
                self.assertIsNotNone(f["cheapRoom"], k)
                seen["bid"] += 1
            elif f["cheapRoom"] is not None:
                seen["cheapOnly"] += 1
            else:
                seen["neither"] += 1
        # The fixture exercises cheap-room-without-Bid (P5) and neither.
        self.assertGreater(seen["cheapOnly"], 0)
        self.assertGreater(seen["neither"], 0)

    def test_bid_fires_when_the_top_rival_is_cold(self):
        # P6 (WR), only C needs one. A room running 0.3x on him: C's limit
        # 9.75 x 0.3 = 2.925, cost to win 3.925. Walk-away 8 (no rival
        # estimate enters it) >= 3.925 + 2: Bid, with a cheap room of 2.
        f = flags("P6", "{tendency:()=>0.3}")
        self.assertAlmostEqual(f["costToWin"], 3.925)
        self.assertEqual(f["walkAway"], 8)
        self.assertTrue(f["flags"]["bid"])
        self.assertEqual(f["cheapRoom"], 2)
        # The same player in a normal room: cost to win 10.75, no Bid.
        self.assertFalse(flags("P6")["flags"]["bid"])

    def test_no_rival_no_bid(self):
        # No rival can roster him: walk-away is the $1 minimum (we never pay
        # past the top rival's max bid + $1), so neither Bid nor the cheap
        # room is set; Uncontested carries it.
        f = _cjs("E.opponentFlags(st({teams:W.teams.map(t=>t.id==='A'?t:Object.assign({},t,{open:{}}))}),'P5')")
        self.assertEqual((f["rivals"], f["costToWin"], f["walkAway"]), (0, 1, 1))
        self.assertFalse(f["flags"]["bid"])
        self.assertIsNone(f["cheapRoom"])
        self.assertTrue(f["flags"]["uncontested"])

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


class VisibleNumbersPinned(unittest.TestCase):
    """The Bid rule change (option C, 2026-12-17) touches only opponentFlags.
    Walk-away, buy limit, push floor rule B and every engine board number
    are pinned at their values from 486633cca (before the change).

    Hash updated by JEG-2415 (2027-01-02): boardRow now returns limitReason
    (a string field).  Every numeric field is unchanged; only the serialized
    blob changes because the new key is included.  The test_walk_away_buy_limit_rule_b
    test still verifies the numbers themselves."""

    BOARD_SHA256 = "2d8888010d19b0a32376b03b55fbf29a4e1588a4c4aacd58c82e27bbc4718153"

    def test_walk_away_buy_limit_rule_b(self):
        got = _cjs("Object.keys(W.players).map(k=>{const p=E.pushFloors(st(),k);return [k,p.walkAway,p.buyLimit,p.pushFloor.B]})")
        self.assertEqual(got, [["P5", 9, 9, 9], ["P6", 8, 8, 8], ["P7", 0, 0, None], ["P8", 5, 5, 5],
                               ["P9", 5, 5, 5], ["P10", 0, 0, None], ["P11", 1, 1, 1], ["P12", 1, 1, 1],
                               ["P13", 1, 1, 1]])

    def test_board_rows_byte_identical(self):
        rows = _cjs("E.board(st()).rows")
        blob = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(hashlib.sha256(blob).hexdigest(), self.BOARD_SHA256)

    def test_flags_walk_away_is_the_board_walk_away(self):
        r = _cjs("(()=>{const b=E.opponentBoard(st());return E.board(st()).rows.every(x=>b[x.key].walkAway===x.walkAway)})()")
        self.assertTrue(r)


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
