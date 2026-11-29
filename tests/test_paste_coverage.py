"""JEG-1743: a league read that leaves 10 or more of the top 100 players by DDF Value on no team gets a warning.

Jeremy, 2026-11-28: "When pasting in a league, if 10 of the top ddf 100 players aren't on rosters, that should be a warning
flag that the paste didn't work properly".

The pasted league is built in the page from the engine's own player list (10 teams of 13, dealt in DDF Value order, so
each team holds 10 of the top 100), so the test does not depend on a fixture's player names staying current.
1. The whole league: no warning.
2. One team cut from the paste (10 of the top 100 missing): the warning, with the count and the best missing names.
3. Nine top-100 players cut: no warning (the flag starts at 10).
4. The pure rule (DDF.leaguePaste.coverage): keys from players and K/DEF lines count; fewer than 100 priced players never flag.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import serve

ENGINE_READY = "() => window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls() && DDF.leaguePaste && DDF.leaguePaste.coverage"
# 10 teams x 13 from the best 130 priced players with a unique name (round-robin by DDF Value) as "Team N" + "POS Name" lines.
BUILD = """({cutTeam, cutTop}) => {
  const all = DDF.engine.players().filter(r => typeof r.ddf === 'number').sort((a, b) => b.ddf - a.ddf || String(a.key).localeCompare(String(b.key)));
  const count = {}; DDF.engine.controls().getAllRows().forEach(r => { count[r.name] = (count[r.name] || 0) + 1; });
  const top = all.filter(r => count[r.n] === 1).slice(0, 130);
  const teams = Array.from({length: 10}, (_, i) => ({name: 'Squad ' + String.fromCharCode(65 + i), lines: []}));
  top.forEach((r, i) => { const rank = all.indexOf(r); if (cutTop && rank < 100 && cutTop.indexOf(rank) >= 0) return; teams[i % 10].lines.push(r.pos + ' ' + r.n); });
  const kept = teams.filter((t, i) => i !== cutTeam);
  return {text: kept.map(t => t.name + '\\n' + t.lines.join('\\n')).join('\\n\\n'), first: top[0].n, dupesInTop: all.slice(0, 100).filter(r => count[r.n] !== 1).length};
}"""


def setUpModule():
    _render_env.ensure_built()


class PasteCoverageTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright, Error as PlaywrightError
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        cls._serve = serve()
        cls.base = cls._serve.__enter__()
        cls._pwcm = sync_playwright()
        cls.pw = cls._pwcm.__enter__()
        try:
            cls.browser = cls.pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
        except PlaywrightError as exc:
            cls._pwcm.__exit__(None, None, None)
            cls._serve.__exit__(None, None, None)
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pwcm.__exit__(None, None, None)
        cls._serve.__exit__(None, None, None)

    def page(self, width=1440):
        context = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(context.close)
        page = context.new_page()
        page.route(lambda u: not (u.startswith("http://127.0.0.1") or u.startswith("http://localhost")), lambda r: r.abort())
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.errors = errors
        page.goto(f"{self.base}/connect.html", wait_until="networkidle", timeout=60000)
        page.wait_for_function(ENGINE_READY, timeout=60000)
        return page

    def read(self, page, cut_team=None, cut_top=None):
        built = page.evaluate(BUILD, {"cutTeam": cut_team, "cutTop": cut_top})
        page.fill("#rosters", built["text"])
        page.click("#recognize-button")
        page.wait_for_selector("#recognized:not([hidden])", timeout=20000)
        page.wait_for_timeout(300)   # the paste's settings reach the engine after the card shows; the warning redraws
        return built

    def test_whole_league_has_no_warning(self):
        page = self.page()
        self.read(page)
        self.assertEqual(len(page.evaluate("JSON.parse(sessionStorage.getItem('ddf:pasted')).teams")), 10)
        self.assertTrue(page.locator("#recognition-coverage").is_hidden())
        self.assertEqual(page.errors, [])

    def test_a_missing_team_is_flagged(self):
        page = self.page(width=390)
        built = self.read(page, cut_team=0)
        self.assertFalse(page.locator("#recognition-coverage").is_hidden())
        text = page.text_content("#recognition-coverage")
        self.assertIn("Check your rosters.", text)
        self.assertIn(f"{10 + built['dupesInTop']} of the top 100 players by DDF Value are not on any team we read from your paste", text)
        self.assertIn(built["first"], text, "the best missing player is named")   # Squad A held the best unique name
        self.assertIn("Copy the whole rosters page again", text)
        self.assertIn("Edit teams", text)
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"), 0)
        # a fixed paste clears it
        self.read(page)
        self.assertTrue(page.locator("#recognition-coverage").is_hidden())
        self.assertEqual(page.errors, [])

    def test_nine_missing_is_not_flagged(self):
        page = self.page()
        self.read(page, cut_top=[0, 1, 2, 3, 4, 5, 6, 7, 8])
        self.assertTrue(page.locator("#recognition-coverage").is_hidden())

    def test_rule(self):
        page = self.page()
        out = page.evaluate("""() => {
            const C = DDF.leaguePaste.coverage, ranked = Array.from({length: 120}, (_, i) => ({key: 'p' + i, name: 'P' + i, ddf: 120 - i}));
            const on = n => [{players: Array.from({length: n}, (_, i) => ({key: 'p' + i})), unmatched: []}];
            const kdef = [{players: Array.from({length: 90}, (_, i) => ({key: 'p' + i})), unmatched: Array.from({length: 10}, (_, i) => ({key: 'p' + (90 + i), reason: 'kdef'}))}];
            return {all: C(on(100), ranked).flag, nine: C(on(91), ranked).flag, ten: C(on(90), ranked), kdef: C(kdef, ranked).flag,
                    few: C(on(0), ranked.slice(0, 99)).flag, numberKey: C([{players: [{key: 7}]}], [{key: '7'}]).missing.length};
        }""")
        self.assertFalse(out["all"])
        self.assertFalse(out["nine"])
        self.assertTrue(out["ten"]["flag"])
        self.assertEqual([m["key"] for m in out["ten"]["missing"]][:2], ["p90", "p91"])
        self.assertFalse(out["kdef"], "keys on K/DEF lines count as rostered")
        self.assertFalse(out["few"], "fewer than 100 priced players never flag")
        self.assertEqual(out["numberKey"], 0)


if __name__ == "__main__":
    unittest.main()
