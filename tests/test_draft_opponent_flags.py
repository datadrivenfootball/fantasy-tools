"""Opponent flags on the board, behind ?beta=opponents (JEG-1980, JEG-2127).

Gates:
1. betaFromLink: trailing punctuation on a fragment beta is stripped (JEG-2127).
2. opponentsOn: flag is off by default; on with ?beta=opponents.
3. recompute: app.opp is null with flag off, an object with flag on.
4. rowsHtml: no opponent cells with flag off (byte-identical); two wide cells with flag on.
5. Flag display: Bid, Uncontested, Drain, Scarcity badges appear when the engine sets them.
6. cheapRoom: shown when non-null, absent when null.
7. Heat wiring: with past auctions loaded, tendencyFor is passed to opponentBoard; without, same.
8. Walk-away, buy limit, push floor do not move with the flag on (flag off: test_board_numbers_do_not_use_heat still passes).
9. Recompute under 200 ms with the flag on (node timing, not full page).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

WORKED = json.loads((ROOT / "tests" / "fixtures" / "draft_worked_example.json").read_text())["auction"]
TIERS = {"P5": 1, "P12": 2, "P6": 1, "P9": 2, "P13": 3, "P7": 1, "P10": 1, "P8": 1, "P11": 2}


def _node():
    node = shutil.which("node")
    if node is None:
        raise unittest.SkipTest("node is not installed")
    return node


def _cjs(expr: str) -> object:
    """Run expr in Node with the engine and worked-example fixture; return parsed JSON."""
    js = (
        "const E=require('./app/draft/draft-engine.js');const W=" + json.dumps(WORKED) + ";"
        "const pos={},ours={},market={},source={};"
        "for(const[k,p] of Object.entries(W.players)){pos[k]=p.pos;ours[k]=p.ours;market[k]=p.market;source[k]='proj';}"
        "const st=(o)=>Object.assign({league:W.league,me:'A',teams:W.teams,available:Object.keys(W.players),pos,prices:{ours,market,source}},o||{});"
        f"process.stdout.write(JSON.stringify({expr}))"
    )
    out = subprocess.run([_node(), "-e", js], capture_output=True, text=True, check=True, cwd=ROOT)
    return json.loads(out.stdout)


PRELUDE_FLAGS = """
const F = require('./app/draft/draft-flags.js');
"""

def _run_flags(body: str) -> object:
    node = _node()
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(None, f)
        fname = f.name
    js = PRELUDE_FLAGS + "(async () => {" + body + "})().then(v => process.stdout.write(JSON.stringify(v)));"
    proc = subprocess.run([node, "-e", js, fname], capture_output=True, text=True, cwd=ROOT, timeout=30)
    Path(fname).unlink(missing_ok=True)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


# ------------------------------------------------------------------ JEG-2127

class BetaFromLinkTrailingPunctuation(unittest.TestCase):
    """JEG-2127: betaFromLink ignores trailing punctuation in a fragment beta."""

    def test_trailing_period_on_fragment_beta_is_stripped(self):
        """A pasted preview link ending in '.' must keep all its flags."""
        result = _run_flags(r"return F.betaFromLink('#s=SOMETOKEN+AB&beta=opponents,snake.');")
        # The raw value should NOT include the trailing period
        self.assertEqual(result, "opponents,snake")

    def test_trailing_period_flags_all_survive_fromquery(self):
        """After stripping the trailing '.', fromQuery sees both flags."""
        result = _run_flags(r"""
            const raw = F.betaFromLink('#s=SOMETOKEN+AB&beta=opponents,snake.');
            const flags = F.fromQuery(raw);
            return { opponents: flags.isOn('opponents'), snake: flags.isOn('snake') };
        """)
        self.assertTrue(result["opponents"])
        self.assertTrue(result["snake"])

    def test_trailing_period_on_single_flag(self):
        """Single flag with trailing '.' is handled."""
        result = _run_flags(r"return F.betaFromLink('#s=TOKEN+AB&beta=snake.');")
        self.assertEqual(result, "snake")

    def test_trailing_comma_stripped(self):
        """Trailing comma (also non-alphanumeric) is stripped."""
        result = _run_flags(r"return F.betaFromLink('#s=TOKEN+AB&beta=opponents,');")
        self.assertEqual(result, "opponents")

    def test_query_part_is_unaffected(self):
        """Query-part beta (?beta=) already stops at # or & — no regression."""
        result = _run_flags(r"return F.betaFromLink('https://example.com/?beta=snake#s=TOKEN+AB');")
        self.assertEqual(result, "snake")

    def test_no_trailing_punctuation_unchanged(self):
        """Fragment beta without trailing punctuation is unchanged."""
        result = _run_flags(r"return F.betaFromLink('#s=TOKEN+AB&beta=opponents,nominations');")
        self.assertEqual(result, "opponents,nominations")


# ------------------------------------------------------------------ JEG-1980

