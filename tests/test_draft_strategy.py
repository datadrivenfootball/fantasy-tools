"""Draft tool strategy layer (JEG-1667, Phase 0): opponent model, push-floor
candidates, personal inflation, nomination plays (app/draft/draft-engine.js)
and the seeded auction simulator (tools/draft_sim.mjs). Synthetic data only.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from tests import _render_env

ROOT = Path(__file__).resolve().parents[1]
WORKED = json.loads((ROOT / "tests" / "fixtures" / "draft_worked_example.json").read_text())["auction"]


def _node():
    node = shutil.which("node")
    if node is None:
        if _render_env.required():
            raise AssertionError("node is required (RENDER_TESTS_REQUIRED=1) but not installed")
        raise unittest.SkipTest("node not installed")
    return node


def _cjs(expr):
    js = ("const E=require('./app/draft/draft-engine.js');const W=" + json.dumps(WORKED) + ";"
          "const pos={},ours={},market={},source={};for(const[k,p] of Object.entries(W.players)){pos[k]=p.pos;ours[k]=p.ours;market[k]=p.market;source[k]='proj'}"
          "const st=(o)=>Object.assign({league:W.league,me:'A',teams:W.teams,available:Object.keys(W.players),pos,prices:{ours,market,source}},o||{});"
          f"process.stdout.write(JSON.stringify({expr}))")
    out = subprocess.run([_node(), "-e", js], capture_output=True, text=True, check=True, cwd=ROOT)
    return json.loads(out.stdout)


class OpponentModel(unittest.TestCase):
    def test_need_factor(self):
        got = _cjs("[E.needFactor({open:{RB:1}},'RB'),E.needFactor({open:{FLEX:1}},'TE'),"
                   "E.needFactor({open:{BN:1}},'QB'),E.needFactor({open:{WR:1}},'QB'),E.needFactor({open:{SUPERFLEX:1}},'QB')]")
        self.assertEqual(got, [1, 1, 0.6, 0, 1])

    def test_rivals_and_cost_to_win(self):
        # P5 (QB): only C has a QB slot; room price = inflated market 19.75.
        m = _cjs("E.opponentModel(st(),'P5')")
        self.assertEqual([r["id"] for r in m["rivals"]], ["C"])
        self.assertAlmostEqual(m["w1"], 19.75)
        pf = _cjs("E.pushFloors(st(),'P5')")
        self.assertEqual(pf["classification"], "fade")
        self.assertAlmostEqual(pf["costToWin"], 20.75)


class PushFloorCandidates(unittest.TestCase):
    def test_candidate_a_is_the_board_rule(self):
        got = _cjs("['P5','P6','P8','P9','P11'].map(k=>E.pushFloors(st({ourFactor:'room'}),k).pushFloor.A)")
        self.assertEqual(got, [13, 8, 3, 5, 1])

    def test_candidate_b_never_above_roster_value(self):
        rows = _cjs("Object.keys(W.players).map(k=>E.pushFloors(st(),k))")
        for r in rows:
            if r["pushFloor"]["B"] is not None:
                self.assertLessEqual(r["pushFloor"]["B"], r["rosterValue"] + 1e-9, r["key"])

    def test_candidate_c_bounds_expected_loss(self):
        rows = _cjs("Object.keys(W.players).map(k=>E.pushFloors(st(),k))")
        for r in rows:
            c = r["pushFloor"]["C"]
            if c is None:
                continue
            self.assertGreaterEqual(c, r["pushFloor"]["B"] or 0, r["key"])
            if r["candidateC"]:
                self.assertLessEqual(r["candidateC"]["expectedLoss"], 1 + 1e-9, r["key"])

    LATE = ("{league:{teams:2,budget:30,minBid:1,slots:{RB:2,WR:1}},me:'us',"
            "teams:[{id:'us',budgetLeft:20,open:{RB:1,WR:1}},{id:'them',budgetLeft:3,open:{RB:1}}],"
            "available:['x'],pos:{x:'RB'},prices:{ours:{x:2},market:{x:2},source:{x:'proj'}}}")

    def test_buy_limit_separate_from_push_floor_b(self):
        """Review of f662c66, item 4: in the late probe our buy limit is $4,
        but no rival can top $3, so push floor B stops at $2."""
        pf = _cjs(f"E.pushFloors({self.LATE},'x')")
        self.assertEqual((pf["buyLimit"], pf["pushFloor"]["B"]), (4, 2))

    def test_top_rival_max_bid_is_the_room_max(self):
        # Rival r1 has the highest estimate (need 1) but r2 has more money (bench only).
        st = ("{league:{teams:3,budget:60,minBid:1,slots:{RB:1,BN:2}},me:'us',teams:["
              "{id:'us',budgetLeft:24,open:{RB:1}},{id:'r1',budgetLeft:12,open:{RB:1}},"
              "{id:'r2',budgetLeft:40,open:{BN:1}}],available:['x','y','z'],pos:{x:'RB',y:'RB',z:'RB'},"
              "prices:{ours:{x:10,y:20,z:20},market:{x:10,y:20,z:20},source:{x:'proj',y:'proj',z:'proj'}}}")
        # Market factor (24+12+40-3)/(9+19+19) = 1.55: room price for x = $14.98,
        # so r1's estimate is $12 (its max) and r2's is 0.6 x 14.98 = $8.99.
        m = _cjs(f"E.opponentModel({st},'x')")
        self.assertEqual(m["rivals"][0]["id"], "r1")
        self.assertEqual(m["topRivalMaxBid"], 40)

    def test_board_push_floor_is_rule_b(self):
        """Jeremy, 2026-11-27: "Roster value (Recommended)". The board's push
        floor and buy limit are pushFloors()'s B and buy limit, for every
        player, under both inflation factors; rule A is not on the board."""
        for factor in ("personal", "room"):
            rows = _cjs(f"Object.keys(W.players).map(k=>{{const s=st({{ourFactor:'{factor}'}});"
                        "const r=E.boardRow(s,k),p=E.pushFloors(s,k);return [k,r.pushFloor,p.pushFloor.B,r.buyLimit,p.buyLimit,'pushFloorA' in r]})")
            for k, board_pf, b, board_bl, bl, has_a in rows:
                self.assertEqual((board_pf, board_bl), (b, bl), (factor, k))
                self.assertFalse(has_a, k)

    def test_candidate_c_capped_at_rival_max(self):
        """Delta review of f0fcfb1, item 7: buy limit $10, best rival max $9.
        B was $8 but C was $10; both now stop at $8."""
        st = ("{league:{teams:2,budget:40,minBid:1,slots:{RB:1}},me:'us',"
              "teams:[{id:'us',budgetLeft:30,open:{RB:1}},{id:'r',budgetLeft:9,open:{RB:1}}],"
              "available:['x','y'],pos:{x:'RB',y:'RB'},prices:{ours:{x:30,y:5},market:{x:20,y:5},source:{x:'proj',y:'proj'}}}")
        pf = _cjs(f"E.pushFloors({st},'x')")
        self.assertEqual(pf["buyLimit"], 10)
        self.assertEqual((pf["pushFloor"]["B"], pf["pushFloor"]["C"]), (8, 8))

    def test_no_money_classification(self):
        st = ("{league:{teams:2,budget:20,minBid:1,slots:{RB:1,BN:1}},me:'us',"
              "teams:[{id:'us',budgetLeft:1,open:{RB:1,BN:1}},{id:'r',budgetLeft:9,open:{RB:1}}],"
              "available:['x'],pos:{x:'RB'},prices:{ours:{x:6},market:{x:6},source:{x:'proj'}}}")
        self.assertEqual(_cjs(f"E.pushFloors({st},'x').classification"), "no money")

    def test_board_rows_carry_price_source(self):
        """Third review (bc19862), item 7: the source reached the row only
        when the caller set state.priceSource."""
        js = ("(()=>{const L={teams:2,budget:30,minBid:1,slots:{RB:1,WR:1}};"
              "const P=E.boardPrices({values:{x:10,y:5},source:{x:'vegas',y:'proj'}},L,{x:9,y:6});"
              "const b=E.board({league:L,me:'a',teams:[{id:'a',budgetLeft:30,open:{RB:1,WR:1}},{id:'b',budgetLeft:30,open:{RB:1,WR:1}}],"
              "available:['x','y'],pos:{x:'RB',y:'WR'},prices:P});return b.rows.map(r=>[r.key,r.source])})()")
        self.assertEqual(_cjs(js), [["x", "vegas"], ["y", "proj"]])

    def test_no_slot_classification(self):
        self.assertEqual(_cjs("E.pushFloors(st(),'P7').classification"), "no slot")

    def test_bench_only_player_worth_half_to_us(self):
        # A has no RB slot and no bench: worth 0 to us. Give A a bench slot only.
        got = _cjs("E.pushFloors(st({ourFactor:'room',teams:[{id:'A',budgetLeft:15,open:{BN:3}},W.teams[1],W.teams[2]]}),'P7')")
        self.assertAlmostEqual(got["rosterValue"], 9.75 * 0.5)
        self.assertEqual(got["buyLimit"], 4)


class PersonalInflation(unittest.TestCase):
    def test_personal_factor_from_money_and_slot_share(self):
        # A: surplus 15 - 3 = 12 of the room's 50; 3 of 8 valued slots.
        # personal = 12 / (40 x 3/8) = 0.8; room factor stays 1.25.
        inf = _cjs("E.inflation(st(),ours)")
        self.assertAlmostEqual(inf["factor"], 1.25)
        self.assertAlmostEqual(inf["personalFactor"], 0.8)
        row = _cjs("E.boardRow(st({ourFactor:'personal'}),'P6')")
        self.assertAlmostEqual(row["oursInflated"], 1 + 9 * 0.8)
        self.assertEqual(row["walkAway"], 8)

    def test_personal_is_the_default_room_on_request(self):
        # Jeremy, 2026-11-27: "Personal by default (Recommended)" (the rule
        # changed, so this assertion flipped from the room factor).
        row = _cjs("E.boardRow(st(),'P6')")
        self.assertEqual((row["ourFactor"], row["walkAway"]), ("personal", 8))
        self.assertAlmostEqual(row["oursInflatedRoom"], 12.25)
        self.assertEqual(_cjs("E.boardRow(st({ourFactor:'room'}),'P6').walkAway"), 12)


class Nominations(unittest.TestCase):
    def test_plays_are_labeled_and_rosterable(self):
        plays = _cjs("E.nominationPlays(st(),{limit:3})")
        self.assertTrue(plays)
        for p in plays:
            self.assertIn(p["play"], {"uncontested", "drain", "endgame", "discovery"})
            self.assertNotEqual(p["key"], "P7")  # we have no RB slot


SIM_JS = """
import { simulate, POLICIES, truthWorld } from './tools/draft_sim.mjs';
const players = {}, ours = {}, market = {}, platform = {}, values = {};
let n = 0;
for (const [pos, count, top] of [['QB', 30, 40], ['RB', 70, 60], ['WR', 90, 58], ['TE', 45, 35]]) {
  for (let i = 0; i < count; i += 1) {
    const k = String(1000 + (n += 1));
    players[k] = { pos, name: pos + i };
    const v = Math.max(0, top * Math.pow(0.93, i) - 1);
    if (v > 0.5) { ours[k] = 1 + v; market[k] = 1 + v * (i % 3 ? 1.05 : 0.9); platform[k] = market[k]; values[k] = v; }
  }
}
const league = { teams: 12, budget: 200, minBid: 1, slots: { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, K: 1, DST: 1, BN: 5 } };
const source = Object.fromEntries(Object.keys(ours).map(k => [k, 'proj']));
const prices = { players, ours, market, platform, values, source };
const out = POLICIES.map(policy => [0, 1].map(d => simulate({ prices, league, policy, draft: d, seed: 7 })));
const again = simulate({ prices, league, policy: POLICIES[3], draft: 0, seed: 7 });
const tw = simulate({ prices, league, policy: POLICIES[3], draft: 0, seed: 7, truth: true });
const tw2 = simulate({ prices, league, policy: POLICIES[3], draft: 0, seed: 7, truth: true });
const world = truthWorld(prices, 7, 0);
const k0 = Object.keys(world.truth)[0];
process.stdout.write(JSON.stringify({ out, again, tw, tw2, names: POLICIES.map(p => p.name),
  world: { truth: world.truth[k0], ours: world.ours[k0], market: world.market[k0], real: ours[k0] } }));
