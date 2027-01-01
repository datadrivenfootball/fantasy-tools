"""Extra backups lose bench value by expected starts in snake drafts (JEG-1990): app/draft under Node.

Jeremy, 2026-12-18 ("A"): the k-th backup's bench factor = 0.5 x his weekly start chance relative to the 1st
backup. Jeremy, 2026-12-23 ("A"): snake drafts only; auctions keep the flat 0.5. Our team only. Method:
docs/research/jeg1990-backup-bench-value.md; rule: docs/draft-tool/snake.md.

Gates covered here:
- snake: with real picks, our 2nd backup QB gets a lower need than the 1st, and the score uses it;
- the factors match the research table, recomputed here in Python (math.comb), and count FLEX and SUPERFLEX;
- without league slots or bench counts the snake score keeps the flat 0.5, and rivals' chances never move;
- auction: board, roster value, buy limit and push floors stay at the flat 0.5 with bench counts in the state.
"""
from __future__ import annotations

import math
import unittest

from tests.draft_app_fixture import bundle
from tests.test_draft_core import run

OUT = {"QB": 0.06, "RB": 0.14, "WR": 0.10, "TE": 0.10, "K": 0.02, "DST": 0.05}
FLEX = ("RB", "WR", "TE")

# A default 12-team league on the synthetic bundle. `buy(pos, n, team)` gives a team the n best players left at
# pos; `teams()` is the engine shape plus bench counts (players in BN slots), as the snake page has to pass it.
SETUP = """
const S = require('./app/draft/draft-snake.js');
const league = C.defaultLeague();
const model = C.buildModel(input.bundle, league, {}, LINEUP);
const st = C.newState(league); st.me = 0;
const buy = (pos, n, team) => { const taken = new Set(st.picks.map(p => p[0]));
  model.order.filter(k => model.pos[k] === pos && !taken.has(k)).slice(0, n).forEach(k => st.picks.push([k, team, 1])); };
const es = () => C.engineState(st, model, C.derive(st, model));
const teams = () => C.derive(st, model).teams.map(t => ({ id: t.id, budgetLeft: t.budgetLeft, open: t.open,
  bench: t.roster.filter(r => r.slot === 'BN').reduce((o, r) => (o[model.pos[r.key]] = (o[model.pos[r.key]] || 0) + 1, o), {}) }));
const noBench = ts => ts.map(({ bench, ...t }) => t);
const snake = (ts, slots) => S.recompute({ order: S.pickOrder(12, 15), me: 0, now: 97, teams: ts, slots, options: { top: 6 },
  players: S.playersFromModel(model, C.derive(st, model).available) });
const needs = r => r.recs.reduce((o, c) => { if (!(c.pos in o)) o[c.pos] = c.myNeed; return o; }, {});
"""


def js(body: str):
    return run(SETUP + body, {"bundle": bundle()})


def share(slots, pos, k):
    s = slots.get(pos, 0) + (slots.get("FLEX", 0) if pos in FLEX else 0) + (slots.get("SUPERFLEX", 0) if pos == "QB" else 0)
    q = OUT[pos] + 1 / 17

    def tail(n, k):
        return sum(math.comb(n, i) * q**i * (1 - q) ** (n - i) for i in range(k, n + 1))

    return tail(s + k - 1, k) / tail(s, 1)


class Snake(unittest.TestCase):
    def test_second_backup_qb_needs_less_than_the_first(self):
        """Fails on main: every backup QB kept 0.5."""
        out = js("""
const rows = [];
for (let i = 0; i < 4; i += 1) { rows.push(needs(snake(teams(), league.slots)).QB); buy('QB', 1, 0); }
return rows;""")
        starter, first, second, third = out
        self.assertEqual((starter, first), (1, 0.5))
        self.assertLess(second, first)
        self.assertAlmostEqual(second, 0.0594, places=4)
        self.assertLess(third, second)

    def test_score_is_need_times_wait_cost(self):
        out = js("""
buy('QB', 3, 0); buy('RB', 5, 0);
return snake(teams(), league.slots).recs.map(c => [c.pos, c.score, c.myNeed * (c.value - c.waitValue), c.myNeed]);""")
        seen = {pos: need for pos, _, _, need in out}
        self.assertAlmostEqual(seen["QB"], 0.007, places=3)
        self.assertAlmostEqual(seen["RB"], 0.059, places=3)
        self.assertEqual(seen["WR"], 1)
        for _, score, want, _ in out:
            self.assertAlmostEqual(score, want)

    def test_flex_holder_is_not_a_backup(self):
        """3 RBs fill RB, RB, FLEX: the 4th is the first backup, the 5th the second."""
        out = js("""
const seen = [];
for (let i = 0; i < 5; i += 1) { buy('RB', 1, 0); const t = teams()[0]; seen.push([t.bench.RB || 0, S.ourNeedFactor(t, 'RB', league.slots, 0.5)]); }
return seen;""")
        self.assertEqual([b for b, _ in out], [0, 0, 0, 1, 2])
        for (_, need), want in zip(out, [1, 1, 0.5, 0.184, 0.059]):
            self.assertAlmostEqual(need, want, places=3)

    def test_flat_half_without_slots_or_bench(self):
        out = js("""
buy('QB', 3, 0); buy('RB', 5, 0);
return [needs(snake(teams())), needs(snake(noBench(teams()), league.slots))];""")
        for old in out:
            self.assertEqual((old["QB"], old["RB"]), (0.5, 0.5))

    def test_rival_chances_do_not_move(self):
        """Rivals hold backup QBs too: P(gone) and rival need are the same with and without the decay."""
        out = js("""
for (let t = 0; t < 12; t += 1) { buy('QB', t < 2 ? 3 : 2, t); buy('RB', 5, t); }
const rows = r => JSON.stringify(r.rows);
return { same: rows(snake(teams(), league.slots)) === rows(snake(noBench(teams()))), bench: teams()[1].bench.QB,
  qb: snake(teams(), league.slots).rows.find(r => r.pos === 'QB').need };""")
        self.assertTrue(out["same"])
        self.assertEqual(out["bench"], 2)
        self.assertAlmostEqual(out["qb"], 0.6)


