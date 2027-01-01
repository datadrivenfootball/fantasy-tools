"""JEG-1862: team.html's Starter Analyst and Roster Analyst columns show only when the analyst average exists.

Jeremy, 2026-12-23: "starter analyst is at 0 at this point in the season here, as is roster analyst. These should be
hidden when the data isn't available". Before, ddf-league.js averaged all three analyst charts, so with any one on an
older week every player's average was null, every analyst lineup summed to 0.0 and every team tied 1st (Strong).

The rule (Jeremy 2026-11-18, option A): the average uses the analyst charts that are current when at least two of the
three are. Each case sets which charts are current itself (getSourceInfo availability, plus a made-up value per current
chart on every row and null on the others, as the week view serves them), so the result does not depend on the data week.
- 0 and 1 of 3: no analyst header, sort button or cell; no "analyst" text in the league section, the team line, an
  opponent's overview or the takeaway cards; the zero-price notice is hidden; leagueTable() gives null values, ranks and
  tiers there; the DDF columns are what they are with the columns shown; at phone width the table does not scroll.
- 2 and 3 of 3: all five columns, each analyst figure equal to the average of the current charts computed here, with a
  tier; the sentences quote the analyst rank.
- A team with no priced player: no Analyst premium card below two current charts either.
- One page: a sort on STARTER ANALYST goes back to the default order when the column goes, and the columns come back.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_team_engine_parity import READY, _browser, _open, seeded_league

SETTINGS = {"scoring": "ppr", "teams": 12, "superflex": False}
ALL = ["cbs", "usatoday", "fantasypros"]

SET_CURRENT = r"""([current, settings]) => {
  const C = window.TradeValueCurveControls;
  if (!C.__orig) { C.__orig = C.getSourceInfo; C.__rows = C.getAllRows; }
  const ALL = ['cbs', 'usatoday', 'fantasypros'], FACTOR = {cbs: 0.8, usatoday: 1.0, fantasypros: 1.3};
  C.getSourceInfo = o => {
    const info = C.__orig(o).filter(i => !ALL.includes(i.key));
    return info.concat(ALL.map(key => ({key, available: current.includes(key)})));
  };
  C.getAllRows = o => C.__rows(o).map(r => {
    const values = Object.assign({}, r.values), estimated = Object.assign({}, r.estimated || {});
    ALL.forEach(k => {
      const v = values.ddf_value;
      values[k] = current.includes(k) && Number.isFinite(v) ? v * FACTOR[k] : null;
      delete estimated[k];
    });
    return Object.assign({}, r, {values, estimated});
  });
  DDF.engine.applyVisit(settings);
  return true;
}"""

READ = r"""() => {
  const shown = el => !!el && el.getClientRects().length > 0;
  const heads = [...document.querySelectorAll('.team-table thead th')].filter(shown).map(th => th.querySelector('button').dataset.sort);
  const rows = {}, order = [];
  document.querySelectorAll('#league-rows tr[data-team]').forEach(tr => {
    const td = [...tr.cells].filter(shown), name = td[0].childNodes[0].textContent.trim();
    order.push(name);
    rows[name] = {cells: td.length};
    heads.slice(1).forEach((k, i) => {
      const c = td[i + 1];
      rows[name][k] = c ? [c.querySelector('.cell > span').textContent.replace('*', '').trim(),
        c.querySelector('.tier') ? c.querySelector('.tier').textContent.trim() : null, !!c.querySelector('.vbar')] : null;
    });
  });
  const wrap = document.querySelector('.team-table .table-wrap');
  return {heads, rows, order,
    league: document.getElementById('league').innerText, context: document.getElementById('team-context').innerText,
    overview: document.getElementById('team-overview').innerText, cards: document.getElementById('take-areas').innerText,
    zero: shown(document.getElementById('analyst-zero')), sortStatus: document.getElementById('sort-status').textContent,
    sorted: [...document.querySelectorAll('.team-table thead th')].map(th => th.getAttribute('aria-sort')),
    table: DDF.league.leagueTable().map(r => [r.analystStarter, r.analystRoster, r.ranks.analystStarter, r.ranks.analystRoster,
      r.tiers.analystStarter, r.tiers.analystRoster]),
    scrolls: wrap.scrollWidth - wrap.clientWidth,
    broken: [...document.querySelectorAll('#league-rows td.number .cell > span')].filter(s => s.getClientRects().length > 1
      || s.offsetHeight > 1.6 * parseFloat(getComputedStyle(s).lineHeight || 20)).length};
}"""

# The expected analyst figures: this test's own average of the current charts on the rows the page holds.
ORACLE = r"""([league, current]) => {
  const F = window.TradeValueFinder, C = window.TradeValueCurveControls;
  const rows = C.getAllRows().filter(r => ['QB', 'RB', 'WR', 'TE'].includes(r.pos));
  const byKey = new Map(rows.map(r => [String(r.player_key), r]));
  const out = {};
  league.teams.forEach(t => {
    const got = [];
    t.players.forEach(e => {
      let r = e.key ? byKey.get(String(e.key)) : null;
      if (!r && e.name) r = F.matchNames([{name: e.name, pos: e.pos || ''}], rows).matched[0] || null;
      if (r && !got.includes(r)) got.push(r);
    });
    const avg = got.map(r => {
      const vals = current.map(k => r.values[k]);
      return Object.assign({}, r, {values: Object.assign({}, r.values,
        {avg: vals.every(Number.isFinite) ? vals.reduce((a, b) => a + b, 0) / vals.length : null})});
    });
    const L = F.lineupValue(avg, C.getRosterShape(), 'avg');
    out[t.name] = [L.starterValue.toFixed(1), L.total.toFixed(1)];
  });
  return out;
}"""


def _session(case, viewport=None, league=None):
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
    if not (DIST / "team.html").exists():
        raise _render_env.unavailable("dist/team.html is not built")
    league = league or seeded_league()
    with serve(DIST) as base, sync_playwright() as pw:
        browser = _browser(pw)
        try:
            page, errors = _open(browser, base, "team.html", league)
            if viewport:
                page.set_viewport_size(viewport)
            page.wait_for_function(READY, timeout=30000)
            result = case(page, league)
            return result, errors
        finally:
            browser.close()


def _read(page, current):
    page.evaluate(SET_CURRENT, [current, SETTINGS])
    page.wait_for_timeout(100)
    page.click("#league-rows tr[data-team='1']")
    return page.evaluate(READ)


def _ddf(state):
    return {name: (r["starter"], r["roster"]) for name, r in state["rows"].items()}


class TeamAnalystColumnsTest(unittest.TestCase):
    def _assert_hidden(self, got):
        self.assertEqual(got["heads"], ["name", "starter", "roster"])
        self.assertEqual(len(got["rows"]), 12)
        self.assertEqual({r["cells"] for r in got["rows"].values()}, {3})
        for part in ("league", "context", "overview", "cards"):
            self.assertNotIn("analyst", got[part].lower(), part)
        self.assertRegex(got["context"], r"in starter value on DDF\. The bars below")
        self.assertRegex(got["overview"], r"in starter value on DDF\.\n")
        self.assertIn("Bench depth", got["cards"])
        self.assertFalse(got["zero"], "zero-price notice shown with no analyst column")
        self.assertEqual(got["table"], [[None] * 6] * 12)

    def _assert_shown(self, got, want):
        self.assertEqual(got["heads"], ["name", "starter", "analystStarter", "roster", "analystRoster"])
        for name, row in got["rows"].items():
            self.assertEqual([row["analystStarter"][0], row["analystRoster"][0]], want[name], name)
            for key in ("analystStarter", "analystRoster"):
                self.assertIn(row[key][1], ("Strong", "Average", "Weak"), name)
                self.assertTrue(row[key][2], f"{name} {key}: no bar")
        self.assertIn("on the analyst charts", got["context"])
        self.assertIn("on the analyst charts", got["overview"])
        self.assertIn("Analyst premium", got["cards"])
        self.assertTrue(got["zero"])

    def test_fewer_than_two_current_hides_both_columns(self):
        def case(page, league):
            return [_read(page, cur) for cur in (ALL, [], ["cbs"])]

        (full, none, one), errors = _session(case)
        self.assertEqual(errors, [])
        for got in (none, one):
            self._assert_hidden(got)
            self.assertEqual(_ddf(got), _ddf(full))

    def test_no_premium_card_when_my_team_has_no_priced_player(self):
        league = seeded_league()
        league["teams"][0]["players"] = [p for p in league["teams"][0]["players"] if p["pos"] == "K"]

        def case(page, league):
            return [_read(page, cur) for cur in (ALL, [], ["cbs"])]

        (full, none, one), errors = _session(case, league=league)
        self.assertEqual(errors, [])
        self.assertIn("Analyst premium", full["cards"])
        for got in (none, one):
            self.assertIn("Bench depth", got["cards"])
            self.assertNotIn("analyst", got["cards"].lower())

    def test_two_or_three_current_show_the_columns(self):
        def case(page, league):
            out = []
            for current in (["cbs", "fantasypros"], ALL):
                got = _read(page, current)
                out.append((got, page.evaluate(ORACLE, [league, current])))
            return out

        states, errors = _session(case)
        self.assertEqual(errors, [])
        for got, want in states:
            self._assert_shown(got, want)

    def test_columns_go_and_come_back_and_a_hidden_sort_is_dropped(self):
        def case(page, league):
            default = _read(page, ALL)
            page.click("[data-sort='analystStarter']")
            ordered = page.evaluate(READ)
            return default, ordered, _read(page, ["cbs"]), _read(page, ALL)

        (default, ordered, held, back), errors = _session(case)
        self.assertEqual(errors, [])
        self.assertIn("Sorted by STARTER ANALYST", ordered["sortStatus"])
        self.assertEqual(held["sortStatus"], "")
        self.assertEqual(set(held["sorted"]), {"none"})
        self.assertEqual(held["order"], default["order"])
        self.assertEqual(back["heads"], default["heads"])
        self.assertEqual(back["rows"], default["rows"])
        self.assertEqual(back["order"], default["order"])

    def test_phone_width_with_columns_hidden_does_not_scroll(self):
        def case(page, league):
            return _read(page, ["cbs"])

        got, errors = _session(case, {"width": 375, "height": 812})
        self.assertEqual(errors, [])
        self._assert_hidden(got)
        self.assertLessEqual(got["scrolls"], 1)
        self.assertEqual(got["broken"], 0, "a value wraps inside its cell")


if __name__ == "__main__":
    unittest.main()
