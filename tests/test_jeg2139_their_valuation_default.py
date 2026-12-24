"""JEG-2139 (option A, Jeremy 2026-12-24): what "Their valuation" starts on while fewer than two analyst charts are current.

Trade & Waiver Recommendations and Build a Trade started the other team on the analyst charts, so once CBS Sports, USA
Today and FantasyPros finished for the season no offer was judged and the trade checks and Why were empty. On both pages,
with a seeded league and the charts held the way the pages see it (getSourceInfo reports them unavailable):
- 0 or 1 current charts: the select starts on Live market (FantasyCalc), a note says so and why, and fit is judged;
- back at 2 or 3 current charts it returns to Analyst charts by itself and the note goes;
- a choice the reader made is kept in both directions, with no note;
- a picked single chart with no current values judges nothing: it is named, and no check passes or fails.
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
# The analyst charts in `keys` report available and the rest do not. The values themselves are the served week's.
CHARTS = r"""(keys) => {
  const C = window.TradeValueCurveControls, all = ['cbs', 'usatoday', 'fantasypros'];
  if (!C.__orig) C.__orig = C.getSourceInfo;
  C.getSourceInfo = o => C.__orig(o).map(i => all.includes(i.key) ? Object.assign({}, i, {available: keys.includes(i.key)}) : i);
}"""
FIND = r"""() => { const n = document.getElementById('analyst-note'), s = document.getElementById('their-valuation'), g = DDF.findPage.state.groups;
  return {their: s.value, note: n.hidden ? '' : n.textContent, groups: g.length, unjudged: g.filter(x => x.cls === 'unjudged').length,
    basis: document.getElementById('neutral-def').textContent, status: document.getElementById('search-status').textContent, filters: document.getElementById('filters-n').textContent}; }"""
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

            def at(keys):
                page.evaluate(CHARTS, keys)
                page.evaluate("async () => { await DDF.findPage.run(true); }")
                page.wait_for_function(READY, timeout=120000)
                return page.evaluate(FIND)

            def pick(value):
                page.evaluate(SET, ["their-valuation", value])
                page.wait_for_timeout(300)
                page.wait_for_function(READY, timeout=120000)
                return page.evaluate(FIND)

            for keys, names in (([], "CBS Sports, USA Today and FantasyPros"), (["cbs"], "USA Today and FantasyPros")):
                s = at(keys)
                self.check_auto(s, names)
                self.assertGreater(s["groups"], 0, s)
                self.assertEqual(s["unjudged"], 0, s)
                self.assertIn("live market (FantasyCalc) value", s["basis"])
                self.assertEqual(s["filters"], "0", "the start value is not a filter the reader changed")
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
            for keys in (["cbs", "fantasypros"], ANALYST):
                s = at(keys)
                self.assertEqual(s["their"], "Market", s)
                self.assertNotIn("Live market", s["note"])
            at([])
            s = pick("Market")
            self.assertEqual((s["their"], s["note"], s["unjudged"]), ("Market", "", s["groups"]), "the reader's own choice is kept")
            s = pick("CBS Sports")
            self.assertEqual(s["unjudged"], s["groups"], s)
            self.assertIn("CBS Sports has no current values", s["status"])
            pick("DDF")
            self.assertEqual(at(ANALYST)["their"], "DDF")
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

            def at(chart_keys):
                page.evaluate(CHARTS, chart_keys)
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
            at([])
            page.select_option("#their-valuation", "CBS Sports")
            s = page.evaluate(BUILD)
            self.assertIn("CBS Sports has no current values", s["checks"])
            self.assertEqual((s["fit"], s["marks"], s["why"], s["note"]), (False, 0, False, ""), s)
            page.select_option("#their-valuation", "Market")
            s = at([])
            self.assertEqual((s["their"], s["note"]), ("Market", ""), "the reader's own choice is kept")
            load("&tv=DDF")
            s = at([])
            self.assertEqual((s["their"], s["note"]), ("DDF", ""), "a carried choice is kept")
            self.assertEqual(errors, [])
            browser.close()


if __name__ == "__main__":
    unittest.main()
