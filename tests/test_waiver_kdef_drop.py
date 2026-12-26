"""JEG-2237: a pickup whose drop is a kicker or defense ("Include kickers and defenses" checked) really drops him.

Before: "Add to my team" on waivers.html added the player, said the defense goes to Waivers, kept him and offered him again.
"Evaluate pickup" opened Build a Trade with another player as the drop, without a word.

What we guard, on the rendered pages, in a saved league (K and DEF among the players) and a pasted one (their lines kept apart):
- Add to my team: he leaves, nobody else does, the roster count and the open spots stay, a reload agrees, and Undo gives
  back the same roster, count and pickups.
- Nobody is lost: a double click, the same move twice, a player to add who is unknown or already on a team, a browser that
  does not save, and a kicker on IR.
- Evaluate pickup, from both pages: Build has him as the picked drop, in the claim note and with the gain the pickup shows.
  He is never the suggested drop, and Build's roster move and its Undo work with him. A pickup with an ordinary drop
  lists no kicker or defense.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_ddf_why import _launch
from tests.test_team_engine_parity import seed_script
from tests.test_waiver_kdef_toggle import PAGES, READY, league, saved_script

SPARE = {"K": "K Al Spare", "DEF": "Bears D/ST"}
TEAM = r"""() => { const c = DDF.league.current(), me = DDF.league.myTeam();
  return {names: me.players.map(p => p.unpriced ? p.name : p.n).concat(me.unmatched.map(u => u.line)).sort(),
    line: document.querySelector('#roster-line').textContent, open: DDF.find.openSpots(c, me, DDF.find.context().shape),
    pickups: [...document.querySelectorAll('#adds [data-pickup]')].map(e => [e.dataset.add, e.dataset.drop, e.dataset.pickupGain])}; }"""
BUILD = r"""() => { const on = document.querySelector('#wv-roster input:checked'), best = document.querySelector('.wv-add.is-picked');
  return {drop: on && on.closest('label').querySelector('span').firstChild.textContent, claim: document.querySelector('#claim').value,
    gain: best && best.querySelector('[data-gain]').dataset.gain, group: on && [...document.querySelectorAll('#wv-roster > *')].reduce((g, e) => e.contains(on) ? {at: g.now} : e.matches('.wv-group') && !g.at ? {now: e.textContent} : g, {}).at,
    suggested: (document.querySelector('.wv-sugg-tag') || {closest: () => ({textContent: ''})}).closest('label').textContent,
    options: [...document.querySelectorAll('#wv-roster label > span:first-of-type')].map(e => e.firstChild.textContent).sort(),
    charts: document.querySelector('#charts').textContent, overflow: document.documentElement.scrollWidth > innerWidth + 1}; }"""


# the best running backs and receivers in the build under test, by its own values
BEST = "() => DDF.engine.players().filter(p => p.pos === 'RB' || p.pos === 'WR').sort((a, b) => b.ddf - a.ddf).map(p => p.key)"


def good_free_agents(sync_playwright) -> list[str]:
    """The three best running backs and receivers not on my team (keys). With no team holding them, each is a pickup in any
    week's data, also after the other two are added. The players left over by the draft are not: some weeks one add ends them."""
    with serve(DIST) as base, sync_playwright() as pw:
        browser = _launch(pw)
        page = browser.new_page()
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.goto(f"{base}/waivers.html", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function("() => window.DDF && DDF.engine && DDF.engine.controls() && DDF.engine.players().length > 100", timeout=180000)
        mine = {p["key"] for p in league(spare=False)["teams"][0]["players"]}
        free = [k for k in page.evaluate(BEST) if k not in mine][:3]
        browser.close()
    return free


def spare_league(pos: str, free=()) -> dict:
    """12 full rosters; mine has one spare kicker or defense. free: players (keys) no team holds."""
    lg = league(spare=False)
    for t in lg["teams"]:
        t["players"] = [p for p in t["players"] if p["key"] not in free]
    lg["teams"][0]["unmatched"].append({"line": SPARE[pos], "pos": pos, "team": "CHI", "key": f"x:{pos}:CHI", "reason": "kdef"})
    return lg


SOURCES = {"saved": saved_script, "pasted": seed_script}


class WaiverKDefDropTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        for page in (*PAGES, "build.html"):
            if not (DIST / page).exists():
                raise _render_env.unavailable(f"dist/{page} is not built")
        cls.sync_playwright = staticmethod(sync_playwright)
        cls.free = good_free_agents(sync_playwright)

    def setUp(self):
        self._pw = self.sync_playwright()
        self.browser = _launch(self._pw.__enter__())
        self.addCleanup(lambda: self._pw.__exit__(None, None, None))
        self.addCleanup(self.browser.close)

    def _open(self, base, name, script, include=True, width=1280):
        page = self.browser.new_page(viewport={"width": width, "height": 900})
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(script)
        page.goto(f"{base}/{name}", wait_until="domcontentloaded", timeout=60000)
        self._list(page, name, include)
        return page

    @staticmethod
    def _list(page, name, include=True):
        """Every pickup with any gain."""
        page.wait_for_function(READY[name], timeout=180000)
        page.select_option(PAGES[name]["basis"], "both")
        page.select_option(PAGES[name]["min"], "0")
        page.set_checked(PAGES[name]["box"], include)

    def _build(self, page, href_from):
        page.goto(href_from, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function("() => document.querySelector('#wv-roster input') && document.querySelector('.wv-add')", timeout=120000)
        return page.evaluate(BUILD)

    def test_add_to_my_team_drops_him(self):
        with serve(DIST) as base:
            for source, script in SOURCES.items():
                for pos, spare in SPARE.items():
                    with self.subTest(source=source, pos=pos):
                        page = self._open(base, "waivers.html", script(spare_league(pos, self.free)))
                        before = page.evaluate(TEAM)
                        self.assertIn(spare, page.inner_text("#adds [data-pickup]"))
                        self.assertIn(f"Your roster: {len(before['names'])} players", before["line"], "the count holds kickers and defenses")
                        added = page.inner_text("#adds [data-pickup] b").split(" · ")[0]
                        page.click("#adds [data-add-move]")
                        self.assertEqual(page.inner_text("#confirm-text"), f"Move {added} from Waivers to My team, and {spare} to Waivers?")
                        page.dblclick("#confirm-yes")
                        after = page.evaluate(TEAM)
                        self.assertEqual(after["names"], sorted([n for n in before["names"] if n != spare] + [added]))
                        self.assertEqual((after["line"], after["open"]), (before["line"], before["open"]))
                        self.assertTrue(after["pickups"])
                        self.assertEqual([p for p in after["pickups"] if p[1].startswith("x:")], [], "he is gone, and the league starts the other one")
                        page.reload()
                        self._list(page, "waivers.html")
                        self.assertEqual(page.evaluate(TEAM), after, "a reload agrees")
                        page.click("#undo-move")
                        self.assertEqual(page.evaluate(TEAM), before, "Undo gives everything back")
                        page.reload()
                        self._list(page, "waivers.html")
                        self.assertEqual(page.evaluate(TEAM), before)
                        self.assertEqual(page.errors, [])
                        page.close()

    def test_nobody_is_lost(self):
        def with_ir(teams):
            teams[0]["entries"].insert(0, {"key": "x:DEF:ir", "name": "Hurt D/ST", "pos": "DEF", "slot": "IR"})

        with serve(DIST) as base:
            for source, script in SOURCES.items():
                with self.subTest(source=source):
                    page = self._open(base, "waivers.html", script(spare_league("DEF", self.free)))
                    before = page.evaluate(TEAM)
                    add, drop = before["pickups"][0][:2]
                    owned = page.evaluate("() => DDF.league.current().teams[1].players[0].key")
                    put = lambda moves: page.evaluate("m => { DDF.league.setMoves(m); }", [{"add": a, "drop": drop, "at": 1} for a in moves]) or page.evaluate(TEAM)  # noqa: B023,E731
                    self.assertEqual(put(["no-such-player"])["names"], before["names"], "nobody to add: he stays")
                    self.assertEqual(put([owned])["names"], before["names"], "the add is on another team: he stays")
                    once = put([add])
                    self.assertEqual(len(once["names"]), len(before["names"]))
                    self.assertNotIn(SPARE["DEF"], once["names"])
                    self.assertEqual(put([add, add]), once, "the same move twice is one move")
                    self.assertEqual(put([]), before)
                    # the browser keeps nothing: the page says so and the roster stays
                    page.evaluate("() => { Storage.prototype.setItem = () => { throw new Error('full'); }; }")
                    page.click("#adds [data-add-move]")
                    page.click("#confirm-yes")
                    self.assertEqual(page.evaluate(TEAM), before)
                    self.assertEqual(page.inner_text("#moves-status"), "That did not save. Try again.")
                    self.assertEqual(page.errors, [])
                    page.close()
            page = self._open(base, "waivers.html", saved_script(spare_league("DEF", self.free), with_ir))
            before = page.evaluate(TEAM)
            page.click("#adds [data-add-move]")
            page.click("#confirm-yes")
            after = page.evaluate(TEAM)
            self.assertEqual(sorted(set(before["names"]) - set(after["names"])), [SPARE["DEF"]], "only the spare one goes")
            self.assertEqual(page.evaluate("() => DDF.league.myTeam().offSpot.map(p => p.name)"), ["Hurt D/ST"], "the one on IR stays")
            self.assertEqual(after["open"], before["open"])

    def test_evaluate_pickup_opens_with_him(self):
        with serve(DIST) as base:
            for source, script in SOURCES.items():
                for pos, spare in SPARE.items():
                    for name, width in (("waivers.html", 1280), ("find.html", 375)):
                        with self.subTest(source=source, pos=pos, page=name):
                            page = self._open(base, name, script(spare_league(pos, self.free)), width=width)
                            card = page.locator(f"{PAGES[name]['cards']} [data-pickup]").first
                            self.assertTrue(card.get_attribute("data-drop").startswith("x:"))
                            gain = float(page.evaluate("n => (n === 'find.html' ? DDF.findPage.state.pickups : DDF.waiversPage.last()).results.find(r => r.drop).totalDelta", name))
                            got = self._build(page, card.locator("a", has_text="Evaluate pickup").evaluate("a => a.href"))
                            self.assertEqual(got["drop"], spare)
                            self.assertRegex(got["claim"], rf"^Waiver claim: add .+, drop {spare} \({pos}\)\.$")
                            self.assertAlmostEqual(float(got["gain"]), gain, delta=0.11)
                            self.assertEqual(got["group"], "Bench · DDF")
                            self.assertTrue(got["suggested"])
                            self.assertNotIn(spare, got["suggested"])
                            self.assertIn("DDF doesn’t value kickers and defenses yet, so there is nothing to draw here.", got["charts"])
                            self.assertFalse(got["overflow"])
                            page.click("#wv-confirm")
                            self.assertIn(f"dropped {spare}.", page.inner_text("#wv-move-status"))
                            self.assertNotIn(spare, page.evaluate(BUILD)["options"])
                            page.click("#wv-undo")
                            self.assertEqual({k: v for k, v in page.evaluate(BUILD).items() if k != "charts"}, {k: v for k, v in got.items() if k != "charts"})
                            self.assertEqual(page.errors, [])
                            page.close()

    def test_an_ordinary_drop_lists_no_kicker_or_defense(self):
        with serve(DIST) as base:
            for source, script in SOURCES.items():
                with self.subTest(source=source):
                    page = self._open(base, "waivers.html", script(spare_league("DEF", self.free)), include=False)
                    card = page.locator("#adds [data-pickup]").first
                    drop = card.locator("b").nth(1).inner_text()
                    got = self._build(page, card.locator("a").evaluate("a => a.href"))
                    self.assertEqual(got["drop"], drop)
                    self.assertEqual([o for o in got["options"] if o.startswith("K ") or "Defense" in o or "D/ST" in o], [])
                    self.assertEqual(len(got["options"]), 13)
                    self.assertEqual(page.errors, [])
                    page.close()


if __name__ == "__main__":
    unittest.main()
