"""Unit tests for DraftCard.boardVerdict (JEG-2291).

Runs in Node.js via node --input-type=module so there is no headless browser
dependency. Tests the pure function only; rendering is in test_draft_app_render.
"""
import subprocess
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


HARNESS = textwrap.dedent(r"""
import { readFileSync } from 'fs';

// Execute draft-card.js as plain script (IIFE with globalThis as root).
const src = readFileSync(process.argv[2], 'utf8');
const fn = new Function('globalThis', 'this', src);
fn(globalThis, globalThis);

const { boardVerdict, TEXTS } = globalThis.DraftCard;

function assert(cond, msg) {
  if (!cond) throw new Error('FAIL: ' + msg);
}

// --- boardVerdict unit tests ---

// 1. No bid yet, have buy limit => Buy
{
  const row = { buyLimit: 30, walkAway: 35, pushFloor: 20, myMaxBid: 40 };
  assert(boardVerdict(row, 0, false) === 'buy', 'no bid, have buy limit => buy');
}

// 2. Bid at buy limit => still Buy (we can still win at our limit)
{
  const row = { buyLimit: 30, walkAway: 35, pushFloor: 20, myMaxBid: 40 };
  assert(boardVerdict(row, 30, false) === 'buy', 'bid === buyLimit => buy');
}

// 3. Bid exceeds buy limit => not Buy; no drain => Pass
{
  const row = { buyLimit: 30, walkAway: 35, pushFloor: 20, myMaxBid: 40 };
  assert(boardVerdict(row, 31, false) === 'pass', 'bid > buyLimit, no drain => pass');
}

// 4. Bid exceeds buy limit, drain flag => Push
{
  const row = { buyLimit: 30, walkAway: 35, pushFloor: 20, myMaxBid: 40 };
  assert(boardVerdict(row, 31, true) === 'push', 'bid > buyLimit, drain => push');
}

// 5. Buy limit 0 (no roster room / no money) => not Buy
{
  const row = { buyLimit: 0, walkAway: 0, pushFloor: null, myMaxBid: 0 };
  assert(boardVerdict(row, 0, false) === 'pass', 'buyLimit 0, no drain => pass');
}

// 6. Buy limit 0, drain flag => Push
{
  const row = { buyLimit: 0, walkAway: 0, pushFloor: null, myMaxBid: 0 };
  assert(boardVerdict(row, 0, true) === 'push', 'buyLimit 0, drain => push');
}

// 7. Missing bid arg defaults to 0 (no bid yet) => Buy if buyLimit >= 1
{
  const row = { buyLimit: 15, walkAway: 20, pushFloor: 10, myMaxBid: 25 };
  assert(boardVerdict(row, undefined, false) === 'buy', 'undefined bid defaults to 0 => buy');
}

// 8. TEXTS keys exist and each has [title, description]
for (const key of ['max','buy','push','ours','market','platform','infl','mb']) {
  assert(Array.isArray(TEXTS[key]) && TEXTS[key].length === 2, 'TEXTS.' + key + ' missing');
  assert(typeof TEXTS[key][0] === 'string' && TEXTS[key][0].length > 0, 'TEXTS.' + key + '[0] empty');
  assert(typeof TEXTS[key][1] === 'string' && TEXTS[key][1].length > 0, 'TEXTS.' + key + '[1] empty');
}

console.log('OK: 8 assertions passed');
""")


class TestDraftCard(unittest.TestCase):

    def test_board_verdict_cases(self):
        # Rewrite harness to use stdin for node --input-type=module
        import tempfile, os
        card_path = str(ROOT / "app" / "draft" / "draft-card.js")
        # Build the harness as a module-compatible script.
        script = (
            "const { readFileSync } = require('fs');\n"
            "const src = readFileSync(" + repr(card_path) + ", 'utf8');\n"
            "eval(src);\n"
            "const { boardVerdict, TEXTS } = global.DraftCard;\n"
            "function assert(cond, msg) { if (!cond) throw new Error('FAIL: ' + msg); }\n"
        )
        script += (
            "assert(boardVerdict({buyLimit:30,walkAway:35,pushFloor:20,myMaxBid:40},0,false)==='buy','no bid=>buy');\n"
            "assert(boardVerdict({buyLimit:30,walkAway:35,pushFloor:20,myMaxBid:40},30,false)==='buy','bid===limit=>buy');\n"
            "assert(boardVerdict({buyLimit:30,walkAway:35,pushFloor:20,myMaxBid:40},31,false)==='pass','bid>limit,no drain=>pass');\n"
            "assert(boardVerdict({buyLimit:30,walkAway:35,pushFloor:20,myMaxBid:40},31,true)==='push','bid>limit,drain=>push');\n"
            "assert(boardVerdict({buyLimit:0,walkAway:0,pushFloor:null,myMaxBid:0},0,false)==='pass','limit0,no drain=>pass');\n"
            "assert(boardVerdict({buyLimit:0,walkAway:0,pushFloor:null,myMaxBid:0},0,true)==='push','limit0,drain=>push');\n"
            "assert(boardVerdict({buyLimit:15,walkAway:20,pushFloor:10,myMaxBid:25},undefined,false)==='buy','undef bid=>buy');\n"
            "for (const k of ['max','buy','push','ours','market','platform','infl','mb']) {\n"
            "  assert(Array.isArray(TEXTS[k])&&TEXTS[k].length===2,'TEXTS.'+k);\n"
            "}\n"
            # Drain (i) explainer must be accurate for both cases:
            # with a push price and without one (JEG-2290).
            "const drain = TEXTS['nom-drain'][1];\n"
            "assert(typeof drain === 'string', 'nom-drain text missing');\n"
            # Must mention stopping at Push to (the case where pushFloor is set)
            "assert(drain.includes('Push to'), 'nom-drain: no Push to mention');\n"
            # Must mention what to do when there is no push price
            "assert(drain.includes('opening'), 'nom-drain: no fallback for missing push price');\n"
            # Must NOT say 'stop at Push to' unconditionally (the old wrong text)
            "assert(!drain.includes('and stop at Push to'), 'nom-drain: still says unconditional stop at Push to');\n"
            "console.log('OK');\n"
        )
        result = subprocess.run(
            ["node", "-e", script],
            capture_output=True, text=True,
            timeout=15
        )
        if result.returncode != 0:
            self.fail("node exited %d:\nstdout: %s\nstderr: %s" % (
                result.returncode, result.stdout, result.stderr))
        self.assertIn("OK", result.stdout)


if __name__ == "__main__":
    unittest.main()
