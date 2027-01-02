"""Unit and integration tests for DraftEngine.noRivalLeft (JEG-2400).

Runs in Node.js; no headless browser dependency. Three test classes:

1. TestNoRivalLeft   — pure-function unit tests (14 cases, node -e).
2. TestNoRivalLeftMock — real board buyLimit, our maxBid, canRoster from our
   seat over 20 seeded drafts (two variants). Must find cases; reports count
   and prices. Fails if no cases found.
3. TestNoRivalLeftTexts — TEXTS['no-rival-left'] key in draft-card.js.
"""
import json
import shutil
import subprocess
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _node():
    n = shutil.which("node")
    if n is None:
        raise unittest.SkipTest("node not installed")
    return n


def run_node(script, timeout=60):
    result = subprocess.run(
        [_node(), "-e", script],
        capture_output=True, text=True, timeout=timeout, cwd=ROOT
    )
    if result.returncode != 0:
        raise AssertionError(
            "node exited %d:\nstdout: %s\nstderr: %s" % (
                result.returncode, result.stdout, result.stderr))
    return result.stdout


def run_node_module(script, timeout=90):
    result = subprocess.run(
        [_node(), "--input-type=module"],
        input=script, capture_output=True, text=True, timeout=timeout, cwd=ROOT
    )
    if result.returncode != 0:
        raise AssertionError(
            "node exited %d:\nstdout: %s\nstderr: %s" % (
                result.returncode, result.stdout, result.stderr))
    return result.stdout


# ---------------------------------------------------------------------------
# Pure-function unit tests for noRivalLeft
# Price formula: winningPrice = richest able rival's maxBid + minBid
#                              = minBid when no able rival exists.
# ---------------------------------------------------------------------------

