"""JEG-2143 (Jeremy, 2026-12-29, "A: Count 0 there too"): trade suggestions and the fit check count a missing chart price as 0.

When a current analyst chart does not price a player, the engine fills in an estimate (row.estimated[k]). Trade & Waiver
Recommendations and Build a Trade's fit check used that estimate; they now count the chart at 0, as Team, Trading
Partners and Pick players do (Jeremy, 2026-11-08: "No price is an implied 0").

Every value is made up here on a seeded 12-team league, so nothing depends on the week's data: only the numbers on the
engine rows, the estimate marks and which charts getSourceInfo reports as current are patched. The same league is read
with each missing price as an estimate, as a plain 0, and as if the chart had published the estimate:
- find.html: every trade, its class and both sides' numbers with estimates equal the run with 0s, and differ from the run
  with published prices; his analyst average is worked out here;
- one current chart picked as "Their valuation" follows the rule too;
- waiver pickups judged on the analyst charts follow it;
- build.html: the fit check and the Why give a suggested trade the same numbers as Trade & Waiver Recommendations;
- Buy / Sell's "Natural fit" tags follow it (JEG-2306);
- an estimate on a chart that is not current (late, held, failed) changes nothing, and FantasyCalc's still counts.

On the engine's own numbers, with the charts pinned to the served week, over several leagues: every value the engine
estimated is marked on the row (JEG-2306: one made only in a lighter slot allocation was not), so both helpers count it 0;
and no player without an engine row, the only kind Build a Trade's otherRow gets, carries an estimate.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests._served_weeks import route_pinned_weeks
from tests.test_team_engine_parity import _browser, seed_script, seeded_league

ALL = ["cbs", "usatoday", "fantasypros"]
SETTINGS = {"scoring": "ppr", "teams": 12, "superflex": False}

# opts: {current: [charts], mode: 'estimate' | 'zero' | 'priced', on: [charts with missing prices]}. Every 4th pick of the
# draft (and every 4th free agent) is missing on the charts in `on`.
PATCH = r"""(o) => {
  const C = window.TradeValueCurveControls, CH = ['cbs', 'usatoday', 'fantasypros', 'fantasycalc'];
  if (!C.__rows2143) {
    C.__rows2143 = C.getAllRows; C.__info2143 = C.getSourceInfo;
    const teams = DDF.league.current().teams.map(t => t.players.filter(p => p.key && !p.unpriced).map(p => String(p.key)));
    C.__order2143 = [];
    for (let i = 0; i < 20; i++) (i % 2 ? teams.slice().reverse() : teams).forEach(t => { if (t[i]) C.__order2143.push(t[i]); });
    const on = new Set(C.__order2143);
    C.getAllRows().filter(r => ['QB', 'RB', 'WR', 'TE'].includes(r.pos) && !on.has(String(r.player_key))).map(r => String(r.player_key)).sort().slice(0, 40)
      .forEach(k => C.__order2143.push(k));
  }
  const at = new Map(C.__order2143.map((k, i) => [k, i]));
  const jitter = (i, s) => 0.7 + ((i * 37 + s * 53) % 61) / 100;   // each chart ranks the players a little differently
  C.getSourceInfo = x => C.__info2143(x).filter(i => !CH.includes(i.key))
    .concat(CH.map(key => ({key, available: key === 'fantasycalc' ? o.live !== false : o.current.includes(key)})));
  C.getAllRows = x => C.__rows2143(x).map(r => {
    const i = at.get(String(r.player_key)), values = {...r.values}, estimated = {};
    const ddf = i === undefined ? 0 : 70 * Math.pow(0.982, i);
    values.ddf_value = values.ddf_value_charts = ddf; values.ddf_value_projections = ddf * jitter(i || 0, 9);
    CH.forEach((k, s) => {
      values[k] = ddf * jitter(i || 0, s);
      if (i === undefined || i % 4 !== 3 || !o.on.includes(k)) return;
      if (o.mode === 'zero') values[k] = 0;
      if (o.mode === 'estimate') estimated[k] = 'Estimated: this chart does not list him';
    });
    return {...r, values, estimated};
  });
  DDF.engine.applyVisit(o.settings);
}"""

SEARCH = r"""async ([your, their]) => {
  for (const [id, v] of [['your-valuation', your], ['their-valuation', their]]) {
    const el = document.getElementById(id); el.value = v; el.dispatchEvent(new Event('change', {bubbles: true})); }
  await DDF.findPage.run(true);
  const S = DDF.findPage.state, r = n => Math.round(n * 1e6) / 1e6, k = x => String(x.player_key), trades = {};
  S.groups.forEach(g => g.trades.forEach(t => { trades[[g.partnerIndex, t.give.map(k).sort(), t.receive.map(k).sort()].join('|')] =
    {cls: t.cls, agree: t.rivalOkCount, us: t.fit && r(t.fit.us.net), them: t.fit && r(t.fit.them.net), ok: t.fit && t.fit.natural.ok,
     href: DDF.engine.buildHref({partner: g.partner, give: t.give.map(x => ({key: k(x), n: x.name})), get: t.receive.map(x => ({key: k(x), n: x.name}))}),
     give: t.give.map(k), get: t.receive.map(k)}; }));
  return {trades, running: S.running, basis: [document.getElementById('your-valuation').value, document.getElementById('their-valuation').value],
    picks: (S.pickupsAll ? S.pickupsAll.results : []).map(p => [p.name, p.drop && p.drop.name, p.starterDelta, p.totalDelta])};
}"""

ROWS = r"""() => DDF.league.current().teams.flatMap(t => {
  const raw = new Map(TradeValueCurveControls.getAllRows().map(r => [String(r.player_key), r]));
  return DDF.find.rowsOf(t).map(r => ({read: r.values, raw: raw.get(String(r.player_key)).values, est: Object.keys(r.estimated),
    avg: TradeValueFinder.withChartAverage([r], DDF.find.context().analyst || [])[0].values.chart_avg})); })"""

BUILD = r"""() => { const f = DDFBuild.state().fit, r = n => Math.round(n * 1e6) / 1e6;
  const row = [...document.querySelectorAll('#build-why .why-raw tr')].find(x => x.cells[0].textContent === 'Starters');
  const shown = n => Math.abs(n) < 0.05 ? '0.0' : (n > 0 ? '+' : '\u2212') + Math.abs(n).toFixed(1);
  return f && {ok: f.natural.ok, us: r(f.us.net), them: r(f.them.net), agree: f.charts.agree,
    checks: [shown(f.us.starterDelta), shown(f.them.starterDelta)], why: row ? [row.cells[1].textContent, row.cells[2].textContent] : null}; }"""


# Buy / Sell: every player in the open buy list, and whether he carries the "Natural fit" tag.
TAGS = r"""() => { const more = document.getElementById('bs-buy-more');
  if (!more.hidden && more.getAttribute('aria-expanded') === 'false') more.click();
  return Object.fromEntries([...document.querySelectorAll('#bs-buy .bs-row')].map(r => [r.dataset.k, !!r.querySelector('.bs-tag.nf')])); }"""


# One league on the engine's own rows: each chart's estimates (its records), the rows' marks, and what the two helpers read.
MARKS = r"""(settings) => {
  DDF.engine.applyVisit(settings);
  const C = TradeValueCurveControls, CH = ['cbs', 'usatoday', 'fantasypros', 'fantasycalc'], rows = C.getAllRows(), players = C.getInspection().players;
  const on = CH.filter(k => C.getSourceInfo().some(i => i.key === k && i.available)), fit = DDF.league.fitRows(rows), chart = DDF.league.chartRows(rows);
  const out = {on, estimates: [], marks: [], fit: [], chart: [], others: DDF.engine.unpriced().filter(p => Object.keys(p.row.estimated || {}).length).length};
  rows.forEach((r, i) => CH.forEach(k => {
    const p = players[k] && players[k][r.player_key], id = r.name + '|' + k;
    if ((r.estimated || {})[k]) out.marks.push(id);
    if (!p || !p.estimated) return;
    out.estimates.push(id);
    if (k !== 'fantasycalc' && on.includes(k)) out.fit.push(fit[i].values[k]);
    out.chart.push(chart[i].values[k]);
  }));
  return out;
}"""


def naturals(got: dict) -> set[str]:
    return {k for k, t in got["trades"].items() if t["cls"] == "natural"}


class MissingPriceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _render_env.ensure_built()
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        cls.server = serve(DIST)
        cls.base = cls.server.__enter__()
        cls.addClassCleanup(cls.server.__exit__, None, None, None)
        cls.playwright = sync_playwright()
        cls.browser = _browser(cls.playwright.__enter__())
        cls.addClassCleanup(cls.playwright.__exit__, None, None, None)
        cls.addClassCleanup(cls.browser.close)

    def open(self, path: str, ready: str, pinned: bool = False):
        page = self.browser.new_page(viewport={"width": 1440, "height": 900})
        self.addCleanup(page.close)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        self.addCleanup(lambda: self.assertEqual(errors, [], path))
        page.route(lambda u: not u.startswith(self.base), lambda route: route.abort())
        if pinned:
            route_pinned_weeks(page, DIST)
        page.add_init_script(seed_script(seeded_league()))
        page.goto(f"{self.base}/{path}", wait_until="load", timeout=60000)
        page.wait_for_function(ready, timeout=60000)
        return page

    def find_page(self, pinned: bool = False):
        return self.open("find.html", "() => window.DDF && DDF.findPage && DDF.findPage.state.sig && !DDF.findPage.state.running"
                                      " && DDF.league.current() !== null", pinned)

    def search(self, page, mode, current, on, your="DDF", their="Market"):
        page.evaluate(PATCH, {"current": current, "mode": mode, "on": on, "settings": SETTINGS})
        got = page.evaluate(SEARCH, [your, their])
        self.assertFalse(got["running"])
        self.assertEqual(got["basis"], [your, their])
        return got

    def test_recommendations_count_a_missing_price_as_zero(self):
        page = self.find_page()
        for current in (ALL, ["cbs", "fantasypros"]):
            with self.subTest(current=current):
                zero = self.search(page, "zero", current, ["cbs"])
                priced = self.search(page, "priced", current, ["cbs"])
                got = self.search(page, "estimate", current, ["cbs"])
                self.assertNotEqual(naturals(zero), naturals(priced), "vacuous: the missing prices change no natural fit")
                self.assertTrue(naturals(zero) & naturals(priced), "vacuous: no natural fit in common")
                self.assertEqual(got["trades"], zero["trades"])
                rows = page.evaluate(ROWS)
                missing = [r for r in rows if r["est"] == ["cbs"]]
                self.assertGreater(len(missing), 20)
                for r in rows:
                    want = sum(0 if k in r["est"] else r["raw"][k] for k in current) / len(current)
                    self.assertAlmostEqual(r["avg"], want, places=9)
                    self.assertEqual(r["read"]["ddf_value"], r["raw"]["ddf_value"])

    def test_one_chart_as_their_valuation(self):
        page = self.find_page()
        zero, priced, got = (self.search(page, m, ["cbs"], ["cbs"], their="CBS Sports") for m in ("zero", "priced", "estimate"))
        self.assertNotEqual(zero["trades"], priced["trades"], "vacuous")
        self.assertEqual(got["trades"], zero["trades"])

    def test_pickups_on_the_analyst_charts(self):
        page = self.find_page()
        zero, priced, got = (self.search(page, m, ALL, ["cbs"], your="Market") for m in ("zero", "priced", "estimate"))
        self.assertTrue(zero["picks"])
        self.assertNotEqual(zero["picks"], priced["picks"], "vacuous")
        self.assertEqual(got["picks"], zero["picks"])
        self.assertEqual(got["trades"], zero["trades"])

    def test_a_chart_that_is_not_current_never_counts_zero(self):
        page = self.find_page()
        for current, on in ((["cbs", "fantasypros"], ["usatoday"]), ([], ALL)):
            with self.subTest(current=current, missing=on):
                their = "Market" if current else "DDF"
                priced = self.search(page, "priced", current, on, their=their)
                got = self.search(page, "estimate", current, on, their=their)
                self.assertTrue(got["trades"])
                self.assertEqual(got["trades"], priced["trades"])
                for r in page.evaluate(ROWS):
                    self.assertEqual(r["read"], r["raw"])

    def test_fantasycalc_is_not_an_analyst_chart(self):
        page = self.find_page()
        priced = self.search(page, "priced", ALL, ["fantasycalc"])
        self.assertEqual(self.search(page, "estimate", ALL, ["fantasycalc"])["trades"], priced["trades"])

    def test_build_a_trade_judges_a_suggested_trade_the_same_way(self):
        find = self.find_page()
        zero, priced = (self.search(find, m, ALL, ["cbs"]) for m in ("zero", "priced"))
        # A suggested trade whose fit test turns on the missing price, each way.
        flips = [k for k in sorted(zero["trades"]) if k in priced["trades"] and zero["trades"][k]["ok"] != priced["trades"][k]["ok"]]
        cases = [next((k for k in flips if zero["trades"][k]["ok"] is ok), None) for ok in (True, False)]
        self.assertNotIn(None, cases, "vacuous: no trade turns on a missing price in each direction")
        for key in cases:
            want = zero["trades"][key]
            with self.subTest(trade=key, natural=want["ok"]):
                page = self.open(want["href"], "() => document.body.classList.contains('build-live')")
                page.evaluate(PATCH, {"current": ALL, "mode": "estimate", "on": ["cbs"], "settings": SETTINGS})
                page.select_option("#their-valuation", "Market")
                page.wait_for_function("k => { const r = TradeValueCurveControls.getAllRows().find(x => String(x.player_key) === k);"
                                       " return DDFBuild.rec(k).ddf === r.values.ddf_value && DDFBuild.state().fit; }", arg=want["give"][0], timeout=30000)
                got = page.evaluate(BUILD)
                self.assertEqual({k: got[k] for k in ("ok", "us", "them", "agree")}, {k: want[k] for k in ("ok", "us", "them", "agree")})
                self.assertEqual(got["why"], got["checks"], "the Why reads other numbers than the fit check")

    def test_buy_sell_tags_count_a_missing_price_as_zero(self):
        page = self.open("values.html#buy-sell", "() => window.DDFValues && DDFValues.bs && DDFValues.bs.isLeague()"
                                                 " && document.querySelector('#bs-buy .bs-row')")
        def tags(mode, current=ALL, on=("cbs", "usatoday")):
            page.evaluate(PATCH, {"current": current, "mode": mode, "on": list(on), "settings": SETTINGS})
            page.evaluate("() => DDFValues.bs.refresh()")
            return page.evaluate(TAGS)

        def both(a, b):   # who is listed can differ (the list compares DDF with the charts that price him): compare shared players
            keys = a.keys() & b.keys()
            return {k: a[k] for k in keys}, {k: b[k] for k in keys}
        zero, priced, got = (tags(m) for m in ("zero", "priced", "estimate"))
        for a, b in (both(zero, priced), both(zero, got)):
            self.assertGreater(len(a), 20)
        self.assertNotEqual(*both(zero, priced), "vacuous: the missing prices change no tag")
        self.assertEqual(*both(got, zero))
        with self.subTest("a chart that is not current"):
            current = ["cbs", "fantasypros"]
            self.assertEqual(*both(tags("estimate", current, ["usatoday"]), tags("priced", current, ["usatoday"])))

    def test_every_estimate_in_a_row_is_marked_and_counts_zero(self):
        page = self.find_page(pinned=True)
        lineup = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 0, "K": 1, "DST": 1, "BENCH": 6}
        analyst = 0
        for scoring in ("half_ppr", "ppr"):
            for roster in (lineup, {**lineup, "WR": 3, "BENCH": 5}, {**lineup, "FLEX": 2}, {**lineup, "SUPERFLEX": 1}):
                with self.subTest(scoring=scoring, roster=roster):
                    got = page.evaluate(MARKS, {"scoring": scoring, "teams": 12, "roster": roster})
                    self.assertTrue(got["estimates"], "vacuous: the engine estimated nobody")
                    self.assertEqual(sorted(got["marks"]), sorted(got["estimates"]))
                    self.assertEqual(set(got["fit"]) | set(got["chart"]), {0})
                    self.assertEqual(got["others"], 0, "a player with no engine row carries an estimate: otherRow needs the rule")
                    analyst += len(got["fit"])
        self.assertTrue(analyst or not set(ALL) & set(got["on"]), "vacuous: no estimate on a current analyst chart")

    def test_the_chart_count_tooltip_names_fantasycalc_only_while_it_counts(self):
        page = self.find_page()
        title = "() => [...new Set([...document.querySelectorAll('a.charts-link')].map(a => a.title))]"
        first = "A chart that doesn’t list a player prices them at zero, below the waiver line."
        for live, want in ((True, first + " FantasyCalc is the exception: where the engine fills in their value, that estimate counts here."), (False, first)):
            page.evaluate(PATCH, {"current": ALL, "mode": "estimate", "on": ["cbs"], "settings": SETTINGS, "live": live})
            page.evaluate(SEARCH, ["DDF", "Market"])
            self.assertEqual(page.evaluate(title), [want])


class WordingTest(unittest.TestCase):
    def test_no_page_says_the_fit_check_uses_an_analyst_estimate(self):
        _render_env.ensure_built()
        learn = (DIST / "learn.html").read_text(encoding="utf-8")
        self.assertNotIn("as they are do count the estimate", learn)
        self.assertIn("count an analyst chart at zero the same way", learn)


if __name__ == "__main__":
    unittest.main()
