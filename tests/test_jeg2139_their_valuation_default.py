"""JEG-2139 (option A, Jeremy 2026-12-24): what "Their valuation" starts on while fewer than two analyst charts are current.

Trade & Waiver Recommendations and Build a Trade started the other team on the analyst charts, so once CBS Sports, USA
Today and FantasyPros finished for the season no offer was judged and the trade checks and Why were empty. On both pages,
with a seeded league and the charts held the way the pages see it (getSourceInfo reports them unavailable):
- 0 or 1 current charts: the select starts on Live market (FantasyCalc), a note says so and why, and fit is judged;
- back at 2 or 3 current charts it returns to Analyst charts by itself and the note goes;
- a choice the reader made is kept in both directions, with no note;
- a picked single chart with no current values judges nothing: it is named, and no check passes or fails; a source on
  hold that still carries values is judged;
- with FantasyCalc not current either, the start stays on Analyst charts;
- from Find to Build a Trade and Back: the reader's choice travels and comes back, the automatic start is never saved as one.
"""
from __future__ import annotations

import json
import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests._served_weeks import pinned_documents
from tests.test_build_offer_render import LIVE, SEED_JS
from tests.test_find_engine_parity import APPLY, READY, SET
from tests.test_team_engine_parity import seed_script, seeded_league

ANALYST = ["cbs", "usatoday", "fantasypros"]
# The trade charts in `keys` report available and the rest do not, and have no values (a finished chart). `held` sources
# report unavailable and keep their values (a source on hold). Other values are the served week's.
CHARTS = r"""([keys, held]) => {
  const C = window.TradeValueCurveControls, off = ['cbs', 'usatoday', 'fantasypros', 'fantasycalc'].filter(k => !keys.includes(k));
  if (!C.__orig) { C.__orig = C.getSourceInfo; C.__rows = C.getAllRows; }
  const blank = Object.fromEntries(off.map(k => [k, null]));
  let seen = null, out = null;
  C.getSourceInfo = o => C.__orig(o).map(i => keys.includes(i.key) ? Object.assign({}, i, {available: true})
    : off.concat(held || []).includes(i.key) ? Object.assign({}, i, {available: false}) : i);
  C.getAllRows = () => { const rows = C.__rows(); if (rows !== seen) { seen = rows; out = rows.map(r => Object.assign({}, r, {values: Object.assign({}, r.values, blank)})); } return out; };
}"""
# The same from the first read of a page: the charts come from localStorage, applied when the engine publishes its controls.
CHARTS_ON_LOAD = "(() => { const apply = " + CHARTS + r"""; let c;
  Object.defineProperty(window, 'TradeValueCurveControls', {configurable: true, get: () => c,
    set: v => { c = v; const k = localStorage.getItem('test-charts'); if (v && k) apply([JSON.parse(k)]); }}); })()"""
FIND = r"""() => { const n = document.getElementById('analyst-note'), s = document.getElementById('their-valuation'), g = DDF.findPage.state.groups;
  return {their: s.value, note: n.hidden ? '' : n.textContent, groups: g.length, unjudged: g.filter(x => x.cls === 'unjudged').length,
    natural: g.filter(x => x.cls === 'natural').length, empty: (document.querySelector('#natural-table .empty') || {}).textContent || '',
    pickups: document.getElementById('pickup-note').textContent, basis: document.getElementById('neutral-def').textContent, status: document.getElementById('search-status').textContent, filters: document.getElementById('filters-n').textContent}; }"""
BUILD = r"""() => { const n = document.getElementById('their-note'), s = document.getElementById('their-valuation');
  return {their: s.value, note: n.hidden ? '' : n.textContent, checks: document.getElementById('checks').textContent, fit: Boolean(DDFBuild.state().fit),
    marks: [...document.querySelectorAll('#checks [data-check]')].length, pass: document.getElementById('check-pass').textContent,
    why: Boolean(document.querySelector('#build-why .why-raw'))}; }"""
# Build a Trade reads its values again on the engine's change.
REREAD = "() => { DDF.engine.setBasis(DDF.engine.basis()); }"


def setUpModule():
    _render_env.ensure_built()