"""


class Simulator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        res = subprocess.run([_node(), "--input-type=module", "-e", SIM_JS], capture_output=True, text=True,
                             check=True, cwd=ROOT)
        cls.data = json.loads(res.stdout)

    def test_every_draft_fills_our_roster_and_spends_within_budget(self):
        for runs in self.data["out"]:
            for r in runs:
                self.assertTrue(r["filled"])
                self.assertGreaterEqual(r["unspent"], 0)

    def test_seeded_runs_repeat_exactly(self):
        self.assertEqual(self.data["again"], self.data["out"][3][0])

    def test_truth_world_is_seeded_and_independent(self):
        """Delta review of f0fcfb1, item 6: the truth judge draws the true
        value first and gives ours and market their own errors, so ours is
        no longer the judge's centre."""
        self.assertEqual(self.data["tw"], self.data["tw2"])
        self.assertGreater(self.data["tw"]["starterTruth"], 0)
        w = self.data["world"]
        self.assertNotEqual(w["ours"], w["truth"])
        self.assertNotEqual(w["market"], w["truth"])
        self.assertNotEqual(w["ours"], w["market"])

    def test_roster_value_bid_never_buys_above_value(self):
        b = self.data["out"][self.data["names"].index("B")]
        self.assertTrue(all(r["aboveValue"] == 0 for r in b))


