"""Extra backups lose bench value by expected starts (JEG-1990): app/draft under Node.

Jeremy, 2026-12-18 ("A"): the k-th backup's bench factor = 0.5 x his weekly start chance relative to the 1st
backup. Our team only. Method: docs/research/jeg1990-backup-bench-value.md; rule: docs/draft-tool/engine.md.

Gates covered here:
- real picks through DraftCore.board: our 2nd backup QB gets a lower need, roster value and buy limit than the 1st;
- the factors match the research table, recomputed here in Python (math.comb), and count FLEX and SUPERFLEX;
- rivals are unchanged: their need stays 0.6 for any backup, and bench counts do not move the opponent model;
- a state without bench counts (older callers, the simulator) prices every backup at 0.5, as before;
- the snake suggestion score uses the same factor; a sale still recomputes in under 200 ms.
"""
from __future__ import annotations

import math
import unittest

from tests.draft_app_fixture import bundle
from tests.test_draft_core import run

OUT = {"QB": 0.06, "RB": 0.14, "WR": 0.10, "TE": 0.10, "K": 0.02, "DST": 0.05}
FLEX = ("RB", "WR", "TE")

# A default 12-team league on the synthetic bundle. `buy(pos, n, team)` sells the n best players left at pos.
SETUP = """
const league = C.defaultLeague();
const model = C.buildModel(input.bundle, league, {}, LINEUP);
const st = C.newState(league); st.me = 0;
const buy = (pos, n, team) => { const taken = new Set(st.picks.map(p => p[0]));
  model.order.filter(k => model.pos[k] === pos && !taken.has(k)).slice(0, n).forEach(k => st.picks.push([k, team, 1])); };
const es = () => C.engineState(st, model, C.derive(st, model));
const noBench = s => ({ ...s, teams: s.teams.map(({ bench, ...t }) => t) });
"""


def js(body: str):
    return run(SETUP + body, {"bundle": bundle()})


def share(slots, pos, k):
    s = slots.get(pos, 0) + (slots.get("FLEX", 0) if pos in FLEX else 0) + (slots.get("SUPERFLEX", 0) if pos == "QB" else 0)
    q = OUT[pos] + 1 / 17

    def tail(n, k):
        return sum(math.comb(n, i) * q**i * (1 - q) ** (n - i) for i in range(k, n + 1))

    return tail(s + k - 1, k) / tail(s, 1)


class LiveBoard(unittest.TestCase):
    def test_second_backup_qb_is_worth_less_than_the_first(self):
        """Fails on main: every backup QB kept 0.5."""
        out = js("""
const key = model.order.filter(k => model.pos[k] === 'QB')[4];
const at = () => { const r = C.board(st, model).rows[key]; return { need: r.rosterValue / r.oursInflated, buy: r.buyLimit, value: r.rosterValue }; };
const rows = [at()];
for (let i = 0; i < 3; i += 1) { buy('QB', 1, 0); rows.push(at()); }
return rows;""")
        starter, first, second, third = out
        self.assertAlmostEqual(starter["need"], 1)
        self.assertAlmostEqual(first["need"], 0.5)
        self.assertLess(second["need"], first["need"])
        self.assertAlmostEqual(second["need"], 0.0594, places=4)
        self.assertLess(third["need"], second["need"])
        self.assertLess(second["buy"], first["buy"])

    def test_push_floors_and_board_agree(self):
        out = js("""
buy('QB', 3, 0); buy('RB', 5, 0);
const s = es(), b = C.board(st, model);
return s.available.filter(k => model.prices.ours[k] > 0).map(k => [E.pushFloors(s, k).rosterValue, b.rows[k].rosterValue]);""")
        self.assertGreater(len(out), 50)
        for a, b in out:
            self.assertAlmostEqual(a, b)

    def test_flex_holder_is_not_a_backup(self):
        """3 RBs fill RB, RB, FLEX: the 4th is the first backup, the 5th the second."""
        out = js("""
const seen = [];
for (let i = 0; i < 5; i += 1) { buy('RB', 1, 0); const t = es().teams[0]; seen.push([t.bench.RB || 0, E.ourNeedFactor(t, 'RB', league.slots, 0.5)]); }
return seen;""")
        self.assertEqual([b for b, _ in out], [0, 0, 0, 1, 2])
        for (_, need), want in zip(out, [1, 1, 0.5, 0.184, 0.059]):
            self.assertAlmostEqual(need, want, places=3)

    def test_a_sale_recomputes_under_200_ms(self):
        out = js("""
for (let t = 0; t < 12; t += 1) { buy('QB', 3, t); buy('RB', 5, t); }
let max = 0;
for (let i = 0; i < 20; i += 1) { buy('WR', 1, i % 12); const c = process.cpuUsage(); C.board(st, model); const d = process.cpuUsage(c); max = Math.max(max, (d.user + d.system) / 1000); }
return max;""")
        self.assertLess(out, 200)