UNIT_HARNESS = textwrap.dedent(r"""
const E = require('./app/draft/draft-engine.js');

function assert(cond, msg) {
  if (!cond) throw new Error('FAIL: ' + msg);
}

const league = (budget, minBid) => ({ budget: budget || 200, minBid: minBid || 1, slots: { QB:1, RB:2, WR:3, TE:1, FLEX:1, K:1, DST:1, BN:5 } });
const team = (id, budgetLeft, open) => ({ id, budgetLeft, open });
const LG = league(200, 1);
const LG2 = league(200, 2);  // $2 minimum bid league

// ---- 1. No able rivals at all (nobody has any slot or money) ----
{
  const teams = [
    team(0, 50, {}),          // me
    team(1, 0, { QB: 1 }),    // has slot but no money (maxBid = 0 < minBid)
    team(2, 5, {}),           // has money but no slots (openCount = 0)
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r !== null, 'result not null');
  assert(r.ableCount === 0, 'no able rivals, ableCount 0');
  assert(r.winningPrice === 1, 'no able rivals => winningPrice = minBid ($1)');
}

// ---- 2. One able rival: winningPrice = rival maxBid + minBid ----
// rival has $5 (maxBid=5), winningPrice = 5+1 = 6.
{
  const teams = [
    team(0, 30, { QB: 1, BN: 5 }),  // me: 6 open, maxBid=25
    team(1, 5, { QB: 1 }),           // rival: maxBid=5
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 1, 'one able rival');
  assert(r.winningPrice === 6, 'winningPrice = 5+1');
}

// ---- 3. Just-under case: rival maxBid 9, winningPrice = 10 ----
{
  const teams = [
    team(0, 40, { QB: 1, BN: 5 }),
    team(1, 10, { QB: 1 }),   // maxBid = 10
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.winningPrice === 11, 'winningPrice = 10+1');
}

// ---- 4. Just-over: winningPrice above some threshold ----
{
  const teams = [
    team(0, 20, { QB: 1, BN: 2 }),
    team(1, 35, { QB: 1 }),   // maxBid=35
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.winningPrice === 36, 'winningPrice = 35+1');
}

// ---- 5. Rival with only K slot counts; winningPrice = their maxBid + 1 ----
{
  const teams = [
    team(0, 30, { QB: 1, BN: 5 }),
    team(1, 8, { K: 1 }),    // openCount=1, maxBid=8
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 1, 'K-only rival counts as able');
  assert(r.winningPrice === 9, 'K-only: 8+1');
}

// ---- 6. Rival with only DST slot counts ----
{
  const teams = [
    team(0, 30, { QB: 1, BN: 5 }),
    team(1, 12, { DST: 1 }),
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 1, 'DST-only rival counts');
  assert(r.winningPrice === 13, 'DST-only: 12+1');
}

// ---- 7. Full rival (budget 0, no slots) is out ----
{
  const teams = [
    team(0, 30, { QB: 1, BN: 5 }),
    team(1, 0, {}),
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 0, 'full rival excluded');
  assert(r.winningPrice === 1, 'winningPrice = minBid when no able rivals');
}

// ---- 8. Our roster full; pure function ignores our state ----
{
  const teams = [
    team(0, 30, {}),            // me: full
    team(1, 10, { QB: 1 }),
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 1, 'rivals counted regardless of our state');
}

// ---- 9. Keepers: team with keeper has reduced budgetLeft and open ----
{
  const teams = [
    team(0, 180, { QB:1, RB:2, WR:3, TE:1, FLEX:1, K:1, DST:1, BN:5 }),
    team(1, 150, { RB:1, WR:3, TE:1, FLEX:1, K:1, DST:1, BN:4 }),
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  const expectedP = E.maxBid(teams[1], LG) + 1;
  assert(r.ableCount === 1, 'keeper scenario: 1 able rival');
  assert(r.winningPrice === expectedP, 'keepers: winningPrice = rival maxBid + 1');
}

// ---- 10. Undo scenario ----
{
  const teams = [
    team(0, 30, { QB:1, BN:3 }),
    team(1, 25, { WR:1 }),
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 1, 'after undo: rival back in play');
}

// ---- 11. Zero-budget team excluded ----
{
  const teams = [
    team(0, 30, { QB:1, BN:3 }),
    team(1, 0, { WR:2 }),
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 0, 'zero-budget team excluded');
}

// ---- 12. null meId returns null ----
{
  const teams = [team(0, 30, { QB:1 })];
  assert(E.noRivalLeft(teams, null, LG) === null, 'null meId => null');
}

// ---- 13. Multiple rivals: winningPrice = richest maxBid + minBid ----
{
  const teams = [
    team(0, 50, { QB:1, BN:3 }),
    team(1, 10, { WR:1 }),   // maxBid=10
    team(2, 22, { RB:1 }),   // maxBid=22
    team(3, 15, { TE:1 }),   // maxBid=15
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 3, 'three able rivals');
  assert(r.winningPrice === 23, 'winningPrice = 22+1');
}

// ---- 14. $2 minimum bid league: winningPrice = richest + 2 ----
{
  const teams = [
    team(0, 60, { QB:1, BN:3 }),   // me: 4 open, maxBid = 60-6=54
    team(1, 20, { QB:1 }),          // 1 open, maxBid=20
  ];
  const r = E.noRivalLeft(teams, 0, LG2);
  assert(r.winningPrice === 22, '$2 minBid league: 20+2');
}

console.log('OK');
""")


class TestNoRivalLeft(unittest.TestCase):
    """Pure-function unit tests for DraftEngine.noRivalLeft (JEG-2400)."""

    def test_unit_cases(self):
        out = run_node(UNIT_HARNESS)
        self.assertIn("OK", out)


# ---------------------------------------------------------------------------
# Real board check: uses actual buyLimit, our maxBid, canRoster from our seat.
# Runs 20 seeded drafts (two variants). Must find cases; reports count+prices.
# Fails if no cases found in either variant.
# ---------------------------------------------------------------------------