SIM_CHEAPEND_JS = """
import { simulate, POLICIES, rankDraw, spendDownFactor, rivalOrder, NOM_DRAW, BANDS, OLD_RIVAL_BIDS } from './tools/draft_sim.mjs';
import { nominationRanks, fitMixture } from './tools/draft_nom_calibrate.mjs';

// Pool: enough players for 12 teams x 13 slots = 156 slots. First few of
// each position are expensive; the rest are a $3 cheap end.
const players = {}, ours = {}, market = {}, platform = {}, values = {};
const add = (k, pos, v) => { players[k]={pos,name:k}; ours[k]=v; market[k]=v; platform[k]=v; values[k]=v; };
for (let i=1;i<=60;i++) add('rb'+i,'RB',i<=5?36-i*5:3);
for (let i=1;i<=80;i++) add('wr'+i,'WR',i<=8?30-i*2:3);
for (let i=1;i<=30;i++) add('qb'+i,'QB',i<=5?30-i*4:3);
for (let i=1;i<=35;i++) add('te'+i,'TE',i<=5?25-i*4:3);
const league = {teams:12,budget:200,minBid:1,slots:{QB:1,RB:2,WR:3,TE:1,FLEX:1,K:1,DST:1,BN:5}};
const source = Object.fromEntries(Object.keys(ours).map(k=>[k,'proj']));
const prices = {players,ours,market,platform,values,source};

const byName = n => POLICIES.find(p => p.name === n);
// These drafts test the spend-down policy, so they keep the rivals it was
// written against. This flat $3 pool has 60 RBs; rivals with a cash reserve
// (JEG-1979) can buy the last one before we fill, which old rivals also do on
// other seeds. SimulatorRivalBids checks spend-down fills on a real-shaped pool.
const rivalBids = OLD_RIVAL_BIDS;
const sdRuns = [], bsdRuns = [];
for (let d=0;d<10;d++) {
  sdRuns.push(simulate({prices,league,policy:byName('walkaway-spenddown'),draft:d,seed:9,rivalBids}));
  bsdRuns.push(simulate({prices,league,policy:byName('B-spenddown'),draft:d,seed:9,rivalBids}));
}
const sdAgain = simulate({prices,league,policy:byName('walkaway-spenddown'),draft:0,seed:9,rivalBids});

// rankDraw on an even grid of u: counts per rank.
const counts = Array(8).fill(0);
for (let i=0;i<40000;i++) counts[rankDraw(8, (i+0.5)/40000, 2)] += 1;

// Tail order: unpriced players by ECR rank, not by key.
const order = rivalOrder(['z','a','m','top'], { market:{top:10}, platform:{}, ecrRank:{z:5,a:30,m:12} });

// The fit recovers a known mixture from 1500 simulated nominations.
let u = 0.5; const next = () => (u = (u * 9301 + 49297) % 233280) / 233280;
const sim = [];
for (let i=0;i<1500;i++) { const h = next() < 0.8 ? 3 : 30; sim.push({ rank: rankDraw(400, next(), h), poolSize: 400 }); }
const fit = fitMixture(sim);
const ranks = nominationRanks(['c','a','x','b'], ['a','b','c','d']);

process.stdout.write(JSON.stringify({
  policyNames: POLICIES.map(p=>p.name), sdRuns, bsdRuns, sdAgain, counts, order, fit, ranks, NOM_DRAW,
  bandNames: BANDS.map(b=>b[0]),
  spend: [spendDownFactor(1.2,1.6,0), spendDownFactor(1.2,1.6,1), spendDownFactor(1.2,1.6,0.25),
          spendDownFactor(null,1.6,0.5), spendDownFactor(1.2,null,0.5)],
}));
"""


