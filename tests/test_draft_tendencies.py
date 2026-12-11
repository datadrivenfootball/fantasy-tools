"""League tendencies from past auctions (JEG-1838, JEG-1677): app/draft/draft-tendencies.js under Node.

Prototype v16 (JEG-1667 comments 2026-11-29): past prices against this season's market by position-rank band,
shrunk toward 1 by n / (n + 4); room heat starts at that prior and moves to this draft's own sales by n / (n + 3)
at the position, then by tier; the board note goes once the draft settles (36 sales, or 6 at a position).

Gates covered here:
- the real Yahoo paste (USO XVIII 2026, exactly as pasted) reads: keepers and K/DEF left out, a player missing from
  the list still counted by the position on his line;
- worked example on USO XVIII: every band's paid, market, raw and prior factor recomputed here in Python from the raw
  paste (a regex, not auction-paste.js) and the board's market curve;
- the fade: with no sale the heat is the prior; each sale at the position moves it by n / (n + 3); sales paid exactly
  at the expected price pull it back to 1 (no compounding); settled after 6 at the position;
- no paste: state, link and board are exactly what they are without the tendencies module.

Fixtures: Yahoo is real (tests/fixtures/draft_auction_paste/uso_xviii_2026_raw.txt). No real ESPN or Sleeper auction
results page is in the repo yet (JEG-1838 handback lists them); none is invented here. The market curve is the
synthetic test bundle's (tests/draft_app_fixture.py), so no third-party numbers are committed.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.draft_app_fixture import bundle

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "draft_auction_paste"
USO_RAW = (FIX / "uso_xviii_2026_raw.txt").read_text()
USO_PLAYERS = json.loads((FIX / "uso_players.json").read_text())
EDGES = {"QB": [3, 6, 12], "TE": [3, 6, 12], "RB": [6, 12, 24], "WR": [6, 12, 24]}

PRELUDE = """
const C = require('./app/draft/draft-core.js');
const E = require('./app/draft/draft-engine.js');
const T = require('./app/draft/draft-tendencies.js');
const LINEUP = require('./config/lineup_parameters.json');
const input = JSON.parse(require('fs').readFileSync(process.argv[1], 'utf8'));
const model = C.buildModel(input.bundle, C.defaultLeague(), {}, LINEUP);
const uso = T.readPast(input.raw, input.players, { budget: 200, label: 'USO XVIII 2026' });
"""


def run(body: str):
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node is not installed")
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump({"bundle": bundle(), "raw": USO_RAW, "players": USO_PLAYERS}, f)
    js = PRELUDE + "(async () => {" + body + "})().then(v => process.stdout.write(JSON.stringify(v)));"
    proc = subprocess.run([node, "-e", js, f.name], capture_output=True, text=True, cwd=ROOT, timeout=120)
    Path(f.name).unlink()
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


def band_of(pos: str, rank: int) -> int:
    for i, edge in enumerate(EDGES[pos]):
        if rank <= edge:
            return i
    return len(EDGES[pos])


def uso_prices_by_pos() -> dict:
    """The USO paste's prices by position, read with a regex (independent of auction-paste.js)."""
    out = {p: [] for p in EDGES}
    for line in USO_RAW.splitlines():
        m = re.match(r"^\d+\.\t.+\((\w+) - (QB|RB|WR|TE|K|DEF)\)\t\$(\d+)\t", line)
        if m and m.group(2) in out:
            out[m.group(2)].append(int(m.group(3)))
    return {p: sorted(v, reverse=True) for p, v in out.items()}


class ReadsTheYahooPaste(unittest.TestCase):
    def test_uso_counts(self):
        r = run("return uso;")
        self.assertTrue(r["ok"], r["errors"])
        want = uso_prices_by_pos()
        self.assertEqual(r["counts"], {p: len(v) for p, v in want.items()})
        self.assertEqual({p: r["draft"][p] for p in EDGES}, want)
        self.assertEqual(r["keepers"], 0)
        self.assertEqual(r["kdef"], 21)  # 12 K + 9 DEF in the 180 picks
        self.assertEqual(r["unread"], 1)  # Tyreek Hill is not on the player list
        self.assertEqual(r["unreadUsed"], 1)  # ... but "(Mia - WR)" places him
        self.assertEqual(r["used"] + r["kdef"], 180)
        self.assertEqual(r["draft"]["budget"], 200)  # Yahoo's nomination table

    def test_keepers_left_out_and_bad_paste_refused(self):
        r = run("""
const kept = T.readPast(input.raw.replace('Jahmyr Gibbs (Det - RB)\\t$78', 'Jahmyr Gibbs (Det - RB) K\\t$78'), input.players, { budget: 200 });
const bad = T.readPast('Draft Results\\n1.\\tJahmyr Gibbs (Det - RB)\\tFear Boners', input.players, { budget: 200 });
const empty = T.readPast('', input.players, { budget: 200 });
return { kept: [kept.ok, kept.keepers, kept.draft.RB.indexOf(78)], bad: [bad.ok, bad.errors.length > 0], empty: empty.ok };
""")
        self.assertEqual(r["kept"], [True, 1, -1])
        self.assertEqual(r["bad"], [False, True])
        self.assertFalse(r["empty"])


