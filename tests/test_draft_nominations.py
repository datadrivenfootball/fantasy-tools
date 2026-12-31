"""Draft tool nomination suggestions (JEG-1676): app/draft/draft-nominations.js under Node.

Decisions (Jeremy, 2026-12-14, on JEG-1668):
- N1 automatic mix: Drain and Price discovery early, Uncontested buy whenever it fires, Tier cliff mid-draft,
  Endgame late; each suggestion labeled with its play.
- N2 buy as soon as a target shows Uncontested; once a third of the room's money is spent, drain only when it does
  not delay a target.
- N3 drain: at least two rivals with a starting need look willing to pay over our walk-away, the board's Drain flag
  (Jeremy, 2026-12-26, option C on JEG-1676).
- N4 top three suggestions, one per play where possible.
- O1/O2 (the opponent model, JEG-1957): willingness = min(max bid, inflated market x need); clearing = second-highest
  willingness + $1, never past the top rival's own limit.

Hand-built rooms: every room sets ourFactor "room" and gives ours and market the same sum over the open valued slots,
so both inflation factors are exactly 1 and every price below is the pre-draft price. Team D is ballast: no open
slot, so it is never a rival, but its money keeps the room's total (and so the factors) fixed while the tests move
money between rivals. league.budget only sets the share of the room's money spent (N2's third).

The mock auction runs the USO XVIII room (12 teams, $200, its nomination order and the order its players came up;
tests/fixtures/draft_auction_paste/uso_xviii_2026_raw.txt) on the synthetic board (tests/draft_app_fixture.py).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.draft_app_fixture import bundle

ROOT = Path(__file__).resolve().parents[1]
USO_RAW = (ROOT / "tests" / "fixtures" / "draft_auction_paste" / "uso_xviii_2026_raw.txt").read_text()

PRELUDE = """
const E = require('./app/draft/draft-engine.js');
const N = require('./app/draft/draft-nominations.js');
// room({budget, slots, teams: [[id, budgetLeft, open]], players: {key: [pos, ours, market]}, me})
function room(r) {
  const pos = {}, ours = {}, market = {}, source = {};
  for (const [k, [p, o, m]] of Object.entries(r.players)) { pos[k] = p; ours[k] = o; market[k] = m; source[k] = 'proj'; }
  return { league: { teams: r.teams.length, budget: r.budget, minBid: 1, slots: r.slots || { RB: 1, WR: 1, BN: 1 } },
    me: r.me || 'A', ourFactor: 'room', teams: r.teams.map(([id, budgetLeft, open]) => ({ id, budgetLeft, open })),
    available: Object.keys(r.players), pos, prices: { ours, market, source } };
}
const plays = (r) => r.suggestions.map(s => [s.play, s.key]);
"""


def run(body: str, data: dict | None = None):
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node is not installed")
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(data or {}, f)
    js = (PRELUDE + "const input = JSON.parse(require('fs').readFileSync(process.argv[1], 'utf8'));"
          "process.stdout.write(JSON.stringify((() => {" + body + "})()));")
    proc = subprocess.run([node, "-e", js, f.name], capture_output=True, text=True, cwd=ROOT, timeout=180)
    Path(f.name).unlink()
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


# Room U (uncontested buy). Open valued slots 5 (A 2, B 2, C 1); ours over them 20+10+9+5+4 and market 20+10+9+5+4,
# each $43 above the $1 minimum; money 20+12+16 = $48 = 43 + 5 x $1, so both factors are 1.
#   r1 RB: only B can roster an RB. B's willingness = min(max bid 11, market 10) = 10: cost to win $11, clearing
#   min(10, $1 opener + 1) = 2. Our walk-away = min(our max 19, ours 20, B's max 11 + 1) = 12 = buy limit.
#   Worth 20 >= 11 + 2: a target, and at most one rival with a starting need has the money: Uncontested buy,
#   score 20 - 11 = 9, stop at $12.
ROOM_U = {"budget": 20, "teams": [["A", 20, {"RB": 1, "WR": 1}], ["B", 12, {"RB": 1, "WR": 1}], ["C", 16, {"WR": 1}]],
          "players": {"r1": ["RB", 20, 10], "w1": ["WR", 10, 20], "w2": ["WR", 9, 9], "w3": ["WR", 5, 5], "r2": ["RB", 4, 4]}}

# Room R (drain). Open valued slots 4 (A 2, B 1, C 1). Ours 30+10+9+6 and market 30+10+9+6 over them, $51 above $1;
# money 20+13+13+9 = 55 = 51 + 4: both factors 1.
#   w1 WR, ours 10, market 30: B and C each will pay min(max bid 13, 30) = 13; clearing min(13, 13 + 1) = 13.
#   Our walk-away 10. B and C (open WR) will each pay 13, over 10: Drain, score 13 - 10 = 3. Push floor
#   = min(buy limit 10, best rival max 13 - 1) = 10.
ROOM_R = {"budget": 20, "teams": [["A", 20, {"RB": 1, "WR": 1}], ["B", 13, {"WR": 1}], ["C", 13, {"WR": 1}], ["D", 9, {}]],
          "players": {"r9": ["RB", 30, 10], "w1": ["WR", 10, 30], "w2": ["WR", 9, 9], "r1": ["RB", 6, 6], "w3": ["WR", 5, 5]}}


def with_teams(base: dict, teams: list, **extra) -> dict:
    out = dict(base, teams=teams)
    out.update(extra)
    return out


class UncontestedBuy(unittest.TestCase):
    def test_target_with_one_chaser_is_a_buy(self):
        r = run("const st = room(input.r); const c = E.boardCache(st);"
                "return {f: [c.ours.factor, c.market.factor], s: N.suggest(st)};", {"r": ROOM_U})
        self.assertEqual(r["f"], [1, 1])
        top = r["s"]["suggestions"][0]
        self.assertEqual((top["play"], top["key"], top["label"]), ("uncontested", "r1", "Uncontested buy"))
        self.assertEqual(top["facts"]["costToWin"], 11)
        self.assertEqual((top["open"], top["stopAt"], top["score"]), (1, 12, 9))
        self.assertIn("Only 1 rival", top["reason"])

    def test_two_chasers_with_money_is_not_a_buy(self):
        # C gets an open RB slot and $16 (max bid 15 >= market 10): two rivals with a starting need and the money.
        r = run("return plays(N.suggest(room(input.r)));",
                {"r": with_teams(ROOM_U, [["A", 20, {"RB": 1, "WR": 1}], ["B", 12, {"RB": 1, "WR": 1}], ["C", 16, {"RB": 1, "WR": 1}]])})
        self.assertNotIn(["uncontested", "r1"], r)

    def test_not_a_target_is_not_a_buy(self):
        # r1 worth only 12 to us (ours 12): 12 < cost to win 11 + 2. Ours stays at $43 over the slots (w2 ours 17).
        rr = json.loads(json.dumps(ROOM_U))
        rr["players"]["r1"] = ["RB", 12, 10]
        rr["players"]["w2"] = ["WR", 17, 9]
        r = run("const st = room(input.r); return [E.boardCache(st).ours.factor, plays(N.suggest(st))];", {"r": rr})
        self.assertEqual(r[0], 1)
        self.assertNotIn("uncontested", [p for p, _ in r[1]])

    def test_buy_leads_even_early(self):
        # N2: buy as soon as a target shows Uncontested, before a third is spent too (spent 0.2 here).
        r = run("return N.suggest(room(input.r));", {"r": ROOM_U})
        self.assertTrue(r["early"])
        self.assertAlmostEqual(r["spentShare"], 1 - 48 / 60)
        self.assertEqual(r["suggestions"][0]["play"], "uncontested")


class DrainN3(unittest.TestCase):
    def test_two_rivals_willing_over_walk_away_drains(self):
        r = run("return N.suggest(room(input.r));", {"r": ROOM_R})
        d = [s for s in r["suggestions"] if s["play"] == "drain"]
        self.assertEqual([s["key"] for s in d], ["w1"])
        self.assertEqual((d[0]["facts"]["clearing"], d[0]["facts"]["walkAway"], d[0]["score"], d[0]["stopAt"]), (13, 10, 3, 10))
        self.assertTrue(d[0]["reason"].startswith(
            "2 rivals with an open starter look willing to outbid us; he should sell for about $13."))

    def at_willingness(self, dollars):
        # B and C each at a max bid of `dollars`, the rest of the $26 on the ballast. -> [walk-away, clearing, plays]
        rr = with_teams(ROOM_R, [["A", 20, {"RB": 1, "WR": 1}], ["B", dollars, {"WR": 1}], ["C", dollars, {"WR": 1}],
                                 ["D", 35 - 2 * dollars, {}]])
        return run("const st = room(input.r); const f = E.opponentFlags(st, 'w1');"
                   "return [f.walkAway, f.clearing, plays(N.suggest(st))];", {"r": rr})

    def test_one_dollar_over_walk_away_drains(self):
        # No $3 margin any more: both will pay 11, over our walk-away of 10.
        r = self.at_willingness(11)
        self.assertEqual(r[:2], [10, 11])
        self.assertIn(["drain", "w1"], r[2])

    def test_willing_to_pay_exactly_our_walk_away_does_not_drain(self):
        r = self.at_willingness(10)
        self.assertEqual(r[0], 10)
        self.assertNotIn("drain", [p for p, _ in r[2]])

    def test_one_willing_starter_does_not_drain(self):
        # A $12 (max bid 11, walk-away still 10), B $24 (open WR, willingness 24), C $19 with only a bench slot
        # (willingness min(19, 0.6 x 30) = 18): both would pay over our walk-away of 10, but only B has a starting
        # need, so no drain. Money is still $55.
        rr = with_teams(ROOM_R, [["A", 12, {"RB": 1, "WR": 1}], ["B", 24, {"WR": 1}], ["C", 19, {"BN": 1}], ["D", 0, {}]])
        r = run("const st = room(input.r); return [E.boardCache(st).market.factor, E.opponentFlags(st, 'w1').clearing, plays(N.suggest(st))];", {"r": rr})
        self.assertEqual(r[0], 1)
        self.assertEqual(r[1], 19)
        self.assertNotIn("drain", [p for p, _ in r[2]])

    def test_runner_up_going_all_in_counts(self):
        # B $24 and C $19, both open at WR: willingness 24 and 19 (C at his max bid). Clearing 20 is past C's max
        # bid, but both will pay over our walk-away of 10: a drain.
        rr = with_teams(ROOM_R, [["A", 12, {"RB": 1, "WR": 1}], ["B", 24, {"WR": 1}], ["C", 19, {"WR": 1}], ["D", 0, {}]])
        r = run("const st = room(input.r); return [E.boardCache(st).market.factor, E.opponentFlags(st, 'w1').clearing, plays(N.suggest(st))];", {"r": rr})
        self.assertEqual(r[0], 1)
        self.assertEqual(r[1], 20)
        self.assertIn(["drain", "w1"], r[2])

    def test_a_target_is_never_drained(self):
        r = run("return N.suggest(room(input.r)).suggestions.filter(s => s.play === 'drain').map(s => s.key);", {"r": ROOM_U})
        self.assertNotIn("r1", r)


# Room N (N2): two Uncontested targets (r1, r8: only B can roster an RB) and a drain candidate (w9: B and C, both
# open at WR with max bid 29, will pay 29 each; we price him near 10). The factors are not 1 here; the tests check
# the play order only, and league.budget alone moves the spent share ($90 left of 4 teams x budget).
N2_ROOM = {"budget": 25, "teams": [["A", 30, {"RB": 1, "WR": 1}], ["B", 30, {"RB": 1, "WR": 1}], ["C", 30, {"WR": 1}], ["D", 0, {}]],
           "players": {"r1": ["RB", 20, 10], "r8": ["RB", 18, 10], "w9": ["WR", 10, 30], "w1": ["WR", 10, 20], "w2": ["WR", 9, 9]}}


class N2Switch(unittest.TestCase):
    def suggest(self, budget, teams=None):
        rr = dict(N2_ROOM, budget=budget)
        if teams:
            rr["teams"] = teams
        return run("return N.suggest(room(input.r));", {"r": rr})

    def test_early_buy_then_drain(self):
        # $90 left of 4 x $25: 10% spent. Buy first, drain next (drain early, N1).
        r = self.suggest(25)
        self.assertTrue(r["early"])
        got = [s["play"] for s in r["suggestions"]]
        self.assertEqual(got[0], "uncontested")
        self.assertIn("drain", got)

    def test_after_a_third_no_drain_while_a_buy_waits(self):
        # $90 left of 4 x $33.75 = $135: exactly a third spent. No drain while a target is Uncontested.
        r = self.suggest(33.75)
        self.assertFalse(r["early"])
        self.assertAlmostEqual(r["spentShare"], 1 / 3)
        got = [s["play"] for s in r["suggestions"]]
        self.assertEqual(got[0], "uncontested")
        self.assertNotIn("drain", got)
        self.assertNotIn("discovery", got)

    def test_after_a_third_drain_returns_when_no_buy_waits(self):
        # Same spend, but C has an RB slot and the money: r1 and r8 are no longer Uncontested.
        teams = [["A", 30, {"RB": 1, "WR": 1}], ["B", 30, {"RB": 1, "WR": 1}], ["C", 30, {"RB": 1, "WR": 1}], ["D", 0, {}]]
        r = self.suggest(33.75, teams)
        self.assertFalse(r["early"])
        got = [s["play"] for s in r["suggestions"]]
        self.assertNotIn("uncontested", got)
        self.assertEqual(got[0], "drain")


class PriceDiscovery(unittest.TestCase):
    # Room P: 4 rivals and us, each open at RB, WR and FLEX (15 open starting slots: the mid band is room-price
    # ranks 3 to 11, middle 7). Ours = market for everyone, so nobody is a target (worth = cost to win - $1).
    # Money = the surplus over the 15 slots + $1 a slot, split evenly ($78 each): both factors 1. league.budget
    # $93.60 puts the room at a sixth spent.
    ROOM = None

    @classmethod
    def setUpClass(cls):
        players = {}
        for i in range(16):
            pos = "RB" if i % 2 == 0 else "WR"
            price = 40 - 2 * i
            players[f"p{i:02d}"] = [pos, price, price]
        open_ = {"RB": 1, "WR": 1, "FLEX": 1}
        # Ours = market: surplus over the 15 open slots = sum of the top 15 (price - 1).
        surplus = sum(40 - 2 * i - 1 for i in range(15))
        per_team = (surplus + 15) / 5
        cls.ROOM = {"budget": per_team * 1.2, "slots": {"RB": 1, "WR": 1, "FLEX": 1},
                    "teams": [[t, per_team, dict(open_)] for t in "ABCEF"], "players": players}

    def test_early_mid_priced_player_many_rivals_need(self):
        r = run("const st = room(input.r); const c = E.boardCache(st);"
                "return {f: [c.ours.factor, c.market.factor], s: N.suggest(st)};", {"r": self.ROOM})
        self.assertEqual(r["f"], [1, 1])
        self.assertTrue(r["s"]["early"])
        disc = [s for s in r["s"]["suggestions"] if s["play"] == "discovery"]
        # Ranks 3..11 by room price are in the band; all need 4 rivals; the middle rank (7) wins: p07 ($26).
        self.assertEqual(disc[0]["key"], "p07")
        self.assertEqual(disc[0]["facts"]["startingNeed"], 4)
        self.assertEqual(disc[0]["label"], "Price discovery")

    def test_no_discovery_after_a_third(self):
        rr = dict(self.ROOM, budget=self.ROOM["teams"][0][1] * 1.6)  # 37.5% spent
        r = run("return N.suggest(room(input.r));", {"r": rr})
        self.assertFalse(r["early"])
        self.assertNotIn("discovery", [s["play"] for s in r["suggestions"]])


class TierCliff(unittest.TestCase):
    # Room T: our TE slot is filled (we keep a bench slot); B, C and E each need a TE and have $32 (max bid 31).
    # Open valued slots 8; ours and market are each $118 over them, money 30 + 3 x 32 = 126 = 118 + 8: factors 1.
    # Tier 1 at TE: t1, t2 left (2 players, 3 needy rivals: scarcity 1.5). The pick is the second-to-last of the
    # tier by our price: t1 (ours 12 > t2 11). Each rival will pay min(31, 20) = 20: clearing min(20, 21) = 20.
    # Our buy limit is half ours on the bench, floor(6) = 6, so the room outbids us; push floor 6.
    # 126 left of 5 x $40: 37% spent (mid-draft).
    ROOM = {"budget": 40, "slots": {"TE": 1, "WR": 1, "BN": 1},
            "teams": [["A", 30, {"WR": 1, "BN": 1}], ["B", 32, {"TE": 1, "WR": 1}], ["C", 32, {"TE": 1, "WR": 1}],
                      ["E", 32, {"TE": 1, "WR": 1}], ["D", 0, {}]],
            "players": {"t1": ["TE", 12, 20], "t2": ["TE", 11, 20], "t3": ["TE", 3, 3], "w1": ["WR", 30, 38],
                        "w2": ["WR", 25, 13], "w3": ["WR", 20, 12], "w4": ["WR", 15, 11], "w5": ["WR", 10, 9]}}
    TIERS = {"t1": 1, "t2": 1, "t3": 2, "w1": 1, "w2": 2, "w3": 3, "w4": 4, "w5": 5}

    def suggest(self, room, tiers=None):
        return run("return N.suggest(room(input.r), input.t ? {tiers: input.t} : {});", {"r": room, "t": tiers})

    def test_mid_draft_scarcity_at_a_filled_position(self):
        f = run("const c = E.boardCache(room(input.r)); return [c.ours.factor, c.market.factor];", {"r": self.ROOM})
        self.assertEqual(f, [1, 1])
        r = self.suggest(self.ROOM, self.TIERS)
        self.assertFalse(r["early"])
        tc = [s for s in r["suggestions"] if s["play"] == "tierCliff"]
        self.assertEqual(len(tc), 1)
        self.assertEqual(tc[0]["key"], "t1")
        self.assertEqual(tc[0]["facts"]["scarcity"]["ratio"], 1.5)
        self.assertEqual((tc[0]["facts"]["clearing"], tc[0]["facts"]["buyLimit"], tc[0]["stopAt"]), (20, 6, 6))

    def test_last_one_left_is_the_pick(self):
        rr = json.loads(json.dumps(self.ROOM))
        del rr["players"]["t2"]
        r = self.suggest(rr, self.TIERS)
        self.assertEqual([s["key"] for s in r["suggestions"] if s["play"] == "tierCliff"], ["t1"])

    def test_not_early(self):
        r = self.suggest(dict(self.ROOM, budget=30), self.TIERS)  # 16% spent
        self.assertTrue(r["early"])
        self.assertNotIn("tierCliff", [s["play"] for s in r["suggestions"]])

    def test_not_at_a_position_we_still_start(self):
        rr = json.loads(json.dumps(self.ROOM))
        rr["teams"][0][2] = {"TE": 1, "WR": 1, "BN": 1}
        r = self.suggest(rr, self.TIERS)
        self.assertNotIn("tierCliff", [s["play"] for s in r["suggestions"]])

    def test_not_when_we_would_buy_him(self):
        # B, C and E keep $6 each (max bid 5; the ballast holds the rest, so the factors stay 1): the room pays
        # min(5, 5 + 1) = 5 for t1, under our buy limit 6 + $1. He is a cheap buy for us, not a player rivals
        # overpay for (guard added here; question in the PR).
        rr = json.loads(json.dumps(self.ROOM))
        rr["teams"] = [["A", 30, {"WR": 1, "BN": 1}], ["B", 6, {"TE": 1, "WR": 1}], ["C", 6, {"TE": 1, "WR": 1}],
                       ["E", 6, {"TE": 1, "WR": 1}], ["D", 78, {}]]
        r = run("const st = room(input.r), f = E.opponentFlags(st, 't1', {tiers: input.t}), b = E.boardRow(st, 't1');"
                "return [f.clearing, b.buyLimit, f.flags.scarcity, N.suggest(st, {tiers: input.t}).suggestions.map(s => s.play)];",
                {"r": rr, "t": self.TIERS})
        self.assertEqual(r[:3], [5, 6, True])
        self.assertNotIn("tierCliff", r[3])

    def test_needs_tiers(self):
        r = self.suggest(self.ROOM)
        self.assertNotIn("tierCliff", [s["play"] for s in r["suggestions"]])


class Endgame(unittest.TestCase):
    # Room G: late. B and C have $2 and $3 for 2 open slots each (max bids $1 and $2); we have $20 for 2.
    ROOM = {"budget": 40, "slots": {"RB": 1, "BN": 1},
            "teams": [["A", 20, {"RB": 1, "BN": 1}], ["B", 2, {"RB": 1, "BN": 1}], ["C", 3, {"RB": 1, "BN": 1}], ["D", 0, {}]],
            "players": {"r1": ["RB", 6, 4], "r2": ["RB", 5, 3], "r3": ["RB", 4, 2], "r4": ["RB", 3, 2], "r5": ["RB", 2, 2],
                        "r6": ["RB", 2, 2], "r7": ["RB", 1, 1]}}

    def test_every_rival_at_two_dollars_wins_at_three(self):
        r = run("return N.suggest(room(input.r));", {"r": self.ROOM})
        top = r["suggestions"][0]
        self.assertEqual((top["play"], top["label"], top["open"], top["stopAt"]), ("endgame", "Endgame", 3, 3))
        self.assertEqual(top["facts"]["rivalCeiling"], 2)
        self.assertTrue(all(s["play"] == "endgame" for s in r["suggestions"]))
        self.assertEqual(top["key"], "r1")  # most value over the $3 that wins him

    def test_one_rival_with_three_dollars_stops_endgame(self):
        rr = json.loads(json.dumps(self.ROOM))
        rr["teams"][2][1] = 4  # C: max bid $3
        rr["teams"][3][1] = -1
        r = run("return N.suggest(room(input.r));", {"r": rr})
        self.assertNotIn("endgame", [s["play"] for s in r["suggestions"]])


class TopThree(unittest.TestCase):
    def test_at_most_three_one_per_play_first_then_fill(self):
        r = run("""
