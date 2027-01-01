"""JEG-2251, JEG-2252, JEG-2260 and JEG-2261 on connect.html: a team called "SF" or "K" keeps its roster, a priced player the player
table lacks stays on his team, and a Yahoo roster's defense above the bench is not a team.
A team whose name starts with a number is read on a page with no records.

Before, both teams were lost with their players, and the player's line and the defense's each started a team of its own. The players are chosen by
rule from the build under test, and the test takes one of them out of the page's player table, so no published data can change
a result. The reader's rules for each line are in tests/test_team_names_paste.js and
tests/test_defense_above_bench_paste.mjs.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import serve

READY = "() => window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls() && DDF.link && DDF.link.table && DDF.leaguePaste"
# 24 priced players the table holds, none with a surname another player has
CHOOSE = r"""() => {
  const last = n => n.split(' ').pop(), held = new Set(DDF.link.table(1).map(r => r.split('|')[3])), priced = DDF.engine.players();
  const all = priced.concat(DDF.engine.unpriced()).map(p => last(p.n));
  return priced.filter(p => held.has(String(p.key)) && /^[A-Z][a-z]+ [A-Z][a-z]{3,}$/.test(p.n) && /^[A-Z]{2,3}$/.test(p.team) && all.filter(s => s === last(p.n)).length === 1)
    .slice(0, 24).map(p => ({name: p.n, pos: p.pos, team: p.team}));
}"""
WITHOUT = "name => { const table = DDF.link.table; DDF.link.table = v => table.call(DDF.link, v).filter(r => r.split('|')[0] !== name); }"


def setUpModule():
    _render_env.ensure_built()


class TeamNamesPasteTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright, Error as PlaywrightError
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        cls._serve = serve()
        cls.base = cls._serve.__enter__()
        cls.addClassCleanup(cls._serve.__exit__, None, None, None)
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        exe = _render_env.chromium_executable(cls.pw)
        try:
            cls.browser = cls.pw.chromium.launch(args=_render_env.HERMETIC_ARGS, **({"executable_path": exe} if exe else {}))
        except PlaywrightError as exc:
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc
        cls.addClassCleanup(cls.browser.close)

    def check(self, names, late=False, yahoo=False, records=True):
        """Paste four teams of six; yahoo: its cells ("Tb - RB") and a defense above the bench; late: the page's player table lacks the third player of the first team."""
        page = self.browser.new_page(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
        self.addCleanup(page.close)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"{self.base}/connect.html", wait_until="domcontentloaded")
        page.wait_for_function(READY, timeout=90000)
        players = page.evaluate(CHOOSE)
        self.assertEqual(len(players), 24)
        teams = [players[t::4] for t in range(4)]
        if late:
            page.evaluate(WITHOUT, teams[0][2]["name"])
        lines = []
        for t, name in enumerate(names):
            lines.append(f"{name} ({5 - t}-{1 + t})" if records else name)
            for k, p in enumerate(teams[t]):
                if yahoo and k == 4:
                    nick, code = (("Chiefs", "Kc"), ("Jets", "Nyj"), ("Ravens", "Bal"), ("Broncos", "Den"))[t]
                    lines += ["DEF", nick, f"{code} - DEF"]
                cell = f"{p['team'].capitalize()} - {p['pos']}" if yahoo else f"{p['pos']} - {p['team']}"
                lines += [p["pos"] if k < 4 else "BN", p["name"], cell]
        page.fill("#rosters", "\n".join(lines))
        page.click("#recognize-button")
        page.wait_for_selector("#recognized:not([hidden])", timeout=30000)
        kept = page.evaluate("() => JSON.parse(sessionStorage.getItem('ddf:pasted')).teams")
        self.assertEqual([[t["name"], sorted(p["name"] for p in t["players"])] for t in kept], [[n, sorted(p["name"] for p in team)] for n, team in zip(names, teams)])
        self.assertIn(f"4 teams and {28 if yahoo else 24} players", page.text_content("#recognition-summary"))
        self.assertEqual(errors, [])

    def test_teams_called_sf_and_k(self):
        self.check(["Alpha Dogs", "SF", "Gamma Rays", "K"])

    def test_a_priced_player_the_table_lacks(self):
        self.check(["Alpha Dogs", "Beta Blockers", "Gamma Rays", "Delta Force"], late=True)

    def test_a_yahoo_defense_above_the_bench(self):
        self.check(["Alpha Dogs", "Beta Blockers", "Gamma Rays", "Delta Force"], yahoo=True)

    def test_names_that_start_with_a_number(self):
        self.check(["Alpha Dogs", "1st and Ten", "12 Monkeys", "Delta Force"], yahoo=True, records=False)


if __name__ == "__main__":
    unittest.main()
