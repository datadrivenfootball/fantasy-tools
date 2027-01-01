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
- keepers (JEG-2147): the top three RBs kept in a room that pays market reads as market, not as underpaying;
- keepers in this draft (JEG-2312): not sales, so they move neither the heat nor the settled count; their money does;
- kept K/DEF (JEG-2206): the cost comes off the money left; a K/DEF that was sold stays out;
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


# A Yahoo-style results page for a room that pays this season's market price, to the dollar, for everyone it
# auctions, with some players kept. kept: {position: {this season's market rank: keeper cost}}.
KEEPER_JS = r"""
const league = C.defaultLeague();
const mc = T.marketCurves(model);
const at = (pos, rank) => Object.keys(mc.rank).find(k => model.pos[k] === pos && mc.rank[k] === rank);
const letters = n => String.fromCharCode(97 + Math.floor(n / 26)) + String.fromCharCode(97 + n % 26);
const nameOf = (pos, rank) => 'Tester ' + { QB: 'Quill', RB: 'Rovan', WR: 'Wexler', TE: 'Tamsin' }[pos] + letters(rank);
const players = [];
T.SKILL.forEach(pos => mc.curve[pos].forEach((m, i) => { const k = at(pos, i + 1); players.push({ player_key: k, name: nameOf(pos, i + 1), pos, team: 'DET' }); }));
function page(kept, opts) {
  const o = opts || {}, lines = ['Draft Results'];
  T.SKILL.forEach(pos => mc.curve[pos].forEach((m, i) => {
    const cost = (kept[pos] || {})[i + 1];
    lines.push('1.\t' + nameOf(pos, i + 1) + ' (Det - ' + pos + ')' + (cost == null ? '' : ' K') + '\t$' + (cost == null ? Math.round(m) : cost) + '\tSome Team');
  }));
  (o.extra || []).forEach(l => lines.push(l));
  if (o.budgets) { lines.push('Nomination Order\tTeam\tStarting Budget'); o.budgets.forEach((b, i) => lines.push((i + 1) + '\tTeam ' + 'ABCDEFGHIJKL'[i] + '\t$' + b)); }
  return lines.join('\n');
}
const read = (kept, opts) => T.readPast(page(kept, opts), players, { budget: 200, label: 'Keeper league' });
const priorOf = d => T.prior(T.normalizeDrafts([d]), model, league);
const topThree = f => ({ 1: f(mc.curve.RB[0]), 2: f(mc.curve.RB[1]), 3: f(mc.curve.RB[2]) });
"""


class ReplayCacheSeesTheKeeperMark(unittest.TestCase):
    def test_marking_a_sale_as_a_keeper_replays_the_later_sales(self):
        # A bargain keeper lifts the prices the draft opened with; the same pick as a sale does not (JEG-2311).
        r = run("""
const st = C.newState(C.defaultLeague());
st.picks = [[model.order[0], 1, 5], [model.order[2], 2, 40]];
const last = live => live.sales[live.sales.length - 1].expected;
const sold = last(T.live(st, model, C));
st.picks[0] = [model.order[0], 1, 5, 2];
return { sold, warm: last(T.live(st, model, C)), cold: last(T.live(st, Object.assign({}, model), C)) };
""")
        self.assertEqual(r["warm"], r["cold"])
        self.assertGreater(r["warm"], r["sold"])


