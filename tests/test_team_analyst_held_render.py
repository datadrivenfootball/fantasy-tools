"""JEG-1862: the league table's analyst columns when analyst charts are on hold (two-of-three rule).

Live on 2026-12-05 (Week 13 transition): USA Today and FantasyPros were still on Week 12, so the week view dropped them
(getSourceInfo: unavailable) and only CBS Sports priced Week 13. ddf-league.js averaged all three charts regardless, so
every player's analyst average was null, every team's analyst lineup summed to 0.0*, and every 0 tied for rank 1, which
badged every team Strong.

The rule (Jeremy 2026-11-18, option A; find-engine.js and build-trade.js): the analyst charts average uses the analyst
charts that run this week when at least two of the three do; below two it is held. What we guard on team.html with the
seeded league, holding charts the way the page sees a hold (TradeValueCurveControls.getSourceInfo reports them
unavailable), at 1440x900:
- 1 of 3 (USA Today and FantasyPros held, and their values null on every row as the week view serves them): every
  analyst cell reads "Held" with no tier badge and no bar, no analyst cell reads 0.0 or Strong, leagueTable() gives null
  values, ranks and tiers there, the DDF columns keep their tiers, the note names both held charts and says the columns
  are held, the team line does not quote an analyst rank, the Analyst premium card says the charts are held (not "None of
  your players..."), and the zero-price notice is hidden;
- a column with no value (all three charts run but every analyst value is null): every team's analyst value is 0 or
  null and none is ranked, tiered or badged;
- 2 of 3 (USA Today held), in a served week where all three charts price players: every team's analyst starter and
  roster value equals a two-chart average (CBS Sports and FantasyPros) computed in this test, each has a tier, and the
  note names USA Today and the two charts used. Skipped when no served week has all three charts.
Discrimination: on origin/main (all-three rule, 0 ranked) the 1-of-3 case reads "0.0*", the no-value column ranks every
team 1st (Strong), and the 2-of-3 case shows the three-chart average (each test fails).
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_team_engine_parity import READY, _browser, _open, seeded_league

SETTINGS = {"scoring": "ppr", "teams": 12, "superflex": False}

# Report the given charts unavailable (what the page reads for a chart on hold), give the nulled charts no value on any
# row (what the engine serves for a chart the week view drops), optionally move to a week, re-render.
HOLD = r"""([keys, nulled, week, settings]) => {
  const C = window.TradeValueCurveControls;
  if (!C.__orig) { C.__orig = C.getSourceInfo; C.__rows = C.getAllRows; }
  C.getSourceInfo = o => C.__orig(o).map(i => keys.includes(i.key) ? Object.assign({}, i, {available: false}) : i);
  C.getAllRows = o => C.__rows(o).map(r => {
    if (!nulled.length) return r;
    const values = Object.assign({}, r.values), estimated = Object.assign({}, r.estimated || {});
    nulled.forEach(k => { values[k] = null; delete estimated[k]; });
    return Object.assign({}, r, {values, estimated});
  });
  DDF.engine.applyVisit(Object.assign({}, settings, week ? {week} : {}));
  return true;
}"""

# A served week whose view prices all three analyst charts, or null.
FULL_WEEK = r"""() => {
  const ws = window.TradeValueCurveControls.getWeekState ? window.TradeValueCurveControls.getWeekState() : null;
  if (!ws || !ws.views) return null;
  const all = ['cbs', 'usatoday', 'fantasypros'];
  const hit = (ws.weeks || []).find(w => ws.views[w] && all.every(k => ws.views[w].sources.includes(k)));
  return hit === undefined ? null : hit;
}"""

READ = r"""() => {
  const rows = {};
  document.querySelectorAll('#league-rows tr[data-team]').forEach(tr => {
    const td = [...tr.cells];
    const cell = c => ({text: c.querySelector('.cell > span').textContent.replace('*', '').trim(),
      tier: c.querySelector('.tier') ? c.querySelector('.tier').textContent.trim() : null, bar: !!c.querySelector('.vbar')});
    rows[td[0].childNodes[0].textContent.trim()] = {starter: cell(td[1]), analystStarter: cell(td[2]), roster: cell(td[3]), analystRoster: cell(td[4])};
  });
  const note = document.getElementById('cmp-held');
  const table = DDF.league.leagueTable().map(r => ({name: r.name, analystStarter: r.analystStarter, analystRoster: r.analystRoster,
    ranks: [r.ranks.analystStarter, r.ranks.analystRoster], tiers: [r.tiers.analystStarter, r.tiers.analystRoster]}));
  const premium = [...document.querySelectorAll('#take-areas > div')].find(d => d.querySelector('h3').textContent.trim() === 'Analyst premium');
  const zero = document.getElementById('analyst-zero');
  return {rows, table, note: note && !note.hidden ? note.textContent.trim() : '',
    context: document.getElementById('team-context').textContent.trim(),
    premium: premium ? premium.querySelector('p').textContent.trim() : null, zeroNotice: !!zero && !zero.hidden};
}"""

# Independent two-chart oracle: engine rows, this test's own average (not withChartAverage), finder lineupValue.
ORACLE = r"""([league, keys]) => {
  const F = window.TradeValueFinder, C = window.TradeValueCurveControls;
  const finite = v => typeof v === 'number' && isFinite(v), fx = v => finite(v) ? v.toFixed(1) : '—';
  const POS = ['QB', 'RB', 'WR', 'TE'];
  const rows = C.getAllRows().filter(r => POS.includes(r.pos));
  const byKey = new Map(rows.map(r => [String(r.player_key), r]));
  const shape = C.getRosterShape();
  const CH = ['cbs', 'usatoday', 'fantasypros', 'fantasycalc'];
  const avg = got => got.map(r => {
    const est = r.estimated || {}, v = Object.assign({}, r.values);
    CH.forEach(k => { if (est[k]) v[k] = 0; });   // JEG-1393 d4: a fill-in estimate counts as 0
    const vals = keys.map(k => v[k]);
    v.chart_avg = vals.every(finite) ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
    return Object.assign({}, r, {values: v});
  });
  const out = {};
  league.teams.forEach(t => {
    const got = [];
    t.players.forEach(e => {
      let r = e.key ? byKey.get(String(e.key)) : null;
      if (!r && e.name) r = F.matchNames([{name: e.name, pos: e.pos || ''}], rows).matched[0] || null;
      if (r && !got.includes(r)) got.push(r);
    });
    if (!got.length) return;
    const A = F.lineupValue(avg(got), shape, 'chart_avg');
    out[t.name] = [fx(A.starterValue), fx(A.total)];
  });
  return out;
}"""


def _run(case):
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
    if not (DIST / "team.html").exists():
        raise _render_env.unavailable("dist/team.html is not built")
    league = seeded_league()
    with serve(DIST) as base, sync_playwright() as pw:
        browser = _browser(pw)
        try:
            page, errors = _open(browser, base, "team.html", league)
            page.wait_for_function(READY, timeout=30000)
            result = case(page, league)
            return result, errors
        finally:
            browser.close()


class TeamAnalystHeldTest(unittest.TestCase):
    def test_one_of_three_is_held_not_zero_strong(self):
        def case(page, league):
            page.evaluate(HOLD, [["usatoday", "fantasypros"], ["usatoday", "fantasypros"], None, SETTINGS])
            return page.evaluate(READ)

        got, errors = _run(case)
        self.assertEqual(errors, [])
        self.assertGreaterEqual(len(got["rows"]), 10, got["rows"])
        for name, row in got["rows"].items():
            for col in ("analystStarter", "analystRoster"):
                c = row[col]
                self.assertNotEqual(c["text"], "0.0", f"{name} {col}: a held average shows as 0.0")
                self.assertNotEqual(c["tier"], "Strong", f"{name} {col}: Strong badge on a held average")
                self.assertEqual((c["text"], c["tier"], c["bar"]), ("Held", None, False), f"{name} {col}: {c}")
            for col in ("starter", "roster"):
                self.assertIn(row[col]["tier"], ("Strong", "Average", "Weak"), f"{name} {col}: DDF column lost its tier")
        for r in got["table"]:
            self.assertEqual((r["analystStarter"], r["analystRoster"], r["ranks"], r["tiers"]), (None, None, [None, None], [None, None]), r)
        self.assertIn("USA Today and FantasyPros are on hold this week", got["note"])
        self.assertIn("analyst columns are held", got["note"])
        self.assertNotIn("in starter value on the analyst charts", got["context"])
        self.assertEqual(got["premium"], "The analyst charts are held this week, so analyst premium can't be judged.")
        self.assertFalse(got["zeroNotice"], "the zero-price notice shows on a held column")

    def test_column_with_no_value_is_never_ranked(self):
        # Every analyst chart runs (none held) but prices nobody: each team's analyst lineup is 0 or null. A column with
        # no value at all is not judged: no rank, no tier, no badge (JEG-1862; it ranked every team 1st, Strong).
        def case(page, league):
            page.evaluate(HOLD, [[], ["cbs", "usatoday", "fantasypros"], None, SETTINGS])
            return page.evaluate(READ)

        got, errors = _run(case)
        self.assertEqual(errors, [])
        self.assertGreaterEqual(len(got["table"]), 10, got["table"])
        for r in got["table"]:
            for v in (r["analystStarter"], r["analystRoster"]):
                self.assertTrue(v is None or v == 0, f"{r['name']}: analyst value {v} with every chart value null")
            self.assertEqual((r["ranks"], r["tiers"]), ([None, None], [None, None]), f"{r['name']}: a column of 0/null was ranked")
        for name, row in got["rows"].items():
            for col in ("analystStarter", "analystRoster"):
                self.assertIsNone(row[col]["tier"], f"{name} {col}: badge on a column with no value")
            self.assertIn(row["starter"]["tier"], ("Strong", "Average", "Weak"), f"{name}: DDF column lost its tier")

    def test_two_of_three_uses_the_two_charts(self):
        def case(page, league):
            week = page.evaluate(FULL_WEEK)
            if week is None:
                return None
            page.evaluate(HOLD, [["usatoday"], [], week, SETTINGS])
            return {"week": week, "read": page.evaluate(READ), "want": page.evaluate(ORACLE, [league, ["cbs", "fantasypros"]])}

        got, errors = _run(case)
        if got is None:
            raise unittest.SkipTest("no served week prices all three analyst charts")
        self.assertEqual(errors, [])
        read, want = got["read"], got["want"]
        self.assertEqual(set(read["rows"]), set(want))
        for name, (starter, roster) in want.items():
            row = read["rows"][name]
            self.assertEqual((row["analystStarter"]["text"], row["analystRoster"]["text"]), (starter, roster), f"week {got['week']} {name}")
            for col in ("analystStarter", "analystRoster"):
                self.assertIn(row[col]["tier"], ("Strong", "Average", "Weak"), f"{name} {col}")
        self.assertTrue(any(r["analystStarter"] for r in read["table"]))
        self.assertEqual(read["note"], "USA Today is on hold this week, so the analyst columns use CBS Sports and FantasyPros.")


if __name__ == "__main__":
    unittest.main()
