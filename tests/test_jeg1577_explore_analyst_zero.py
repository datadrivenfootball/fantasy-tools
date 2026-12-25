"""JEG-1577 (Jeremy, 2026-11-08, "no price is an implied 0"): Pick players and Build a Trade count a fill-in estimate as 0.

When a current analyst chart does not price a player, the engine fills in an estimate (row.estimated[k]). That estimate
is not the chart's own number, so the chart counts 0 in his analyst average, as Team and Trading Partners already do.
The average still needs two of the three charts current (JEG-1868, JEG-2132).

Every case patches only the inputs: the chart numbers and estimate marks on the engine rows, and which charts
getSourceInfo reports as current. DDF.league.analystCharts and chartRows run for real. The expected averages are worked
out here in Python. A chart that is not current keeps a large number (HELD), so any use of it shows.
- one current chart estimated: that chart counts 0; all current charts estimated: 0.0, not a dash;
- a real price is unchanged; an estimate only on a chart that is not current changes nothing;
- a current chart with no value and no estimate (a real null) stays a dash; below two current charts, all dashes;
- the same player reads the same on Pick players and Build a Trade, and Team's ROSTER ANALYST is the sum of those;
- the analyst premium tag follows the average with the 0;
- the offer message still goes by what the charts list: "not every player listed", and no "add-in" for a player only
  because a chart leaves him out; the trade chart shows Analyst charts with the zero line.
Also: Learn's "Value above waivers" must not say top starters always have a higher DDF Value (false for most TE starters).
"""
from __future__ import annotations

import unittest
from decimal import ROUND_HALF_UP, Decimal

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_team_engine_parity import APPLY, READY, SETTINGS as PARITY_SETTINGS, _browser, seed_script, seeded_league

ROOT = DIST.parent
SETTINGS = {"scoring": "ppr", "teams": 12, "superflex": False}
ALL = ["cbs", "usatoday", "fantasypros"]
TWO = ["cbs", "fantasypros"]
FACTOR = {"cbs": 0.8, "usatoday": 1.0, "fantasypros": 1.3}
HELD = 999.0
NOISE_FLOOR = 2.0   # team-summary.js NOISE_FLOOR: the smallest gap that earns the analyst premium tag
ZERO_LINE = "A chart that doesn’t price a player counts them at zero."
BUILD_LINE = "A chart that doesn’t price a player counts him at zero."   # JEG-2187: Build a Trade changes after #2804

# cases: {player key: {ddf, est: [charts], none: [charts]}}; every other row gets ddf_value x FACTOR on each chart.
PATCH = r"""([current, cases, factor, held, settings]) => {
  const C = window.TradeValueCurveControls, ALL = Object.keys(factor);
  if (!C.__rows1577) { C.__rows1577 = C.getAllRows; C.__info1577 = C.getSourceInfo; }
  C.getSourceInfo = o => C.__info1577(o).filter(i => !ALL.includes(i.key))
    .concat(ALL.map(key => ({key, available: current.includes(key)})));
  C.getAllRows = o => C.__rows1577(o).map(r => {
    const c = cases[String(r.player_key)] || {}, values = {...r.values}, estimated = {...(r.estimated || {})};
    if (c.ddf !== undefined) values.ddf_value = c.ddf;
    ALL.forEach(k => {
      values[k] = (c.none || []).includes(k) ? null : current.includes(k) ? values.ddf_value * factor[k] : held;
      delete estimated[k];
      if ((c.est || []).includes(k)) estimated[k] = 'Estimated: this chart does not list him';
    });
    return {...r, values, estimated};
  });
  DDF.engine.applyVisit(settings);
}"""

NOTE = "() => { const n = document.getElementById('zero-note'); return n && n.getClientRects().length ? n.textContent.trim() : ''; }"
READ_EXPLORE = r"""() => Object.fromEntries([...document.querySelectorAll('#roster-rows tr.prow')].map(tr => [tr.dataset.key,
  {an: tr.querySelector('td.mkt').childNodes[0].textContent.trim(), premium: !!tr.querySelector('.prem')}]))"""
READ_BUILD = r"""() => Object.fromEntries(['give', 'get'].map(side => [side, Object.fromEntries(
  [...document.querySelectorAll('#' + side + '-picker tr[data-key]')].map(tr => [tr.dataset.key, tr.querySelectorAll('td.number')[1].textContent.trim()]))]))"""
READ_TEAM = r"""() => { const heads = [...document.querySelectorAll('.team-table thead th')].filter(th => !th.hidden)
    .map(th => th.querySelector('button').dataset.sort), i = heads.indexOf('analystRoster');
  const tr = [...document.querySelectorAll('#league-rows tr[data-team]')].find(x => x.cells[0].childNodes[0].textContent.trim() === 'My Squad');
  return i < 0 || !tr ? null : Number(tr.cells[i].querySelector('.cell > span').textContent.replace('*', '').trim()); }"""