class KeepersAreNotSales(unittest.TestCase):
    """JEG-2312 (Jeremy, 2026-12-31: "A"): a keeper's price is a league rule, not bidding, so it says nothing about the room."""

    SETUP = """
const keep = (st, n, mark) => C.derive(st, model).available.filter(k => model.pos[k] === 'RB').filter((k, i) => i % 2).slice(0, n)
  .forEach((k, i) => st.picks.push(mark ? [k, i % 12, 5, mark] : [k, i % 12, 5]));
const fresh = () => { const st = C.newState(C.defaultLeague()); st.tend = [uso.draft]; return st; };
const rb = st => C.derive(st, model).available.find(k => model.pos[k] === 'RB');
"""

    def test_bargain_keepers_leave_the_heat_at_the_prior(self):
        r = run(self.SETUP + """
return [0, 2, 3].map(mark => { const st = fresh(); keep(st, 8, mark); const h = T.heat(st, model, C), a = h.at(rb(st));
  return { heat: a.heat, prior: Math.max(0.6, Math.min(1.6, a.priorFactor)), n: a.n, settled: a.settled, live: [h.live.total, h.live.skill, h.live.count.RB, h.live.sales.length] }; });
""")
        sold, kept, over = r
        self.assertEqual((sold["n"], sold["settled"], sold["live"]), (8, True, [8, 8, 8, 8]))
        self.assertLess(sold["heat"], sold["prior"])  # the same picks as sales read as a cold room
        for k in (kept, over):  # 3 = a keeper saved over the team's limit
            self.assertEqual((k["n"], k["settled"], k["live"]), (0, False, [0, 0, 0, 0]))
            self.assertEqual(k["heat"], k["prior"])

    def test_sales_after_keepers_count_with_the_keepers_money_and_spots_gone(self):
        r = run(self.SETUP + """
const st = fresh(); keep(st, 8, 2);
const key = rb(st), expected = E.opponentModel(C.engineState(st, model, C.derive(st, model)), key, {}).clearing;
const bare = E.opponentModel(C.engineState(fresh(), model, C.derive(fresh(), model)), key, {}).clearing;
st.picks.push([key, 9, 50]);
const h = T.heat(st, model, C), teams = C.derive(st, model).teams;
return { sales: h.live.sales.map(s => [s.key, s.paid, s.expected]), key, expected, bare, total: h.live.total, spent: teams.reduce((t, x) => t + x.spent, 0) };
""")
        self.assertEqual(r["sales"], [[r["key"], 50, r["expected"]]])
        self.assertNotEqual(r["expected"], r["bare"])
        self.assertEqual((r["total"], r["spent"]), (1, 90))

    def test_keepers_do_not_settle_the_draft(self):
        r = run(self.SETUP + """
const st = fresh(); keep(st, 8, 2);
const kd = Object.keys(model.pos).filter(k => model.pos[k] === 'K' || model.pos[k] === 'DST');
kd.slice(0, 16).forEach((k, i) => st.picks.push([k, i % 12, 1, 2]));
kd.slice(16, 32).forEach((k, i) => st.picks.push([k, i % 12, 1]));
const h = T.heat(st, model, C);
return [st.picks.length, h.live.total, h.settled];
""")
        self.assertEqual(r, [40, 16, False])  # 36 sales settle a draft