class SimulatorCheapEnd(unittest.TestCase):
    """JEG-1739: nomination draw, tail order, spend-down policy."""

    @classmethod
    def setUpClass(cls):
        res = subprocess.run([_node(), "--input-type=module", "-e", SIM_CHEAPEND_JS],
                             capture_output=True, text=True, check=True, cwd=ROOT)
        cls.data = json.loads(res.stdout)

    def test_factor_grid_under_walkaway_and_b(self):
        names = set(self.data["policyNames"])
        for n in ["walkaway-room", "walkaway", "walkaway-spenddown", "B-room", "B", "B-spenddown"]:
            self.assertIn(n, names)

    def test_spenddown_fills_roster_within_budget(self):
        for r in self.data["sdRuns"] + self.data["bsdRuns"]:
            self.assertTrue(r["filled"], f"open slots: {r.get('openLeft')}")
            self.assertGreaterEqual(r["unspent"], 0)

    def test_spenddown_is_deterministic(self):
        self.assertEqual(self.data["sdRuns"][0], self.data["sdAgain"])

    def test_spenddown_factor_moves_room_to_personal(self):
        self.assertEqual(self.data["spend"], [1.2, 1.6, 1.3, 1.6, 1.2])

    def test_rank_draw_halves_each_half_life(self):
        c = self.data["counts"]
        # Half-life 2 ranks: weights 1, 0.707, 0.5, ...; rank 2 is half of rank 0.
        self.assertAlmostEqual(c[2] / c[0], 0.5, delta=0.01)
        self.assertAlmostEqual(c[4] / c[2], 0.5, delta=0.02)
        self.assertEqual(sum(c), 40000)

    def test_unpriced_tail_ordered_by_ecr_not_key(self):
        self.assertEqual(self.data["order"], ["top", "z", "m", "a"])

    def test_fit_recovers_known_mixture(self):
        f = self.data["fit"]
        self.assertAlmostEqual(f["w"], 0.8, delta=0.08)
        self.assertAlmostEqual(f["short"], 3, delta=1)
        self.assertAlmostEqual(f["long"], 30, delta=8)

    def test_nomination_ranks_track_the_shrinking_pool(self):
        # c is 3rd of a,b,c,d; then a is 1st of a,b,d; x is not in the pool; b is 1st of b,d.
        self.assertEqual([r["rank"] for r in self.data["ranks"]], [2, 0, 0])
        self.assertEqual([r["poolSize"] for r in self.data["ranks"]], [4, 3, 2])

    def test_band_diagnostics_count_every_sale(self):
        for r in self.data["sdRuns"]:
            self.assertEqual(len(r["bands"]), len(self.data["bandNames"]))
            self.assertEqual(sum(b["n"] for b in r["bands"]), r["sales"])
            self.assertLessEqual(sum(b["oursN"] for b in r["bands"]), 13)