DDF_VALUES = "() => Object.fromEntries(TradeValueCurveControls.getAllRows().map(r => [String(r.player_key), r.values.ddf_value]))"
OFFER = r"""() => ({shape: document.getElementById('offer-shape').textContent, message: document.getElementById('message').value,
  options: [...document.querySelectorAll('#styles button')].map(b => b.textContent), charts: document.getElementById('charts').textContent})"""


def my_keys(league: dict) -> list[str]:
    return [str(p["key"]) for p in league["teams"][league["me"]]["players"] if p.get("key")]


def cases_for(keys: list[str], current: list[str]) -> dict:
    """One player per case, on fixed DDF Values, so nothing depends on the week's data."""
    off = [k for k in ALL if k not in current]
    return {
        keys[0]: {"ddf": 50.0, "est": [current[0]]},                 # one current chart does not price him
        keys[1]: {"ddf": 70.0},                                      # priced by every current chart
        keys[2]: {"ddf": 40.0, "est": list(current)},                # no current chart prices him
        keys[3]: {"ddf": 30.0, "none": [current[0]]},                # a real null
        keys[4]: {"ddf": 45.0, "est": off},                          # an estimate only on a chart that is not current
    }


def average(case: dict, current: list[str], ddf: float) -> float | None:
    if len(current) < 2 or any(k in case.get("none", []) for k in current):
        return None
    return sum(0.0 if k in case.get("est", []) else ddf * FACTOR[k] for k in current) / len(current)


def show(value: float | None, digits: int) -> str:
    # Half up, as the pages' toFixed does on an exact tie.
    return "—" if value is None else str(Decimal(value).quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP))


class PageCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _render_env.ensure_built()
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        if not all((DIST / p).exists() for p in ("explore.html", "build.html", "team.html")):
            raise _render_env.unavailable("dist workspace pages are not built")
        cls.league = seeded_league()
        cls.keys = my_keys(cls.league)
        cls.server = serve(DIST)
        cls.base = cls.server.__enter__()
        cls.addClassCleanup(cls.server.__exit__, None, None, None)
        cls.playwright = sync_playwright()
        cls.browser = _browser(cls.playwright.__enter__())
        cls.addClassCleanup(cls.playwright.__exit__, None, None, None)
        cls.addClassCleanup(cls.browser.close)

    def open(self, name: str, ready: str = READY, width: int = 1440):
        page = self.browser.new_page(viewport={"width": width, "height": 900})
        self.addCleanup(page.close)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        self.addCleanup(lambda: self.assertEqual(errors, [], name))
        page.route(lambda u: not u.startswith(self.base), lambda route: route.abort())
        page.add_init_script(seed_script(self.league))
        page.goto(f"{self.base}/{name}", wait_until="load", timeout=60000)
        page.wait_for_function(ready, timeout=60000)
        return page

    def patch(self, page, current: list[str], cases: dict) -> dict:
        page.evaluate(PATCH, [current, cases, FACTOR, HELD, SETTINGS])
        page.wait_for_timeout(300)
        return page.evaluate(DDF_VALUES)

    def open_build(self, width: int = 1440):
        page = self.open("build.html", "() => document.body.classList.contains('build-live')", width)
        page.wait_for_function("() => document.querySelectorAll('#give-picker tr[data-key]').length > 0", timeout=30000)
        return page


