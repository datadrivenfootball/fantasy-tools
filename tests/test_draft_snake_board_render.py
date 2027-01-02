"""Snake draft on the draft page (JEG-1959): app/draft/index.html in headless Chromium, ?beta=snake.

Gates covered here:
1. An auction page: with the flag on, every screen is the flag-off page byte for byte apart from the Draft type card,
   and the saved link is the same; with the flag off, not loading draft-snake.js changes nothing. (Checked once by hand
   against the page at origin/main e2c4b46d8 too: identical; see docs/claude-log/2026-12-24-jeg1959-snake-board.md.)
2. Setup, by clicks: Auction to Snake and back, our slot, the whole round 1 order, third-round reversal. A change that
   would move or drop a recorded pick asks first; not confirming keeps the picks and the control shows the old value.
3. Every pick goes to the team on the clock across a turn, with and without reversal.
4. The suggestions are DraftSnake.recompute's for the state, with the league's slots and our bench counts passed.
5. "Ours" is the pre-draft value, the same number in the list, the suggestions, the pick card and Values.
6. League changes: fetch, team count, slots, my team. Picks are never lost or moved without a confirm.
7. A link with the flag off, a link whose picks clash with its order, more picks than slots, a finished draft.
8. Keys: Enter on a focused button picks once, a held Enter once, auction keys nothing.
9. 375 px: no sideways scroll, and the Pick button is in view. Every pick recomputes and redraws in under 200 ms.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import serve
from tests.draft_app_fixture import bundle
from tests.test_draft_app_render import LEAGUE_FX, PAGE, preview_script

ROOT = Path(__file__).resolve().parents[1]
TIMER = re.compile(r"Recomputed in \d+ ms")
READY = "() => window.DraftApp && DraftApp.app.calc && document.querySelector('#app[data-view]') && DraftApp.app.token"
SLOTS = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 0, "K": 0, "DST": 0, "BN": 5}
KEYS = {p: [x["key"] for x in bundle()["players"] if x["pos"] == p] for p in ("QB", "RB", "WR", "TE", "K", "DST")}

# The suggestions as a caller outside the page would ask for them: everything is rebuilt from the saved state.
DIRECT = """(drop) => {
  const s = DraftApp.app.state, m = DraftApp.app.model, d = DraftCore.derive(s, m);
  const input = { order: { teams: s.league.teams.length, rounds: Object.values(s.league.slots).reduce((a, b) => a + b, 0),
      draftOrder: s.snake.draftOrder, thirdRoundReversal: s.snake.thirdRoundReversal },
    me: s.me, now: s.picks.length + 1, slots: s.league.slots,
    teams: d.teams.map(t => { const bench = {}; t.roster.filter(r => r.slot === 'BN').forEach(r => { bench[m.pos[r.key]] = (bench[m.pos[r.key]] || 0) + 1; });
      return drop === 'bench' ? { id: t.id, open: t.open } : { id: t.id, open: t.open, bench }; }),
    players: DraftSnake.playersFromModel(m, d.available) };
  if (drop === 'slots') delete input.slots;
  return DraftSnake.recompute(input);
}"""


def snake_order(n: int, rounds: int, first=None, reversal=False) -> list[int]:
    """The pick order, written out again so the page is not checked against its own code."""
    first, out, forward = list(first or range(n)), [], True
    for r in range(1, rounds + 1):
        out += first if forward else first[::-1]
        if not (reversal and r == 2):
            forward = not forward
    return out


def snake_state(picks=(), n=4, order=None, reversal=False, me=0, slots=None, **extra) -> dict:
    """picks: player keys; each goes to the team the order gives it."""
    seq = snake_order(n, 40, order, reversal)
    return {"v": 1, "me": me, "picks": [p if isinstance(p, list) else [p, seq[i], 0] for i, p in enumerate(picks)], "overrides": {},
            "league": {"teams": [{"name": "Team %s" % chr(65 + i), "budget": 200} for i in range(n)], "budget": 200, "minBid": 1,
                       "slots": slots or SLOTS},
            "snake": {"draftType": "snake", "draftOrder": list(order or range(n)), "thirdRoundReversal": reversal}, **extra}


class SnakeBoardPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise _render_env.unavailable("playwright is not installed")
        cls._server = serve(ROOT)
        cls.base = cls._server.__enter__()
        cls._pwcm = sync_playwright()
        cls.pw = cls._pwcm.__enter__()
        try:
            cls.browser = cls.pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
        except Exception as exc:
            cls._pwcm.__exit__(None, None, None)
            cls._server.__exit__(None, None, None)
            raise _render_env.unavailable(f"chromium could not start: {exc}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pwcm.__exit__(None, None, None)
        cls._server.__exit__(None, None, None)

    def open(self, query="?beta=snake", state=None, width=1280, fragment="", blank=(), routes=None):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.set_default_timeout(10000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        self.addCleanup(lambda: self.assertEqual(errors, []))
        for name in blank:
            page.route("**/" + name, lambda route: route.fulfill(status=200, content_type="text/javascript", body=""))
        for pattern, handler in (routes or {}).items():
            page.route(pattern, handler)
        page.add_init_script(preview_script(", state: " + json.dumps(state) if state else ""))
        page.goto(self.base.rstrip("/") + "/" + PAGE + query + fragment)
        page.wait_for_function(READY)
        return page

    def state(self, page):
        return page.evaluate("() => JSON.parse(JSON.stringify(DraftApp.app.state))")

    def picks(self, page):
        return page.evaluate("DraftApp.app.state.picks")

    def saved(self, page):
        """The state in the page's link, once the newest save is written."""
        return page.evaluate("""async () => { await DraftApp.app.latestSave();
          return JSON.parse(JSON.stringify(await DraftCore.decodeLink(location.hash))); }""")

    # -------------------------------------------------------------------- 1
    AUCTION = {"v": 1, "me": 3, "picks": [[k, i % 12, 3 + (i * 7) % 40] for i, k in enumerate(KEYS["RB"][:20] + KEYS["WR"][:20])]}
    SCREENS = """async () => { await DraftApp.app.latestSave(); const out = { hash: location.hash, state: JSON.stringify(DraftApp.app.state),
        head: document.querySelector('header').innerHTML, help: document.querySelector('#help').innerHTML, title: document.title, cards: 0 };
      for (const v of ['board', 'values', 'roster', 'setup']) {
        document.querySelector(`nav [data-view=${v}]`).click();
        const c = document.querySelector('#app').cloneNode(true), card = c.querySelector('#draft-type');
        if (card) { card.remove(); out.cards += 1; }
        out[v] = c.innerHTML; }
      document.querySelector('nav [data-view=board]').click();
      out.head = document.querySelector('header').innerHTML;
      return out; }"""

    def screens(self, page):
        return {k: TIMER.sub("_", v) if isinstance(v, str) else v for k, v in page.evaluate(self.SCREENS).items()}

    def test_auction_is_unchanged_apart_from_the_draft_type_card(self):
        # snake is DEFAULT_ON (JEG-1960): compare with every other default on but snake off,
        # so the only difference is the snake Draft type card.
        off, on = self.open("?beta=none,opponents,nominations,news", state=self.AUCTION), self.open(state=self.AUCTION)
        bare = self.open("?beta=none,opponents,nominations,news", state=self.AUCTION, blank=["draft-snake.js"])
        for page_round in range(2):
            a, b, c = self.screens(off), self.screens(on), self.screens(bare)
            self.assertEqual((a.pop("cards"), b.pop("cards"), c.pop("cards")), (0, 1, 0))
            for key in a:
                self.assertEqual(a[key], b[key], key)
                self.assertEqual(a[key], c[key], key)
            self.assertNotIn('"snake"', a["state"])
            self.assertNotIn("nake", a["setup"])
            for page in (off, on, bare):
                # S + team-letter removed in JEG-2291; use DraftApp API
                page.evaluate("() => { DraftApp.select(DraftApp.app.calc.derived.available[0]); DraftApp.setBid('7'); DraftApp.sell(1); }")
            self.assertEqual(len(self.picks(off)), 41 + page_round)

    # -------------------------------------------------------------------- 2
    def test_setup_clicks_end_to_end(self):
        page = self.open()  # a new draft opens on Setup
        self.assertEqual(page.get_attribute("#app", "data-view"), "setup")
        self.assertEqual(page.get_attribute("#snake-type-auction", "aria-pressed"), "true")
        page.click("#snake-type-snake")
        self.assertEqual(self.state(page)["snake"], {"draftType": "snake", "draftOrder": list(range(12)), "thirdRoundReversal": False})
        self.assertEqual(page.get_attribute("#snake-type-snake", "aria-pressed"), "true")
        page.select_option("#snake-slot", "4")
        self.assertEqual(self.state(page)["snake"]["draftOrder"], [1, 2, 3, 0] + list(range(4, 12)))
        page.click("#snake-trr-1")
        self.assertTrue(self.state(page)["snake"]["thirdRoundReversal"])
        # the whole order, top to bottom: each choice leaves the slots above it alone
        want = [7, 3, 11, 0, 5, 1, 9, 2, 10, 4, 8, 6]
        for i, team in enumerate(want):
            page.select_option("#snake-at-%d" % i, str(team))
            self.assertEqual(self.state(page)["snake"]["draftOrder"][:i + 1], want[:i + 1])
        self.assertEqual(page.input_value("#snake-slot"), "4")
        self.assertEqual(self.saved(page)["snake"], {"draftType": "snake", "draftOrder": want, "thirdRoundReversal": True})
        # and it drives the board
        page.keyboard.press("b")
        for _ in range(37):
            page.keyboard.press("Enter")
        self.assertEqual([p[1] for p in self.picks(page)], snake_order(12, 4, want, True)[:37])
        self.assertEqual({p[2] for p in self.picks(page)}, {0})
        self.assertIn("SNAKE DRAFT", page.inner_text(".brand"))

    def test_order_is_set_from_the_keyboard(self):
        page = self.open(state=snake_state())
        page.keyboard.press("l")
        page.focus("#snake-up-3")
        for want in ([0, 1, 3, 2], [0, 3, 1, 2], [3, 0, 1, 2]):  # focus follows the team up
            page.keyboard.press("Enter")
            self.assertEqual(self.state(page)["snake"]["draftOrder"], want)
        self.assertEqual(page.evaluate("document.activeElement.id"), "snake-at-0")
        page.focus("#snake-trr-1")
        page.keyboard.press("Enter")
        self.assertTrue(self.state(page)["snake"]["thirdRoundReversal"])

    def test_changes_that_move_a_pick_ask_first(self):
        made = KEYS["RB"][:10]  # 4 teams: into round 3
        page = self.open(state=snake_state(made))
        page.keyboard.press("l")
        before = self.state(page)
        # not confirmed: nothing changes, and the select shows the slot we still have
        page.select_option("#snake-slot", "3")
        self.assertIn("clears all 10 picks", page.inner_text("#snake-ask"))
        self.assertRegex(page.inner_text("#snake-ask"), r"^Change to: \S.*\. That would change who")  # says which change
        self.assertEqual((self.state(page), page.input_value("#snake-slot")), (before, "1"))
        page.select_option("#snake-at-1", "3")
        self.assertEqual((self.state(page), page.input_value("#snake-at-1")), (before, "1"))
        page.click("#snake-trr-1")
        self.assertEqual((self.state(page), page.get_attribute("#snake-trr-0", "aria-pressed")), (before, "true"))
        self.assertEqual(self.saved(page), before)
        page.click("[data-act=snake-keep]")
        self.assertEqual((self.state(page), page.locator("#snake-ask").count()), (before, 0))
        # leaving Setup drops the question; the picks are still there
        page.select_option("#snake-slot", "2")
        page.keyboard.press("b")
        page.keyboard.press("l")
        self.assertEqual(page.locator("#snake-ask").count(), 0)
        page.select_option("#snake-slot", "3")
        page.select_option("#snake-slot", "3")  # choosing again is not a yes
        self.assertEqual(self.state(page), before)
        page.click("#snake-sure")
        after = self.state(page)
        self.assertEqual((after["picks"], after["snake"]["draftOrder"]), ([], [1, 2, 0, 3]))
        self.assertEqual(self.saved(page), after)

    def test_a_change_that_moves_no_pick_keeps_them(self):
        # Reversal starts in round 3 and slots 3 and 4 have not picked: no recorded pick would change hands.
        page = self.open(state=snake_state(KEYS["RB"][:2]))
        page.keyboard.press("l")
        page.click("#snake-trr-1")
        page.select_option("#snake-at-2", "3")
        s = self.state(page)
        self.assertEqual((len(s["picks"]), s["snake"]["thirdRoundReversal"], s["snake"]["draftOrder"]), (2, True, [0, 1, 3, 2]))

    def test_back_to_auction_confirms_then_clears(self):
        page = self.open(state=snake_state(KEYS["RB"][:5]))
        page.keyboard.press("l")
        page.click("#snake-type-auction")
        self.assertIn("clears the 5 picks", page.inner_text("#snake-msg"))
        self.assertEqual((len(self.picks(page)), "snake" in self.state(page)), (5, True))
        page.click("#snake-type-auction")
        s = self.saved(page)
        self.assertEqual((s["picks"], "snake" in s), ([], False))
        self.assertIn("AUCTION DRAFT", page.inner_text(".brand"))
        self.assertEqual(page.title(), "DDF · Auction draft")
        page.keyboard.press("b")  # the auction board works again
        # M shortcut removed in JEG-2291; use DraftApp API
        page.evaluate("() => { DraftApp.select(DraftApp.app.calc.derived.available[0]); DraftApp.setBid('9'); DraftApp.sell(DraftApp.app.state.me); }")
        self.assertEqual([p[1:] for p in self.picks(page)], [[0, 9]])
        # and auction sales are confirmed on the way to snake
        page.keyboard.press("l")
        page.click("#snake-type-snake")
        self.assertIn("clears the 1 sale ", page.inner_text("#snake-msg"))
        self.assertEqual((len(self.picks(page)), "snake" in self.state(page)), (1, False))
        page.click("#snake-type-snake")
        self.assertEqual((self.picks(page), "snake" in self.state(page)), ([], True))

    def test_double_click_does_not_confirm_or_pick_twice(self):
        page = self.open(state=snake_state(KEYS["RB"][:5]))
        page.dblclick("#rows tr:nth-child(1) button[data-pick]")
        self.assertEqual(len(self.picks(page)), 6)
        page.keyboard.press("l")
        page.dblclick("#snake-type-auction")
        self.assertEqual(len(self.picks(page)), 6)

    # -------------------------------------------------------------------- 3
    def test_picks_across_the_turns(self):
        for reversal in (False, True):
            page = self.open(state=snake_state(reversal=reversal, me=3))
            want = snake_order(4, 4, None, reversal)
            self.assertEqual(want[8:12], [3, 2, 1, 0] if reversal else [0, 1, 2, 3])
            for n in range(16):
                self.assertEqual(page.inner_text("#snake-now"), "%d.%02d" % (n // 4 + 1, n % 4 + 1))
                who = "We are" if want[n] == 3 else "Team %s is" % chr(65 + want[n])
                self.assertIn(who + " on the clock", page.inner_text("#snake-on"))
                if n % 2:
                    page.click("#rows tr:nth-child(2) button[data-pick]")
                else:
                    page.keyboard.press("Enter")
            self.assertEqual([p[1] for p in self.picks(page)], want)
            # the grid: a team keeps its column, the pick number says when, our column is marked, name and position
            cells = page.evaluate("""() => [...document.querySelectorAll('.snake-grid td')].map(td => ({ no: Number(td.dataset.no),
              col: td.cellIndex - 1, row: td.parentNode.rowIndex, label: td.querySelector('.sg-no').textContent, me: td.classList.contains('sg-me'),
              name: (td.querySelector('.sg-name') || {}).textContent, pos: (td.querySelector('.sg-pos') || {}).textContent }))""")
            order, picks = snake_order(4, 12, None, reversal), self.picks(page)
            self.assertEqual(sorted(c["no"] for c in cells), list(range(1, 49)))
            info = page.evaluate("Object.fromEntries(Object.entries(DraftApp.app.model.players).map(([k, p]) => [k, [p.name, p.pos]]))")
            for c in cells:
                self.assertEqual((order[c["no"] - 1], (c["no"] - 1) // 4 + 1, c["col"] == 3), (c["col"], c["row"], c["me"]))
                self.assertEqual(c["label"], "%d.%02d %d" % ((c["no"] - 1) // 4 + 1, (c["no"] - 1) % 4 + 1, c["no"]))
                if c["no"] <= 16:
                    self.assertEqual([c["name"], c["pos"]], info[picks[c["no"] - 1][0]])
            arrows = page.evaluate("[...document.querySelectorAll('.sg-dir')].map(x => x.textContent).slice(0, 5).join('')")
            self.assertEqual(arrows, "→←←→←" if reversal else "→←→←→")

    # -------------------------------------------------------------------- 4
    def test_suggestions_are_a_direct_recompute_call(self):
        # Us (team 0, picks 1, 8, 9, 16, 17, 24, 25, 32, 33): starters full, then a second QB and a fourth RB on the bench.
        ours = [KEYS["QB"][0], KEYS["RB"][0], KEYS["RB"][1], KEYS["WR"][0], KEYS["WR"][1], KEYS["TE"][0], KEYS["RB"][2], KEYS["QB"][1], KEYS["RB"][3]]
        seq = snake_order(4, 12)
        for n, on_clock in ((32, True), (34, False)):
            mine, theirs = iter(ours), iter(KEYS["WR"][2:22] + KEYS["RB"][4:24])
            picks = [next(mine) if t == 0 else next(theirs) for t in seq[:n]]
            page = self.open(state=snake_state(picks))
            direct = page.evaluate(DIRECT, None)
            self.assertEqual(direct["onClock"], on_clock)
            self.assertEqual(page.evaluate("JSON.parse(JSON.stringify(DraftApp.app.snakeCalc.rec))"), json.loads(json.dumps(direct)))
            shown = page.evaluate("""[...document.querySelectorAll('#snake-recs li')].map(li => [li.querySelector('[data-nom]').dataset.nom, li.querySelector('p').textContent])""")
            self.assertEqual([k for k, _ in shown], [r["key"] for r in direct["recs"]])
            self.assertEqual(len(shown), 3)
            for (_, text), r in zip(shown, direct["recs"]):
                self.assertTrue(text.startswith(r["reason"] if r["value"] > 0 else "No draft value of ours. Market rank %d." % r["rank"]), text)
            rows = {r["key"]: r for r in direct["rows"]}
            for key, gone in page.evaluate("[...document.querySelectorAll('#rows tr')].map(r => [r.dataset.key, r.querySelector('[data-f=gone]').textContent])"):
                self.assertTrue(gone.endswith("%d%%" % int(rows[key]["pGone"] * 100 + 0.5)), (gone, rows[key]["pGone"]))
                self.assertEqual("Likely there" in gone, rows[key]["stillThere"])
            # The page must pass both slots and bench: without either, our later backups score too high here.
            got = page.evaluate("DraftApp.app.snakeCalc.rec.recs.map(r => [r.key, r.score])")
            for drop in ("slots", "bench"):
                self.assertNotEqual([[r["key"], r["score"]] for r in page.evaluate(DIRECT, drop)["recs"]], got, drop)

    # -------------------------------------------------------------------- 5
    def test_ours_does_not_move_and_is_one_number_everywhere(self):
        page = self.open(state=snake_state())
        cells = "Object.fromEntries([...document.querySelectorAll('#rows tr')].map(r => [r.dataset.key, r.querySelector('[data-f=ours]').textContent]))"
        first = page.evaluate(cells)
        for _ in range(20):
            page.keyboard.press("Enter")
        later = page.evaluate(cells)
        for key in set(first) & set(later):
            self.assertEqual(first[key], later[key])
        for key, text in page.evaluate("[...document.querySelectorAll('#snake-recs [data-nom]')].map(b => [b.dataset.nom, b.querySelector('.num').textContent])"):
            self.assertEqual(text, later[key])
        self.assertEqual(page.inner_text("#block-ours"), later[page.evaluate("DraftApp.app.sel")])
        page.keyboard.press("v")
        for key, text in page.evaluate("[...document.querySelectorAll('#vrows tr')].map(r => [r.dataset.key, r.querySelector('[data-f=ours]').textContent])"):
            if key in later:
                self.assertEqual(text, later[key])

    def test_list_order_and_position_chips(self):
        page = self.open(state=snake_state(slots={**SLOTS, "K": 1, "DST": 1}))
        self.assertEqual(page.evaluate("[...document.querySelectorAll('[data-pos]')].map(b => b.textContent)"), ["All", "QB", "RB", "WR", "TE", "K", "DST"])
        ours = page.evaluate("[...document.querySelectorAll('#rows [data-f=ours]')].map(c => Number(c.textContent.slice(1)))")
        self.assertEqual(ours, sorted(ours, reverse=True))
        for pos in ("K", "DST"):
            page.click("[data-pos=%s]" % pos)
            self.assertEqual(page.evaluate("[...document.querySelectorAll('#rows tr')].map(r => r.dataset.key)"), KEYS[pos])  # market rank order
            self.assertEqual(page.evaluate("DraftApp.app.sel"), KEYS[pos][0])  # Enter picks someone in the list
        page.keyboard.press("Enter")
        self.assertEqual(self.picks(page), [[KEYS["DST"][0], 0, 0]])

    def test_adp_column_only_when_the_pull_has_it(self):
        page = self.open(state=snake_state())
        heads = "[...document.querySelectorAll('#snake-list thead th')].map(t => t.textContent)"
        self.assertNotIn("ADP", page.evaluate(heads))
        self.assertNotIn("fantasyfootballcalculator", page.content())
        before = page.evaluate("JSON.stringify([DraftApp.app.snakeCalc.rec, DraftApp.app.model.prices])")
        first, second = page.evaluate("""() => { const a = DraftApp.app, ks = [...document.querySelectorAll('#rows tr')].map(r => r.dataset.key), f = a.model.formats.ecr;
          a.bundle.adp = { [f]: { from: '2026-09-08', to: '2026-09-13', teams: 12 } };
          a.model.players[ks[0]].adp = { [f]: 7 };
          document.querySelector('[data-pos=ALL]').click(); return ks; }""")[:2]
        self.assertEqual(page.evaluate(heads)[:5], ["Player", "Ours", "Rank", "ADP", "Tier"])
        cell = lambda k: page.locator(f'#rows tr[data-key="{k}"] [data-f=adp]').text_content()
        self.assertEqual((cell(first), cell(second)), ("7.0", "–"))
        self.assertEqual(page.evaluate("[...new Set([...document.querySelectorAll('#rows tr')].map(r => r.cells.length))]"), [7])
        self.assertEqual(page.get_attribute("a[href*=fantasyfootballcalculator]", "href"), "https://fantasyfootballcalculator.com")
        self.assertEqual(page.evaluate("JSON.stringify([DraftApp.app.snakeCalc.rec, DraftApp.app.model.prices])"), before)  # reading only

    def test_search_keeps_the_snake_list(self):
        page = self.open(state=snake_state())
        page.keyboard.press("/")
        page.keyboard.type("WR Player 3")
        self.assertEqual(page.locator("#rows tr").count(), 10)
        self.assertEqual(page.locator("#rows button[data-pick]").count(), 10)
        self.assertEqual(page.locator("#rows [data-f=walk]").count(), 0)
        page.keyboard.press("Enter")   # selects
        self.assertEqual(self.picks(page), [])
        page.keyboard.press("Enter")   # picks
        self.assertEqual(self.picks(page), [[KEYS["WR"][29], 0, 0]])
        self.assertEqual(page.input_value("#q"), "")

    # -------------------------------------------------------------------- 6
    def test_fetching_a_league(self):
        fx = lambda name: (LEAGUE_FX / name).read_text()

        def sleeper(route):
            url = route.request.url
            route.fulfill(status=200, content_type="application/json", headers={"access-control-allow-origin": "*"},
                          body=fx("sleeper_drafts.json") if "/drafts" in url else fx("sleeper_users.json") if "/users" in url else fx("sleeper_league.json"))

        page = self.open(state=snake_state(KEYS["RB"][:5], order=[2, 0, 1, 3], reversal=True), routes={"**/api.sleeper.app/**": sleeper})
        page.keyboard.press("l")
        before, want = self.state(page), json.loads(fx("sleeper_league.json"))
        page.fill("#league-ref", "https://sleeper.com/leagues/%s" % want["league_id"])
        page.click("button[data-act=fetch-league]")
        page.wait_for_function("() => /clears the 5 picks/.test((document.querySelector('#league-msg') || {}).textContent)")
        self.assertEqual(self.state(page), before)
        page.click("button[data-act=fetch-league]")
        page.wait_for_function("() => DraftApp.app.state.league.platform === 'sleeper'")
        n, s = want["total_rosters"], self.state(page)
        self.assertEqual((s["picks"], s["snake"]), ([], {"draftType": "snake", "draftOrder": list(range(n)), "thirdRoundReversal": True}))
        self.assertIn("now the league's team list", page.inner_text("#snake-msg"))
        # the same teams again: the order entered by hand and our team stay
        page.select_option("select[data-lg=me]", "2")
        page.select_option("#snake-slot", "1")
        kept = self.state(page)
        page.click("button[data-act=fetch-league]")
        page.wait_for_function("() => /order is unchanged/.test((document.querySelector('#snake-msg') || {}).textContent)")
        self.assertEqual((self.state(page)["snake"], self.state(page)["me"]), (kept["snake"], 2))
        # a paste with picks recorded changes nothing until it is confirmed
        page.keyboard.press("Escape")
        page.evaluate("document.activeElement.blur()")
        page.keyboard.press("b")
        page.keyboard.press("Enter")
        page.keyboard.press("l")
        before = self.state(page)
        page.fill("#league-paste", (LEAGUE_FX / "yahoo_settings_paste-real.txt").read_text())
        page.click("button[data-act=read-paste]")
        self.assertEqual((len(before["picks"]), self.state(page)), (1, before))
        page.click("button[data-act=read-paste]")
        self.assertEqual((self.state(page)["league"]["platform"], self.state(page)["picks"], "snake" in self.state(page)), ("yahoo", [], True))

    def test_draft_order_is_read_from_the_league(self):
        fx = lambda name: json.loads((LEAGUE_FX / name).read_text())
        lg, n = fx("sleeper_league.json"), fx("sleeper_league.json")["total_rosters"]
        draft = {"draft_id": "9", "type": "snake", "settings": {"reversal_round": 3}, "slot_to_roster_id": {str(s): n + 1 - s for s in range(1, n + 1)}}
        answers = {"/drafts": [draft], "/users": fx("sleeper_users.json"), "/rosters": [{"roster_id": i + 1, "owner_id": None} for i in range(n)]}

        def sleeper(route):
            body = next((v for k, v in answers.items() if route.request.url.endswith(k)), lg)
            route.fulfill(status=200, content_type="application/json", headers={"access-control-allow-origin": "*"}, body=json.dumps(body))

        def fetch(page, done):
            page.fill("#league-ref", "https://sleeper.com/leagues/%s" % lg["league_id"])
            page.click("button[data-act=fetch-league]")
            page.wait_for_function(done)

        want = {"draftType": "snake", "draftOrder": list(range(n - 1, -1, -1)), "thirdRoundReversal": True}
        # already a snake draft
        page = self.open(state=snake_state(), routes={"**/api.sleeper.app/**": sleeper})
        page.keyboard.press("l")
        fetch(page, "() => /third-round reversal are from Sleeper/.test((document.querySelector('#snake-msg') || {}).textContent)")
        self.assertEqual(self.state(page)["snake"], want)
        # league first, then Snake
        page = self.open(routes={"**/api.sleeper.app/**": sleeper})
        page.keyboard.press("l")
        fetch(page, "() => DraftApp.app.state.league.platform === 'sleeper'")
        self.assertNotIn("snake", self.state(page))
        page.click("[data-act=draft-type-snake]")
        self.assertEqual(self.state(page)["snake"], want)
        self.assertEqual(self.saved(page)["snake"], want)
        # an order for teams that have since changed is not used
        page.click("[data-act=draft-type-auction]")
        page.evaluate("DraftApp.app.state.league.teams[0].name = 'Someone else'")
        page.click("[data-act=draft-type-snake]")
        self.assertEqual(self.state(page)["snake"], {"draftType": "snake", "draftOrder": list(range(n)), "thirdRoundReversal": False})
        # a saved draft with the same team names is another draft: it does not get this league's order
        fetch(page, "() => /third-round reversal are from Sleeper/.test((document.querySelector('#snake-msg') || {}).textContent)")
        page.click("[data-act=draft-type-auction]")
        page.evaluate("async () => { const s = JSON.parse(JSON.stringify(DraftApp.app.state)); s.league.platform = 'espn'; await DraftApp.openLink('#s=' + await DraftCore.encodeState(s), true); }")
        self.assertEqual(self.state(page)["league"]["platform"], "espn")
        self.assertEqual(page.locator("#snake-msg").count(), 0)
        page.click("[data-act=draft-type-snake]")
        self.assertEqual(self.state(page)["snake"], {"draftType": "snake", "draftOrder": list(range(n)), "thirdRoundReversal": False})
        self.assertNotIn("from", page.inner_text("#snake-msg"))
        # not set yet: the page says so and keeps the list's order
        draft.pop("slot_to_roster_id")
        fetch(page, "() => /not set on Sleeper yet/.test((document.querySelector('#snake-msg') || {}).textContent)")
        self.assertEqual(self.state(page)["snake"]["draftOrder"], list(range(n)))

    def set_field(self, page, selector, value):
        page.fill(selector, str(value))
        page.press(selector, "Tab")
        page.wait_for_timeout(50)  # redrawn once the focus has moved on
        page.evaluate("document.activeElement.blur()")  # Tab lands in the next field, where a shortcut key would be typed

    def test_team_count(self):
        page = self.open(state=snake_state(KEYS["RB"][:2], order=[2, 0, 3, 1]))
        page.keyboard.press("l")
        before = self.state(page)
        self.set_field(page, "[data-lg=teamCount]", 3)
        self.assertIn("clears the 2 picks", page.inner_text("#league-msg"))
        self.assertEqual((self.state(page), page.input_value("[data-lg=teamCount]")), (before, "4"))
        self.set_field(page, "[data-lg=teamCount]", 3)
        s = self.state(page)
        self.assertEqual((s["picks"], s["snake"]["draftOrder"], len(s["league"]["teams"])), ([], [2, 0, 1], 3))
        self.set_field(page, "[data-lg=teamCount]", 5)  # no picks: no question, the order stays, new teams go last
        self.assertEqual(self.state(page)["snake"]["draftOrder"], [2, 0, 1, 3, 4])

    def test_slots_and_my_team_keep_the_picks(self):
        page = self.open(state=snake_state(KEYS["RB"][:10], order=[2, 0, 3, 1]))
        page.keyboard.press("l")
        picks = self.picks(page)
        page.select_option("[data-lg=me]", "3")
        self.assertEqual((self.picks(page), page.input_value("#snake-slot")), (picks, "3"))
        for slot, value in (("BN", 0), ("FLEX", 0), ("TE", 0), ("WR", 0), ("QB", 0)):  # 2 rounds x 4 teams = 8, and 10 picks made
            self.set_field(page, "[data-slot=%s]" % slot, value)
        self.assertEqual(self.picks(page), picks)
        page.keyboard.press("b")
        self.assertIn("2 picks more than", page.inner_text("#snake-extra"))
        self.assertEqual(page.locator(".snake-grid .sg-pos").count(), 10)  # every recorded pick is still on the grid
        page.keyboard.press("Enter")
        self.assertEqual(self.picks(page), picks)
        self.assertEqual(page.locator("#rows button[data-pick]").count(), 0)
        page.keyboard.press("l")
        self.set_field(page, "[data-slot=BN]", 5)
        page.keyboard.press("b")
        self.assertEqual(page.inner_text("#snake-now"), "3.03")

    def test_player_without_a_slot_is_shown(self):
        page = self.open(state=snake_state(KEYS["QB"][:4], n=2, slots={**{k: 0 for k in SLOTS}, "QB": 1, "RB": 1, "WR": 1}))
        roster = page.evaluate("[...document.querySelectorAll('#snake-roster .snake-slot')].map(d => d.textContent)")
        self.assertEqual(len(roster), 4)
        self.assertIn("NO SLOTQB Player 04", roster[-1])
        page.click("[data-pos=QB]")
        page.keyboard.press("Enter")
        self.assertIn("No open slot for a QB.", page.inner_text("#toast"))

    # -------------------------------------------------------------------- 7
    def test_link_round_trip(self):
        page = self.open(state=snake_state(order=[3, 1, 0, 2], reversal=True))
        for _ in range(6):
            page.keyboard.press("Enter")
        saved = self.saved(page)
        # snake is DEFAULT_ON (JEG-1960): save link has no beta param (clean URL)
        self.assertIn("#s=", page.url)
        self.assertNotIn("beta=snake", page.url)
        again = self.open(fragment=page.evaluate("location.hash"))
        self.assertEqual((self.state(again), self.state(page)), (saved, saved))
        self.assertEqual(again.inner_text("#snake-now"), "2.03")
        self.assertEqual(again.inner_text(".snake-grid"), page.inner_text(".snake-grid"))

    def test_flag_off_snake_link(self):
        """?beta=none is the flag-off state; snake picks in a fragment are preserved (JEG-1960)."""
        src = self.open(state=snake_state(KEYS["RB"][:5]))
        saved, fragment = self.saved(src), src.evaluate("location.hash")
        # ?beta=none turns off the snake board; the fragment's picks are kept
        page = self.open("?beta=none", fragment=fragment)
        self.assertIn("This is a snake draft", page.inner_text("#snake-off"))
        self.assertIn("5 picks", page.inner_text("#snake-off"))
        for sel in ("#rows", "#sales", "#last-sale", "#infl-main", "#maxbids", "#block"):
            self.assertEqual(page.locator(sel).count(), 0, sel)
        for key in ("Enter", "u", "7", "m", "s", "a", "w", "p"):
            page.keyboard.press(key)
        self.assertEqual(self.state(page), saved)
        # no screen reads the picks as $0 sales
        for view in ("r", "v", "l"):
            page.keyboard.press(view)
            self.assertNotRegex(page.inner_text("#app"), r"\$0\b|[Ss]old|Max bid|spent")
        self.assertEqual(page.get_attribute("#snake-type-snake", "aria-pressed"), "true")  # the way back to an auction
        page.keyboard.press("b")
        page.click("[data-act=snake-enable]")
        self.assertEqual((page.inner_text("#snake-now"), self.saved(page)), ("2.02", saved))
        # after enable: only snake comes back on, and the link says so
        self.assertIn("beta=none,snake", page.url.replace("%2C", ","))
        self.assertNotIn("beta=snake", page.url)  # snake is now DEFAULT_ON

    def test_link_whose_picks_do_not_match_its_order(self):
        bad = snake_state([[KEYS["RB"][0], 0, 0], [KEYS["RB"][1], 2, 0], [KEYS["RB"][2], 1, 0]])  # the order says 0, 1, 2
        page = self.open(state=bad)
        text = page.inner_text("#snake-clash")
        self.assertIn("Pick 1.02, RB Player 02, is recorded for Team C, but the draft order gives that pick to Team B.", text)
        self.assertEqual(page.locator("#snake-recs, .snake-grid, [data-pick]").count(), 0)
        page.keyboard.press("Enter")
        page.keyboard.press("ArrowDown")
        self.assertEqual(self.picks(page), bad["picks"])
        # fixing the order keeps every pick
        page.click("#snake-clash [data-view=setup]")
        page.select_option("#snake-at-1", "2")
        self.assertEqual((self.picks(page), self.state(page)["snake"]["draftOrder"]), (bad["picks"], [0, 2, 1, 3]))
        page.keyboard.press("b")
        self.assertEqual(page.inner_text("#snake-now"), "1.04")
        # or clear from there on, confirmed
        page = self.open(state=bad)
        page.click("#snake-trim")
        self.assertIn("clears 2 picks, from 1.02 on", page.inner_text("#toast"))
        self.assertEqual(self.picks(page), bad["picks"])
        page.click("#snake-trim")
        self.assertEqual((self.picks(page), page.inner_text("#snake-now")), (bad["picks"][:1], "1.02"))

    def test_finished_draft(self):
        page = self.open(state=snake_state(n=2, slots={**{k: 0 for k in SLOTS}, "QB": 1, "K": 1, "BN": 1}))
        for _ in range(3):
            page.keyboard.press("Enter")
        self.assertRegex(page.inner_text("#snake-recs"), r"No draft value of ours. Market rank \d+\.")  # only the K slot is open
        for _ in range(2):
            page.keyboard.press("Enter")
        self.assertIn("Pick 6 of 6", page.inner_text("#snake-on"))
        page.keyboard.press("Enter")
        self.assertEqual((page.inner_text("#snake-now"), len(self.picks(page))), ("Done", 6))
        for view in ("r", "v", "l", "b"):
            page.keyboard.press(view)
        page.keyboard.press("Enter")
        self.assertEqual(len(self.picks(page)), 6)
        again = self.open(fragment=page.evaluate("async () => { await DraftApp.app.latestSave(); return location.hash; }"))
        self.assertEqual(again.inner_text("#snake-now"), "Done")
        again.keyboard.press("u")
        self.assertEqual(again.inner_text("#snake-now"), "3.02")
        # no roster slots at all: nothing to pick, no crash
        none = self.open(state=snake_state(slots={k: 0 for k in SLOTS}))
        self.assertEqual(none.inner_text("#snake-now"), "Done")

    # -------------------------------------------------------------------- 8
    def test_enter_on_a_button_picks_once_and_auction_keys_do_nothing(self):
        page = self.open(state=snake_state())
        page.focus("#rows tr:nth-child(4) button[data-pick]")
        want = page.get_attribute("#rows tr:nth-child(4)", "data-key")
        page.keyboard.press("Enter")
        self.assertEqual(self.picks(page), [[want, 0, 0]])
        page.keyboard.down("Enter")
        page.keyboard.down("Enter")  # held: repeats
        page.keyboard.down("Enter")
        page.keyboard.up("Enter")
        self.assertEqual(len(self.picks(page)), 2)
        before = self.state(page)
        for key in ("7", "+", "-", "Backspace", "w", "p", "m", "s", "a", "b", "o"):
            page.keyboard.press(key)
        self.assertEqual((self.state(page), page.evaluate("DraftApp.app.bid"), page.evaluate("DraftApp.app.buyer")), (before, "", None))

    def test_undo(self):
        page = self.open(state=snake_state())
        for _ in range(4):
            page.keyboard.press("Enter")
        last = self.picks(page)[-1][0]
        page.click("[data-pos=TE]")
        page.keyboard.press("u")
        self.assertEqual(len(self.picks(page)), 3)
        name = page.evaluate("k => DraftApp.app.model.players[k].name", last)
        self.assertEqual(page.inner_text("#toast"), "Undid 1.04: %s to Team D." % name)
        self.assertEqual((page.evaluate("DraftApp.app.sel"), page.inner_text("#block-name")), (last, name))
        self.assertEqual(page.locator("#rows tr[aria-selected=true]").get_attribute("data-key"), last)  # back in the list
        page.keyboard.press("Enter")
        self.assertEqual(self.picks(page)[-1], [last, 3, 0])
        for _ in range(4):
            page.click("[data-act=undo]")
        page.keyboard.press("u")
        self.assertEqual((self.picks(page), page.inner_text("#toast")), ([], "Nothing to undo."))

    def test_nothing_from_the_auction_on_any_screen(self):
        tend = [{"label": "2025", "budget": 200, "QB": [20, 10], "RB": [60, 50, 40], "WR": [55, 45, 30], "TE": [30, 9]}]
        page = self.open("?beta=snake,nominations,opponents", state=snake_state(KEYS["RB"][:9], tend=tend))
        got = page.evaluate("() => [DraftApp.app.heat, DraftApp.app.noms, DraftApp.app.opp]")
        self.assertEqual(got, [None, None, None])
        self.assertEqual(len(self.state(page)["tend"]), 1)  # league history is kept for an auction
        self.assertEqual(page.inner_text(".tabs [data-view=sold]"), "Drafted")
        for view in ("b", "r", "v", "z", "l"):
            page.keyboard.press(view)
            text = page.inner_text("#app")
            self.assertNotRegex(text, r"(?i)\$0\b|\bsales?\b|\bsold\b|max bid|inflation|walk-away|push floor|minimum bid|budget|spent|nominat", view)
        page.keyboard.press("?")
        self.assertNotRegex(page.inner_text("#help"), r"(?i)\bbid|\bsold\b|walk-away|\bsale")

    # -------------------------------------------------------------------- 9
    def test_375px(self):
        page = self.open(state=snake_state(KEYS["RB"][:30], n=12), width=375)
        for view in ("b", "r", "v", "l", "b"):
            page.keyboard.press(view)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 375, view)
        box = page.evaluate("""() => [...document.querySelectorAll('#rows button[data-pick]')].map(b => b.getBoundingClientRect())
          .reduce((m, r) => [Math.max(m[0], r.right), Math.min(m[1], r.height)], [0, 99])""")
        self.assertLessEqual(box[0], 375 - 16)
        self.assertGreaterEqual(box[1], 36)
        clock = page.evaluate("""() => { const c = document.querySelector('.sg-clock').getBoundingClientRect(), w = document.querySelector('#snake-grid').getBoundingClientRect();
          return [c.left - w.left, w.right - c.right, c.top - w.top, w.bottom - c.bottom]; }""")
        self.assertGreaterEqual(min(clock), 0)  # the grid opens on the pick on the clock

    def test_full_draft_under_200ms_a_pick(self):
        page = self.open(state=snake_state(n=12, slots={**SLOTS, "K": 1, "DST": 1}))
        times = []
        for _ in range(12 * 14):
            page.keyboard.press("Enter")
            times.append(page.evaluate("DraftApp.app.lastMs"))
        self.assertEqual(page.inner_text("#snake-now"), "Done")
        self.assertLess(max(times), 200)


if __name__ == "__main__":
    unittest.main()