class Factor(unittest.TestCase):
    def test_matches_the_research_table(self):
        slots = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 0, "K": 1, "DST": 1, "BN": 6}
        table = {"QB": (0.059, 0.007), "RB": (0.184, 0.059), "WR": (0.150, 0.038), "TE": (0.116, 0.024),
                 "K": (0.039, 0.003), "DST": (0.054, 0.006)}
        got = run("return input.pos.map(p => [1, 2, 3].map(k => 0.5 * require('./app/draft/draft-snake.js').backupStartShare(input.slots, p, k)));",
                  {"slots": slots, "pos": list(table)})
        for (pos, (second, third)), row in zip(table.items(), got):
            self.assertEqual(row[0], 0.5, pos)
            self.assertAlmostEqual(row[1], second, delta=0.00051, msg=pos)
            self.assertAlmostEqual(row[2], third, delta=0.00051, msg=pos)

    def test_other_leagues_against_python(self):
        """SUPERFLEX counts for QB only, FLEX for RB/WR/TE."""
        for slots in ({"QB": 1, "RB": 2, "WR": 3, "TE": 1, "FLEX": 2, "SUPERFLEX": 1, "K": 1, "DST": 1, "BN": 7},
                      {"QB": 2, "RB": 1, "WR": 1, "TE": 2, "FLEX": 0, "SUPERFLEX": 0, "K": 1, "DST": 1, "BN": 9}):
            got = run("return input.pos.map(p => [1, 2, 3, 4, 5, 6].map(k => require('./app/draft/draft-snake.js').backupStartShare(input.slots, p, k)));",
                      {"slots": slots, "pos": list(OUT)})
            for pos, row in zip(OUT, got):
                for k, v in enumerate(row, 1):
                    self.assertAlmostEqual(v, share(slots, pos, k), places=9, msg=f"{pos} {k}")
                self.assertEqual(row, sorted(row, reverse=True))

    def test_no_starting_slot_stays_finite(self):
        got = run("return ['K', 'QB', 'IDP'].map(p => [1, 2, 3].map(k => require('./app/draft/draft-snake.js').backupStartShare({ BN: 5 }, p, k)));")
        for row in got:
            self.assertEqual(row[0], 1)
            self.assertTrue(all(v is not None and 0 <= v <= 1 for v in row), row)


class AuctionUnchanged(unittest.TestCase):
    def test_bench_counts_do_not_move_the_auction(self):
        """Jeremy, 2026-12-23: auctions keep the flat 0.5, even for a 4th backup and with bench counts in the state."""
        out = js("""
buy('QB', 4, 0); buy('RB', 5, 0); for (let t = 1; t < 12; t += 1) buy('QB', 3, t);
const plain = es(), s = { ...plain, teams: teams() }, me = s.teams[0];
const bad = [];
let benchOnly = 0;
E.board(s).rows.forEach(r => {
  const need = E.needFactor(me, r.pos, { benchNeed: 0.5 });
  if (need === 0.5) benchOnly += 1;
  const v = r.oursInflated == null ? 0 : r.oursInflated * need;
  const buyLimit = Math.max(0, Math.min(r.walkAway, Math.floor(v + 1e-9)));
  const model = E.opponentModel(s, r.key), rv = E.rosterValue(s, r.key, model);
  if (r.rosterValue !== v || r.buyLimit !== buyLimit || rv.value !== v || rv.buyLimit !== buyLimit) bad.push(r.key);
});
const all = x => JSON.stringify([E.board(x), x.available.map(k => E.pushFloors(x, k)), E.nominationPlays(x), E.opponentBoard(x)]);
return { bad, benchOnly, bench: me.bench.QB, same: all(s) === all(plain) };""")
        self.assertEqual(out["bad"], [])
        self.assertEqual(out["bench"], 3)
        self.assertGreater(out["benchOnly"], 20)
        self.assertTrue(out["same"])


if __name__ == "__main__":
    unittest.main()