class KeepersHoldTheirRankSlot(unittest.TestCase):
    """JEG-2147: a keeper takes the slot this season's market ranks him at, and the money is what keepers left."""

    def test_top_three_rbs_kept_in_a_room_that_pays_market_reads_as_market(self):
        r = run(KEEPER_JS + """
const got = read({ RB: topThree(Math.round) });
return { ok: got.ok, errors: got.errors, keepers: got.keepers, n: got.counts.RB, bands: priorOf(got.draft).bands.RB, curve: mc.curve.RB };
""")
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["keepers"], 3)
        self.assertEqual(r["n"], len(r["curve"]) - 3)
        # the first auctioned RB is the market's RB4: the top band holds 3 sales, set beside RB4 to RB6
        self.assertEqual([b["n"] for b in r["bands"]], [3, 6, 12, len(r["curve"]) - 24])
        self.assertAlmostEqual(r["bands"][0]["market"], sum(r["curve"][3:6]), places=9)
        for b in r["bands"][:3]:
            with self.subTest(band=b["label"]):
                self.assertAlmostEqual(b["raw"], 1.0, delta=0.02)  # whole-dollar rounding only

    def test_the_slot_comes_from_the_market_rank_not_the_keeper_cost(self):
        r = run(KEEPER_JS + """
const n = kept => priorOf(read({ RB: kept }).draft).bands.RB.map(b => [b.n, b.market]);
return { cheap: n({ 2: 1, 9: 1 }), dear: n({ 2: 90, 9: 90 }), curve: mc.curve.RB };
""")
        self.assertEqual(r["cheap"], r["dear"])
        c = r["curve"]
        self.assertEqual([x[0] for x in r["cheap"]], [5, 5, 12, len(c) - 24])
        self.assertAlmostEqual(r["cheap"][0][1], sum(c[:6]) - c[1], places=9)
        self.assertAlmostEqual(r["cheap"][1][1], sum(c[6:12]) - c[8], places=9)

    def test_budget_scale_uses_the_money_left_after_keepers(self):
        # Top three RBs kept at $10 each: the room had 2400 - 30 left for a pool the market prices at 2400 less
        # those three. The extra cash is taken out, so only spending beyond it reads as overpaying.
        r = run(KEEPER_JS + """
const d = read({ RB: topThree(() => 10) }).draft;
const twice = Object.assign({}, d, { budget: 400, keep: d.keep.map(k => [k[0], 20]) });
T.SKILL.forEach(p => { twice[p] = d[p].map(x => 2 * x); });
const small = Object.assign({}, d, { teams: 10 });
return { rb: d.RB, qb: priorOf(d).bands.QB[0], qbTwice: priorOf(twice).bands.QB[0], qbSmall: priorOf(small).bands.QB[0], qbPaid: d.QB, curve: mc.curve.RB };
""")
        worth = sum(r["curve"][:3])
        paid = sum(r["qbPaid"][:3])
        self.assertAlmostEqual(r["qb"]["paid"], paid * (1 - worth / 2400) / (1 - 30 / 2400), places=9)
        # everything doubled (budget, prices, keeper costs) is the same room
        self.assertAlmostEqual(r["qbTwice"]["paid"], r["qb"]["paid"], places=9)
        # costs are a league total: a 10-team past league's keepers used a bigger share of its $2000
        self.assertAlmostEqual(r["qbSmall"]["paid"], paid * (1 - worth / 2400) / (1 - 30 / 2000), places=9)

    def test_unknown_player_or_cost(self):
        r = run(KEEPER_JS + """
const plain = read({}).draft;
const stranger = read({}, { extra: ['1.\\tZebulon Quist (Mia - RB) K\\t$40\\tSome Team'] });
const known = [at('RB', 1), Math.round(mc.curve.RB[0])];
const base = read({ RB: { 1: 5 } }).draft;
const noCost = Object.assign({}, base, { keep: [[base.keep[0][0], null]] });
const raws = d => T.SKILL.map(p => priorOf(d).bands[p].map(b => [b.n, b.paid]));
return { ok: stranger.ok, keepers: stranger.keepers, keep: stranger.draft.keep, plain: raws(plain), stranger: raws(stranger.draft),
  noCost: priorOf(noCost).bands.QB[0].paid, qb: base.QB, rb: priorOf(noCost).bands.RB[0].n };
""")
        # a keeper the list does not know: no slot, and his cost stands for his worth, so nothing moves
        self.assertTrue(r["ok"])
        self.assertEqual((r["keepers"], r["keep"]), (1, [["", 40]]))
        for p, q in zip(r["plain"], r["stranger"]):
            for a, b in zip(p, q):
                self.assertEqual(a[0], b[0])
                self.assertAlmostEqual(a[1], b[1], places=9)
        # an unknown cost: he keeps his slot and his market price stands for the cost
        self.assertEqual(r["rb"], 5)
        self.assertAlmostEqual(r["noCost"], sum(r["qb"][:3]), places=9)

    def test_listed_budgets_with_keeper_costs_already_taken_out(self):
        r = run(KEEPER_JS + """
const kept = { RB: topThree(Math.round) };
const full = read(kept), cost = full.draft.keep.reduce((t, k) => t + k[1], 0);
const gross = read(kept, { budgets: Array(12).fill(200) });
const net = read(kept, { budgets: Array(12).fill(200).map((b, i) => i < 3 ? b - full.draft.keep[i][1] : b) });
return { cost, gross: [gross.ok, gross.draft.budget, gross.draft.teams], net: [net.ok, net.draft.budget, net.draft.teams] };
""")
        self.assertEqual(r["gross"], [True, 200, 12])
        self.assertEqual(r["net"], [True, 200, 12])

    def test_a_team_whose_keepers_used_its_whole_budget_still_counts(self):
        # Codex on PR 2762: one $200 keeper leaves his team $0 and the other 11 start with $200. That is a
        # 12-team, $200 league, whether the room spent all its money or left some.
        r = run(KEEPER_JS + """
const budgets = [0].concat(Array(11).fill(200));
const spent = o => { const g = read({ RB: { 1: 200 } }, Object.assign({ budgets }, o)); return [g.ok, g.draft.budget, g.draft.teams]; };
const noKeeper = read({}, { budgets }).draft;
return { under: spent({}), full: spent({ extra: ['1.\\tZebulon Quist (Mia - RB)\\t$150\\tSome Team', '1.\\tYorick Pell (Mia - RB)\\t$150\\tSome Team'] }),
  noKeeper: [noKeeper.budget, 'teams' in noKeeper] };
""")
        self.assertEqual(r["under"], [True, 200, 12])
        self.assertEqual(r["full"], [True, 200, 12])
        self.assertEqual(r["noKeeper"], [200, False])  # no keepers: as before

    def test_keepers_survive_the_link_and_old_links_load_unchanged(self):
        r = run(KEEPER_JS + """
const kept = {}; T.SKILL.forEach(p => { kept[p] = {}; for (let i = 1; i <= 6; i += 1) kept[p][i] = 7; });
const d = read(kept, { budgets: Array(12).fill(200) }).draft;
const st = C.newState(league); st.tend = [d];
const tok = await C.encodeState(st);
const back = await C.decodeLink('#s=' + tok);
const old = { label: 'old', budget: 200, QB: [30, 9], RB: [70, 60], WR: [], TE: [4] };
const junk = Object.assign({}, old, { teams: 12, keep: ['x', null, [], ['', null], ['5'], ['5', 9], ['6', -2], ['7', 'abc'], ['8', '3.9']] });
return { back: back.tend[0], d, same: JSON.stringify(priorOf(back.tend[0])) === JSON.stringify(priorOf(d)), len: tok.length,
  old: JSON.stringify(T.normalizeDraft(old)) === JSON.stringify(old), emptyKeep: JSON.stringify(T.normalizeDraft(Object.assign({ keep: [], teams: 12 }, old))) === JSON.stringify(old),
  junk: T.normalizeDraft(junk).keep, uso: Object.keys(uso.draft) };
""")
        self.assertEqual(len(r["d"]["keep"]), 24)
        self.assertEqual(r["back"], r["d"])
        self.assertTrue(r["same"])
        self.assertLess(r["len"], 2000)
        self.assertTrue(r["old"])
        self.assertTrue(r["emptyKeep"])
        self.assertEqual(r["junk"], [["5", None], ["6", None], ["7", None], ["8", 3]])
        self.assertEqual(r["uso"], ["label", "budget", "QB", "RB", "WR", "TE"])  # no keepers: the old shape


