"""Unit tests for DraftEngine.noRivalLeft (JEG-2400).

Runs in Node.js; no headless browser dependency. Tests the pure function
for the "No rival left" certainty check, and a brute-force check over a
full seeded mock draft (draft_mock_drafts.mjs shapes) that whenever the
label would show, no other team could legally top the winning price.
"""
import json
import shutil
import subprocess
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "app" / "draft" / "draft-engine.js"
MOCK_DRAFTS = ROOT / "tests" / "draft_mock_drafts.mjs"


def _node():
    n = shutil.which("node")
    if n is None:
        raise unittest.SkipTest("node not installed")
    return n


def run_node(script, args=(), timeout=60):
    result = subprocess.run(
        [_node(), "-e", script] + list(args),
        capture_output=True, text=True, timeout=timeout, cwd=ROOT
    )
    if result.returncode != 0:
        raise AssertionError(
            "node exited %d:\nstdout: %s\nstderr: %s" % (
                result.returncode, result.stdout, result.stderr))
    return result.stdout


def run_node_module(script, timeout=60):
    """Run an ES-module snippet (--input-type=module) via stdin."""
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
# ---------------------------------------------------------------------------

UNIT_HARNESS = textwrap.dedent(r"""
const E = require('./app/draft/draft-engine.js');

function assert(cond, msg) {
  if (!cond) throw new Error('FAIL: ' + msg);
}

const league = (budget, minBid) => ({ budget: budget || 200, minBid: minBid || 1, slots: { QB:1, RB:2, WR:3, TE:1, FLEX:1, K:1, DST:1, BN:5 } });
const team = (id, budgetLeft, open) => ({ id, budgetLeft, open });

// Helper: max bid
function mb(t, lg) { return E.maxBid(t, lg); }

const LG = league(200, 1);

// ---- 1. No able rivals at all (nobody has any slot) ----
{
  const teams = [
    team(0, 50, {}),          // me
    team(1, 0, { QB: 1 }),    // has slot but no money (maxBid = 0 < 1)
    team(2, 5, {}),           // has money but no slots (openCount = 0)
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r !== null, 'result not null');
  assert(r.ableCount === 0, 'no able rivals, ableCount 0');
  assert(r.winningPrice === 1, 'no able rivals, winningPrice = minBid ($1)');
}

// ---- 2. One able rival just under the winning price ----
// rival has $5 (maxBid=5), we have $30 (buyLimit $30). winningPrice=5.
{
  const teams = [
    team(0, 30, { QB: 1, BN: 5 }),  // me: 6 open slots, maxBid = 30-5=25
    team(1, 5, { QB: 1 }),           // rival: 1 open slot, maxBid = 5
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 1, 'one able rival');
  assert(r.winningPrice === 5, 'winningPrice = rival maxBid (5)');
}

// ---- 3. Rival whose max bid exactly equals the winning price ----
// At a tie the first bidder wins. winningPrice = their maxBid.
{
  const teams = [
    team(0, 40, { QB: 1, BN: 5 }),  // me
    team(1, 10, { QB: 1 }),          // rival: maxBid = 10
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.winningPrice === 10, 'tie: winningPrice = rival maxBid exactly');
}

// ---- 4. Rival at just over: one rival can top buyLimit, condition fails ----
// Not directly tested here (noRivalLeft returns regardless; caller decides),
// but verify winningPrice = richest rival maxBid even when > some threshold.
{
  const teams = [
    team(0, 20, { QB: 1, BN: 2 }),  // me: openCount=3, maxBid=20-2=18
    team(1, 35, { QB: 1 }),          // rival: maxBid=35
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.winningPrice === 35, 'winningPrice = richest rival');
}

// ---- 5. Rival with only K slot (min-bid position) still counts ----
// The spec says any slot including K and DST, regardless of player position.
{
  const teams = [
    team(0, 30, { QB: 1, BN: 5 }),
    team(1, 8, { K: 1 }),            // only K slot, but openCount > 0, maxBid = 8
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 1, 'K-only rival counts as able');
  assert(r.winningPrice === 8, 'K-only rival maxBid is winningPrice');
}

// ---- 6. Rival with only DST slot counts ----
{
  const teams = [
    team(0, 30, { QB: 1, BN: 5 }),
    team(1, 12, { DST: 1 }),
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 1, 'DST-only rival counts as able');
  assert(r.winningPrice === 12, 'DST-only rival maxBid');
}

// ---- 7. Full rival (budget 0, no slots) is out ----
{
  const teams = [
    team(0, 30, { QB: 1, BN: 5 }),
    team(1, 0, {}),   // spent out, no slots
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 0, 'full rival excluded');
  assert(r.winningPrice === 1, 'winningPrice = minBid when no able rivals');
}

// ---- 8. Our roster full (no open slots) ----
// noRivalLeft only looks at OTHER teams. Our open slots don't matter here.
// The caller (noRivalLeftHtml) checks canRoster(me). Pure function is unaffected.
{
  const teams = [
    team(0, 30, {}),             // me: roster full, openCount=0
    team(1, 10, { QB: 1 }),     // rival: able
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 1, 'rivals counted regardless of our state');
}

// ---- 9. Keepers: a team with a keeper has reduced budgetLeft and open ----
// Simulate a team that kept a player: spent $20, has $180 left, 9 open slots.
{
  const teams = [
    team(0, 180, { QB:1, RB:2, WR:3, TE:1, FLEX:1, K:1, DST:1, BN:5 }),  // me: 15 open, mb = 180-14=166
    team(1, 150, { RB:1, WR:3, TE:1, FLEX:1, K:1, DST:1, BN:4 }),         // 12 open, mb=150-11=139
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 1, 'keeper scenario: 1 able rival');
  assert(r.winningPrice === E.maxBid(teams[1], LG), 'winningPrice = rival maxBid');
}

// ---- 10. Undo scenario: after undo, team gets budget and slot back ----
// Simulate a state after undo: team 1 got their money back.
{
  const teams = [
    team(0, 30, { QB:1, BN:3 }),
    team(1, 25, { WR:1 }),   // undo restored $25 and WR slot
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 1, 'after undo: rival back in play');
}

// ---- 11. Team with typed budget 0 is excluded ----
// budgetLeft = 0 => maxBid = 0 < minBid
{
  const teams = [
    team(0, 30, { QB:1, BN:3 }),
    team(1, 0, { WR:2 }),   // budget explicitly 0
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 0, 'zero-budget team excluded');
}

// ---- 12. meId null returns null ----
{
  const teams = [team(0, 30, { QB:1 })];
  assert(E.noRivalLeft(teams, null, LG) === null, 'null meId => null');
}

// ---- 13. Multiple rivals: winningPrice = richest ----
{
  const teams = [
    team(0, 50, { QB:1, BN:3 }),
    team(1, 10, { WR:1 }),   // maxBid=10
    team(2, 22, { RB:1 }),   // maxBid=22
    team(3, 15, { TE:1 }),   // maxBid=15
  ];
  const r = E.noRivalLeft(teams, 0, LG);
  assert(r.ableCount === 3, 'three able rivals');
  assert(r.winningPrice === 22, 'winningPrice = richest rival maxBid');
}

// ---- 14. no-rival-left TEXTS key exists in DraftCard ----
const DC_SRC = require('fs').readFileSync('./app/draft/draft-card.js', 'utf8');
eval(DC_SRC);  // loads globalThis.DraftCard
const { TEXTS } = globalThis.DraftCard;
assert(Array.isArray(TEXTS['no-rival-left']) && TEXTS['no-rival-left'].length === 2, 'TEXTS no-rival-left exists');
assert(TEXTS['no-rival-left'][1].includes('entered correctly'), 'no-rival-left (i) mentions entry accuracy');
assert(TEXTS['no-rival-left'][1].includes('kicker'), 'no-rival-left (i) mentions kicker');

console.log('OK');
""")