class WorkedExampleUsoXviii(unittest.TestCase):
    def test_every_band_matches_a_hand_computation(self):
        r = run("""
const pr = T.prior([uso.draft], model, C.defaultLeague());
const mc = T.marketCurves(model);
return { bands: pr.bands, curve: mc.curve };
""")
        prices = uso_prices_by_pos()
        for pos in EDGES:
            curve = r["curve"][pos]
            acc = [{"n": 0, "paid": 0.0, "market": 0.0} for _ in range(len(EDGES[pos]) + 1)]
            for i, price in enumerate(prices[pos]):
                if i >= len(curve):
                    continue  # past the end of this season's market list
                a = acc[band_of(pos, i + 1)]
                a["n"] += 1
                a["paid"] += price
                a["market"] += curve[i]
            for b, a in enumerate(acc):
                got = r["bands"][pos][b]
                raw = a["paid"] / a["market"] if a["market"] else 1.0
                factor = 1 + (raw - 1) * a["n"] / (a["n"] + 4)
                with self.subTest(pos=pos, band=got["label"]):
                    self.assertEqual(got["n"], a["n"])
                    self.assertAlmostEqual(got["paid"], a["paid"], places=9)
                    self.assertAlmostEqual(got["market"], a["market"], places=9)
                    self.assertAlmostEqual(got["raw"], raw, places=9)
                    self.assertAlmostEqual(got["factor"], factor, places=9)

    def test_rb_top_band_by_hand(self):
        # USO XVIII's six priciest RBs: Gibbs 78, Bijan 68, McCaffrey 61, Taylor 59, Cook 59, Henry 55 = $380.
        self.assertEqual(sum(uso_prices_by_pos()["RB"][:6]), 380)
        r = run("return T.prior([uso.draft], model, C.defaultLeague()).bands.RB[0];")
        self.assertEqual((r["label"], r["n"], r["paid"]), ("1-6", 6, 380))
        self.assertAlmostEqual(r["factor"], 1 + (380 / r["market"] - 1) * 6 / 10, places=9)

    def test_budget_scaling(self):
        r = run("""
const half = Object.assign({}, uso.draft, { budget: 100 });
return [T.prior([uso.draft], model, C.defaultLeague()).bands.RB[0].paid, T.prior([half], model, C.defaultLeague()).bands.RB[0].paid];
""")
        self.assertEqual(r, [380, 760])


FADE_JS = """
const st = C.newState(C.defaultLeague());
st.tend = [uso.draft];
const pr = T.prior([uso.draft], model, st.league);
// the target: the top market RB; the sales: RBs from other tiers, so only the position layer moves.
const rank = pr.rank;
const rbs = Object.keys(rank).filter(k => model.pos[k] === 'RB').sort((a, b) => rank[a] - rank[b]);
const target = rbs[0];
const sellable = rbs.filter(k => model.tiers[k] !== model.tiers[target]);
const steps = [];
for (let n = 0; n <= 8; n += 1) {
  const h = T.heat(st, model, C);
  const a = h.at(target);
  const lv = h.live.sales.filter(s => s.pos === 'RB');
  steps.push({ n: a.n, heat: a.heat, fromPrior: a.fromPrior, prior: a.priorFactor, settled: a.settled, line: a.line,
    paid: lv.reduce((t, s) => t + s.paid, 0), expected: lv.reduce((t, s) => t + s.expected, 0) });
  if (n === 8) break;
  // the room pays MULT x the opponent model's expected price, worked out just before the sale
  const d = C.derive(st, model);
  const key = sellable[n];
  const exp = E.opponentModel(C.engineState(st, model, d), key, {}).clearing;
  st.picks.push([key, (n % 11) + 1, Math.max(1, Math.round(exp * MULT))]);
}
return steps;
"""