class TheirValuationDefault(unittest.TestCase):
    def browser(self, pw):
        return pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable(pw))

    def playwright(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        return sync_playwright()

    def check_auto(self, s, missing_names):
        self.assertEqual(s["their"], "FantasyCalc", s)
        self.assertIn("Live market (FantasyCalc) because " + missing_names + " have no current values", s["note"])
        self.assertIn("goes back to Analyst charts when at least two do", s["note"])

    def test_find(self):
        with serve() as base, self.playwright() as pw:
            browser = self.browser(pw)
            page = browser.new_page(viewport={"width": 375, "height": 812})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route(lambda u: not u.startswith("http://127.0.0.1"), lambda r: r.abort())
            page.add_init_script(seed_script(seeded_league()))
            page.goto(f"{base}/find.html", wait_until="domcontentloaded", timeout=60000)
            page.evaluate(APPLY, ["half_ppr", 12, False])
            page.wait_for_timeout(300)
            page.wait_for_function(READY, timeout=120000)

            def at(keys, fc=True, held=()):
                page.evaluate(CHARTS, [list(keys) + ["fantasycalc"] * fc, list(held)])
                page.evaluate("async () => { await DDF.findPage.run(true); }")
                page.wait_for_function(READY, timeout=120000)
                return page.evaluate(FIND)

            def pick(value, which="their-valuation"):
                page.evaluate(SET, [which, value])
                page.wait_for_timeout(300)
                page.wait_for_function(READY, timeout=120000)
                return page.evaluate(FIND)

            for keys, names in (([], "CBS Sports, USA Today and FantasyPros"), (["cbs"], "USA Today and FantasyPros")):
                s = at(keys)
                self.check_auto(s, names)
                self.assertGreater(s["groups"], 0, s)
                self.assertEqual(s["unjudged"], 0, s)
                self.assertIn("live market (FantasyCalc) value", s["basis"])
                self.assertEqual("takes two public trade charts" in s["empty"], not keys, s["empty"])
                self.assertEqual(s["filters"], "0", "the start value is not a filter the reader changed")
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
            for keys in (["cbs", "fantasypros"], ANALYST):
                s = at(keys)
                self.assertEqual(s["their"], "Market", s)
                self.assertNotIn("Live market", s["note"])
            s = at([], fc=False)
            self.assertEqual((s["their"], s["note"]), ("Market", ""), "FantasyCalc is not current either")
            at([], held=["espn"])
            s = pick("ESPN projections")
            self.assertTrue(page.evaluate("DDF.find.context().priced.includes('espn')"), "ESPN carries values in this data")
            self.assertEqual((s["their"], s["unjudged"]), ("ESPN projections", 0), "a source on hold with values is judged")
            at([])
            s = pick("Market")
            self.assertEqual((s["their"], s["note"], s["unjudged"]), ("Market", "", s["groups"]), "the reader's own choice is kept")
            s = pick("CBS Sports")
            self.assertEqual(s["unjudged"], s["groups"], s)
            self.assertIn("no current values from CBS Sports", s["status"])
            pick("DDF")
            s = pick("CBS Sports", "your-valuation")
            for text in (s["empty"], s["pickups"]):
                self.assertIn("There are no current values from CBS Sports", text)
            pick("DDF", "your-valuation")
            self.assertEqual(at(ANALYST)["their"], "DDF")
            pick("Market")
            self.assertEqual(at(ANALYST)["filters"], "0", "Analyst charts is the default again")
            page.evaluate("document.getElementById('reset').click()")
            page.wait_for_timeout(300)
            page.wait_for_function(READY, timeout=120000)
            self.check_auto(at([]), "CBS Sports, USA Today and FantasyPros")
            self.assertEqual(errors, [])
            browser.close()

    def test_build(self):
        overrides = {path: text.encode() for path, text in pinned_documents(DIST).items()}
        top = "() => DDF.engine.ready.then(() => DDF.engine.players().filter(p => p.ddf !== null && p.fc !== null).sort((a, b) => b.ddf - a.ddf).slice(0, 32).map(p => p.key))"
        with serve(DIST, overrides) as base, self.playwright() as pw:
            browser = self.browser(pw)
            page = browser.new_page()
            page.goto(f"{base}/build.html", wait_until="load", timeout=60000)
            keys = page.evaluate(top)
            page.close()
            page = browser.new_page(viewport={"width": 375, "height": 812})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.add_init_script(f"({SEED_JS})({json.dumps(keys)})")
            url = f"{base}/build.html?mode=league&give={keys[4]}&get={keys[5]}"

            def load(suffix=""):
                page.goto(url + suffix, wait_until="load", timeout=60000)
                page.wait_for_function(LIVE, timeout=60000)

            def at(chart_keys, fc=True, held=()):
                page.evaluate(CHARTS, [list(chart_keys) + ["fantasycalc"] * fc, list(held)])
                page.evaluate(REREAD)
                page.wait_for_timeout(400)
                return page.evaluate(BUILD)

            load()
            for chart_keys, names in (([], "CBS Sports, USA Today and FantasyPros"), (["cbs"], "USA Today and FantasyPros")):
                s = at(chart_keys)
                self.check_auto(s, names)
                self.assertTrue(s["fit"] and s["why"] and s["marks"] > 1, s)
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
            for chart_keys in (["cbs", "fantasypros"], ANALYST):
                s = at(chart_keys)
                self.assertEqual((s["their"], s["note"]), ("Market", ""), s)
            s = at([], fc=False)
            self.assertEqual((s["their"], s["note"]), ("Market", ""), "FantasyCalc is not current either")
            at([], held=["espn"])
            page.select_option("#their-valuation", "ESPN projections")
            self.assertTrue(page.evaluate(BUILD)["fit"], "a source on hold with values is judged")
            at([])
            page.select_option("#their-valuation", "CBS Sports")
            s = page.evaluate(BUILD)
            self.assertIn("no current values from CBS Sports", s["checks"])
            self.assertEqual((s["fit"], s["marks"], s["why"], s["note"]), (False, 0, False, ""), s)
            page.select_option("#their-valuation", "Market")
            s = at([])
            self.assertEqual((s["their"], s["note"]), ("Market", ""), "the reader's own choice is kept")
            load("&tv=DDF")
            s = at([])
            self.assertEqual((s["their"], s["note"]), ("DDF", ""), "a carried choice is kept")
            load("&tv=nonsense")
            self.check_auto(at([]), "CBS Sports, USA Today and FantasyPros")
            self.assertEqual(errors, [])
            browser.close()

    def test_find_to_build_and_back(self):
        with serve() as base, self.playwright() as pw:
            browser = self.browser(pw)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.route(lambda u: not u.startswith("http://127.0.0.1"), lambda r: r.abort())
            page.add_init_script(seed_script(seeded_league()))
            page.add_init_script(CHARTS_ON_LOAD)
            page.goto(f"{base}/robots.txt")
            charts = lambda keys: page.evaluate("k => localStorage.setItem('test-charts', JSON.stringify(k))", keys + ["fantasycalc"])

            def on(which):
                if which == "find":
                    page.wait_for_function(READY, timeout=120000)
                    page.wait_for_selector("a[data-build]", timeout=60000)
                else:
                    page.wait_for_function("() => window.DDFBuild && DDFBuild.state() && document.getElementById('partner').options.length", timeout=60000)
                    page.wait_for_timeout(400)
                return page.evaluate("id => { const n = document.getElementById(id); return [document.getElementById('their-valuation').value, n.hidden ? '' : 'note']; }",
                                     "analyst-note" if which == "find" else "their-note")

            def pick(value):
                page.evaluate(SET, ["their-valuation", value])
                page.wait_for_timeout(300)

            def follow():
                page.evaluate("document.querySelector('a[data-build]').click()")
                page.wait_for_url("**/build.html*", timeout=60000)
                return on("build")

            charts([])
            page.goto(f"{base}/find.html", wait_until="domcontentloaded", timeout=60000)
            self.assertEqual(on("find"), ["FantasyCalc", "note"])
            self.assertEqual(follow(), ["FantasyCalc", "note"], "the automatic start is not carried as a choice")
            page.goto(f"{base}/build.html", wait_until="load", timeout=60000)
            self.assertEqual(on("build"), ["FantasyCalc", "note"])
            charts(ANALYST)
            page.goto(f"{base}/build.html?x=1", wait_until="load", timeout=60000)
            self.assertEqual(on("build"), ["Market", ""], "and does not stick once the charts are back")
            charts([])
            page.goto(f"{base}/find.html", wait_until="domcontentloaded", timeout=60000)
            on("find")
            for value in ("Market", "DDF"):
                pick(value)
                self.assertEqual(on("find"), [value, ""])
                self.assertEqual(follow(), [value, ""], "the reader's choice goes with the offer")
                page.go_back(wait_until="domcontentloaded", timeout=60000)
                self.assertEqual(on("find"), [value, ""], "and is there on Back")
            follow()
            page.select_option("#their-valuation", "USA Today")
            page.goto(f"{base}/robots.txt")
            page.go_back(wait_until="load", timeout=60000)
            self.assertEqual(on("build"), ["USA Today", ""], "a choice made on Build a Trade is there on Back")
            browser.close()


if __name__ == "__main__":
    unittest.main()
