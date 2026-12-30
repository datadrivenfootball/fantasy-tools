"""JEG-2229: a Sleeper rosters page pasted on connect.html reads as its real teams, never as teams named after NFL defenses.

Before, "NYJ" in Sleeper's "DEF", "NYJ", "Jets" was taken for the next team's name, so the page split into more teams than it
has. Two of the four here are really called KC and Jets. The players and kickers are chosen by rule from the build under test,
never by name. The reader's rules for each line are in tests/test_sleeper_rosters_paste.js.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import serve

READY = "() => window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls() && DDF.leaguePaste && window.TradeValueKDef"
TEAMS = ["Alpha Dogs", "KC", "Gamma Rays", "Jets"]
DEFENSES = [("KC", "Chiefs"), ("NYJ", "Jets"), ("SF", "49ers"), ("JAX", "Jaguars"), ("NYG", "Giants"), ("BAL", "Ravens"), ("LAR", "Rams"), ("DEN", "Broncos")]
# 24 priced players and 4 kickers, none with a surname another player or kicker has
CHOOSE = r"""() => {
  const plain = p => /^[A-Z][a-z]+ [A-Z][a-z]{3,}$/.test(p.name) && /^[A-Z]{2,3}$/.test(p.team), last = n => n.split(' ').pop();
  const priced = DDF.engine.players().map(p => ({name: p.n, pos: p.pos, team: p.team})), kickers = TradeValueKDef.kickers.map(k => ({name: k.name, pos: 'K', team: k.team}));
  const all = priced.concat(kickers, DDF.engine.unpriced().map(p => ({name: p.n}))).map(p => last(p.name)), one = p => plain(p) && all.filter(s => s === last(p.name)).length === 1;
  return {players: priced.filter(one).slice(0, 24), kickers: kickers.filter(one).slice(0, 4)};
}"""


def setUpModule():
    _render_env.ensure_built()


class SleeperRostersPasteTest(unittest.TestCase):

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

    def test_the_page_finds_its_real_teams(self):
        page = self.browser.new_page(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
        self.addCleanup(page.close)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"{self.base}/connect.html", wait_until="domcontentloaded")
        page.wait_for_function(READY, timeout=90000)
        got = page.evaluate(CHOOSE)
        self.assertEqual((len(got["players"]), len(got["kickers"])), (24, 4))
        lines, want = ["Sleeper", "LEAGUE", "TEAM", "PLAYERS"], []
        row = lambda slot, p: [slot, p["name"], f"{p['pos']} - {p['team']}"]
        for t, name in enumerate(TEAMS):
            players, kicker, defenses = got["players"][t::4], got["kickers"][t], [DEFENSES[t], DEFENSES[t + 4]]
            lines += [name, f"@manager{t}", f"{5 - t}-{1 + t}"] + sum((row(p["pos"], p) for p in players[:4]), [])
            lines += ["DEF", *defenses[0]] + row("K", kicker) + row("BN", players[4]) + ["BN", *defenses[1]] + row("BN", players[5])
            want.append([name, sorted(p["name"] for p in players), sorted([kicker["name"], defenses[0][1], defenses[1][1]])])
        page.fill("#rosters", "\n".join(lines))
        page.click("#recognize-button")
        page.wait_for_selector("#recognized:not([hidden])", timeout=30000)
        kept = page.evaluate("() => JSON.parse(sessionStorage.getItem('ddf:pasted')).teams")
        self.assertEqual([[t["name"], sorted(p["name"] for p in t["players"]), sorted(u["line"] for u in t["unmatched"])] for t in kept], want)
        self.assertIn("4 teams and 36 players", page.text_content("#recognition-summary"))
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