class AnalystZeroTest(PageCase):
    def test_pick_players_and_build_a_trade_count_an_estimate_as_zero(self):
        explore, build, team = self.open("explore.html"), self.open_build(), self.open("team.html")
        for current in (TWO, ALL):
            with self.subTest(current=current):
                cases = cases_for(self.keys, current)
                ddf = self.patch(explore, current, cases)
                want = lambda key: average(cases.get(key, {}), current, ddf[key])
                picks = explore.evaluate(READ_EXPLORE)
                self.assertTrue(set(cases) <= set(picks), "a case player is not on Pick players")
                self.assertEqual({k: c["an"] for k, c in picks.items()}, {k: show(want(k), 1) for k in picks})
                self.assertEqual({k for k, c in picks.items() if c["premium"]},
                                 {k for k in picks if want(k) is not None and want(k) - ddf[k] >= NOISE_FLOOR})
                self.assertEqual(explore.evaluate(NOTE), ZERO_LINE)

                self.patch(build, current, cases)
                sides = build.evaluate(READ_BUILD)
                self.assertTrue(set(cases) <= set(sides["give"]), "a case player is not on Build a Trade")
                self.assertEqual(set(sides["give"]), set(picks), "the two pages list different players for my team")
                self.assertTrue(sides["get"])
                for side, cells in sides.items():
                    self.assertEqual(cells, {k: show(want(k), 2) for k in cells}, side)
                self.assertEqual(build.evaluate(NOTE), BUILD_LINE)

                self.patch(team, current, cases)
                self.assertAlmostEqual(team.evaluate(READ_TEAM), sum(want(k) or 0.0 for k in picks), delta=0.051)

        # The cases themselves, so a wrong average() above cannot hide: two charts, 0.8 (estimated) and 1.3 of DDF Value.
        cases = cases_for(self.keys, TWO)
        self.assertEqual([show(average(cases[k], TWO, cases[k]["ddf"]), 1) for k in self.keys[:5]],
                         ["32.5", "73.5", "0.0", "—", "47.3"])

    def test_below_two_current_charts_is_a_dash(self):
        explore, build = self.open("explore.html"), self.open_build()
        for current in ([], ["cbs"]):
            with self.subTest(current=current):
                cases = {self.keys[0]: {"ddf": 50.0, "est": ["cbs"]}, self.keys[1]: {"ddf": 60.0, "est": ["usatoday"]}}
                self.patch(explore, current, cases)
                picks = explore.evaluate(READ_EXPLORE)
                self.assertTrue(set(cases) <= set(picks))
                self.assertEqual({(c["an"], c["premium"]) for c in picks.values()}, {("—", False)})
                self.assertEqual(explore.evaluate(NOTE), "", "nothing counts as zero when every cell is a dash")
                self.patch(build, current, cases)
                sides = build.evaluate(READ_BUILD)
                self.assertTrue(sides["give"] and sides["get"])
                self.assertEqual({v for cells in sides.values() for v in cells.values()}, {"—"})
                self.assertEqual(build.evaluate(NOTE), "")

    def test_offer_message_goes_by_what_the_charts_list(self):
        build = self.open_build()
        self.patch(build, TWO, cases_for(self.keys, TWO))
        for key in (self.keys[1], self.keys[2]):   # a priced player and one no current chart prices (average 0.0)
            build.click(f'#give-picker tr[data-key="{key}"] button')
        build.click("#get-picker tr[data-key] button")
        got = build.evaluate(OFFER)
        self.assertIn("Analyst charts: not every player listed", got["shape"])
        self.assertNotIn("add-in", got["shape"] + got["message"] + " ".join(got["options"]))
        self.assertIn("Analyst charts: a chart that doesn’t price a player counts him at zero.", got["charts"])
        # Without him every player is listed: the trade chart drops the line and the message reads the charts again.
        build.click(f'#give-picker tr[data-key="{self.keys[2]}"] button')
        got = build.evaluate(OFFER)
        self.assertNotIn("not every player listed", got["shape"])
        self.assertNotIn("counts him at zero", got["charts"])

    def test_zero_line_fits_a_phone(self):
        for page, line in ((self.open("explore.html", width=390), ZERO_LINE), (self.open_build(width=390), BUILD_LINE)):
            self.patch(page, TWO, cases_for(self.keys, TWO))
            self.assertEqual(page.evaluate(NOTE), line)
            box = page.evaluate("() => { const r = document.getElementById('zero-note').getBoundingClientRect(); return [r.left, r.right]; }")
            self.assertGreaterEqual(box[0], 0)
            self.assertLessEqual(box[1], 390)
            self.assertLessEqual(page.evaluate("() => document.documentElement.scrollWidth"), 390)


# Every position's rostered players in DDF Value order: how closely DDF Value / value above waivers falls with rank (rank
# correlation, 1 = always), and across positions the share of bench players at or below their value above waivers. Not
# "the best starters are above it": false for superflex QBs in weeks when DDF Value averages the charts. Under 0.5 is noise.
RELATIVE = r"""() => { let bench = 0, below = 0; const fit = {};
  TradeValueCurveControls.getAdjustmentWeights().allocation.forEach(a => {
    const list = DDF.engine.players().filter(r => r.pos === a.pos && Number.isFinite(r.vaw)).sort((x, y) => y.ddf - x.ddf).slice(0, a.rostered);
    list.slice(a.lineup).forEach(r => { bench += 1; below += r.ddf <= r.vaw; });
    const ratio = list.filter(r => r.vaw > 0.5).map(r => r.ddf / r.vaw), n = ratio.length;
    const byRatio = ratio.map((x, i) => i).sort((i, j) => ratio[j] - ratio[i]);
    fit[a.pos] = 1 - 6 * byRatio.reduce((s, i, at) => s + (i - at) ** 2, 0) / (n * (n * n - 1));
  });
  return {fit, below: below / bench}; }"""


class GlossaryTest(PageCase):
    """The clause as worded, and that it holds at every position on the built data at all 12 settings."""

    CLAUSE = ("So the better they rank at their position, the higher their DDF Value tends to be relative to their value above "
              "waivers, and for most bench players it is below it")

    def test_value_above_waivers_clause(self):
        for path in ("app/next/learn.html", "config/public_build/strings.json"):   # app/public-preview is an older record
            text = (ROOT / path).read_text(encoding="utf-8")
            self.assertNotIn("top starters have a higher DDF Value than value above waivers", text, path)
            self.assertIn(self.CLAUSE, text, path)

    def test_clause_holds_at_every_position(self):
        page, seen = self.open("explore.html"), 0
        for scoring, teams, sf in PARITY_SETTINGS:
            page.evaluate(APPLY, [scoring, teams, sf])
            got = page.evaluate(RELATIVE)
            with self.subTest(setting=(scoring, teams, sf)):
                self.assertGreater(got["below"], 0.5)
                for pos, fit in got["fit"].items():
                    seen += 1
                    self.assertGreater(fit, 0, pos)
        self.assertEqual(seen, 48)


if __name__ == "__main__":
    unittest.main()
