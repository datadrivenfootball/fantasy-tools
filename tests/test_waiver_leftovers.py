"""JEG-2238: what the review of the kicker and defense drop (JEG-2237) left over, on the rendered pages.

- One player count for a team. A paste keeps kicker and defense lines apart; Waivers and Edit teams counted them, Setup and Team
  didn't (16 and 13). They now agree, as in the saved copy of the league: with a kicker on IR, and with a kicker line that was
  also read as a player (one player). Connect's own count (league-paste.js, which also runs without site.js) follows the same rule.
- Waivers, with a list of available players entered: Undo puts the player back where he was on the list, after a reload and
  with several moves. A list cleared since stays empty: one name would replace "everyone available".
- Undo in a browser that keeps nothing says so.
- Build a Trade, opened by a pickup whose drop it no longer has (a pickup confirmed there), says so. Any other pickup: no note.
  The sentence goes once the reader picks a drop, confirms, or leaves for another tab, and only a fresh load brings it back.
"""
from __future__ import annotations

import re
import unittest
from urllib.parse import quote

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_ddf_why import _launch
from tests.test_team_engine_parity import seed_script
from tests.test_waiver_kdef_drop import SPARE, good_free_agents, spare_league
from tests.test_waiver_kdef_toggle import PAGES, READY, saved_script

NOTE = "{} is not on your roster on this page, so a different player is picked to drop."
NOT_SAVED = "That did not save. Try again."
# page: (its count of my team is there, that count)
COUNTS = {
    "setup.html": "() => [...document.querySelectorAll('.setup-option .player-count')].map(e => e.textContent)",
    "teams.html": "() => [...document.querySelectorAll('#tm-teams small')].map(e => e.textContent)",
    "team.html": "() => { const e = document.querySelector('#sub-roster'); return /player/.test(e.textContent) ? [e.textContent] : []; }",
    "waivers.html": "() => { const e = document.querySelector('#roster-line'); return /player/.test(e.textContent) ? [e.textContent] : []; }",
}
LIST = "() => [...document.querySelectorAll('#list li')].map(e => e.firstChild.textContent.trim())"
NO_STORAGE = "() => { Storage.prototype.setItem = () => { throw new Error('full'); }; }"


def odd_league() -> dict:
    """My team also has a kicker on IR; Team 02's kicker line was read as a player too."""
    lg = spare_league("DEF")
    lg["teams"][0]["unmatched"].append({"line": "IR Hurt Kicker", "pos": "K", "team": "NYJ", "key": "x:K:NYJ", "reason": "kdef", "slot": "IR"})
    line = lg["teams"][1]["unmatched"][0]["line"]
    lg["teams"][1]["players"].append({"name": "Kicker 1", "key": None, "pos": "K", "line": line})
    return lg


class WaiverLeftoversTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        for page in (*COUNTS, "build.html"):
            if not (DIST / page).exists():
                raise _render_env.unavailable(f"dist/{page} is not built")
        cls.sync_playwright = staticmethod(sync_playwright)
        cls.free = good_free_agents(sync_playwright)

    def setUp(self):
        self._pw = self.sync_playwright()
        self.browser = _launch(self._pw.__enter__())
        self.addCleanup(lambda: self._pw.__exit__(None, None, None))
        self.addCleanup(self.browser.close)

    def _page(self, base, script):
        page = self.browser.new_page(viewport={"width": 1280, "height": 900})
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(script)
        return page

    def _waivers(self, base, page, kdef=False):
        page.goto(f"{base}/waivers.html", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function(READY["waivers.html"], timeout=180000)
        page.select_option(PAGES["waivers.html"]["basis"], "both")
        page.select_option(PAGES["waivers.html"]["min"], "0")
        page.set_checked(PAGES["waivers.html"]["box"], kdef)

    def _add(self, page, name=None):
        """Add to my team: the first pickup, or the one adding `name`."""
        card = page.locator("#adds [data-pickup]", has_text=name).first if name else page.locator("#adds [data-pickup]").first
        added = card.locator("b").first.inner_text().split(" · ")[0]
        card.locator("[data-add-move]").click()
        page.click("#confirm-yes")
        return added

    # ---------- one count ----------
    def _counts(self, base, page):
        got = {}
        for name, read in COUNTS.items():
            page.goto(f"{base}/{name}", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_function(f"() => ({read})().length", timeout=120000)
            got[name] = page.evaluate(read)
        return got

    def test_every_page_counts_a_team_the_same(self):
        with serve(DIST) as base:
            for case, lg, mine, theirs in (("spare defense", spare_league("DEF"), 16, 16), ("IR kicker, a line read twice", odd_league(), 17, 16)):
                with self.subTest(case):
                    page = self._page(base, seed_script(lg))
                    got = self._counts(base, page)
                    page.goto(f"{base}/team.html", wait_until="domcontentloaded")
                    page.wait_for_function("() => document.querySelector('#pos-grid .posname')", timeout=120000)
                    no_value = page.evaluate("() => [...document.querySelectorAll('#pos-grid tr')].filter(r => /^Not priced/.test(r.textContent)).map(r => r.querySelector('.players').textContent).join('')")
                    number = {name: [int(re.search(r"\d+", t)[0]) for t in texts] for name, texts in got.items()}
                    self.assertEqual({name: n[0] for name, n in number.items()}, dict.fromkeys(COUNTS, mine))
                    self.assertEqual([number[p][1] for p in ("setup.html", "teams.html")], [theirs, theirs])
                    self.assertIn(f"{mine} players ({mine - 13} not priced)", got["team.html"][0], "Team says how many of them have no value")
                    self.assertEqual(len(no_value.split(" · ")), mine - 13)
                    self.assertIn(SPARE["DEF"], no_value)
                    page.goto(f"{base}/teams.html", wait_until="domcontentloaded")
                    page.wait_for_function("() => /player/.test(document.querySelector('#tm-editor-sub').textContent)", timeout=60000)
                    self.assertEqual(page.inner_text("#tm-editor-sub"), f"{mine} players")
                    page.goto(f"{base}/connect.html", wait_until="domcontentloaded")
                    page.wait_for_function("() => window.DDF && DDF.leaguePaste && DDF.rosterCount", timeout=60000)
                    self.assertEqual(page.evaluate("lg => lg.teams.map(t => DDF.leaguePaste.teamCount(t).all)", lg), page.evaluate("lg => lg.teams.map(t => DDF.rosterCount(t))", lg))
                    self.assertEqual(page.errors, [])
                    page.close()
            with self.subTest("the saved copy"):
                page = self._page(base, saved_script(spare_league("DEF")))
                got = self._counts(base, page)
                self.assertEqual({name: int(re.search(r"\d+", t[0])[0]) for name, t in got.items()}, dict.fromkeys(COUNTS, 16))
                self.assertIn("16 players (3 not priced)", got["team.html"][0])
                page.close()

    def test_the_count_follows_a_dropped_kicker_or_defense(self):
        with serve(DIST) as base:
            page = self._page(base, seed_script(spare_league("DEF", self.free)))
            self._waivers(base, page, kdef=True)
            self._add(page)
            self.assertIn("Your roster: 16 players", page.inner_text("#roster-line"))
            page.goto(f"{base}/team.html", wait_until="domcontentloaded")
            page.wait_for_function(f"() => ({COUNTS['team.html']})().length", timeout=120000)
            self.assertIn("16 players (2 not priced)", page.inner_text("#sub-roster"))
            self.assertNotIn(SPARE["DEF"], page.inner_text("#pos-grid"))
            page.close()

    # ---------- Undo ----------
    def _entered(self, base, page):
        """A list of three available players, each a pickup also after the other two are added; returns their names in the list's order."""
        self._waivers(base, page)
        names = page.evaluate("keys => keys.map(k => DDF.engine.player(k).n)", self.free)
        page.evaluate("() => { document.querySelector('#entry').open = true; }")
        page.fill("#pool", "\n".join(names))
        page.click("#paste-add")
        page.wait_for_function("() => document.querySelectorAll('#list li').length === 3", timeout=60000)
        self.assertEqual(sorted(page.evaluate(LIST)), sorted(names))
        self.assertEqual(page.locator("#adds [data-pickup]").count(), 3, "each is a pickup")
        return page.evaluate(LIST)

    def test_undo_puts_the_player_back_on_the_entered_list(self):
        with serve(DIST) as base:
            page = self._page(base, saved_script(spare_league("DEF", self.free)))
            names = self._entered(base, page)
            self._add(page, names[1])
            self.assertEqual(page.evaluate(LIST), [names[0], names[2]])
            page.click("#undo-move")
            self.assertEqual(page.evaluate(LIST), names, "back where he was")
            self.assertEqual(page.inner_text("#moves-status"), "Last move undone.")
            first = self._add(page)
            second = self._add(page)
            left = [n for n in names if n not in (first, second)]
            self.assertEqual(page.evaluate(LIST), left)
            page.reload()
            self._waivers(base, page)
            self.assertEqual(page.evaluate(LIST), left)
            page.click("#undo-move")
            self.assertEqual(page.evaluate(LIST), [n for n in names if n != first], "the last move first")
            page.click("#undo-move")
            self.assertEqual(page.evaluate(LIST), names)
            page.reload()
            self._waivers(base, page)
            self.assertEqual(page.evaluate(LIST), names)
            self._add(page)
            page.click("#clear-list")
            page.click("#undo-move")
            self.assertEqual(page.evaluate(LIST), [], "the reader cleared the list")
            self.assertEqual(page.errors, [])
            page.close()

    def test_undo_says_when_it_did_not_save(self):
        with serve(DIST) as base:
            page = self._page(base, saved_script(spare_league("DEF", self.free)))
            names = self._entered(base, page)
            added = self._add(page)
            state = "() => [DDF.league.moves().length, DDF.league.myTeam().players.map(p => p.n || p.name)]"
            before, left = page.evaluate(state), page.evaluate(LIST)
            self.assertIn(added, before[1])
            page.evaluate(NO_STORAGE)
            page.click("#undo-move")
            self.assertEqual(page.inner_text("#moves-status"), NOT_SAVED)
            self.assertEqual((page.evaluate(state), page.evaluate(LIST)), (before, left))
            self.assertEqual(len(left), len(names) - 1)
            self.assertEqual(page.errors, [])
            page.close()

    # ---------- Build ----------
    def test_build_says_when_the_drop_is_not_on_its_roster(self):
        def opened(page, href):
            page.goto(href, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_function("() => document.querySelector('#wv-roster input:checked') && document.querySelector('.wv-add')", timeout=120000)
            return page.evaluate("() => [document.querySelector('#wv-roster input:checked').closest('label').querySelector('span').firstChild.textContent, document.querySelector('#prefill-note').hidden ? '' : document.querySelector('#prefill-note').textContent]")

        with serve(DIST) as base:
            for script in (saved_script, seed_script):
                for kdef in (False, True):
                    with self.subTest(source=script.__name__, kdef=kdef):
                        page = self._page(base, script(spare_league("DEF", self.free)))
                        self._waivers(base, page, kdef)
                        links = page.evaluate("() => [...document.querySelectorAll('#adds [data-pickup]')].map(c => [c.querySelector('a').href, c.querySelectorAll('b')[1].textContent])")
                        drop = next(d for i, (_, d) in enumerate(links) if d in [x[1] for x in links[:i]])   # two pickups that name the same drop
                        links = [x for x in links if x[1] == drop]
                        self.assertEqual(opened(page, links[0][0]), [drop, ""])
                        page.click("#wv-confirm")
                        picked, note = opened(page, links[1][0])
                        self.assertNotEqual(picked, drop)
                        self.assertEqual(note, NOTE.format(drop))
                        self.assertFalse(page.evaluate("() => document.documentElement.scrollWidth > innerWidth + 1"))
                        self.assertEqual(page.errors, [])
                        page.close()

    def test_build_drops_the_sentence_once_it_is_no_longer_true(self):
        note = "() => document.querySelector('#prefill-note').hidden ? '' : document.querySelector('#prefill-note').textContent"
        confirm = ["#wv-confirm"]
        cases = {   # clicks, each followed by a look: the sentence is gone and stays gone
            "another drop": ["#wv-roster label:has(input:not(:checked))"],
            "confirm, then Undo": confirm + ["#wv-undo"],
            "the trade tab and back": ["[data-pick-kind=trade]", "[data-pick-kind=waivers]"],
        }
        with serve(DIST) as base:
            page = self._page(base, saved_script(spare_league("DEF", self.free)))
            self._waivers(base, page)
            add = page.locator("#adds [data-pickup] b").first.inner_text().split(" · ")[0]
            gone = page.evaluate("() => DDF.league.current().teams[1].players[0].n")
            link = f"{base}/build.html?mode=league&waivers=1&drop={quote(gone)}&add={quote(add)}"
            for name, clicks in cases.items():
                with self.subTest(name):
                    page.goto(link, wait_until="domcontentloaded", timeout=60000)
                    page.wait_for_function("() => document.querySelector('.wv-add.is-picked')", timeout=120000)
                    self.assertEqual(page.evaluate(note), NOTE.format(gone), "a fresh load says it")
                    page.click("[data-min='0']")
                    self.assertEqual(page.evaluate(note), NOTE.format(gone), "a filter changes no drop")
                    for selector in clicks:
                        page.locator(selector).first.click()
                        self.assertEqual(page.evaluate(note), "", selector)
            with self.subTest("the Prefilled note stays"):
                give = page.evaluate("() => DDF.league.myTeam().players[0].n")
                page.goto(f"{base}/build.html?mode=league&give={quote(give)}&get={quote(gone)}", wait_until="domcontentloaded", timeout=60000)
                page.wait_for_function(f"() => ({note})()", timeout=120000)
                before = page.evaluate(note)
                self.assertTrue(before.startswith("Prefilled: "), before)
                page.click("[data-pick-kind=waivers]")
                page.locator("#wv-roster label:has(input:not(:checked))").first.click()
                page.click("[data-pick-kind=trade]")
                self.assertEqual(page.evaluate(note), before)
            self.assertEqual(page.errors, [])
            page.close()


if __name__ == "__main__":
    unittest.main()
