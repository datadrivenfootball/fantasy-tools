"""Snake mode core (JEG-1959): app/draft/draft-snake.js under Node.

Spec and worked example: docs/draft-tool/snake.md.

Gates covered here:
- pick order: plain snake and third-round reversal, a custom round-1 order, an explicit order (traded picks), and
  the window of rival picks before our next pick (on the clock, off the clock, at the turn, after our last pick);
- P(gone): the chances add up to the picks in the window, stay in 0-1, fall with available rank when needs are
  equal, are 0 with no window or no slot, and drop for a bench-only need (0.6) against a starting need (1);
- the spread widens with market rank; the "ecr" option reads the pull's ECR sd;
- the worked example in snake.md: every number recomputed here in Python (math.erf and its own bisection, not the
  module) and matched to the table in the doc;
- recommendations: our value minus the expected best at his position at our next pick, one per position, no
  player we have no slot for, a last pick by value, and the one-line reasons;
- off the clock (JEG-2170): each score weighted by the chance the player reaches our pick, against what is left after
  the picks on both sides of ours; the second worked example, recomputed here in Python; on the clock nothing changes;
- speed: a full 12-team, 16-round mock draft on the synthetic bundle, one recompute per pick (open slots derived as
  the board does), every recompute under 200 ms of CPU time and the wall-clock median under 50 ms (wall-clock
  spikes on a loaded gate machine come from other processes); also with third-round reversal;
- isolation: no DOM or network in the module, and no page loads it yet.
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.draft_app_fixture import bundle

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "tests" / "draft_snake_driver.js"
MODULE = ROOT / "app" / "draft" / "draft-snake.js"
BUDGET_MS = 200


def node(mode: str, payload: dict):
    exe = shutil.which("node")
    if not exe:
        raise unittest.SkipTest("node is not installed")
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(payload, f)
    try:
        proc = subprocess.run([exe, "--expose-gc", str(DRIVER), mode, f.name], capture_output=True, text=True, cwd=ROOT, timeout=300)
    finally:
        Path(f.name).unlink()
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


def call(fn: str, *args):
    return node("call", {"fn": fn, "args": list(args)})


def players(rows):
    return [{"key": k, "pos": pos, "rank": rank, "value": v} for k, pos, rank, v in rows]


# ---------------------------------------------------------------- worked example (snake.md)
# 4 teams, 4 rounds, slots QB 1, RB 1, WR 1, BN 1, plain snake, we are team 1 (second pick).
# Picks 1-6 made: 1 t0 RB, 2 t1 (us) WR, 3 t2 RB, 4 t3 RB, 5 t3 WR, 6 t2 QB. We are on the clock at pick 7;
# our next pick is 10, so the window is picks 8 and 9, both team 0 (open QB, WR, BN).
WE_PLAYERS = [("RB-D", "RB", 7, 30), ("WR-C", "WR", 8, 28), ("QB-B", "QB", 9, 25), ("WR-D", "WR", 10, 22),
              ("RB-E", "RB", 11, 20), ("QB-C", "QB", 12, 15), ("WR-E", "WR", 13, 14), ("RB-F", "RB", 14, 12)]
WE_TEAMS = [{"id": 0, "open": {"QB": 1, "RB": 0, "WR": 1, "BN": 1}}, {"id": 1, "open": {"QB": 1, "RB": 1, "WR": 0, "BN": 1}},
            {"id": 2, "open": {"QB": 0, "RB": 0, "WR": 1, "BN": 1}}, {"id": 3, "open": {"QB": 1, "RB": 0, "WR": 0, "BN": 1}}]
# The table in snake.md, to 4 decimals: key -> (sigma, base, need, P(gone)).
WE_TABLE = {"RB-D": (1.7, 0.8112, 0.6, 0.6259), "WR-C": (1.8, 0.6094, 1, 0.6031), "QB-B": (1.9, 0.3962, 1, 0.3910),
            "WR-D": (2.0, 0.2266, 1, 0.2232), "RB-E": (2.1, 0.1169, 0.6, 0.0707), "QB-C": (2.2, 0.0558, 1, 0.0549),
            "WR-E": (2.3, 0.0252, 1, 0.0248), "RB-F": (2.4, 0.0110, 0.6, 0.0065)}
WE_LAMBDA = 0.9829
WE_WAIT = {"RB": 23.3838, "WR": 23.2579, "QB": 20.7683}
WE_RECS = [("RB-D", 6.6162, "RB drops from $30 now to about $23 at pick 10; 63% chance he is gone by then."),
           ("QB-B", 4.2317, "QB drops from $25 now to about $21 at pick 10; 39% chance he is gone by then."),
           ("WR-C", 2.3711, "WR drops from $28 now to about $23 at pick 10; 60% chance he is gone by then. Bench only for us.")]


def reference(rows, m, need, slope=0.1, base0=1.0):
    """Independent P(gone): base Phi((m + 0.5 - r) / sigma), hazard x need, lambda so the sum is m."""
    out = []
    for i, (key, pos, rank, value) in enumerate(rows, start=1):
        sigma = base0 + slope * rank
        b = 0.5 * (1 + math.erf((m + 0.5 - i) / sigma / math.sqrt(2)))
        out.append({"key": key, "pos": pos, "value": value, "sigma": sigma, "base": b, "need": need[pos],
                    "w": need[pos] * -math.log(1 - b)})
    lo, hi = 1e-9, 1e9
    for _ in range(200):
        mid = math.sqrt(lo * hi)
        s = sum(1 - math.exp(-mid * r["w"]) for r in out)
        lo, hi = (mid, hi) if s < m else (lo, mid)
    lam = math.sqrt(lo * hi)
    for r in out:
        r["p"] = 1 - math.exp(-lam * r["w"])
    return out, lam


def expected_best(rows, pos):
    e, gone = 0.0, 1.0
    for r in sorted((r for r in rows if r["pos"] == pos), key=lambda r: -r["value"]):
        e += r["value"] * (1 - r["p"]) * gone
        gone *= r["p"]
    return e


class PickOrderTests(unittest.TestCase):
    def test_plain_snake(self):
        order = call("pickOrder", 12, 4, {})
        self.assertEqual(order[:12], list(range(12)))
        self.assertEqual(order[12:24], list(range(11, -1, -1)))
        self.assertEqual(order[24:36], list(range(12)))
        self.assertEqual(call("ourPicks", order, 0), [1, 24, 25, 48])
        self.assertEqual(call("ourPicks", order, 11), [12, 13, 36, 37])

    def test_third_round_reversal(self):
        order = call("pickOrder", 12, 5, {"thirdRoundReversal": True})
        fwd, rev = list(range(12)), list(range(11, -1, -1))
        self.assertEqual([order[i * 12:(i + 1) * 12] for i in range(5)], [fwd, rev, rev, fwd, rev])
        self.assertEqual(call("ourPicks", order, 0), [1, 24, 36, 37, 60])
        self.assertEqual(call("ourPicks", order, 11), [12, 13, 25, 48, 49])

    def test_custom_round_one_order(self):
        order = call("pickOrder", 3, 2, {"draftOrder": [2, 0, 1]})
        self.assertEqual(order, [2, 0, 1, 1, 0, 2])

    def test_bad_round_one_order(self):
        with self.assertRaises(AssertionError):
            call("pickOrder", 3, 2, {"draftOrder": [0, 1]})

    def test_window_on_and_off_the_clock(self):
        order = call("pickOrder", 12, 16, {})
        on = call("timeline", order, 0, 1)
        self.assertEqual((on["onClock"], on["ourPick"], on["afterPick"], on["nextPick"]), (True, 1, 24, 24))
        self.assertEqual(on["goneWindow"], list(range(1, 12)) + list(range(11, 0, -1)))  # 22 rival picks
        off = call("timeline", order, 4, 3)
        self.assertEqual((off["onClock"], off["ourPick"], off["nextPick"], off["goneWindow"]), (False, 5, 5, [2, 3]))
        self.assertEqual(len(off["waitWindow"]), 14)  # picks 6-19; our next after 5 is 20
        turn = call("timeline", order, 11, 12)
        self.assertEqual((turn["nextPick"], turn["goneWindow"]), (13, []))
        last = call("timeline", order, 1, 192)  # team 1's last pick is 191
        self.assertEqual((last["ourPick"], last["afterPick"], last["nextPick"]), (None, None, None))

    def test_explicit_order_for_traded_picks(self):
        order = [0, 1, 2, 2, 1, 2]  # team 2 owns team 0's round-2 pick
        res = node("call", {"fn": "recompute", "args": [{"order": order, "me": 0, "now": 1,
                                                         "players": players(WE_PLAYERS)}]})
        self.assertEqual((res["ourPick"], res["afterPick"], res["picksBefore"]), (1, None, 5))


class GoneChanceTests(unittest.TestCase):
    def test_sum_range_and_monotone(self):
        rows = players([(f"P{i}", "WR", i, 100 - i) for i in range(1, 41)])
        res = call("recompute", {"order": {"teams": 10, "rounds": 4}, "me": 0, "now": 1, "players": rows})
        p = [r["pGone"] for r in res["rows"]]
        self.assertEqual(res["picksBefore"], 18)
        self.assertAlmostEqual(sum(p), 18, places=6)
        self.assertTrue(all(0 <= x <= 1 for x in p))
        self.assertTrue(all(a >= b for a, b in zip(p, p[1:])), p)
        self.assertGreater(p[0], 0.999)
        self.assertLess(p[-1], 0.001)

    def test_no_window_means_nothing_gone(self):
        res = call("recompute", {"order": {"teams": 12, "rounds": 2}, "me": 11, "now": 12, "players": players(WE_PLAYERS)})
        self.assertEqual(res["picksBefore"], 0)
        self.assertTrue(all(r["pGone"] == 0 and r["stillThere"] for r in res["rows"]))

    def test_need_zero_bench_and_starter(self):
        # Two rivals pick between our picks. Neither can roster a QB; both have only a bench spot for a RB.
        teams = [{"id": 0, "open": {"QB": 1, "RB": 1, "WR": 1, "BN": 1}},
                 {"id": 1, "open": {"QB": 0, "RB": 0, "WR": 1, "BN": 1, "K": 0}},
                 {"id": 2, "open": {"QB": 0, "RB": 0, "WR": 1, "BN": 1}}]
        rows = players([("QB1", "QB", 1, 30), ("RB1", "RB", 2, 30), ("WR1", "WR", 3, 30), ("WR2", "WR", 4, 25),
                        ("WR3", "WR", 5, 20), ("RB2", "RB", 6, 20)])
        # No QB slot and no bench for team 1 or 2 in this variant:
        no_bench = [dict(t, open=dict(t["open"], BN=0)) if t["id"] else t for t in teams]
        res = call("recompute", {"order": [0, 1, 2, 0], "me": 0, "now": 1, "teams": no_bench, "players": rows})
        by = {r["key"]: r for r in res["rows"]}
        self.assertEqual(by["QB1"]["pGone"], 0)
        self.assertEqual(by["RB1"]["pGone"], 0)
        self.assertAlmostEqual(sum(r["pGone"] for r in res["rows"]), 2, places=6)
        # With a bench spot the RB counts at 0.6 against a WR's 1.
        res = call("recompute", {"order": [0, 1, 2, 0], "me": 0, "now": 1, "teams": teams, "players": rows})
        by = {r["key"]: r for r in res["rows"]}
        self.assertEqual((by["RB1"]["need"], by["WR1"]["need"]), (0.6, 1))
        same = call("recompute", {"order": [0, 1, 2, 0], "me": 0, "now": 1, "players": rows})
        plain = {r["key"]: r for r in same["rows"]}
        self.assertLess(by["RB1"]["pGone"], plain["RB1"]["pGone"])
        self.assertGreater(by["WR1"]["pGone"], plain["WR1"]["pGone"])

    def test_fewer_wanted_players_than_picks(self):
        teams = [{"id": 0, "open": {"QB": 1}}, {"id": 1, "open": {"WR": 1}}, {"id": 2, "open": {"WR": 1}}]
        rows = players([("QB1", "QB", 1, 30), ("WR1", "WR", 2, 30)])
        res = call("recompute", {"order": [0, 1, 2, 0], "me": 0, "now": 1, "teams": teams, "players": rows})
        self.assertEqual([r["pGone"] for r in res["rows"]], [0, 1])

    def test_spread(self):
        self.assertAlmostEqual(call("spread", 1, None, {}), 1.1)
        self.assertAlmostEqual(call("spread", 100, None, {}), 11.0)
        self.assertAlmostEqual(call("spread", 100, 4.5, {}), 11.0)  # default ignores the ECR sd
        self.assertAlmostEqual(call("spread", 100, 4.5, {"spread": "ecr"}), 4.5)
        self.assertAlmostEqual(call("spread", 3, 0.4, {"spread": "ecr"}), 1.0)
        self.assertAlmostEqual(call("spread", 100, None, {"spread": "ecr"}), 11.0)

    def test_unranked_after_ranked(self):
        rows = [{"key": "A", "pos": "WR", "rank": None, "value": 9}, {"key": "B", "pos": "WR", "rank": 5, "value": 1},
                {"key": "C", "pos": "WR", "rank": None, "value": 20}]
        out = call("marketOrder", rows)
        self.assertEqual([(r["key"], r["rank"], r["availRank"]) for r in out], [("B", 5, 1), ("C", 6, 2), ("A", 7, 3)])


def reference_logs(rows, m, need, sds=None):
    """Independent P(gone) in logs (Codex P2s on 13c1e945f): base from math.erfc, which keeps the far tail; lambda
    bisected on ln lambda over a bracket wide enough for any hazard. sds: per-row spread ("ecr"), else 1 + 0.1 rank."""
    logw = []
    for i, (key, pos, rank, value) in enumerate(rows, start=1):
        sigma = max(1.0, sds[i - 1]) if sds else 1 + 0.1 * rank
        b = min(1 - 1e-9, 0.5 * math.erfc(-(m + 0.5 - i) / sigma / math.sqrt(2)))
        logw.append(math.log(need[pos]) + math.log(-math.log1p(-b)) if need[pos] > 0 else None)

    def p_of(loglam, lw):
        return 0.0 if lw is None else -math.expm1(-math.exp(min(700.0, loglam + lw)))

    lo, hi = -800.0, 800.0
    for _ in range(300):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if sum(p_of(mid, lw) for lw in logw) < m else (lo, mid)
    return [p_of((lo + hi) / 2, lw) for lw in logw]


class TailAndBracketTests(unittest.TestCase):
    """Codex P2 findings on 13c1e945f: rosterable players far down the list."""
    QB_ONLY = [{"id": 0, "open": {"QB": 1, "WR": 1}}, {"id": 1, "open": {"QB": 1, "WR": 0}},
               {"id": 2, "open": {"QB": 1, "WR": 0}}]

    def check(self, res, rows, ref):
        by = {r["key"]: r for r in res["rows"]}
        self.assertEqual(res["picksBefore"], 2)
        self.assertAlmostEqual(sum(r["pGone"] for r in res["rows"]), 2, places=9)
        for (key, pos, _, _), want in zip(rows, ref):
            if pos == "WR":
                self.assertEqual(by[key]["pGone"], 0, key)  # no rival can roster a WR: unchanged
            else:
                self.assertGreater(by[key]["pGone"], 0, key)
                self.assertAlmostEqual(by[key]["pGone"], want, places=9, msg=key)
        qbs = [by[k]["pGone"] for k, pos, _, _ in rows if pos == "QB"]
        self.assertTrue(all(a >= b for a, b in zip(qbs, qbs[1:])), qbs)
        self.assertFalse(by["QB1"]["stillThere"])
        self.assertFalse(by["QB2"]["stillThere"])
        return by

    def test_lambda_bracket_reaches_the_window(self):
        # 20 WRs at ranks 1-20, then QBs at 21-23; both rivals have only a QB slot. 13c1e945f capped lambda at
        # 1e9 and the chances summed to about 1.354, not 2.
        rows = [(f"WR{i}", "WR", i, 50 - i) for i in range(1, 21)] + [(f"QB{i}", "QB", 20 + i, 20 - i) for i in range(1, 4)]
        res = call("recompute", {"order": [0, 1, 2, 0], "me": 0, "now": 1, "teams": self.QB_ONLY,
                                 "players": players(rows)})
        self.assertGreater(res["lambda"], 1e9)
        self.check(res, rows, reference_logs(rows, 2, {"QB": 1, "WR": 0}))

    def test_far_tail_keeps_a_positive_hazard(self):
        # 12 WRs then 3 QBs, spread "ecr" with sd 1, a two-pick window, both rivals QB-only. In 13c1e945f the normal
        # CDF rounded to 0, so every QB had pGone 0 and stillThere true although the rivals must take two of them.
        rows = players([(f"WR{i}", "WR", i, 50 - i) for i in range(1, 13)] +
                       [(f"QB{i}", "QB", 12 + i, 20 - i) for i in range(1, 4)])
        for r in rows:
            r["sd"] = 1
        res = call("recompute", {"order": [0, 1, 2, 0], "me": 0, "now": 1, "teams": self.QB_ONLY, "players": rows,
                                 "options": {"spread": "ecr"}})
        ref = reference_logs([(r["key"], r["pos"], r["rank"], r["value"]) for r in rows], 2, {"QB": 1, "WR": 0},
                             sds=[1] * len(rows))
        by = self.check(res, [(r["key"], r["pos"], r["rank"], r["value"]) for r in rows], ref)
        self.assertLess(by["QB3"]["pGone"], 0.2)

    def test_hazard_below_the_smallest_double(self):
        # z near -45: Phi itself underflows to 0, the chance of going must still be positive and ordered.
        rows = players([(f"WR{i}", "WR", i, 50 - i) for i in range(1, 48)] +
                       [(f"QB{i}", "QB", 47 + i, 20 - i) for i in range(1, 4)])
        for r in rows:
            r["sd"] = 1
        res = call("recompute", {"order": [0, 1, 2, 0], "me": 0, "now": 1, "teams": self.QB_ONLY, "players": rows,
                                 "options": {"spread": "ecr"}})
        by = {r["key"]: r for r in res["rows"]}
        self.assertEqual(by["QB1"]["base"], 0)
        self.assertAlmostEqual(sum(r["pGone"] for r in res["rows"]), 2, places=9)
        self.assertTrue(by["QB1"]["pGone"] >= by["QB2"]["pGone"] >= by["QB3"]["pGone"] > 0)
        self.assertTrue(all(by[f"WR{i}"]["pGone"] == 0 for i in range(1, 48)))


class WorkedExampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = call("recompute", {"order": {"teams": 4, "rounds": 4}, "me": 1, "now": 7, "teams": WE_TEAMS,
                                     "players": players(WE_PLAYERS)})
        cls.ref, cls.lam = reference(WE_PLAYERS, 2, {"QB": 1, "WR": 1, "RB": 0.6})

    def test_window(self):
        r = self.res
        self.assertEqual((r["onClock"], r["ourPick"], r["afterPick"], r["nextPick"], r["picksBefore"], r["window"]),
                         (True, 7, 10, 10, 2, [0, 0]))

    def test_python_reference_matches_module(self):
        self.assertAlmostEqual(self.res["lambda"], self.lam, places=6)
        for got, want in zip(self.res["rows"], self.ref):
            self.assertEqual(got["key"], want["key"])
            for f, g in (("sigma", "sigma"), ("base", "base"), ("need", "need"), ("pGone", "p")):
                self.assertAlmostEqual(got[f], want[g], places=6, msg=f"{got['key']} {f}")

    def test_doc_table(self):
        self.assertAlmostEqual(self.lam, WE_LAMBDA, places=4)
        for r in self.ref:
            sigma, base, need, p = WE_TABLE[r["key"]]
            self.assertEqual((round(r["sigma"], 4), round(r["base"], 4), r["need"], round(r["p"], 4)), (sigma, base, need, p))
        for pos, e in WE_WAIT.items():
            self.assertAlmostEqual(expected_best(self.ref, pos), e, places=4)
        flags = {r["key"]: r["stillThere"] for r in self.res["rows"]}
        self.assertEqual([k for k, v in flags.items() if v], ["RB-E", "QB-C", "WR-E", "RB-F"])

    def test_equal_needs_line_in_doc(self):
        res = call("recompute", {"order": {"teams": 4, "rounds": 4}, "me": 1, "now": 7, "players": players(WE_PLAYERS)})
        ref, lam = reference(WE_PLAYERS, 2, {"QB": 1, "WR": 1, "RB": 1})
        self.assertAlmostEqual(res["lambda"], lam, places=6)
        self.assertAlmostEqual(lam, 0.8300, places=4)
        got = {r["key"]: round(r["pGone"], 4) for r in res["rows"]}
        self.assertEqual((got["RB-D"], got["WR-C"], got["QB-B"]), (0.7494, 0.5417, 0.3421))

    def test_recommendations(self):
        recs = self.res["recs"]
        self.assertEqual([(c["key"], round(c["score"], 4), c["reason"]) for c in recs], WE_RECS)
        # Python: score = our need x (value - expected best at the position at pick 10).
        my = {"RB": 1, "QB": 1, "WR": 0.5}
        for key, score, _ in WE_RECS:
            r = next(x for x in self.ref if x["key"] == key)
            self.assertAlmostEqual(my[r["pos"]] * (r["value"] - expected_best(self.ref, r["pos"])), score, places=4)


class RecommendTests(unittest.TestCase):
    def test_one_per_position_and_no_slot_excluded(self):
        teams = [dict(t) for t in WE_TEAMS]
        teams[1] = {"id": 1, "open": {"QB": 0, "RB": 1, "WR": 0, "BN": 0, "K": 1}}
        rows = players(WE_PLAYERS) + [{"key": "K-A", "pos": "K", "rank": 150, "value": 1}]
        res = call("recompute", {"order": {"teams": 4, "rounds": 4}, "me": 1, "now": 7, "teams": teams, "players": rows})
        self.assertEqual([c["key"] for c in res["recs"]], ["RB-D", "K-A", "RB-E"])  # two positions only, then a filler

    def test_last_pick_by_value(self):
        res = call("recompute", {"order": {"teams": 4, "rounds": 4}, "me": 1, "now": 15, "teams": WE_TEAMS,
                                 "players": players(WE_PLAYERS)})
        self.assertIsNone(res["afterPick"])
        self.assertEqual([c["key"] for c in res["recs"]], ["RB-D", "QB-B", "WR-C"])
        self.assertEqual(res["recs"][0]["reason"], "Our last pick: $30, the most value left.")

    def test_can_wait_reason_and_threshold(self):
        res = call("recompute", {"order": {"teams": 4, "rounds": 4}, "me": 1, "now": 7, "teams": WE_TEAMS,
                                 "players": players(WE_PLAYERS), "options": {"stillThere": 0.65}})
        self.assertTrue(all(r["stillThere"] == (r["pGone"] < 0.65) for r in res["rows"]))
        self.assertEqual(res["recs"][0]["reason"],
                         "RB drops from $30 now to about $23 at pick 10; 63% chance he is gone by then, so he can wait.")
        self.assertTrue(all("\n" not in c["reason"] for c in res["recs"]))


# ---------------------------------------------------------------- off the clock (snake.md, second worked example)
# 4 teams, plain snake, we are team 1 (picks 2, 7, 10, 15). Pick 3 is on the clock: picks 3-6 come before ours at 7,
# picks 8 and 9 between it and our pick 10. No teams are passed, so every need is 1.
OFF_PLAYERS = [("RB-A", "RB", 2, 40), ("WR-A", "WR", 3, 38), ("RB-B", "RB", 4, 34), ("QB-A", "QB", 5, 22), ("WR-B", "WR", 6, 33),
               ("RB-C", "RB", 7, 31), ("WR-C", "WR", 8, 24), ("TE-A", "TE", 9, 18), ("RB-D", "RB", 10, 22), ("QB-B", "QB", 11, 20),
               ("WR-D", "WR", 12, 21), ("RB-E", "RB", 13, 16), ("TE-B", "TE", 14, 9), ("WR-E", "WR", 15, 15), ("QB-C", "QB", 16, 17)]
OFF_ORDER = {"teams": 4, "rounds": 4}
# The table in snake.md: (key, chance he reaches us, expected best left at pick 10, score).
OFF_RECS = [("WR-B", 0.6563, 25.0385, 5.2251), ("RB-C", 0.8303, 25.6069, 4.4777), ("TE-A", 0.9708, 16.2525, 1.6966)]


def off_reference(rows, before, both):
    """Independent off-the-clock scores: reach x (value - expected best after every rival pick before our next one)."""
    ones = {"QB": 1, "RB": 1, "WR": 1, "TE": 1}
    first, _ = reference(rows, before, ones)
    second, _ = reference(rows, both, ones)
    out = [{"key": a["key"], "pos": a["pos"], "value": a["value"], "reach": 1 - a["p"], "gone": b["p"], "wait": expected_best(second, a["pos"])}
           for a, b in zip(first, second)]
    for r in out:
        r["score"] = r["reach"] * (r["value"] - r["wait"])
    return out


class OffTheClockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = call("recompute", {"order": OFF_ORDER, "me": 1, "now": 3, "players": players(OFF_PLAYERS)})
        cls.ref = off_reference(OFF_PLAYERS, 4, 6)

    def test_scores_match_the_python_reference(self):
        self.assertEqual((self.res["onClock"], self.res["ourPick"], self.res["afterPick"], self.res["picksBefore"]), (False, 7, 10, 4))
        best = {}
        for r in self.ref:
            if r["pos"] not in best or r["score"] > best[r["pos"]]["score"]:
                best[r["pos"]] = r
        want = sorted(best.values(), key=lambda r: -r["score"])[:3]
        self.assertEqual([c["key"] for c in self.res["recs"]], [r["key"] for r in want])
        for c, r in zip(self.res["recs"], want):
            for f, g in (("score", "score"), ("reach", "reach"), ("waitValue", "wait"), ("pWait", "gone")):
                self.assertAlmostEqual(c[f], r[g], places=6, msg=f"{c['key']} {f}")

    def test_doc_example(self):
        got = [(c["key"], round(c["reach"], 4), round(c["waitValue"], 4), round(c["score"], 4)) for c in self.res["recs"]]
        self.assertEqual(got, OFF_RECS)
        doc = (ROOT / "docs/draft-tool/snake.md").read_text()
        for key, reach, wait, score in OFF_RECS:
            self.assertIn(f"| {reach:.4f} | {wait:.2f} | **{score:.2f}** |", doc, key)

    def test_a_star_who_will_be_gone_is_not_the_suggestion(self):
        gone = {r["key"]: r["pGone"] for r in self.res["rows"]}
        # RB-A and WR-A are the best by value, and were the suggestions before JEG-2170.
        self.assertGreater(min(gone["RB-A"], gone["WR-A"]), 0.95)
        self.assertEqual([c["key"] for c in self.res["recs"][:2]], ["WR-B", "RB-C"])

    def test_chances_gone_do_not_change(self):
        first, _ = reference(OFF_PLAYERS, 4, {"QB": 1, "RB": 1, "WR": 1, "TE": 1})
        for got, want in zip(self.res["rows"], first):
            self.assertAlmostEqual(got["pGone"], want["p"], places=6)

    def test_on_the_clock_every_player_reaches_us(self):
        res = call("recompute", {"order": OFF_ORDER, "me": 1, "now": 7, "players": players(OFF_PLAYERS)})
        gone = {r["key"]: r["pGone"] for r in res["rows"]}
        for c in res["recs"]:
            self.assertEqual((c["reach"], c["pWait"]), (1, gone[c["key"]]))
            self.assertAlmostEqual(c["score"], c["value"] - c["waitValue"], places=9)

    def test_before_our_last_pick(self):
        res = call("recompute", {"order": OFF_ORDER, "me": 1, "now": 13, "players": players(OFF_PLAYERS)})
        gone = {r["key"]: r["pGone"] for r in res["rows"]}
        self.assertEqual((res["onClock"], res["ourPick"], res["afterPick"]), (False, 15, None))
        top = res["recs"][0]
        self.assertAlmostEqual(top["score"], max((1 - gone[k]) * v for k, _, _, v in OFF_PLAYERS), places=9)
        self.assertEqual(top["reason"], f"Our last pick: ${top['value']}, the best bet for it.")


class SpeedTests(unittest.TestCase):
    def run_mock(self, trr: bool):
        return node("mock", {"bundle": bundle(), "teams": 12, "rounds": 16, "me": 4, "bench": 7, "thirdRoundReversal": trr})

    def check(self, out):
        self.assertEqual(out["picks"], 192)
        self.assertEqual(out["violations"], [])
        self.assertEqual(out["overflow"], [0] * 12)
        self.assertEqual(len(out["ours"]), 16)
        # CPU time is the gate: on a loaded gate machine wall-clock spikes come from other processes, not from
        # this code. Wall-clock median is checked too, with room to spare.
        note = (f"recompute CPU max {out['maxCpuMs']:.1f} ms, median {out['medianCpuMs']:.2f} ms; "
                f"wall max {out['maxMs']:.1f} ms, median {out['medianMs']:.2f} ms")
        self.assertLess(out["maxCpuMs"], BUDGET_MS, note)
        self.assertLess(out["medianMs"], BUDGET_MS / 4, note)

    def test_full_draft_under_budget(self):
        self.check(self.run_mock(False))

    def test_full_draft_third_round_reversal(self):
        self.check(self.run_mock(True))


class IsolationTests(unittest.TestCase):
    def test_pure(self):
        src = MODULE.read_text()
        for token in ("document.", "fetch(", "XMLHttpRequest", "localStorage", "Date.now", "Math.random"):
            self.assertFalse(token in src, token)

    def test_loaded_and_published_by_the_draft_page(self):
        # JEG-1959 wired snake into the board: the page loads the file, after the core it reads and before the app,
        # and the build publishes it (test_draft_publish builds the page and checks every script).
        html = (ROOT / "app/draft/index.html").read_text()
        order = [html.index('src="%s"' % name) for name in ("draft-engine.js", "draft-core.js", "draft-snake.js", "draft-app.js")]
        self.assertEqual(order, sorted(order))
        self.assertIn('"draft-snake.js"', (ROOT / "pipelines/build_draft_page.py").read_text())


if __name__ == "__main__":
    unittest.main()