SIM_RIVAL_BIDS_JS = """
import { simulate, POLICIES, rivalCap, rivalReserve, bandOf, BANDS, EVEN_RIVAL_BIDS, VARIED_RIVAL_BIDS, OLD_RIVAL_BIDS } from './tools/draft_sim.mjs';
import { salesByBand, fitScore, simBands, unpricedSplit, realMaxBids, topThree } from './tools/draft_noise_calibrate.mjs';

// A 120-player market shaped like the USO 2026 room (JEG-2111): the same
// number of players per price band as its sales (27 at $35+, 23 at $15-35, 27
// at $5-15, 43 at $1-5; docs/draft-tool/engine.md), a $68.50 top price, and
// straight lines between the band edges, which puts the $1-5 mean at $3 (USO
// $2.99). Then players the market leaves unpriced; the platform puts a few
// dollars on the first 5 of those, as ESPN did.
const KNOTS = [[0, 68.5], [27, 35], [50, 15], [77, 5], [120, 1]];
const curve = i => {
  const n = KNOTS.findIndex(([at]) => at > i), [x0, y0] = KNOTS[n - 1], [x1, y1] = KNOTS[n];
  return y0 + (y1 - y0) * (i - x0) / (x1 - x0);
};
const players = {}, market = {}, platform = {}, values = {}, ecrRank = {};
const cycle = ['RB', 'WR', 'WR', 'RB', 'TE', 'WR', 'QB', 'RB', 'WR'];
for (let i = 0; i < 260; i += 1) {
  const k = String(1000 + i);
  players[k] = { pos: cycle[i % cycle.length], name: k };
  ecrRank[k] = i + 1;
  if (i < 120) { market[k] = curve(i); values[k] = market[k] - 1; }
  if (i < 125) platform[k] = i < 120 ? market[k] : 3;
}
const source = Object.fromEntries(Object.keys(market).map(k => [k, 'proj']));
const prices = { players, ours: market, market, platform, values, source, ecrRank };
const league = {teams:12,budget:200,minBid:1,slots:{QB:1,RB:2,WR:3,TE:1,FLEX:1,K:1,DST:1,BN:5}};
const policy = POLICIES.find(p => p.name === 'B');
const run = rivalBids => Array.from({ length: 6 }, (_, d) => simulate({ prices, league, policy, draft: d, seed: 5, rivalBids }));
const before = run(OLD_RIVAL_BIDS), even = run(EVEN_RIVAL_BIDS), after = run(VARIED_RIVAL_BIDS), byDefault = run(undefined);
const checkpoints = [135];
const late = rivalBids => {
  const runs = Array.from({ length: 12 }, (_, d) => simulate({ prices, league, policy, draft: d, seed: 5, rivalBids, checkpoints }));
  return { top: runs.reduce((t, r) => t + topThree(r.maxBids[135]), 0) / runs.length, split: unpricedSplit(runs.flatMap(r => r.saleLog), prices) };
};
const keepers = [{ key: '1000', team: 0, price: 50 }, { key: '1001', team: 3, price: 5 }];
const kept = simulate({ prices, league, policy, draft: 1, seed: 5, keepers, checkpoints: [0] });
const paste = ['1.\tA One (Det - RB)\t$60\tX', '2.\tK Two (Dal - K)\t$3\tY', '3.\tB Three (Atl - WR)\t$10\tY', '4.\tC Four (Atl - WR)\t$2\tX'].join('\\n');
const bandMarket = Object.fromEntries(BANDS.map(([name], b) => {
  const v = Object.values(market).filter(x => bandOf(x) === b);
  return [name, v.length ? v.reduce((t, x) => t + x, 0) / v.length : 0];
}));
const real = salesByBand([{key:'a',price:1},{key:'b',price:3},{key:'c',price:4},{key:'d',price:6}], {c:3,d:5});
process.stdout.write(JSON.stringify({
  late: { even: late(EVEN_RIVAL_BIDS), varied: late(VARIED_RIVAL_BIDS) },
  variedFilled: POLICIES.map(policy => [policy.name, Array.from({ length: 6 }, (_, d) => simulate({ prices, league, policy, draft: d, seed: 5, rivalBids: VARIED_RIVAL_BIDS }))
    .every(r => r.filled && r.unspent >= 0 && r.bands.every(b => Number.isInteger(b.paid)))]),
  reserves: [rivalReserve(0.9, EVEN_RIVAL_BIDS), rivalReserve(0, VARIED_RIVAL_BIDS),
    Array.from({ length: 2000 }, (_, i) => rivalReserve((i + 0.5) / 2000, VARIED_RIVAL_BIDS)).reduce((a, b) => a + b, 0) / 2000],
  kept: { sold: kept.saleLog.map(s => s.key).filter(k => k === '1000' || k === '1001'), start: kept.maxBids[0] },
  realMax: realMaxBids(paste, { budget: 100, slots: { RB: 1, WR: 1, K: 1 } }, [1, 2, 3]),
  before: simBands(before), even: simBands(even), after: simBands(after), bandMarket, real,
  bandCounts: BANDS.map((_, b) => Object.values(market).filter(x => bandOf(x) === b).length),
  sameDefault: JSON.stringify(after) === JSON.stringify(byDefault),
  filled: POLICIES.map(policy => [policy.name, Array.from({ length: 6 }, (_, d) => simulate({ prices, league, policy, draft: d, seed: 5 }))
    .every(r => r.filled && r.unspent >= 0)]),
  caps: [rivalCap(100, 5, 0) === Infinity, rivalCap(100, 5, 4), rivalCap(20, 5, 4), rivalCap(9, 5, 4), rivalCap(5, 5, 4), rivalCap(7, 1, 4)],
  fractionalCaps: [rivalCap(100, 4, 3.75), rivalCap(20, 5, 3.75), rivalCap(9, 5, 3.75)],
  wholeDollars: Array.from({ length: 2 }, (_, d) => simulate({ prices, league, policy, draft: d, seed: 5, rivalBids: { ...EVEN_RIVAL_BIDS, reserve: 3.75 } }))
    .every(r => Number.isInteger(r.unspent) && r.bands.every(b => Number.isInteger(b.paid))),
  score: fitScore({ unpriced: { meanPrice: 3 } }, { unpriced: { meanPrice: 2, se: 0.5 } }, ['unpriced']) }));
"""