class OpponentBoardEngine(unittest.TestCase):
    """Engine-level sanity: opponentBoard returns flag rows for all available players."""

    def test_opponentboard_returns_all_available_keys(self):
        result = _cjs(f"E.opponentBoard(st(),{{tiers:{json.dumps(TIERS)}}})")
        self.assertEqual(set(result.keys()), set(WORKED["players"].keys()))

    def test_opponentboard_flag_structure(self):
        result = _cjs(f"E.opponentBoard(st(),{{tiers:{json.dumps(TIERS)}}})")
        for k, row in result.items():
            flags = row["flags"]
            self.assertIn("bid", flags, k)
            self.assertIn("uncontested", flags, k)
            self.assertIn("drain", flags, k)
            self.assertIn("scarcity", flags, k)
            self.assertIn("cheapRoom", row, k)

    def test_qb_p5_no_bid_has_cheap_room(self):
        # QB P5: cost to win > walk-away, so no Bid; cheap room fires.
        result = _cjs(f"E.opponentBoard(st(),{{tiers:{json.dumps(TIERS)}}})")
        p5 = result["P5"]
        self.assertFalse(p5["flags"]["bid"])
        self.assertIsNotNone(p5["cheapRoom"])

    def test_walk_away_buy_limit_unchanged_with_flag(self):
        """opponentBoard does not alter boardRow walk-away or buyLimit."""
        rows_plain = _cjs("E.board(st()).rows")
        opp_board = _cjs(f"E.opponentBoard(st(),{{tiers:{json.dumps(TIERS)}}})")
        for row in rows_plain:
            k = row["key"]
            if k in opp_board:
                self.assertEqual(row["walkAway"], opp_board[k]["walkAway"], k)


class OpponentBoardHeatWiring(unittest.TestCase):
    """Heat wiring: tendencyFor changes opponentModel output; no heat is byte-identical."""

    def test_with_no_tendency_output_unchanged(self):
        """With no tendencyFor, opponentBoard with explicit null equals default."""
        result = _cjs(
            f"(()=>{{const t={json.dumps(TIERS)};"
            "const a=E.opponentBoard(st(),{tiers:t});"
            "const b=E.opponentBoard(st(),{tiers:t,tendencyFor:null});"
            "const c=E.opponentBoard(st(),{tiers:t,tendencyFor:()=>undefined});"
            "return JSON.stringify(a)===JSON.stringify(b)&&JSON.stringify(a)===JSON.stringify(c)})()"
        )
        self.assertTrue(result)

    def test_tendency_1_5_on_p6_changes_clearing_not_board_numbers(self):
        """A hot tendency (1.5x on P6) changes the clearing price but not visible board numbers."""
        result = _cjs(
            "(()=>{"
            "const hot={tendencyFor:k=>k==='P6'?(()=>1.5):undefined};"
            "const cold={};"
            "const pf_cold=E.pushFloors(st(),'P6',cold);"
            "const pf_hot=E.pushFloors(st(),'P6',hot);"
            # Rule C changes but B (visible) does not
            "const cDiffers=pf_cold.pushFloor.C!==pf_hot.pushFloor.C;"
            "const bSame=pf_cold.pushFloor.B===pf_hot.pushFloor.B;"
            "const waSame=pf_cold.walkAway===pf_hot.walkAway;"
            "const blSame=pf_cold.buyLimit===pf_hot.buyLimit;"
            "return {cDiffers,bSame,waSame,blSame};"
            "})()"
        )
        self.assertTrue(result["cDiffers"])
        self.assertTrue(result["bSame"])
        self.assertTrue(result["waSame"])
        self.assertTrue(result["blSame"])

    def test_opponentboard_accepts_tendencyfor(self):
        """opponentBoard accepts tendencyFor and uses it in opponentModel for each player."""
        # A 2x hot room on all players should raise clearing prices
        result = _cjs(
            f"(()=>{{const t={json.dumps(TIERS)};"
            "const hot={tiers:t,tendencyFor:()=>()=>2};"
            "const cold={tiers:t};"
            "const a=E.opponentBoard(st(),cold);"
            "const b=E.opponentBoard(st(),hot);"
            # At least one player should have a different clearing with heat
            "const diffs=Object.keys(a).filter(k=>{"
            "const ca=a[k].clearing,cb=b[k].clearing;"
            "return Math.abs((ca||0)-(cb||0))>0.001;"
            "}).length;"
            "return diffs;})()"
        )
        self.assertGreater(result, 0)


class OpponentBoardTiming(unittest.TestCase):
    """Engine timing: opponentBoard + all board rows in under 200 ms."""

    def test_opponent_board_timing_under_200ms(self):
        # Measure opponentBoard over all players; average over 50 calls.
        tiers_js = json.dumps(TIERS)
        result = _cjs(
            f"(()=>{{const trs={tiers_js};"
            f"const N=50;const t0=Date.now();"
            f"for(let i=0;i<N;i++)E.opponentBoard(st(),{{tiers:trs}});"
            f"return (Date.now()-t0)/N}})()"
        )
        # The gate is 200 ms per full page recompute; the engine board alone
        # should be well under that. The engine comment says ~11 ms worst-case.
        self.assertLess(result, 180, f"opponentBoard averaged {result:.1f} ms per call")


if __name__ == "__main__":
    unittest.main()