class TestNoRivalLeft(unittest.TestCase):
    """Pure-function unit tests for DraftEngine.noRivalLeft (JEG-2400)."""

    def test_unit_cases(self):
        out = run_node(UNIT_HARNESS)
        self.assertIn("OK", out)


# ---------------------------------------------------------------------------
# Brute-force mock-draft check: whenever noRivalLeft would show, verify no
# other team could legally top the winning price.
# ---------------------------------------------------------------------------

BRUTE_HARNESS = textwrap.dedent(r"""
import { readFileSync } from 'fs';
import { createRequire } from 'module';
const require = createRequire(import.meta.url);

const E = require('./app/draft/draft-engine.js');
const M = require('./app/draft/draft-mock.js');

// Load pool from draft_mock_sim (reuse its pool helper).
const simSrc = readFileSync('./tests/draft_mock_sim.mjs', 'utf8');
// Extract pool export via dynamic eval in a module context isn't easy; use
// the compiled version instead. We re-implement a minimal pool inline.

// Minimal seeded pool copied from draft_mock_sim.mjs logic:
// 12 teams, standard slots, 3 seeds.
const STANDARD = { QB:1, RB:2, WR:3, TE:1, FLEX:1, SUPERFLEX:0, K:1, DST:1, BN:5 };
const league = { teams:12, budget:200, minBid:1, slots: STANDARD };

// Generate a tiny player pool using the engine's own prices shapes.
// We don't need real players; just need valid prices so the engine runs.
const pos = {};
const prices = { ours:{}, market:{}, platform:{}, source:{} };
let pid = 1;
for (const [p, n] of [['QB',20],['RB',40],['WR',50],['TE',20],['K',12],['DST',12]]) {
  for (let i=0; i<n; i++, pid++) {
    const k = String(pid);
    pos[k] = p;
    prices.ours[k] = Math.max(1, 30 - i * (p === 'QB' ? 1.5 : p === 'RB' ? 0.7 : p === 'WR' ? 0.6 : p === 'TE' ? 1.2 : 0.1));
    prices.market[k] = prices.ours[k] * 1.05;
    prices.platform[k] = prices.ours[k] * 0.95;
    prices.source[k] = 'test';
  }
}
const available = Object.keys(pos);

let violations = 0, shown = 0;
for (const seed of [7, 8, 9]) {
  let s = M.start({ league, prices, pos, me:3, seed });
  while (s.nominator != null) {
    const key = s.nominator === s.me
      ? available.filter(k => s.available.includes(k) && M.planSlot(s.teams[s.me], pos[k]))[0]
      : M.rivalNomination(s);
    if (!key) break;
    const sale = M.auction(s, key, M.canBid(s, s.me, key)
      ? Math.min(E.maxBid(s.teams[s.me], s.league), Math.floor(prices.market[key] || 1))
      : null);

    // Before recording: check noRivalLeft for the nominated player
    const r = E.noRivalLeft(s.teams, s.me, s.league);
    if (r) {
      const meTeam = s.teams[s.me];
      const myMb = E.maxBid(meTeam, s.league);
      const meRow = E.boardRow ? null : null; // skip boardRow; we just check raw conditions
      // Compute buyLimit roughly (use market price as proxy)
      const buyLimitProxy = Math.min(myMb, Math.floor(prices.market[key] || 1));
      if (myMb >= r.winningPrice && r.winningPrice <= buyLimitProxy && E.canRoster(meTeam, pos[key])) {
        shown++;
        // Verify: no other team can top winningPrice
        s.teams.forEach((t, i) => {
          if (i === s.me) return;
          const mb = E.maxBid(t, s.league);
          const hasSlot = t.open && Object.keys(t.open).reduce((n, k) => n + Math.max(0, Math.floor(t.open[k]||0)), 0) > 0;
          if (mb > r.winningPrice && hasSlot) {
            violations++;
            console.error('VIOLATION seed=' + seed + ' key=' + key + ' rival=' + i + ' mb=' + mb + ' winningPrice=' + r.winningPrice);
          }
        });
      }
    }

    s = M.record(s, sale);
  }
}

if (violations > 0) {
  process.exitCode = 1;
  console.error('violations: ' + violations);
} else {
  console.log('OK shown=' + shown + ' violations=0');
}
""")


class TestNoRivalLeftMock(unittest.TestCase):
    """Brute-force: whenever noRivalLeft label would show, no rival can top it."""

    def test_mock_draft_no_violations(self):
        out = run_node_module(BRUTE_HARNESS, timeout=90)
        self.assertIn("OK", out, "Expected OK in: " + out)


if __name__ == "__main__":
    unittest.main()