class SimulatorRivalBids(unittest.TestCase):
    """JEG-1979: rivals keep cash back, so the cheap end sells above market."""

    @classmethod
    def setUpClass(cls):
        res = subprocess.run([_node(), "--input-type=module", "-e", SIM_RIVAL_BIDS_JS],
                             capture_output=True, text=True, check=True, cwd=ROOT)
        cls.data = json.loads(res.stdout)

    def test_cheap_players_sell_above_market_by_default(self):
        """USO 2026 paid 1.5x market for $1-5 players and $1.74 for unpriced
        ones; without the reserve the simulator sold both below that. The
        default is the varied rivals (Jeremy, 2026-12-26; JEG-2111)."""
        d = self.data
        self.assertEqual(d["bandCounts"], [0, 43, 27, 23, 27])
        self.assertTrue(d["sameDefault"])
        market = d["bandMarket"]["$1-5"]
        self.assertLess(d["before"]["$1-5"]["meanPrice"], market)
        for rule in ("after", "even"):
            with self.subTest(rule=rule):
                self.assertGreater(d[rule]["$1-5"]["meanPrice"], 1.2 * market)
                self.assertGreater(d[rule]["unpriced"]["meanPrice"], d["before"]["unpriced"]["meanPrice"] + 0.2)

    def test_stars_do_not_get_dearer(self):
        d = self.data
        for rule in ("after", "even"):
            with self.subTest(rule=rule):
                self.assertLessEqual(d[rule]["$35+"]["meanPrice"], d["before"]["$35+"]["meanPrice"])

    def test_every_policy_still_fills_within_budget(self):
        self.assertEqual([name for name, ok in self.data["filled"] if not ok], [])
        self.assertEqual(len(self.data["filled"]), 8)

    def test_rival_cap_keeps_the_reserve_then_spreads_what_is_left(self):
        # $100, 5 open: keep 4 x $4 = $84. $20: $4 each. $9 and $5: an even $1.
        # Last slot: everything.
        self.assertEqual(self.data["caps"], [True, 84, 4, 1, 1, 7])

    def test_fractional_reserve_still_bids_whole_dollars(self):
        """Codex on PR 2740: a $3.75 calibration candidate gave an $88.75 cap,
        so its score came from an auction with cents in it."""
        self.assertEqual(self.data["fractionalCaps"], [88, 5, 1])
        self.assertTrue(self.data["wholeDollars"])

    def test_real_sales_by_band_and_fit_score(self):
        real = self.data["real"]
        self.assertEqual([real[b]["n"] for b in ("unpriced", "$1-5", "$5-15")], [2, 2, 0])
        self.assertEqual((real["unpriced"]["meanPrice"], real["unpriced"]["se"], real["unpriced"]["atMin"]), (2, 1, 0.5))
        self.assertEqual((real["$1-5"]["meanPrice"], real["$1-5"]["meanMarket"]), (5, 4))
        self.assertEqual(self.data["score"], 4)

    def test_varied_rivals_fill_within_budget_in_whole_dollars(self):
        self.assertEqual([name for name, ok in self.data["variedFilled"] if not ok], [])
        self.assertEqual(len(self.data["variedFilled"]), 8)

    def test_varied_rivals_are_broke_by_the_endgame(self):
        """JEG-2111: with one equal reserve the top three max bids after 135
        sales stayed at $13-16; USO 2026's were $4, $4 and $2."""
        late = self.data["late"]
        self.assertLess(late["varied"]["top"], 0.6 * late["even"]["top"])

    def test_varied_rivals_move_both_unpriced_groups_toward_the_real_room(self):
        """Players with an ESPN value sold too high (USO $2.60), those with no
        price anywhere at a flat $1 (USO $1.62)."""
        even, varied = self.data["late"]["even"]["split"], self.data["late"]["varied"]["split"]
        self.assertLess(varied["espnValue"]["meanPrice"], even["espnValue"]["meanPrice"] - 0.5)
        self.assertGreater(varied["noPrice"]["meanPrice"], even["noPrice"]["meanPrice"] + 0.3)

    def test_reserve_varies_by_rival_around_the_same_mean(self):
        flat, lowest, mean = self.data["reserves"]
        self.assertEqual((flat, lowest), (4, 0))
        self.assertAlmostEqual(mean, 4, delta=0.05)

    def test_keepers_start_on_rosters_and_are_not_sold(self):
        # $198 less 12 other open slots is $186; the two keeper teams start
        # with $148 and $193 and 12 open slots.
        self.assertEqual(self.data["kept"]["sold"], [])
        self.assertEqual(self.data["kept"]["start"], [186] * 10 + [182, 137])

    def test_real_max_bids_take_kickers_off_up_front(self):
        # X: $100, 3 slots, pays $60 then $2. Y: $97, 2 slots, pays $10.
        self.assertEqual(self.data["realMax"], {"1": [96, 39], "2": [87, 39], "3": [87, 38]})


if __name__ == "__main__":
    unittest.main()