class TheFade(unittest.TestCase):
    def test_heat_moves_from_prior_to_the_room(self):
        steps = run(FADE_JS.replace("MULT", "1.5"))
        prior = steps[0]["prior"]
        self.assertAlmostEqual(steps[0]["heat"], max(0.6, min(1.6, prior)), places=9)
        for s in steps:
            n = s["n"]
            with self.subTest(n=n):
                self.assertAlmostEqual(s["fromPrior"], 3 / (n + 3), places=9)
                ratio = s["paid"] / s["expected"] if n else prior
                self.assertAlmostEqual(s["heat"], max(0.6, min(1.6, prior + (ratio - prior) * n / (n + 3))), places=9)
                self.assertEqual(s["settled"], n >= 6)
                if n >= 6:
                    self.assertFalse(s["line"])
        # the room is paying ~1.5x: heat rises past the prior toward it
        self.assertGreater(steps[-1]["heat"], steps[0]["heat"])
        self.assertGreater(steps[-1]["heat"], steps[3]["heat"])

    def test_sales_at_the_expected_price_pull_heat_to_one(self):
        steps = run(FADE_JS.replace("MULT", "1.0"))
        prior = steps[0]["prior"]
        last = steps[-1]
        # expected prices carry no tendency, so the room's own ratio is ~1, not prior squared
        self.assertAlmostEqual(last["paid"] / last["expected"], 1.0, delta=0.08)
        self.assertLess(abs(last["heat"] - 1), abs(prior - 1) + 1e-9)

    def test_hook_feeds_the_opponent_model(self):
        r = run("""
const st = C.newState(C.defaultLeague()); st.tend = [uso.draft];
const h = T.heat(st, model, C);
const d = C.derive(st, model); const es = C.engineState(st, model, d);
const qb = d.available.find(k => model.pos[k] === 'QB' && h.at(k) && h.at(k).band === 0);
const a = h.at(qb);
const base = E.opponentModel(es, qb, {}), tend = E.opponentModel(es, qb, { tendency: T.hookFor(h, qb) });
return { heat: a.heat, base: base.rivals.map(x => x.estimate), tend: tend.rivals.map(x => x.estimate), maxes: tend.rivals.map(x => x.maxBid),
  none: T.hookFor(null, qb) === undefined };
""")
        self.assertTrue(r["none"])
        self.assertNotEqual(r["heat"], 1)
        for b, t, mb in zip(sorted(r["base"]), sorted(r["tend"]), sorted(r["maxes"])):
            self.assertAlmostEqual(t, min(mb, max(1, b * r["heat"])), delta=1e-6 + b * 1e-9)


