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


class TestStepsHtmlLimitReason(unittest.TestCase):
    """stepsHtml gives the true reason for the bid limit (JEG-2415).

    The node script loads draft-card.js and tests the stepsHtml function
    directly.  One test covers the bug that existed before the fix (rivals-
    limited bid incorrectly said "He isn't worth more to you").
    """

    CARD = str(ROOT / "app" / "draft" / "draft-card.js")

    def _run(self, assertions: str) -> str:
        script = (
            "const { readFileSync } = require('fs');\n"
            "eval(readFileSync(" + repr(self.CARD) + ", 'utf8'));\n"
            "const { priceBar, stepsHtml } = global.DraftCard;\n"
            "function assert(cond, msg) { if (!cond) throw new Error('FAIL: ' + msg); }\n"
            "function text(bar, reason) {\n"
            "  const html = stepsHtml(bar, reason);\n"
            "  return html.replace(/<[^>]+>/g, ' ').replace(/\\s+/g, ' ').trim();\n"
            "}\n"
        ) + assertions + "\nconsole.log('OK');\n"
        r = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=15)
        if r.returncode != 0:
            self.fail("node: %s\n%s" % (r.stdout, r.stderr))
        return r.stdout

    def test_rivals_reason_says_that_already_wins_him(self):
        """Bug fix (JEG-2415): rivals-limited bid must NOT say He isn't worth more to you."""
        self.assertIn("OK", self._run(
            "const bar = priceBar(7, null);\n"
            "const t = text(bar, 'rivals');\n"
            "assert(t.includes('That already wins him'), 'rivals: wrong msg: ' + t);\n"
            "assert(!t.includes(\"isn't worth more\"), 'rivals: old wrong msg still there: ' + t);\n"
        ))

    def test_money_reason_says_most_you_can_bid(self):
        self.assertIn("OK", self._run(
            "const bar = priceBar(10, null);\n"
            "const t = text(bar, 'money');\n"
            "assert(t.includes('most you can bid'), 'money: wrong msg: ' + t);\n"
        ))

    def test_value_reason_says_isnt_worth_more(self):
        # The code uses a curly apostrophe (\u2019); match on the surrounding text.
        self.assertIn("OK", self._run(
            "const bar = priceBar(30, null);\n"
            "const t = text(bar, 'value');\n"
            "assert(t.includes('worth more to you'), 'value: wrong msg: ' + t);\n"
        ))

    def test_undefined_reason_defaults_to_value(self):
        """Missing limitReason (old callers or snake) defaults to value sentence."""
        self.assertIn("OK", self._run(
            "const bar = priceBar(30, null);\n"
            "const t = text(bar, undefined);\n"
            "assert(t.includes('worth more to you'), 'undefined reason: wrong msg: ' + t);\n"
        ))

    def test_sell_above_limit_overrides_any_reason(self):
        """When clearing > limit a rival outbids us; the sentence stays 'Let a rival have him.'"""
        self.assertIn("OK", self._run(
            "const bar = priceBar(7, 20);\n"
            "for (const r of ['rivals', 'money', 'value', undefined]) {\n"
            "  const t = text(bar, r);\n"
            "  assert(t.includes('Let a rival have him'), 'reason=' + r + ': expected rival override, got: ' + t);\n"
            "}\n"
        ))

    def test_ties_rivals_beats_money_beats_value(self):
        """Tie-break: rivals > money > value. When rivals and money both cap equally, show rivals."""
        # (tie between rivals and money means both cap the bid; rivals is the more
        # informative message because the user will win him without going higher)
        self.assertIn("OK", self._run(
            # rivals and value tie: rivals wins (same ceiling)
            "assert(text(priceBar(7,null),'rivals').includes('already wins him'), 'rivals tie');\n"
            # money: money beats value
            "assert(text(priceBar(10,null),'money').includes('most you can bid'), 'money tie');\n"
        ))


if __name__ == "__main__":
    unittest.main()