KDEF_JS = KEEPER_JS + r"""
const K5 = '1.\tBooth Kicksworth (Dal - K) K\t$5\tSome Team', DEF15 = '1.\tDenver Broncos (Den - DEF) (K)\t$15\tSome Team';
const K5_SOLD = K5.replace(') K', ')'), DEF15_SOLD = DEF15.replace(' (K)', '');
"""


class KeptKickersAndDefenses(unittest.TestCase):
    """JEG-2206: a kept K or DEF has no rank slot, but its cost left the room's money like any keeper's."""

    def test_budget_scale_by_hand(self):
        # A 10-team, $100 league = $1000. RB1 (market $100) kept at $20, a K at $5, a DEF at $15; one RB sold at $48.
        # Market left: 1000 - 100 - 5 - 15 = 880. Past money left: 1000 - 20 - 5 - 15 = 960. 48 x 880 / 960 = 44.
        # RB1's slot is taken, so the $48 sale sits beside RB2's $50. Leaving the K and DEF out gives 48 x 900 / 980.
        r = run(r"""
const players = [{ player_key: 'a', name: 'Alvin Aardman', pos: 'RB', team: 'DET' }, { player_key: 'b', name: 'Burt Bixby', pos: 'RB', team: 'DAL' }];
const toy = { pos: { a: 'RB', b: 'RB' }, prices: { market: { a: 100, b: 50 } } };
const text = ['Draft Results', '1.\tAlvin Aardman (Det - RB) K\t$20\tT', '2.\tBurt Bixby (Dal - RB)\t$48\tT',
  '3.\tBooth Kicksworth (Dal - K) K\t$5\tT', '4.\tDenver Broncos (Den - DEF) (K)\t$15\tT'].join('\n');
const got = T.readPast(text, players, { budget: 100 });
const band = T.prior(T.normalizeDrafts([got.draft]), toy, { budget: 100, teams: 10 }).bands.RB[0];
return { ok: got.ok, keep: got.draft.keep, band };
""")
        self.assertTrue(r["ok"])
        self.assertEqual(r["keep"], [["a", 20], ["", 5], ["", 15]])
        self.assertEqual((r["band"]["n"], r["band"]["market"]), (1, 50))
        self.assertAlmostEqual(r["band"]["paid"], 44, places=9)

    def test_counts_do_not_overlap_and_equal_costs_both_survive_the_link(self):
        r = run(KDEF_JS + """
const got = read({ RB: { 1: 20 } }, { extra: [K5, DEF15.replace('$15', '$5'), '1.\\tSold Kicker (Mia - K)\\t$1\\tSome Team'], budgets: Array(12).fill(200) });
const st = C.newState(league); st.tend = [got.draft];
const back = (await C.decodeLink('#s=' + await C.encodeState(st))).tend[0];
return { ok: got.ok, keepers: got.keepers, kdef: got.kdef, d: got.draft, back, same: JSON.stringify(priorOf(back)) === JSON.stringify(priorOf(got.draft)) };
""")
        self.assertTrue(r["ok"])
        self.assertEqual((r["keepers"], r["kdef"]), (3, 1))  # RB, K and DEF kept; one K sold
        self.assertEqual(r["back"]["keep"][1:], [["", 5], ["", 5]])
        self.assertEqual(r["back"], r["d"])
        self.assertTrue(r["same"])

    def test_only_a_kicker_kept_changes_no_price_and_restores_a_net_budget(self):
        # The known cost stands for both sides, so alone it moves nothing. Eleven $200 teams and one at $0, whose
        # kept DEF cost all $200 (absurd, but plain to add up), are a 12-team $200 league.
        r = run(KDEF_JS + """
const raws = d => T.SKILL.map(p => priorOf(d).bands[p].map(b => [b.n, b.paid, b.market]));
const net = read({}, { extra: [DEF15.replace('$15', '$200')], budgets: [0].concat(Array(11).fill(200)) });
return { plain: raws(read({}).draft), kept: raws(read({}, { extra: [K5] }).draft), net: [net.ok, net.draft.budget, net.draft.teams] };
""")
        for p, q in zip(r["plain"], r["kept"]):
            for a, b in zip(p, q):
                self.assertEqual((a[0], a[2]), (b[0], b[2]))
                self.assertAlmostEqual(a[1], b[1], places=9)
        self.assertEqual(r["net"], [True, 200, 12])

    def test_a_kept_kicker_over_the_past_budget_is_refused_with_its_line(self):
        r = run(KDEF_JS + """
const got = read({}, { extra: [K5.replace('$5', '$201')] });
return { ok: got.ok, errors: got.errors, line: page({}, { extra: [K5] }).split('\\n').length };
""")
        self.assertFalse(r["ok"])
        self.assertEqual(len(r["errors"]), 1)
        self.assertEqual(r["errors"][0]["lineNo"], r["line"])
        self.assertIn("Booth Kicksworth", r["errors"][0]["text"])
        self.assertIn("cost $201 over the past budget $200", r["errors"][0]["reason"])

    def test_sold_kickers_and_defenses_stay_out(self):
        r = run(KDEF_JS + """
const out = [{}, { RB: { 1: 20 } }].map(kept => {
  const a = read(kept), b = read(kept, { extra: [K5_SOLD, DEF15_SOLD] });
  return { same: JSON.stringify(a.draft) === JSON.stringify(b.draft), keepers: [a.keepers, b.keepers], kdef: [a.kdef, b.kdef], keys: Object.keys(b.draft) };
});
return out;
""")
        shape = ["label", "budget", "QB", "RB", "WR", "TE"]
        self.assertEqual(r[0], {"same": True, "keepers": [0, 0], "kdef": [0, 2], "keys": shape})
        self.assertEqual(r[1], {"same": True, "keepers": [1, 1], "kdef": [0, 2], "keys": shape + ["keep"]})

    def test_listed_kicker_multi_line_loads_in_readpast(self):
        """JEG-2214: a listed K player in multi-line format (name / 'Dal - K' / cost)
        must load in readPast without error; it counts in kdef, not sales or unread."""
        r = run("""
const kplayers = [{ player_key: 'kk1', name: 'Listed Kicker', pos: 'K', team: 'DAL' },
                  { player_key: 'rb1', name: 'Some Running Back', pos: 'RB', team: 'DET' }];
const kpaste = 'Draft Results\\n1.\\tSome Running Back (Det - RB)\\t$30\\tT\\nListed Kicker\\nDal - K\\n$2\\n';
const got = T.readPast(kpaste, kplayers, { budget: 200 });
return { ok: got.ok, errors: got.errors || [], kdef: got.kdef, keepers: got.keepers };
""")
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["kdef"], 1)
        self.assertEqual(r["keepers"], 0)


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