const st = room(input.r);
const all = N.suggest(st, {limit: 9}).suggestions, three = N.suggest(st).suggestions;
return {three: three.map(s => [s.play, s.key]), all: all.map(s => [s.play, s.key])};
""", {"r": N2_ROOM})
        self.assertLessEqual(len(r["three"]), 3)
        self.assertEqual(r["three"], r["all"][:3])
        plays_in_three = [p for p, _ in r["three"]]
        distinct = []
        for p, _ in r["all"]:
            if p not in distinct:
                distinct.append(p)
        # every play that has a candidate shows once before any play shows twice
        self.assertEqual(plays_in_three[:len(distinct)], distinct[:3])
        keys = [k for _, k in r["all"]]
        self.assertEqual(len(keys), len(set(keys)))  # a player appears once

    def test_every_suggestion_has_a_label_and_a_one_line_reason(self):
        r = run("return [input.a, input.b, input.c].flatMap(x => N.suggest(room(x)).suggestions);",
                {"a": ROOM_U, "b": ROOM_R, "c": Endgame.ROOM})
        self.assertTrue(r)
        labels = {"uncontested": "Uncontested buy", "drain": "Drain", "tierCliff": "Tier cliff", "discovery": "Price discovery", "endgame": "Endgame"}
        for s in r:
            self.assertEqual(s["label"], labels[s["play"]])
            self.assertTrue(s["reason"] and "\n" not in s["reason"], s)

    def test_no_money_no_suggestions(self):
        rr = with_teams(ROOM_U, [["A", 1, {"RB": 1, "WR": 1}], ["B", 12, {"RB": 1, "WR": 1}], ["C", 16, {"WR": 1}], ["D", 19, {}]])
        r = run("return N.suggest(room(input.r)).suggestions;", {"r": rr})
        self.assertEqual(r, [])



# ------------------------------------------------------------------ mock auction on the USO XVIII room
MOCK = """
const C = require('./app/draft/draft-core.js');
const LINEUP = require('./config/lineup_parameters.json');
const sales = [], order = [];
input.raw.split('\\n').forEach(l => {
  let m = /^\\d+\\.\\t.+\\((\\w+) - (QB|RB|WR|TE|K|DEF)\\)\\t\\$(\\d+)\\t(.+)$/.exec(l);
  if (m) sales.push({ pos: m[2] === 'DEF' ? 'DST' : m[2], price: +m[3], team: m[4].trim() });
  m = /^(\\d+)\\t(.+)\\t\\$(\\d+)$/.exec(l);
  if (m) order.push(m[2].trim());
});
const league = C.defaultLeague(); league.teams = order.map(n => ({ name: n, budget: 200 }));
const model = C.buildModel(input.bundle, league, {}, LINEUP);
// The k-th priciest USO sale at a position comes up as the k-th player at that position by market price.
const byPos = {}; sales.forEach((s, i) => { (byPos[s.pos] = byPos[s.pos] || []).push(i); });
const seq = [];
Object.keys(byPos).forEach(pos => {
  const idx = byPos[pos].slice().sort((a, b) => sales[b].price - sales[a].price || a - b);
  const keys = model.order.filter(k => model.pos[k] === pos)
    .sort((a, b) => (model.prices.market[b] || 0) - (model.prices.market[a] || 0) || (a < b ? -1 : 1));
  idx.forEach((si, r) => { seq[si] = keys[r]; });
});
const st = C.newState(league); st.me = order.indexOf('Tiny Hands');
const openN = t => Object.values(t.open).reduce((a, b) => a + b, 0);
const turns = []; let nom = 0, guard = 0, maxMs = 0;
while (guard++ < 400) {
  const d = C.derive(st, model), es = C.engineState(st, model, d);
  if (!es.teams.some(t => openN(t) > 0 && d.available.some(k => E.canRoster(t, model.pos[k])))) break;
  while (!(openN(es.teams[nom]) > 0)) nom = (nom + 1) % 12;
  let key = null, stop = null;
  if (nom === st.me) {
    const t0 = performance.now();
    const r = N.suggest(es, { tiers: model.tiers });
    maxMs = Math.max(maxMs, performance.now() - t0);
    turns.push({ sale: st.picks.length, share: r.spentShare, plays: r.suggestions.map(s => s.play) });
    if (r.suggestions.length) { key = r.suggestions[0].key; stop = r.suggestions[0].stopAt; }
  }
  if (!key) key = seq.find(k => k && !d.sold[k] && E.canRoster(es.teams[nom], model.pos[k]))
    || d.available.find(k => E.canRoster(es.teams[nom], model.pos[k]));
  // English auction on the opponent model: each rival bids to its willingness; we bid to the suggestion's stop on
  // our own nominations, else our buy limit on targets for an open starting slot (we keep the bench for the end).
  // Rivals bid with the money left (live inflation), as real rooms do (JEG-2311); only our board holds its prices.
  const cache = E.boardCache(es), om = E.opponentModel(Object.assign({}, es, { heldFactors: null }), key);
  const bids = om.rivals.map(r => ({ id: r.id, limit: Math.floor(r.estimate + 1e-9) }));
  const me = es.teams[st.me];
  if (E.canRoster(me, model.pos[key]) && E.maxBid(me, es.league) >= 1) {
    const row = E.boardRow(es, key, cache), ctw = om.rivals.length ? om.w1 + 1 : 1;
    const want = row.rosterValue >= ctw + 2 && E.needFactor(me, model.pos[key]) >= 1;
    bids.push({ id: st.me, limit: stop != null ? stop : (want ? row.buyLimit : 0) });
  }
  let live = bids.filter(b => b.limit >= 1);
  if (!live.length) live = [{ id: nom, limit: 1 }];
  live.sort((a, b) => b.limit - a.limit || (a.id === st.me) - (b.id === st.me) || ((a.id - nom + 12) % 12) - ((b.id - nom + 12) % 12));
  st.picks.push([key, live[0].id, Math.max(1, Math.min(live[0].limit, (live[1] ? live[1].limit : 0) + 1))]);
  nom = (nom + 1) % 12;
}
const d = C.derive(st, model);
return { turns, maxMs, sales: st.picks.length, me: st.me, overflow: d.teams.reduce((t, x) => t + x.overflow, 0) };
"""


class MockAuctionUso(unittest.TestCase):
    """Our nominations follow the top suggestion through a whole USO XVIII-shaped auction."""

    @classmethod
    def setUpClass(cls):
        cls.r = run(MOCK, {"bundle": bundle(), "raw": USO_RAW})

    def test_whole_auction_runs(self):
        self.assertEqual(self.r["sales"], 180)  # 12 teams x 15 slots, as USO XVIII
        self.assertEqual(self.r["overflow"], 0)
        self.assertEqual(self.r["me"], 6)  # Tiny Hands, seventh to nominate
        self.assertGreaterEqual(len(self.r["turns"]), 12)

    def test_mix_shifts_from_drain_to_buys_to_endgame(self):
        turns = [t for t in self.r["turns"] if t["plays"]]
        first = lambda t: t["plays"][0]
        early = [first(t) for t in turns if t["share"] < 1 / 3]
        later = [first(t) for t in turns if t["share"] >= 1 / 3]
        self.assertTrue(early)
        self.assertTrue(set(early) <= {"drain", "discovery", "uncontested"}, early)
        self.assertIn("discovery", [p for t in turns if t["share"] < 1 / 3 for p in t["plays"]])
        self.assertNotIn("discovery", [p for t in turns if t["share"] >= 1 / 3 for p in t["plays"]])
        # In order: the first uncontested buy comes after the first drain, and the first endgame after the
        # first buy; endgame is the last play we lead with.
        idx = lambda p: next(i for i, x in enumerate(later) if x == p)
        tops = [first(t) for t in turns]
        self.assertLess(tops.index("drain"), tops.index("uncontested"))
        self.assertLess(tops.index("uncontested"), tops.index("endgame"))
        self.assertEqual(tops[-1], "endgame")
        self.assertIn("tierCliff", later)
        self.assertGreaterEqual(idx("uncontested"), 0)

    def test_each_suggestion_under_200_ms(self):
        self.assertLess(self.r["maxMs"], 200, "slowest suggest %.1f ms" % self.r["maxMs"])


class RecomputeSpeed(unittest.TestCase):
    def test_board_flags_and_suggestions_per_sale_under_200_ms(self):
        # As tests/test_draft_opponent_model.py RecomputeSpeed, with suggestions (and room heat) added.
        r = run("""