class Factor(unittest.TestCase):
    def test_matches_the_research_table(self):
        slots = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 0, "K": 1, "DST": 1, "BN": 6}
        table = {"QB": (0.059, 0.007), "RB": (0.184, 0.059), "WR": (0.150, 0.038), "TE": (0.116, 0.024),
                 "K": (0.039, 0.003), "DST": (0.054, 0.006)}
        got = run("return input.pos.map(p => [1, 2, 3].map(k => 0.5 * E.backupStartShare(input.slots, p, k)));",
                  {"slots": slots, "pos": list(table)})
        for (pos, (second, third)), row in zip(table.items(), got):
            self.assertEqual(row[0], 0.5, pos)
            self.assertAlmostEqual(row[1], second, delta=0.00051, msg=pos)
            self.assertAlmostEqual(row[2], third, delta=0.00051, msg=pos)

    def test_other_leagues_against_python(self):
        """SUPERFLEX counts for QB only, FLEX for RB/WR/TE."""
        for slots in ({"QB": 1, "RB": 2, "WR": 3, "TE": 1, "FLEX": 2, "SUPERFLEX": 1, "K": 1, "DST": 1, "BN": 7},
                      {"QB": 2, "RB": 1, "WR": 1, "TE": 2, "FLEX": 0, "SUPERFLEX": 0, "K": 1, "DST": 1, "BN": 9}):
            got = run("return input.pos.map(p => [1, 2, 3, 4, 5, 6].map(k => E.backupStartShare(input.slots, p, k)));",
                      {"slots": slots, "pos": list(OUT)})
            for pos, row in zip(OUT, got):
                for k, v in enumerate(row, 1):
                    self.assertAlmostEqual(v, share(slots, pos, k), places=9, msg=f"{pos} {k}")
                self.assertEqual(row, sorted(row, reverse=True))

    def test_no_starting_slot_stays_finite(self):
        got = run("return ['K', 'QB', 'IDP'].map(p => [1, 2, 3].map(k => E.backupStartShare({ BN: 5 }, p, k)));")
        for row in got:
            self.assertEqual(row[0], 1)
            self.assertTrue(all(v is not None and 0 <= v <= 1 for v in row), row)


class Unchanged(unittest.TestCase):
    def test_rival_values_do_not_move(self):
        """A rival with 3 QBs still needs a QB at 0.6, and no bench count moves any rival estimate."""
        out = js("""
buy('QB', 3, 0); for (let t = 1; t < 12; t += 1) { buy('QB', 3, t); buy('RB', 5, t); }
const s = es(), key = s.available.find(k => model.pos[k] === 'QB');
const all = x => x.available.map(k => { const m = E.opponentModel(x, k); return [m.w1, m.w2, m.clearing, m.rivals]; });
return { bench: s.teams[1].bench.QB, needs: E.opponentModel(s, key).rivals.map(r => r.need),
  same: JSON.stringify(all(s)) === JSON.stringify(all(noBench(s))) };""")
        self.assertEqual(out["bench"], 2)
        self.assertEqual(out["needs"], [0.6] * 11)
        self.assertTrue(out["same"])

    def test_no_bench_counts_keeps_the_old_rule(self):
        """Older callers and the simulator pass no bench counts: our value is price x needFactor at 0.5, everywhere."""
        out = js("""
buy('QB', 4, 0); buy('RB', 5, 0);
const s = noBench(es()), me = s.teams[0];
const bad = [];
let benchOnly = 0;
E.board(s).rows.forEach(r => {
  const need = E.needFactor(me, r.pos, { benchNeed: 0.5 });
  if (need === 0.5) benchOnly += 1;
  const v = r.oursInflated == null ? 0 : r.oursInflated * need;
  const buyLimit = Math.max(0, Math.min(r.walkAway, Math.floor(v + 1e-9)));
  if (r.rosterValue !== v || r.buyLimit !== buyLimit || E.pushFloors(s, r.key).rosterValue !== v) bad.push(r.key);
});
return { bad, benchOnly };""")
        self.assertEqual(out["bad"], [])
        self.assertGreater(out["benchOnly"], 20)


class Snake(unittest.TestCase):
    def test_score_uses_the_decay_when_slots_and_bench_are_given(self):
        out = js("""
const S = require('./app/draft/draft-snake.js');
buy('QB', 3, 0); buy('RB', 5, 0);
const s = es(), order = S.pickOrder(12, 15);
const call = (teams, slots) => S.recompute({ order, me: 0, now: 97, teams, slots, options: { top: 6 },
  players: S.playersFromModel(model, s.available) }).recs.reduce((o, c) => { if (!(c.pos in o)) o[c.pos] = c.myNeed; return o; }, {});
return { decay: call(s.teams, league.slots), noSlots: call(s.teams), noBench: call(noBench(s).teams, league.slots) };""")
        self.assertAlmostEqual(out["decay"]["QB"], 0.5 * 0.0139, places=3)
        self.assertAlmostEqual(out["decay"]["RB"], 0.059, places=3)
        for old in (out["noSlots"], out["noBench"]):
            self.assertEqual((old["QB"], old["RB"]), (0.5, 0.5))
        self.assertEqual(out["decay"]["WR"], 1)


if __name__ == "__main__":
    unittest.main()