TOYMODEL_JS = """
// Synthetic model: QB=[20,10], RB=[40,20,10], WR=[30,15], TE=[8]; budget $200.
// Draft objects are built directly (bypassing readPast/auction-paste.js) so that
// these unit tests depend only on prior() and positionShare(), not on paste parsing.
//
// Hand-computed paid totals (scale = 200/200 = 1):
//   QB $24+$8=32  market 20+10=30
//   RB $44+$22+$11=77  market 40+20+10=70
//   WR $33+$12=45  market 30+15=45
//   TE $10         market 8
//   totalPaid=164  totalMarket=153
const tmPos = {}, tmMkt = {};
const tmPrices = { QB: [20, 10], RB: [40, 20, 10], WR: [30, 15], TE: [8] };
['QB','RB','WR','TE'].forEach(p => tmPrices[p].forEach((m, i) => { tmPos[p+(i+1)]=p; tmMkt[p+(i+1)]=m; }));
const toyModel = { pos: tmPos, prices: { market: tmMkt }, tiers: {} };
// A draft object in the shape prior() and normalizeDraft() accept.
const toyDraftA = { label: 'A', budget: 200, QB: [24, 8], RB: [44, 22, 11], WR: [33, 12], TE: [10] };
// Draft B: QB-light, RB-heavy (deliberately different position mix from A).
// hand-computed: QB $12+$4=16, RB $44+$22=66, WR $33+$12=45, TE $10; total=137
const toyDraftB = { label: 'B', budget: 200, QB: [12, 4], RB: [44, 22], WR: [33, 12], TE: [10] };
// Keeper draft: RB1 (market $40) kept at $10; past budget $100; 12-team past league.
// budgetScale = 200/100 x (1 - 40/2400) / (1 - 10/1200)
//             = 2 x (59/60) / (119/120) = 2 x 59x120/(60x119) = 14160/7140 = 236/119.
// Sales: QB $24+$8, RB $22+$11 (ranks 2+3, slot 1 taken), WR $33+$12, TE $10.
// Scaled paid: each x 236/119; scale cancels in the ratio.
//   QB=32, RB=33, WR=45, TE=10; total=120 -> shares are 32/120, 33/120, 45/120, 10/120.
// Market (rank 1 skipped for RB): QB=30, RB=20+10=30, WR=45, TE=8; total=113
//   market shares: 30/113, 30/113, 45/113, 8/113.
const toyDraftK = { label: 'K', budget: 100, teams: 12,
  QB: [24, 8], RB: [22, 11], WR: [33, 12], TE: [10],
  keep: [['RB1', 10]] };
"""