const C = require('./app/draft/draft-core.js');
const T = require('./app/draft/draft-tendencies.js');
const LINEUP = require('./config/lineup_parameters.json');
const model = C.buildModel(input.bundle, C.defaultLeague(), {}, LINEUP);
const players = JSON.parse(require('fs').readFileSync('tests/fixtures/draft_auction_paste/uso_players.json', 'utf8'));
const uso = T.readPast(input.raw, players, { budget: 200, label: 'USO XVIII 2026' });
const st = C.newState(C.defaultLeague()); st.tend = [uso.draft];
const times = [];
for (let i = 0; i < 150; i += 1) {
  const k = C.derive(st, model).available[0];
  st.picks.push([k, i % 12, Math.max(1, Math.round(model.prices.market[k] || 1))]);
  const t = performance.now();
  const b = C.board(st, model);
  const h = T.heat(st, model, C);
  const es = C.engineState(st, model, b.derived);
  N.suggest(es, { tiers: model.tiers, tendencyFor: k => T.hookFor(h, k) });
  times.push(performance.now() - t);
}
times.sort((a, b) => a - b);
return { max: times[times.length - 1], median: times[75] };
""", {"bundle": bundle(), "raw": USO_RAW})
        self.assertLess(r["max"], 200, "slowest %.1f ms (median %.1f)" % (r["max"], r["median"]))


if __name__ == "__main__":
    unittest.main()