class TierLayerAndCache(unittest.TestCase):
    def test_tier_layer_on_top_of_the_position(self):
        r = run("""
const st = C.newState(C.defaultLeague()); st.tend = [uso.draft];
const pr = T.prior([uso.draft], model, st.league);
const rbs = Object.keys(pr.rank).filter(k => model.pos[k] === 'RB').sort((a, b) => pr.rank[a] - pr.rank[b]);
const target = rbs[1];
const same = rbs.filter(k => k !== target && model.tiers[k] === model.tiers[target])[0];
const other = rbs.filter(k => model.tiers[k] !== model.tiers[target])[0];
[same, other].forEach((key, i) => {
  const exp = E.opponentModel(C.engineState(st, model, C.derive(st, model)), key, {}).clearing;
  st.picks.push([key, i + 1, Math.round(exp * (i ? 0.7 : 1.6))]);
});
const h = T.heat(st, model, C), a = h.at(target);
const lv = h.live.sales.filter(x => x.pos === 'RB'), lt = lv.filter(x => x.tier === model.tiers[target]);
const ratio = l => l.reduce((t, x) => t + x.paid, 0) / l.reduce((t, x) => t + x.expected, 0);
return { a, rPos: ratio(lv), rTier: ratio(lt), nTier: lt.length };
""")
        a = r["a"]
        self.assertEqual((a["n"], a["nTier"], r["nTier"]), (2, 1, 1))
        hp = a["priorFactor"] + (r["rPos"] - a["priorFactor"]) * 2 / 5
        want = max(0.6, min(1.6, hp + (r["rTier"] - hp) * 1 / 4))
        self.assertAlmostEqual(a["heat"], want, places=9)
        self.assertAlmostEqual(a["fromPrior"], 3 / 5 * 3 / 4, places=9)

    def test_cached_replay_equals_a_cold_one(self):
        r = run("""
const st = C.newState(C.defaultLeague()); st.tend = [uso.draft];
for (let i = 0; i < 40; i += 1) { const k = C.derive(st, model).available[0]; st.picks.push([k, i % 12, Math.max(1, Math.round((model.prices.market[k] || 1) * 1.1))]); }
const cold = s => T.live(s, Object.assign({}, model), C);  // a new model object: no cache
const warm = s => T.live(s, model, C);
const out = [];
warm(st);
st.picks.splice(35, 5); out.push(JSON.stringify(warm(st)) === JSON.stringify(cold(st)));        // undo
st.picks[10] = [st.picks[10][0], st.picks[10][1], st.picks[10][2] + 9]; out.push(JSON.stringify(warm(st)) === JSON.stringify(cold(st)));  // price edit
st.me = 4; out.push(JSON.stringify(warm(st)) === JSON.stringify(cold(st)));                       // my team
st.league = C.normalizeLeague(Object.assign({}, st.league, { minBid: 2 })); out.push(JSON.stringify(warm(st)) === JSON.stringify(cold(st)));  // league
return out;
""")
        self.assertEqual(r, [True, True, True, True])

    def test_settled_counts_every_sale(self):
        r = run("""
const st = C.newState(C.defaultLeague()); st.tend = [uso.draft];
const kd = Object.keys(model.pos).filter(k => model.pos[k] === 'K' || model.pos[k] === 'DST');
kd.slice(0, 30).forEach((k, i) => st.picks.push([k, i % 12, 1]));
const qbs = C.derive(st, model).available.filter(k => model.pos[k] === 'QB');
qbs.slice(0, 5).forEach((k, i) => st.picks.push([k, i, 10]));
const h = T.heat(st, model, C);
const rb = C.derive(st, model).available.find(k => model.pos[k] === 'RB');
st.picks.push([qbs[5], 6, 10]);
const h2 = T.heat(st, model, C);
return [h.live.total, h.settled, h2.live.total, h2.settled, h2.at(rb).settled];
""")
        self.assertEqual(r, [35, False, 36, True, True])

    def test_board_numbers_do_not_use_heat(self):
        r = run("""
const st = C.newState(C.defaultLeague());
st.picks = [[C.derive(st, model).available[0], 3, 40]];
const withT = Object.assign({}, st, { tend: [uso.draft] });
return JSON.stringify(C.board(C.normalizeState(st), model).board) === JSON.stringify(C.board(C.normalizeState(withT), model).board);
""")
        self.assertTrue(r)


class NoPasteIsUnchanged(unittest.TestCase):
    def test_state_link_and_board_are_byte_identical(self):
        r = run("""
const st = C.newState(C.defaultLeague());
st.picks = [[C.derive(st, model).available[0], 3, 40]];
const plain = JSON.stringify(C.normalizeState(st));
const emptied = JSON.stringify(C.normalizeState(Object.assign({}, st, { tend: [] })));
const junk = JSON.stringify(C.normalizeState(Object.assign({}, st, { tend: [{ label: 'x', budget: 0 }] })));
const board = JSON.stringify(C.board(C.normalizeState(st), model).board);
const heat = T.heat(C.normalizeState(st), model, C);
// the board without the tendencies module loaded at all
delete require.cache[require.resolve('./app/draft/draft-tendencies.js')];
delete globalThis.DraftTendencies;
const C2path = require.resolve('./app/draft/draft-core.js'); delete require.cache[C2path];
const C2 = require('./app/draft/draft-core.js');
const board2 = JSON.stringify(C2.board(C2.normalizeState(st), model).board);
return { plain, emptied, junk, board: board === board2, heat, hasTend: 'tend' in JSON.parse(plain) };
""")
        self.assertEqual(r["plain"], r["emptied"])
        self.assertEqual(r["plain"], r["junk"])
        self.assertFalse(r["hasTend"])
        self.assertTrue(r["board"])
        self.assertIsNone(r["heat"])

    def test_link_round_trip_keeps_past_auctions(self):
        r = run("""
const st = C.newState(C.defaultLeague()); st.tend = [uso.draft];
const tok = await C.encodeState(st);
const back = await C.decodeLink('#s=' + tok);
return { same: JSON.stringify(back) === JSON.stringify(C.normalizeState(st)), rb: back.tend[0].RB.length, len: tok.length };
""")
        self.assertTrue(r["same"])
        self.assertEqual(r["rb"], len(uso_prices_by_pos()["RB"]))
        self.assertLess(r["len"], 2000)


if __name__ == "__main__":
    unittest.main()