class PositionMoneyShare(unittest.TestCase):
    """JEG-2239: positionShare() shows how room and market split skill-player money by position."""

    def test_hand_computed_no_keepers(self):
        """Literal expected fractions worked out by hand; a wrong implementation would produce different values.

        Toy model: QB market [20,10], RB [40,20,10], WR [30,15], TE [8]; budget $200 (scale=1).
        Draft pays: QB $24+$8=32, RB $44+$22+$11=77, WR $33+$12=45, TE $10; totalPaid=164.
        Market totals: QB 30, RB 70, WR 45, TE 8; totalMarket=153.
        Draft objects are built directly (not via readPast) so this test covers only
        prior() + positionShare(), independent of paste parsing.
        """
        r = run(TOYMODEL_JS + """
const pr = T.prior([toyDraftA], toyModel, C.defaultLeague());
const ps = T.positionShare(pr, [toyDraftA]);
return ps;
""")
        # QB: 32/164, RB: 77/164, WR: 45/164, TE: 10/164
        self.assertAlmostEqual(r["pos"]["QB"]["room"], 32 / 164, places=12)
        self.assertAlmostEqual(r["pos"]["RB"]["room"], 77 / 164, places=12)
        self.assertAlmostEqual(r["pos"]["WR"]["room"], 45 / 164, places=12)
        self.assertAlmostEqual(r["pos"]["TE"]["room"], 10 / 164, places=12)
        # QB: 30/153, RB: 70/153, WR: 45/153, TE: 8/153
        self.assertAlmostEqual(r["pos"]["QB"]["market"], 30 / 153, places=12)
        self.assertAlmostEqual(r["pos"]["RB"]["market"], 70 / 153, places=12)
        self.assertAlmostEqual(r["pos"]["WR"]["market"], 45 / 153, places=12)
        self.assertAlmostEqual(r["pos"]["TE"]["market"],  8 / 153, places=12)
        # single draft: per is empty
        self.assertEqual(r["per"], [])

    def test_hand_computed_with_keepers_different_budget(self):
        """Literal shares with a keeper holding a rank slot and a past budget different from the league's.

        Draft object built directly (bypassing readPast). See TOYMODEL_JS comment for derivation.
        Room shares (scale cancels): QB=32/120, RB=33/120, WR=45/120, TE=10/120.
        Market shares: QB=30/113, RB=30/113 (rank 1 slot skipped), WR=45/113, TE=8/113.
        A build that ignores the keeper slot uses RB market 40+20=60, giving RB=60/143 ≠ 30/113.
        """
        r = run(TOYMODEL_JS + """
const drafts = T.normalizeDrafts([toyDraftK]);
const pr = T.prior(drafts, toyModel, C.defaultLeague());
const ps = T.positionShare(pr, drafts);
return ps;
""")
        # room shares (scale cancels): QB=32/120, RB=33/120, WR=45/120, TE=10/120
        self.assertAlmostEqual(r["pos"]["QB"]["room"], 32 / 120, places=10)
        self.assertAlmostEqual(r["pos"]["RB"]["room"], 33 / 120, places=10)
        self.assertAlmostEqual(r["pos"]["WR"]["room"], 45 / 120, places=10)
        self.assertAlmostEqual(r["pos"]["TE"]["room"], 10 / 120, places=10)
        # market shares: QB=30/113, RB=30/113 (slot 1 skipped), WR=45/113, TE=8/113
        self.assertAlmostEqual(r["pos"]["QB"]["market"], 30 / 113, places=10)
        self.assertAlmostEqual(r["pos"]["RB"]["market"], 30 / 113, places=10)
        self.assertAlmostEqual(r["pos"]["WR"]["market"], 45 / 113, places=10)
        self.assertAlmostEqual(r["pos"]["TE"]["market"],  8 / 113, places=10)

    def test_zero_total_and_zero_position_returns_null(self):
        """Null, never 0, when no sale was compared — across all positions or at one position."""
        # Case 1: no market prices at all -> every position null
        r1 = run("""
const noMkt = Object.assign({}, model, { prices: { market: {} } });
const pr = T.prior([uso.draft], noMkt, C.defaultLeague());
const ps = T.positionShare(pr, [uso.draft]);
return ps.pos;
""")
        for pos in ["QB", "RB", "WR", "TE"]:
            with self.subTest(case="no market", pos=pos):
                self.assertIsNone(r1[pos]["room"])
                self.assertIsNone(r1[pos]["market"])

        # Case 2: draft has no QB sales -> QB is null, others are non-null
        r2 = run(TOYMODEL_JS + """
// Draft with no QB sales; RB/WR/TE have sales (direct object, no readPast)
const noQbDraft = { label: 'NoQB', budget: 200, QB: [], RB: [44, 22, 11], WR: [33, 12], TE: [10] };
const pr = T.prior([noQbDraft], toyModel, C.defaultLeague());
const ps = T.positionShare(pr, [noQbDraft]);
return ps.pos;
""")
        with self.subTest(case="no QB sales"):
            self.assertIsNone(r2["QB"]["room"])
            self.assertIsNone(r2["QB"]["market"])
            self.assertIsNotNone(r2["RB"]["room"])
            self.assertIsNotNone(r2["WR"]["market"])

    def test_two_draft_per_draft_shares_different_mixes(self):
        """Per-draft shares are labelled correctly and differ when drafts have different position mixes.

        Draft A: QB $24+$8=32, RB $44+$22+$11=77, WR $33+$12=45, TE $10; total=164
          QB per = 32/164, RB per = 77/164
        Draft B: QB $12+$4=16, RB $44+$22=66, WR $33+$12=45, TE $10; total=137
          QB per = 16/137, RB per = 66/137
        These are clearly different; a swapped or pooled implementation would not match.
        Draft objects built directly (not via readPast).
        """
        r = run(TOYMODEL_JS + """
const drafts = T.normalizeDrafts([toyDraftA, toyDraftB]);
const pr = T.prior(drafts, toyModel, C.defaultLeague());
const ps = T.positionShare(pr, drafts);
return { per: ps.per };
""")
        self.assertEqual(len(r["per"]), 2)
        a, b = r["per"][0], r["per"][1]
        self.assertEqual(a["label"], "A")
        self.assertEqual(b["label"], "B")
        # Draft A: QB=32/164, RB=77/164
        self.assertAlmostEqual(a["pos"]["QB"], 32 / 164, places=12)
        self.assertAlmostEqual(a["pos"]["RB"], 77 / 164, places=12)
        # Draft B: QB=16/137, RB=66/137
        self.assertAlmostEqual(b["pos"]["QB"], 16 / 137, places=12)
        self.assertAlmostEqual(b["pos"]["RB"], 66 / 137, places=12)
        # They differ (different position mixes)
        self.assertNotAlmostEqual(a["pos"]["QB"], b["pos"]["QB"], places=4)
        self.assertNotAlmostEqual(a["pos"]["RB"], b["pos"]["RB"], places=4)

    def test_no_history_posshare_is_null(self):
        """With no past auction heat() returns null, so posShare is never computed."""
        r = run("return T.heat(C.newState(C.defaultLeague()), model, C);")
        self.assertIsNone(r)

    def test_posshare_on_heat_does_not_alter_at_or_board(self):
        """posShare field on heat() does not change at() values or board numbers.

        With no live sales, heat = clamp(priorFactor) for each ranked player.
        Board independence is pinned by test_board_numbers_do_not_use_heat.
        at(key).heat == clamp(at(key).priorFactor) is pinned here with USO data.
        """
        r = run("""
const st = C.newState(C.defaultLeague()); st.tend = [uso.draft];
const h = T.heat(st, model, C);
// pick a QB at rank 1 (band 0 has prior data from USO)
const key = Object.keys(h.prior.rank).filter(k => model.pos[k] === 'QB')
  .sort((a, b) => h.prior.rank[a] - h.prior.rank[b])[0];
const a = h.at(key);
// board with tend == board without
const board1 = JSON.stringify(C.board(C.normalizeState(st), model).board);
const st2 = C.newState(C.defaultLeague()); // no tend
const board2 = JSON.stringify(C.board(C.normalizeState(st2), model).board);
return { posShareExists: 'posShare' in h, heat: a.heat, priorFactor: a.priorFactor, boardSame: board1 === board2 };
""")
        self.assertTrue(r["posShareExists"])
        self.assertTrue(r["boardSame"])
        # heat with no live sales: exactly clamp(priorFactor)
        expected = max(0.6, min(1.6, r["priorFactor"]))
        self.assertAlmostEqual(r["heat"], expected, places=12)


if __name__ == "__main__":
    unittest.main()