MOCK_HARNESS = textwrap.dedent(r"""
import { createRequire } from 'module';
const require = createRequire(import.meta.url);

const E = require('./app/draft/draft-engine.js');
const M = require('./app/draft/draft-mock.js');

// Use the real pool from draft_mock_sim.mjs via its own require.
// It exports pool() which returns {players, ours, market, platform, source, ecrRank}.
const { pool } = await import('./tests/draft_mock_sim.mjs');
const P = pool();
const pos = Object.fromEntries(Object.entries(P.players).map(([k, p]) => [k, p.pos]));
const prices = { ours: P.ours, market: P.market, platform: P.platform, source: P.source };

const STANDARD = { QB:1, RB:2, WR:3, TE:1, FLEX:1, SUPERFLEX:0, K:1, DST:1, BN:5 };
const league = (teams) => ({ teams, budget:200, minBid:1, slots: STANDARD });

// Our seat: team index 3.
const ME = 3;

// Bid at our buyLimit (real board row value).
function wantsBuyLimit(s, key) {
  if (!M.canBid(s, ME, key)) return null;
  const cache = E.boardCache(s);
  const row = E.boardRow(s, key, cache);
  const myMb = E.maxBid(s.teams[ME], s.league);
  return Math.min(myMb, Math.max(0, row.buyLimit));
}

// Never bid (hold money back so we're rich late).
function wantsNone() { return null; }

function runDrafts(bidFn, seeds) {
  const cases = [];
  let violations = 0;
  for (const seed of seeds) {
    let s = M.start({ league: league(12), prices, pos, me: ME, seed });
    while (s.nominator != null) {
      const key = s.nominator === ME
        ? M.rivalOrder(s.available.filter(k => M.planSlot(s.teams[ME], pos[k])), prices)[0]
        : M.rivalNomination(s);
      if (!key) break;

      // Check noRivalLeft BEFORE the sale is recorded.
      const nrl = E.noRivalLeft(s.teams, ME, s.league);
      if (nrl) {
        const meTeam = s.teams[ME];
        const myMb = E.maxBid(meTeam, s.league);
        // Use the real board row's buyLimit.
        let buyLimit = 0;
        try {
          const cache = E.boardCache(s);
          const row = E.boardRow(s, key, cache);
          buyLimit = row.buyLimit;
        } catch (_) {}
        const p = nrl.winningPrice;
        if (myMb >= p && p <= buyLimit && E.canRoster(meTeam, pos[key])) {
          cases.push({ seed, key, pos: pos[key], price: p });
          // Assert: no other team with any open slot has maxBid >= p.
          s.teams.forEach((t, i) => {
            if (i === ME) return;
            const tMb = E.maxBid(t, s.league);
            const hasSlot = Object.keys(t.open || {}).reduce(
              (n, k) => n + Math.max(0, Math.floor((t.open[k]) || 0)), 0) > 0;
            if (hasSlot && tMb >= p) {
              violations++;
              process.stderr.write('VIOLATION seed=' + seed + ' key=' + key +
                ' rival=' + i + ' tMb=' + tMb + ' price=' + p + '\n');
            }
          });
        }
      }

      const myBid = bidFn(s, key); // on every player, whoever nominated him
      s = M.record(s, M.auction(s, key, myBid));
    }
  }
  return { cases, violations };
}

const seeds10 = Array.from({length:10}, (_, i) => i + 7);
const seeds20 = Array.from({length:10}, (_, i) => i + 20);

const r1 = runDrafts(wantsBuyLimit, seeds10);
const r2 = runDrafts(wantsNone, seeds20);  // rich-late: we accumulate money

if (r1.violations + r2.violations > 0) {
  process.exitCode = 1;
  console.error('violations: ' + (r1.violations + r2.violations));
  process.exit(1);
}

const prices1 = r1.cases.map(c => c.price).join(',');
const prices2 = r2.cases.map(c => c.price).join(',');
console.log(JSON.stringify({
  variant1_cases: r1.cases.length,
  variant1_prices: prices1,
  variant2_cases: r2.cases.length,
  variant2_prices: prices2,
  violations: 0
}));
""")


class TestNoRivalLeftMock(unittest.TestCase):
    """Real board buyLimit check over 20 seeded mock drafts (JEG-2400)."""

    def test_mock_real_board(self):
        out = run_node_module(MOCK_HARNESS, timeout=90)
        try:
            result = json.loads(out.strip().split('\n')[-1])
        except (json.JSONDecodeError, IndexError) as exc:
            self.fail("Could not parse output: %s\nraw: %s" % (exc, out))

        self.assertEqual(result["violations"], 0, "No-rival-left violated: a rival had the money")

        total = result["variant1_cases"] + result["variant2_cases"]
        self.assertGreater(result["variant1_cases"], 0, "no cases while buying at Bid to, so the check proved nothing")
        self.assertGreater(total, 0,
            "No cases found in 20 seeded drafts. The condition may never show. "
            "Check noRivalLeft logic or the bid strategy. "
            "variant1=%d variant2=%d" % (result["variant1_cases"], result["variant2_cases"]))

        # Report (visible when -v).
        print("\nno-rival-left mock results:")
        print("  buy-at-buyLimit (10 drafts): %d cases, prices: %s" % (
            result["variant1_cases"], result["variant1_prices"] or "(none)"))
        print("  hold-back/rich-late (10 drafts): %d cases, prices: %s" % (
            result["variant2_cases"], result["variant2_prices"] or "(none)"))


if __name__ == "__main__":
    unittest.main()
