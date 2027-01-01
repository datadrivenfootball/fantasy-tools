"""Game plan tab for auction drafts (JEG-2303): browser tests.

Coverage:
1. Tab visible for auction, hidden for snake.
2. G key switches to game plan view (auction only).
3. Pre-draft state: spot table renders, no JS errors.
4. Two-QB league shows unavailable message.
5. No horizontal scroll at 375px (phone).
6. Tab renders in dark mode without errors.
7. During a draft: lost and bought targets, money left, how the plan is
   changing, Go after and Back off, New and Dropped targets, undo, names with
   an apostrophe, phone width and dark mode.
8. The plan from before the draft is held once sales start.

No plan number is written here: each is read from the page before the draft.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import serve
from tests.draft_app_fixture import PULLED_AT, bundle

ROOT = Path(__file__).resolve().parents[1]
LINEUP = json.loads((ROOT / "config" / "lineup_parameters.json").read_text())
PAGE = "app/draft/index.html"
USO_RAW = (ROOT / "tests" / "fixtures" / "draft_auction_paste" / "uso_xviii_2026_raw.txt").read_text()
PULL_MS = "Date.parse(%s)" % json.dumps(PULLED_AT)


def preview_script(extra: str = "", hours_after_pull: float = 2) -> str:
    return ("window.DRAFT_PREVIEW = { bundle: %s, lineup: %s, now: %s + %s * 3600000 %s };"
            % (json.dumps(bundle()), json.dumps(LINEUP), PULL_MS, hours_after_pull, extra))


def snake_script(extra: str = "") -> str:
    """Preview script for a 12-team snake (non-auction) draft.
    snake: {} in the state triggers isSnakeDraft().
    """
    b = bundle()
    return ("window.DRAFT_PREVIEW = { bundle: %s, lineup: %s, now: %s + 2 * 3600000, "
            "state: { v: 1, me: 0, "
            "league: { teams: Array.from({length:12},(_,i)=>({name:'T'+i})), slots: {QB:1,RB:2,WR:2,TE:1,FLEX:1,K:1,DST:1,BN:7} }, "
            "picks: [], snake: { draftType: 'snake', draftOrder: null, thirdRoundReversal: false } } %s };"
            % (json.dumps(b), json.dumps(LINEUP), PULL_MS, extra))


class GameplanScreenTest(unittest.TestCase):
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
            cls.browser = cls.pw.chromium.launch(
                args=_render_env.HERMETIC_ARGS,
                executable_path=_render_env.chromium_executable()
            )
        except Exception as exc:
            cls._pwcm.__exit__(None, None, None)
            cls._server.__exit__(None, None, None)
            raise _render_env.unavailable(f"chromium could not start: {exc}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pwcm.__exit__(None, None, None)
        cls._server.__exit__(None, None, None)

    def open(self, script=None, width=1280):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("dialog", lambda d: d.accept())
        page.add_init_script(script if script is not None else preview_script())
        page.goto(self.base.rstrip("/") + "/" + PAGE)
        page.wait_for_function(
            "() => window.DraftApp && DraftApp.app.calc && document.querySelector('#app[data-view]')"
        )
        return page

    # ------------------------------------------------------------------ 1
    def test_gp_tab_visible_for_auction_hidden_for_snake(self):
        """Tab button exists for auction; hidden for snake."""
        # Auction: tab should be visible
        page = self.open(script=preview_script())
        gp_btn = page.query_selector("#gp-tab")
        self.assertIsNotNone(gp_btn, "gp-tab button missing from DOM for auction")
        self.assertFalse(page.evaluate("document.getElementById('gp-tab').hidden"), "gp-tab should not be hidden for auction")

        # Snake: tab should be hidden
        page2 = self.open(script=snake_script())
        self.assertTrue(page2.evaluate("document.getElementById('gp-tab') && document.getElementById('gp-tab').hidden"), "gp-tab should be hidden for snake")

        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 2
    def test_g_key_switches_to_gameplan_view(self):
        """Pressing G on an auction board switches to gameplan view."""
        page = self.open()
        page.keyboard.press("b")
        self.assertEqual(page.get_attribute("#app", "data-view"), "board")
        page.keyboard.press("g")
        self.assertEqual(page.get_attribute("#app", "data-view"), "gameplan")
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 3
    def test_pre_draft_spot_table_renders(self):
        """Pre-draft game plan shows a table with rows for each roster spot."""
        page = self.open()
        page.keyboard.press("g")
        self.assertEqual(page.get_attribute("#app", "data-view"), "gameplan")
        # Must have a table inside the game plan view
        rows = page.evaluate("""
            () => {
                const tbodies = document.querySelectorAll('#app[data-view="gameplan"] tbody');
                if (!tbodies.length) return 0;
                return [...tbodies[0].querySelectorAll('tr')].length;
            }
        """)
        self.assertGreater(rows, 0, "Expected spot rows in pre-draft game plan table")
        # No blank prices shown as 0 — all should be '$N' or '–'
        zero_prices = page.evaluate("""
            () => [...document.querySelectorAll('#app[data-view="gameplan"] td')].filter(td =>
                td.textContent.trim() === '$0'
            ).length
        """)
        self.assertEqual(zero_prices, 0, "Found $0 values in game plan — should show — for missing values")
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 4
    def test_two_qb_league_shows_unavailable_message(self):
        """Two-QB leagues show an unavailable message, not a crash."""
        script = preview_script(
            extra=", state: { v: 1, me: 0, "
                  "league: { teams: Array.from({length:12},(_,i)=>({name:'T'+i,budget:200})), "
                  "slots: {QB:2,RB:2,WR:3,TE:1,FLEX:1,K:1,DST:1,BN:4} }, picks: [] }"
        )
        page = self.open(script=script)
        page.keyboard.press("g")
        self.assertEqual(page.get_attribute("#app", "data-view"), "gameplan")
        text = page.inner_text("#app[data-view=gameplan]")
        self.assertIn("not available", text.lower(), f"Expected unavailable message, got: {text[:200]}")
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 5
    def test_phone_width_no_horizontal_scroll(self):
        """375px width: no horizontal overflow on the game plan tab."""
        page = self.open(width=375)
        page.keyboard.press("g")
        self.assertEqual(page.get_attribute("#app", "data-view"), "gameplan")
        self.assert_fits(page)
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 6
    def test_dark_mode_no_errors(self):
        """Dark mode renders the game plan tab without JS errors."""
        ctx = self.browser.new_context(
            viewport={"width": 1280, "height": 900},
            color_scheme="dark"
        )
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("dialog", lambda d: d.accept())
        page.add_init_script(preview_script())
        page.goto(self.base.rstrip("/") + "/" + PAGE)
        page.wait_for_function(
            "() => window.DraftApp && DraftApp.app.calc && document.querySelector('#app[data-view]')"
        )
        page.keyboard.press("g")
        self.assertEqual(page.get_attribute("#app", "data-view"), "gameplan")
        # Must have rendered something
        text = page.inner_text("#app")
        self.assertGreater(len(text.strip()), 0, "Dark mode game plan is empty")
        self.assertEqual(errors, [])

    # ---------------------------------------------------------- during a draft

    def gp(self, page):
        page.keyboard.press("b")
        page.keyboard.press("g")
        self.assertEqual(page.get_attribute("#app", "data-view"), "gameplan")

    def undo(self, page):
        n = page.evaluate("DraftApp.app.state.picks.length")
        page.keyboard.press("b")  # U works on the board
        page.keyboard.press("u")
        self.assertEqual(page.evaluate("DraftApp.app.state.picks.length"), n - 1)
        self.gp(page)

    def sell(self, page, key, price, team):
        n = page.evaluate("DraftApp.app.state.picks.length")
        page.evaluate("([k, p, t]) => { DraftApp.select(k); DraftApp.setBid(String(p)); DraftApp.sell(t); }", [key, price, team])
        self.assertEqual(page.evaluate("DraftApp.app.state.picks.length"), n + 1, "sale refused")

    def rows(self, page):
        """The plan table: one dict a spot."""
        return page.evaluate("""() => {
            const name = el => el ? el.childNodes[0].textContent.trim() : null;
            return [...document.querySelector('.gp-wrap table').tBodies[0].rows].map(r => ({
              slot: r.cells[0].textContent, cls: r.className, text: r.cells[1].textContent,
              name: name(r.cells[1].querySelector('b') || r.cells[1]),
              pos: ((r.cells[1].querySelector('.gp-pt') || {}).textContent || '').split(' ')[0],
              sell: r.cells.length > 3 ? r.cells[2].textContent : null,
              was: (r.querySelector('.gp-was') || {}).textContent || null })) }""")

    def positions(self, page):
        """How the plan is changing: {pos: [plan, spent, next, shift, why]}."""
        return page.evaluate("""() => Object.fromEntries([...document.querySelectorAll('.gp-pos-row')]
            .map(r => [r.children[0].textContent, [...r.children].slice(1).map(c => c.textContent)]))""")

    def section(self, page, title):
        """The text of the rows under one Go after / Back off / New / Dropped heading."""
        return page.evaluate("""title => { const h = [...document.querySelectorAll('.gp-wrap h3')].find(x => x.textContent === title);
            const out = []; for (let e = h.nextElementSibling; e && e.tagName !== 'H3'; e = e.nextElementSibling) if (e.className === 'gp-grp') out.push(e.textContent);
            return out; }""", title)

    def key_of(self, page, name):
        return page.evaluate("n => Object.keys(DraftApp.app.model.players).find(k => DraftApp.app.model.players[k].name === n)", name)

    def assert_fits(self, page):
        """Nothing scrolls sideways, inside the table's box either, and no
        heading runs into the next."""
        over = page.evaluate("""() => [document.documentElement, ...document.querySelectorAll('.gp-wrap .tw')]
            .map(e => e.scrollWidth - e.clientWidth)""")
        self.assertEqual([x for x in over if x > 0], [], "sideways scroll")
        tight = page.evaluate("""() => [...document.querySelectorAll('.gp-pos-hdr span')]
            .filter(e => e.offsetParent && e.scrollWidth > e.clientWidth).map(e => e.textContent)""")
        self.assertEqual(tight, [])

    def money_in_plan(self, rows):
        """Should sell by position over the targets in a table."""
        out = {p: 0 for p in ("QB", "RB", "WR", "TE")}
        for r in rows:
            if r["pos"] in out:
                out[r["pos"]] += int(r["sell"].lstrip("$"))
        return {p: "$%d" % v for p, v in out.items()}

    def play(self, page):
        """A few sales that change the plan. -> (rows before, lost row, bought row)"""
        self.gp(page)
        before = self.rows(page)
        targets = [r for r in before if r["pos"] in ("RB", "WR")]
        lost, bought = targets[0], targets[1]
        self.sell(page, self.key_of(page, lost["name"]), int(lost["sell"][1:]) + 20, 1)
        self.sell(page, self.key_of(page, bought["name"]), int(bought["sell"][1:]), 0)
        # Rivals pay well over for the best backs left, which moves the money.
        for team in (2, 3, 4, 5, 6, 7):
            key = page.evaluate("() => DraftApp.app.calc.derived.available.find(k => DraftApp.app.model.pos[k] === 'RB')")
            self.sell(page, key, 55, team)
        self.gp(page)
        return before, lost, bought

    def apostrophes(self, **kw):
        b = bundle()
        for p in b["players"]:
            p["name"] = "De'Von " + p["name"]
        teams = [{"name": "O'Team %d" % i, "budget": 200} for i in range(12)]
        state = {"v": 1, "me": 0, "picks": [], "league": {"teams": teams, "budget": 200, "minBid": 1,
                 "slots": {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "K": 1, "DST": 1, "BN": 6},
                 "scoring": {"rec": 1}}}
        return self.open(script=preview_script(extra=", state: %s" % json.dumps(state)).replace(
            json.dumps(bundle()), json.dumps(b)), **kw)

    def test_during_draft_lost_bought_money_and_changes(self):
        page = self.apostrophes()
        before, lost, bought = self.play(page)
        rows = self.rows(page)
        # lost to a rival: marked changed, with who paid what
        was = [r for r in rows if r["was"] and lost["name"] in r["was"]]
        self.assertEqual(len(was), 1, [r["was"] for r in rows])
        self.assertIn("gp-changed", was[0]["cls"])
        self.assertEqual(was[0]["was"], "Was %s %s, O'Team 1 paid $%d" % (lost["name"], lost["sell"], int(lost["sell"][1:]) + 20))
        # bought: ours, with the price paid
        own = [r for r in rows if "gp-own" in r["cls"]]
        self.assertEqual([r["name"] for r in own], [bought["name"]])
        self.assertIn("%s \u2013 yours" % bought["sell"], own[0]["text"])
        # the count matches the rows that are marked; money and spots left
        marked = sum("gp-changed" in r["cls"] for r in rows)
        left = 200 - int(bought["sell"][1:])
        note = page.inner_text(".gp-wrap .card .note")
        self.assertIn("%d of %d spots" % (marked, len(rows)), note)
        self.assertIn("You have $%d left for %d open spots." % (left, len(rows) - 1), note)
        # How the plan is changing: the first plan's money, and reasons
        pos = self.positions(page)
        self.assertEqual({p: v[0] for p, v in pos.items()}, self.money_in_plan(before))
        why = " ".join(v[4] for v in pos.values())
        self.assertIn("%s ($%d)" % (lost["name"], int(lost["sell"][1:]) + 20), why)
        self.assertRegex(why, r"Rivals paid about \$\d+ (more|less) a sale than expected, on \d+ sales\.")
        # groups and targets
        for title in ("Go after", "Back off", "New targets", "Dropped targets"):
            self.assertTrue(self.section(page, title), title + " is empty")
        names = {r["name"] for r in before}
        for text in self.section(page, "New targets"):
            self.assertTrue(any(r["name"] and r["name"] in text for r in rows), text)
            self.assertFalse(any(n and n.split(" ")[-1] and text.startswith(n + " ") for n in names), text)
        gaps = [int(re.search(r"\$(\d+) over", t).group(1)) for t in self.section(page, "Back off")]
        self.assertEqual(gaps, sorted(gaps, reverse=True), "widest first")
        # every name is escaped once
        text = page.inner_text(".gp-wrap")
        self.assertNotIn("&#39;", text)
        self.assertNotIn("&amp;", text)
        self.assertIn("De'Von", " ".join(self.section(page, "Go after")))
        self.assertEqual(self.errors, [])

    def test_undo_brings_the_earlier_plan_back(self):
        page = self.open()
        self.gp(page)
        start = page.inner_text(".gp-wrap")
        before = self.rows(page)
        first, second = [r for r in before if r["pos"] in ("RB", "WR")][:2]
        self.sell(page, self.key_of(page, first["name"]), 60, 1)
        self.gp(page)
        one = page.inner_text(".gp-wrap")
        self.sell(page, self.key_of(page, second["name"]), 58, 2)
        self.gp(page)
        self.assertNotEqual(page.inner_text(".gp-wrap"), one)
        self.undo(page)
        self.assertEqual(page.inner_text(".gp-wrap"), one)
        self.undo(page)
        self.assertEqual(page.inner_text(".gp-wrap"), start)
        self.assertEqual(self.errors, [])

    def test_past_auctions_do_not_move_the_first_plan(self):
        """The room heat moves with each sale; the first plan must not."""
        page = self.open()
        page.keyboard.press("l")
        page.fill("#tend-paste", USO_RAW)
        page.click("[data-act=tend-read]")
        page.wait_for_selector("#tend-table")
        self.gp(page)
        plan = self.money_in_plan(self.rows(page))
        for n in range(24):
            key = page.evaluate("() => DraftApp.app.calc.derived.available[0]")
            self.sell(page, key, 45 if n < 12 else 3, 1 + n % 11)
            if n in (0, 11, 23):
                self.gp(page)
                self.assertEqual({p: v[0] for p, v in self.positions(page).items()}, plan, "after sale %d" % (n + 1))
        self.assertEqual(self.errors, [])

    def refreshable(self):
        """A page whose next load has new prices once localStorage says so."""
        fresh = bundle()
        for p in fresh["players"]:
            if p["proj"] and p["pos"] == "WR":
                p["proj"] = {k: round(v * 1.4, 1) for k, v in p["proj"].items()}
        return self.open(script=preview_script() +
                         "if (localStorage.getItem('test-refresh')) window.DRAFT_PREVIEW.bundle = %s;" % json.dumps(fresh))

    def reload(self, page, new_prices=False):
        page.evaluate("DraftApp.app.saving")
        if new_prices:
            page.evaluate("localStorage.setItem('test-refresh', '1')")
        page.reload()
        page.wait_for_function("() => window.DraftApp && DraftApp.app.calc && document.querySelector('#app[data-view]')")

    def test_new_prices_replace_the_plan_only_before_the_first_sale(self):
        page = self.refreshable()
        self.gp(page)
        old = self.money_in_plan(self.rows(page))
        self.reload(page, new_prices=True)
        self.gp(page)
        self.assertNotEqual(self.money_in_plan(self.rows(page)), old, "the new prices should change the plan")

        # The tab is not opened between the first sale and the new prices.
        page = self.refreshable()
        self.gp(page)
        before = self.rows(page)
        page.keyboard.press("b")
        key = page.evaluate("() => DraftApp.app.calc.derived.available.find(k => DraftApp.app.model.pos[k] === 'QB')")
        self.sell(page, key, 30, 3)
        self.reload(page)
        self.gp(page)
        shown = self.rows(page)
        self.reload(page, new_prices=True)
        self.gp(page)
        self.assertEqual({p: v[0] for p, v in self.positions(page).items()}, self.money_in_plan(before))
        self.assertNotEqual(self.rows(page), shown, "what is recommended now still follows today's prices")
        self.assertEqual(self.errors, [])

    def link(self, page):
        return page.evaluate("DraftApp.app.saving.then(() => DraftApp.app.token)")

    def open_draft(self, page, token):
        page.evaluate("t => DraftApp.openLink('#s=' + t)", token)
        page.wait_for_function("t => DraftApp.app.token === t", arg=token)

    def sell_first_at(self, page, pos, price, team):
        key = page.evaluate("p => DraftApp.app.calc.derived.available.find(k => DraftApp.app.model.pos[k] === p)", pos)
        self.sell(page, key, price, team)

    def test_two_drafts_set_up_alike_keep_their_own_plans(self):
        page = self.refreshable()
        empty = self.link(page)
        self.gp(page)
        old = self.money_in_plan(self.rows(page))
        self.sell_first_at(page, "QB", 30, 3)
        one = self.link(page)
        self.reload(page, new_prices=True)
        # A second draft with the same settings: untouched, then under way.
        self.open_draft(page, empty)
        self.gp(page)
        new = self.money_in_plan(self.rows(page))
        self.assertNotEqual(new, old)
        self.sell_first_at(page, "TE", 20, 5)
        self.gp(page)
        self.assertEqual({p: v[0] for p, v in self.positions(page).items()}, new, "the second draft's own plan")
        self.open_draft(page, one)
        self.gp(page)
        self.assertEqual({p: v[0] for p, v in self.positions(page).items()}, old, "the first draft's plan is still held")
        self.assertEqual(self.errors, [])

    def test_keepers(self):
        page = self.open()
        self.gp(page)
        open_spots = len(self.rows(page))
        key = page.evaluate("() => DraftApp.app.calc.derived.available.find(k => DraftApp.app.model.pos[k] === 'RB')")
        page.evaluate("k => { DraftApp.app.state.picks.push([k, DraftApp.app.state.me, 12, 2]); }", key)
        page.evaluate("DraftApp.app.state.picks.length")
        self.gp(page)
        rows = self.rows(page)
        own = [r for r in rows if "gp-own" in r["cls"]]
        self.assertEqual(len(own), 1)
        self.assertIn("$12 \u2013 yours", own[0]["text"])
        note = page.inner_text(".gp-wrap .card .note")
        self.assertIn("The other %d spots" % (open_spots - 1), note)
        self.assertEqual(page.evaluate("document.querySelector('.gp-pos')"), None, "a keeper is not a sale")
        plan = self.money_in_plan([r for r in rows if "gp-own" not in r["cls"]])
        sale = page.evaluate("() => DraftApp.app.calc.derived.available.find(k => DraftApp.app.model.pos[k] === 'WR')")
        self.sell(page, sale, 50, 2)
        self.gp(page)
        self.assertEqual({p: v[0] for p, v in self.positions(page).items()}, plan)
        self.assertEqual(self.errors, [])

    def test_desktop_headings_do_not_collide(self):
        page = self.open()
        self.play(page)
        self.assert_fits(page)

    def test_headers_have_their_i_buttons(self):
        page = self.open()
        self.gp(page)
        self.assertEqual(page.locator(".gp-wrap th [data-info]").count(), 2)
        page.click(".gp-wrap th [data-info=clr]")
        self.assertEqual(page.get_attribute(".gp-wrap th [data-info=clr]", "aria-expanded"), "true")

    def test_snake_draft_leaves_the_tab_and_has_no_auction_words(self):
        """A snake draft opened from a link while Game plan is on screen."""
        snake = self.open(script=snake_script())
        link = snake.evaluate("DraftApp.app.saving.then(() => DraftApp.app.token)")
        page = self.open()
        self.gp(page)
        page.evaluate("t => DraftApp.openLink('#s=' + t)", link)
        self.assertEqual(page.get_attribute("#app", "data-view"), "board")
        self.assertTrue(page.locator("#gp-tab").is_hidden())
        page.keyboard.press("g")
        self.assertEqual(page.get_attribute("#app", "data-view"), "board")
        self.assertNotIn("Game plan", page.inner_text("body"))
        self.assertEqual(self.errors, [])

    def test_during_draft_phone_and_dark(self):
        page = self.apostrophes(width=375)
        page.emulate_media(color_scheme="dark")
        self.gp(page)
        self.assert_fits(page)  # before the draft
        self.play(page)
        self.assert_fits(page)
        # header and rows keep the same columns with Backups hidden
        columns = page.evaluate("""() => [...document.querySelector('.gp-wrap table').rows].map(r =>
            [...r.cells].filter(c => getComputedStyle(c).display !== 'none').reduce((n, c) => n + c.colSpan, 0))""")
        self.assertEqual(set(columns), {4})
        # Why has room to be read
        widths = page.evaluate("[...document.querySelectorAll('.gp-pos-row small')].map(e => e.getBoundingClientRect().width)")
        self.assertGreater(min(widths), 200)
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
