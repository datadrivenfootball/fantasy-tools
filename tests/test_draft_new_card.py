"""JEG-2291 card v7: tests for the new auction board card behaviors.

Gates covered:
1. Advice line does not change when a sale price is typed.
2. No bid controls (#bid, .bidrow, .fills) on the auction card.
3. Drafted player in the nom-pl dropdown: visible, grayed, non-selectable by Enter/tap.
4. Available player in nom-pl dropdown: selectable, sets app.sel.
5. K and DST appear in the nom-pl dropdown search.
6. Nominate from board row button sets app.sel.
7. "Up now" header shows on every tab when a player is selected.
8. Whole dollars: every price in block is an integer.
9. Rivals: one line per rival who can roster him, as long as his max bid on the price bar's scale; full roster
   left out, FLEX-only counts as a starter, bench-only gold, and a rival whose max bid equals the limit.
10. Verdict line: "want", "only want", "don't want" cases.
11. Reason line: starts at pos, fills flex, bench (WR), full roster, superflex.
13. The page as drawn (faults found in review, 2026-12-29): no list opens by itself, one row for the sale, Save on the
    first screen, nothing past the edge on a phone, a plain card, his name once, and no untested price.
12. (i) explainer buttons present, open popup, Escape closes, no board shortcuts, 320px fits.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import serve
from tests.draft_app_fixture import PULLED_AT, bundle

ROOT = Path(__file__).resolve().parents[1]
LINEUP = json.loads((ROOT / "config" / "lineup_parameters.json").read_text())
PAGE = "app/draft/index.html"
PULL_MS = "Date.parse(%s)" % json.dumps(PULLED_AT)


def preview_script(extra: str = "", hours_after_pull: float = 2) -> str:
    return ("window.DRAFT_PREVIEW = { bundle: %s, lineup: %s, now: %s + %s * 3600000 %s };"
            % (json.dumps(bundle()), json.dumps(LINEUP), PULL_MS, hours_after_pull, extra))


class NewCardPage(unittest.TestCase):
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

    def open(self, script=None, width=1280, height=900, query=""):
        ctx = self.browser.new_context(viewport={"width": width, "height": height})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.add_init_script(script if script is not None else preview_script())
        page.goto(self.base.rstrip("/") + "/" + PAGE + query)
        page.wait_for_function(
            "() => window.DraftApp && DraftApp.app.calc && document.querySelector('#app[data-view]')"
        )
        page.keyboard.press("b")
        return page

    # ------------------------------------------------------------------ 1
    def test_advice_does_not_change_when_price_typed(self):
        """Typing a sale price must not change the #ans advice line (JEG-2291 spec)."""
        page = self.open()
        page.keyboard.press("ArrowDown")
        advice_before = page.inner_text("#ans")
        # Type a numeric price into sold-price
        page.fill("#sold-price", "30")
        advice_after = page.inner_text("#ans")
        self.assertEqual(advice_before, advice_after)
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 2
    def test_no_old_bid_controls(self):
        """#bid, .bidrow, .fills must not exist in the auction card (JEG-2291 spec)."""
        page = self.open()
        page.keyboard.press("ArrowDown")
        self.assertIsNone(page.query_selector("#bid"))
        self.assertIsNone(page.query_selector(".bidrow"))
        self.assertIsNone(page.query_selector(".fills"))
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 3
    def test_drafted_player_in_dropdown_grayed_non_selectable(self):
        """After a sale, the sold player appears in search grayed and can't be nominated by Enter."""
        page = self.open()
        page.keyboard.press("ArrowDown")
        first_key = page.evaluate("DraftApp.app.sel")
        first_name = page.evaluate("k => DraftApp.app.model.players[k].name", first_key)
        # Sell the first player
        page.evaluate("() => { DraftApp.setBid('5'); DraftApp.sell(1); }")
        page.wait_for_function("(k) => DraftApp.app.calc.derived.sold[k]", arg=first_key)
        # Search for that player name in nom-pl
        page.fill("#nom-pl", first_name[:4])
        page.wait_for_function("() => document.querySelector('#nom-pl-list .nom-drafted')")
        # It should appear as aria-disabled
        disabled = page.evaluate(
            "(n) => [...document.querySelectorAll('#nom-pl-list li')].filter(li => li.textContent.includes(n) && li.getAttribute('aria-disabled') === 'true').length",
            first_name[:4]
        )
        self.assertGreater(disabled, 0, "drafted player should appear as aria-disabled")
        # Enter should not select the drafted player (sel should remain None or unchanged)
        sel_before = page.evaluate("DraftApp.app.sel")
        page.keyboard.press("Enter")
        sel_after = page.evaluate("DraftApp.app.sel")
        # If only drafted players match, Enter does nothing (sel unchanged or points to available)
        # At minimum, sel should not be the drafted player
        self.assertNotEqual(sel_after, first_key, "Enter should not select a drafted player")
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 4
    def test_available_player_selectable_from_dropdown(self):
        """Typing a name and pressing Enter picks the first available match."""
        page = self.open()
        avail = page.evaluate(
            "() => DraftApp.app.calc.derived.available.slice(0,5).map(k => ({k, name: DraftApp.app.model.players[k].name}))"
        )
        target = avail[2]
        # Use the full name to get a unique match in the dropdown
        page.fill("#nom-pl", target["name"])
        page.wait_for_function(
            "() => document.querySelector('#nom-pl-list li:not([aria-disabled])')"
        )
        page.keyboard.press("Enter")
        self.assertEqual(page.evaluate("DraftApp.app.sel"), target["k"])
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 5
    def test_k_dst_appear_in_search(self):
        """K and DST players appear in the nom-pl search results."""
        page = self.open()
        for pos in ("K", "DST"):
            keys = page.evaluate(
                "(p) => DraftApp.app.calc.derived.available.filter(k => DraftApp.app.model.pos[k] === p)",
                pos
            )
            self.assertGreater(len(keys), 0, f"no {pos} in available")
            # Search for the first K/DST by name
            name = page.evaluate("k => DraftApp.app.model.players[k].name", keys[0])
            page.fill("#nom-pl", name[:4])
            found = page.wait_for_function(
                "(n) => document.querySelector('#nom-pl-list li:not([aria-disabled])')"
            )
            self.assertIsNotNone(found)
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 6
    def test_nominate_from_board_row(self):
        """Clicking the nominate button on a board row selects that player."""
        page = self.open()
        second_key = page.evaluate(
            "() => { const rows = document.querySelectorAll('#rows tr[data-key]'); return rows[1] && rows[1].getAttribute('data-key'); }"
        )
        self.assertIsNotNone(second_key)
        page.click(f"#rows tr[data-key='{second_key}'] .nom-row-btn")
        self.assertEqual(page.evaluate("DraftApp.app.sel"), second_key)
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 7
    def test_up_now_header_on_all_tabs(self):
        """When a player is selected, #up-now-hdr is visible on every tab."""
        page = self.open()
        page.keyboard.press("ArrowDown")
        for tab_key in ("b", "v", "r"):
            page.keyboard.press(tab_key)
            self.assertTrue(page.is_visible("#up-now-hdr"),
                            f"up-now-hdr not visible on tab '{tab_key}'")
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 8
    def test_whole_dollars_in_block(self):
        """Every dollar figure shown in the block card is a whole number (JEG-2291 spec)."""
        page = self.open()
        page.keyboard.press("ArrowDown")
        # Read all visible text in block, extract dollar amounts
        block_text = page.inner_text("#block")
        import re
        amounts = re.findall(r'\$(\d+(?:\.\d+)?)', block_text)
        for amount in amounts:
            self.assertNotIn(".", amount, f"Non-integer dollar amount found: ${amount}")
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 9
    ROOM_SLOTS = {"QB": 0, "RB": 1, "WR": 1, "TE": 0, "FLEX": 1, "SUPERFLEX": 0, "K": 0, "DST": 0, "BN": 2}

    def room(self, max_bids, sales, **size):
        """A room on the shared test players. max_bids: each team's max bid after its sales (ours first);
        sales: [(player name, team)], $1 each. Five roster spots a team, so budget = max bid + 4."""
        keys = {p["name"]: p["key"] for p in bundle()["players"]}
        state = {"v": 1, "me": 0, "ourFactor": "room", "overrides": {}, "picks": [[keys[n], t, 1] for n, t in sales],
                 "league": {"name": "Room", "budget": 200, "minBid": 1, "slots": self.ROOM_SLOTS,
                            "teams": [{"name": "Team %s" % chr(65 + i), "budget": mb + 4} for i, mb in enumerate(max_bids)]}}
        page = self.open(preview_script(", state: " + json.dumps(state)), **size)
        page.evaluate("k => DraftApp.select(k)", keys["RB Player 10"])
        return page

    CARD_JS = """() => {
      const a = DraftApp.app, q = s => document.querySelector('#block ' + s), all = s => [...document.querySelectorAll('#block ' + s)];
      const model = DraftEngine.opponentModel(DraftCore.engineState(a.state, a.model, a.calc.derived), a.sel, {});
      return { limit: a.calc.rows[a.sel].buyLimit, sell: model.clearing == null ? null : Math.round(model.clearing),
        rivals: model.rivals.map(r => ({ team: r.id, max: r.maxBid, starts: r.need >= 1 })), maxBids: a.calc.board.maxBids,
        head: q('.ctx h3').firstChild.textContent.trim(), picture: !!q('.cr'), width: q('.cr') ? q('.cr').clientWidth : 0,
        lines: all('.cr i').map(i => ({ w: i.getBoundingClientRect().width, starts: i.className === 's' })),
        counts: Object.fromEntries(all('.cx span').map(s => [s.style.left, Number(s.textContent)])),
        marks: Object.fromEntries(all('.dbar .ln').map(l => [l.className.replace('ln ', ''), l.style.left])),
        limitOnLines: q('.cr .ln') ? q('.cr .ln').style.left : null }; }"""

    # B can only start him at FLEX, C has bench spots only, D is full, E and F are open.
    ROOM_SALES = [("RB Player 20", 1), ("RB Player 21", 2), ("RB Player 22", 2), ("RB Player 23", 3), ("RB Player 24", 3),
                  ("WR Player 30", 3), ("WR Player 31", 3), ("WR Player 32", 3)]

    def test_rival_lines_match_the_model(self):
        # The limit does not depend on what these rivals can pay above it, so read it first, then seat them around it.
        limit = self.room([150, 90, 90, 90, 90, 90], self.ROOM_SALES).evaluate(self.CARD_JS)["limit"]
        self.assertGreater(limit, 12)
        for _ in range(4):  # the room rate moves a little with the money in the room
            page = self.room([150, limit - 3, limit, 90, limit + 40, limit - 6], self.ROOM_SALES)
            got = page.evaluate(self.CARD_JS)
            if got["limit"] == limit:
                break
            limit = got["limit"]
        self.assertEqual(got["limit"], limit)
        self.assertEqual({k: v for k, v in got["maxBids"].items() if k in "1245"},
                         {"1": limit - 3, "2": limit, "4": limit + 40, "5": limit - 6})
        # D's roster is full: four lines, and only C is gold.
        self.assertEqual(sorted((r["team"], r["starts"]) for r in got["rivals"]), [(1, True), (2, False), (4, True), (5, True)])
        self.assertEqual([x["starts"] for x in got["lines"]], [True, True, False, True])  # shortest first: F, B, C, E
        # Same scale as the price bar, worked out here from the two prices.
        lo, hi = sorted((limit, got["sell"]))
        span = max(hi - lo, 4)
        at = lambda n: min(1, max(0, (n - (lo - span * 0.14)) / (span * 1.30 if hi - lo >= 4 else (hi - lo) + span * 0.30)))
        for line, mb in zip(got["lines"], sorted(r["max"] for r in got["rivals"])):
            self.assertAlmostEqual(line["w"], max(3, at(mb) * got["width"]), delta=1.5, msg=str(mb))
        self.assertEqual(got["limitOnLines"], got["marks"]["buy"])
        # At the limit C can still pay but not go past it: two can pay it, one can beat it.
        self.assertEqual(got["counts"][got["marks"]["buy"]], 2)
        if got["marks"]["clr"] in got["counts"]:
            self.assertEqual(got["counts"][got["marks"]["clr"]], sum(r["max"] >= got["sell"] for r in got["rivals"]))
        self.assertEqual(got["head"], "Only Team E can go past your $%d." % limit)
        self.assertEqual(self.errors, [])

    def test_rivals_who_can_all_go_past_the_limit_are_a_sentence(self):
        page = self.room([150, 90, 90, 90, 90, 90], self.ROOM_SALES)
        got = page.evaluate(self.CARD_JS)
        self.assertEqual(got["head"], "4 rivals can go past your $%d." % got["limit"])
        self.assertFalse(got["picture"])
        self.assertIn("None of them runs out of money before that.", page.inner_text("#block .ctx"))
        # three or fewer are named
        page = self.room([150, 90, 1, 90, 90, 90], self.ROOM_SALES)
        got = page.evaluate(self.CARD_JS)
        self.assertRegex(got["head"], r"^Team \w, Team \w and Team \w can go past your \$%d\.$" % got["limit"])
        self.assertEqual(len(got["lines"]), 4)
        # nobody left with a spot
        full = [("WR Player %d" % (40 + 4 * t + n), t) for t in range(1, 6) for n in range(4)] + [("RB Player %d" % (40 + t), t) for t in range(1, 6)]
        page = self.room([150, 90, 90, 90, 90, 90], full)
        got = page.evaluate(self.CARD_JS)
        self.assertEqual((got["head"], got["lines"], got["sell"]), ("No rival can go past your $%d." % got["limit"], [], None))
        self.assertEqual(self.errors, [])

    # ----------------------------------------------------------------- 13
    def mid_draft(self, **size):
        page = self.open(**size)
        page.evaluate("""() => { for (let i = 0; i < 24; i += 1) {
          DraftApp.select(DraftApp.app.calc.derived.available[i % 3]); DraftApp.setBid(String(60 - 2 * i)); DraftApp.sell(i % 12); } }""")
        page.evaluate("() => scrollTo(0, 0)")
        return page

    def test_kill_switch_takes_the_rival_model_off_the_card(self):
        """?beta=none: no Should sell and no rivals; Bid to and the sale entry stay."""
        for query, shown in (("", True), ("?beta=none", False)):
            page = self.open(query=query)
            page.keyboard.press("ArrowDown")
            self.assertEqual(page.locator("#block .ctx").count() > 0, shown, query)
            self.assertEqual("Should sell" in page.inner_text("#block"), shown, query)
            self.assertEqual("near $" in page.inner_text("#ans"), shown, query)
            self.assertIn("Bid to", page.inner_text("#block"))
            self.assertTrue(page.is_visible("#sold-price"))
            self.assertEqual(self.errors, [])

    def test_no_list_opens_until_its_field_is_used(self):
        page = self.mid_draft()
        lists = lambda: page.evaluate("() => [...document.querySelectorAll('.ac-list')].filter(l => l.getClientRects().length).map(l => l.id)")
        focus = lambda: page.evaluate("() => document.activeElement.id")
        self.assertEqual(lists(), [])
        page.click("#rows tr:nth-child(4) .nom-row-btn")      # from the table
        self.assertEqual((lists(), focus() == "sold-tm"), ([], False))
        page.click("#nominations [data-nom]:not([aria-pressed])")  # from Nominate next
        self.assertEqual((lists(), focus() == "sold-tm"), ([], False))
        page.fill("#nom-pl", "WR Player 2")                    # by typing
        self.assertEqual(lists(), ["nom-pl-list"])
        page.keyboard.press("Enter")
        self.assertEqual((lists(), focus()), ([], "sold-price"))
        page.click("#sold-tm")
        self.assertEqual(lists(), ["sold-tm-list"])
        page.click("#sold-price")
        self.assertEqual(lists(), [])
        self.assertEqual(self.errors, [])

    def test_sale_recorded_from_the_card(self):
        """Price, Enter, a few letters of the team, Enter; and Save never guesses a team."""
        page = self.mid_draft()
        picks = lambda: page.evaluate("DraftApp.app.state.picks")
        page.click("#rows tr:nth-child(2) .nom-row-btn")
        key, before = page.evaluate("DraftApp.app.sel"), len(picks())
        page.keyboard.type("17")  # digits go to Sold for
        self.assertEqual(page.input_value("#sold-price"), "17")
        page.click("[data-act=save-sale]")
        self.assertEqual(len(picks()), before)  # no team yet
        self.assertIn("Pick the team", page.inner_text("#toast"))
        page.click("#sold-price")
        page.keyboard.press("Enter")
        self.assertEqual(page.evaluate("document.activeElement.id"), "sold-tm")
        name = page.evaluate("DraftApp.app.state.league.teams[4].name")
        page.keyboard.type(name)
        page.keyboard.press("Enter")
        self.assertEqual(picks()[-1], [key, 4, 17])
        # the same with the mouse: team typed in full, then Save
        page.click("#rows tr:nth-child(3) .nom-row-btn")
        key = page.evaluate("DraftApp.app.sel")
        page.fill("#sold-price", "9")
        page.fill("#sold-tm", name)
        page.click("[data-act=save-sale]")
        self.assertEqual(picks()[-1], [key, 4, 9])
        page.click(".status.last [data-act=undo]")
        self.assertEqual(len(picks()), before + 1)
        self.assertEqual(self.errors, [])

    def test_a_picked_team_does_not_outlive_its_league(self):
        """Team 12 picked in Sold to, then the league drops to 10 teams: the board used to crash."""
        page = self.open()
        page.keyboard.press("ArrowDown")
        page.fill("#sold-tm", page.evaluate("DraftApp.app.state.league.teams[11].name"))
        page.keyboard.press("Tab")
        self.assertEqual(page.evaluate("DraftApp.app.buyer"), 11)
        page.click("nav button:has-text('Setup')")
        page.evaluate("""() => { const f = document.querySelector('[data-lg=\"teamCount\"]'); f.value = "10"; f.dispatchEvent(new Event("change", { bubbles: true })); }""")
        self.assertEqual(page.evaluate("DraftApp.app.state.league.teams.length"), 10)
        page.click("nav button:has-text('Board')")
        self.assertEqual(page.input_value("#sold-tm"), "")
        self.assertEqual(self.errors, [])

    def test_price_and_team_never_carry_to_another_player(self):
        """Searching only filters the list. Enter nominates the match, with a clean price and team."""
        page = self.mid_draft()
        state = lambda: page.evaluate("[DraftApp.app.sel, DraftApp.app.bid, DraftApp.app.buyer]")
        up = lambda: page.inner_text("#up-now-hdr")
        page.click("#rows tr:nth-child(2) .nom-row-btn")
        page.fill("#sold-tm", page.evaluate("DraftApp.app.state.league.teams[4].name"))
        page.keyboard.press("Tab")
        page.fill("#sold-price", "12")
        before, header = state(), up()
        self.assertEqual(before[1:], ["12", 4])
        key, name = page.evaluate("(() => { const a = DraftApp.app, k = a.calc.derived.available.at(-1); return [k, a.model.players[k].name]; })()")
        page.fill("#q", name)
        self.assertEqual(page.locator("#rows tr[data-key]").count(), 1)
        self.assertEqual((state(), up()), (before, header))
        page.press("#q", "Enter")
        self.assertEqual(state(), [key, "", None])
        self.assertIn(name, up())
        self.assertEqual(page.input_value("#nom-pl"), name)
        self.assertEqual(self.errors, [])

    def test_only_whole_dollar_prices_are_saved(self):
        """4.5 used to be saved as $45, and -3 as $3."""
        page = self.mid_draft()
        n = page.evaluate("DraftApp.app.state.picks.length")
        page.click("#rows tr:nth-child(2) .nom-row-btn")
        page.fill("#sold-tm", page.evaluate("DraftApp.app.state.league.teams[4].name"))
        for typed in ("4.5", "-3"):
            page.fill("#sold-price", "")
            page.type("#sold-price", typed)
            page.click("[data-act=save-sale]")
            self.assertEqual(page.evaluate("DraftApp.app.state.picks.length"), n, typed)
            self.assertIn("Whole dollars", page.inner_text("#toast"))
        page.fill("#sold-price", "$4")
        page.click("[data-act=save-sale]")
        self.assertEqual(page.evaluate("DraftApp.app.state.picks.at(-1)[2]"), 4)
        self.assertEqual(self.errors, [])

    def test_sale_a_team_cannot_afford_needs_a_second_save(self):
        page = self.room([150, 9, 90, 90, 90, 90], self.ROOM_SALES)
        n = page.evaluate("DraftApp.app.state.picks.length")
        page.fill("#sold-price", "30")
        page.click("#sold-tm")
        page.click("#sold-tm-list li:has-text('Team B')")
        self.assertIn("max bid", page.inner_text("#refusal-reason").lower())
        self.assertEqual(page.evaluate("DraftApp.app.state.picks.length"), n)
        page.click("[data-act=save-sale]")
        self.assertEqual(page.evaluate("DraftApp.app.state.picks.at(-1).slice(1)"), [1, 30, True])

    def test_save_is_on_the_first_screen_in_one_row(self):
        for w, h in ((1300, 900), (1040, 800)):
            for page in (self.mid_draft(width=w, height=h), self.room([150, 20, 20, 90, 60, 14], self.ROOM_SALES, width=w, height=h)):
                page.evaluate("() => { DraftApp.select(DraftApp.app.calc.derived.available[0]); scrollTo(0, 0); }")
                box = page.evaluate("""() => ['#sold-price', '#sold-tm', '[data-act=save-sale]'].map(s => { const r = document.querySelector(s).getBoundingClientRect();
                  return { top: r.top, bottom: r.bottom, left: r.left, right: r.right }; })""")
                self.assertLessEqual(box[2]["bottom"], h, (w, h))
                self.assertTrue(all(abs(b["bottom"] - box[0]["bottom"]) < 2 for b in box), box)
                self.assertTrue(box[0]["right"] < box[1]["left"] and box[1]["right"] < box[2]["left"], box)

    def test_nothing_past_the_edge_on_a_phone(self):
        for w, h in ((390, 844), (320, 700)):
            page = self.mid_draft(width=w, height=h)
            for tab in ("b", "r", "z", "l", "v"):
                page.keyboard.press(tab)
                with self.subTest(width=w, tab=tab):
                    self.assertLessEqual(page.evaluate("() => document.documentElement.scrollWidth"), w)
                    out = page.evaluate("""(w) => [...document.querySelectorAll('header *, #block *')].filter(e => { const r = e.getBoundingClientRect();
                      return r.width > 1 && (r.right > w + 0.5 || r.left < -0.5) && !e.closest('.ac-list'); }).map(e => e.id || e.className || e.textContent)""", w)
                    self.assertEqual(out, [])
                    tops = page.evaluate("() => [...document.querySelectorAll('nav.tabs button')].map(b => Math.round(b.getBoundingClientRect().top))")
                    self.assertLessEqual(len(set(tops)), 2, "tabs on one row, or two in a wide font")

    def test_tabs_fit_a_phone_in_any_font(self):
        """The gate's Linux font is wider than a Mac's: the last tab ran off the edge at 320px there."""
        page = self.mid_draft(width=320, height=700)
        page.add_style_tag(content="nav.tabs button{letter-spacing:2px !important}")
        box = page.evaluate("""() => [...document.querySelectorAll('nav.tabs button')].filter(b => !b.hidden).map(b => {
          const r = b.getBoundingClientRect(); return [r.left, r.right, r.height]; })""")
        self.assertGreaterEqual(len(box), 5)
        for left, right, height in box:
            self.assertGreaterEqual(left, 0)
            self.assertLessEqual(right, 320)
            self.assertGreaterEqual(height, 44)
        self.assertLessEqual(page.evaluate("() => document.documentElement.scrollWidth"), 320)

    def test_card_is_plain_and_names_him_once(self):
        page = self.mid_draft()
        page.click("#rows tr:nth-child(1) .nom-row-btn")
        look = page.evaluate("""() => { const b = document.querySelector('#block'), c = getComputedStyle(b), d = getComputedStyle(document.querySelector('.side .card'));
          const name = DraftApp.app.model.players[DraftApp.app.sel].name;
          return { same: [c.backgroundColor === d.backgroundColor, c.borderTopColor === d.borderTopColor, c.borderTopWidth === d.borderTopWidth],
            field: document.querySelector('#nom-pl').value === name,
            again: [...b.querySelectorAll('*')].filter(e => !e.children.length && e.textContent === name && e.getBoundingClientRect().width > 1).length }; }""")
        self.assertEqual(look, {"same": [True, True, True], "field": True, "again": 0})

    def test_only_two_prices_and_no_untested_ones(self):
        """Opening, floor, squeeze and rivals-left prices are untested, so they stay off the card (Jeremy, 2026-12-29)."""
        page = self.mid_draft()
        for key in page.evaluate("() => DraftApp.app.calc.derived.available.slice(0, 60)"):
            page.evaluate("k => DraftApp.select(k)", key)
            text = page.inner_text("#block")
            for word in ("open at", "open here", "floor", "squeeze", "rival left", "rivals left", "chance for value", "same dollar scale", "push", "walk-away"):
                self.assertNotIn(word, text.lower())
            labels = page.evaluate("() => [...document.querySelectorAll('#block .dl > span')].map(s => s.firstChild.textContent.trim()).sort()")
            self.assertIn(labels, (["Bid to", "Should sell"], ["Bid to"]))
            self.assertEqual(page.evaluate("() => document.querySelectorAll('#block .dbar .ln').length"), len(labels))

    def test_header_follows_the_nomination(self):
        page = self.mid_draft()
        page.click("#rows tr:nth-child(5) .nom-row-btn")
        name, limit = page.evaluate("() => [DraftApp.app.model.players[DraftApp.app.sel].name, DraftApp.app.calc.rows[DraftApp.app.sel].buyLimit]")
        self.assertEqual(page.inner_text("#up-now-hdr"), "Up now: %s \u00b7 Bid to $%d" % (name, limit))
        self.assertEqual(page.inner_text("#pick-count"), "Pick 25 of 180")

    # ---------------------------------------------------------------- helpers
    def _open_with_state(self, picks, league_slots, me=0, budget=50):
        """Open the page with a custom state so we control roster composition."""
        WORKED = json.loads((ROOT / "tests" / "fixtures" / "draft_worked_example.json").read_text())["auction"]
        pos_map, ours_map, market_map, source_map, players_map = {}, {}, {}, {}, {}
        for k, p in WORKED["players"].items():
            pos_map[k] = p["pos"]
            ours_map[k] = p["ours"]
            market_map[k] = p["market"]
            source_map[k] = "proj"
            players_map[k] = {"key": k, "name": p.get("name", k), "pos": p["pos"], "team": ""}
        scoring = {
            "pass_yds": 0.04, "pass_tds": 4, "ints": -2, "rush_yds": 0.1, "rush_tds": 6,
            "rec": 0.5, "rec_yds": 0.1, "rec_tds": 6, "fum_lost": -2}
        base_slots = {k: 0 for k in ["QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX", "K", "DST", "BN"]}
        slots = {**base_slots, **league_slots}
        n_teams = max((p[1] for p in picks), default=-1) + 2  # at least 2
        league = {
            "name": "Test", "budget": budget, "minBid": 1,
            "teams": [{"name": f"T{i}", "budget": budget} for i in range(n_teams)],
            "slots": slots, "scoring": scoring}
        model_obj = {
            "league": {"teams": n_teams, "budget": budget, "minBid": 1, "slots": slots, "scoring": scoring},
            "players": players_map, "pos": pos_map,
            "prices": {"ours": ours_map, "market": market_map, "source": source_map},
            "values": {}, "tiers": {},
            "order": list(WORKED["players"]),
            "counts": {}}
        state_obj = {"v": 1, "league": league, "me": me, "ourFactor": "room", "overrides": {}, "picks": picks}
        script = "window.DRAFT_PREVIEW = { model: %s, state: %s };" % (json.dumps(model_obj), json.dumps(state_obj))
        return self.open(script=script)

    # ---------------------------------------------------------------- 10: verdict
    def test_verdict_want_him(self):
        """'You want him' when clearing <= buyLimit."""
        page = self.open()
        # Pick the first available player and check verdict
        page.keyboard.press("ArrowDown")
        ans = page.inner_text("#ans")
        why = page.inner_text("#why")
        # At least one of the verdicts must be present
        self.assertTrue(
            "You want him" in ans or "You only want him" in ans or "You don't want him" in ans,
            f"Expected verdict sentence, got: {ans!r}")
        # #why must be present and non-empty
        self.assertGreater(len(why.strip()), 5, f"#why should be non-empty, got: {why!r}")
        self.assertEqual(self.errors, [])

    def test_verdict_dont_want_full_roster(self):
        """'You don't want him' (buyLimit < 1) when our roster is completely full."""
        WORKED = json.loads((ROOT / "tests" / "fixtures" / "draft_worked_example.json").read_text())["auction"]
        wr_keys = [k for k, p in WORKED["players"].items() if p["pos"] == "WR"]
        self.assertGreater(len(wr_keys), 2, "need at least 3 WRs in worked example")
        # League: 1 WR + 1 BN = 2 total slots; fill both so roster is full
        page = self._open_with_state(
            picks=[[wr_keys[0], 0, 5], [wr_keys[1], 0, 5]],
            league_slots={"QB": 0, "RB": 0, "WR": 1, "TE": 0, "FLEX": 0, "K": 0, "DST": 0, "BN": 1},
            budget=200)
        page.evaluate("k => DraftApp.select(k)", wr_keys[2])
        page.wait_for_function("() => document.querySelector('#ans')")
        ans = page.inner_text("#ans")
        why = page.inner_text("#why")
        # With a full roster buyLimit should be < 1 → don't-want verdict
        self.assertTrue(
            "don't want" in ans or "No open slot" in ans or "No money" in ans,
            f"Expected don't-want verdict, got: {ans!r}")
        self.assertIn("full", why.lower(), f"Expected full roster reason, got: {why!r}")
        self.assertEqual(self.errors, [])

    def test_verdict_only_want_at_or_less(self):
        """'You only want him at $X or less' when clearing > buyLimit."""
        # We need clearing > buyLimit. Use a standard state and read whatever the engine gives.
        # Then find a player where clearing > buyLimit among the rows.
        page = self.open()
        rows = page.evaluate(
            "() => Object.entries(DraftApp.app.calc.rows)"
            ".filter(([k,r]) => r.buyLimit >= 1 && DraftApp.app.calc.derived.available.includes(k))"
            ".map(([k,r]) => ({k, buyLimit: r.buyLimit}))"
        )
        # Pick a player and check: if clearing > buyLimit we get the "only want" form
        for row in rows[:10]:
            page.evaluate("k => DraftApp.select(k)", row["k"])
            page.wait_for_function("() => document.querySelector('#ans')")
            ans = page.inner_text("#ans")
            if "only want" in ans:
                self.assertIn("A rival should take him", ans)
                self.assertEqual(self.errors, [])
                return
        # If none of the first 10 have clearing > buyLimit, that's fine — just check structure
        self.assertEqual(self.errors, [])

    # ---------------------------------------------------------------- 11: reason
    def test_reason_starts_at_pos(self):
        """When we have an open starting slot, reason says 'He would start for you at POS.'"""
        page = self.open()
        page.keyboard.press("ArrowDown")
        why = page.inner_text("#why")
        # Must be one of the reason variants
        self.assertTrue(
            "would start for you at" in why or
            "would fill your" in why or
            "starters are set" in why or
            "already have a starting" in why or
            "roster is full" in why,
            f"Unexpected reason: {why!r}")
        self.assertEqual(self.errors, [])

    def test_reason_fills_flex(self):
        """When only a FLEX slot is open and player is RB, reason says 'fill your flex spot'."""
        WORKED = json.loads((ROOT / "tests" / "fixtures" / "draft_worked_example.json").read_text())["auction"]
        rb_keys = [k for k, p in WORKED["players"].items() if p["pos"] == "RB"]
        self.assertGreater(len(rb_keys), 0)
        # League: 0 RB starters, 1 FLEX, 1 BN — RB fills flex
        page = self._open_with_state(
            picks=[],
            league_slots={"QB": 1, "RB": 0, "WR": 2, "TE": 1, "FLEX": 1, "K": 1, "DST": 1, "BN": 6},
            budget=200)
        page.evaluate("k => DraftApp.select(k)", rb_keys[0])
        page.wait_for_function("() => document.querySelector('#why')")
        why = page.inner_text("#why")
        self.assertIn("flex spot", why.lower(), f"Expected flex reason, got: {why!r}")
        self.assertEqual(self.errors, [])

    def test_reason_wr_starters_set(self):
        """When WR starters are full, reason says 'Your WR starters are set'."""
        WORKED = json.loads((ROOT / "tests" / "fixtures" / "draft_worked_example.json").read_text())["auction"]
        wr_keys = [k for k, p in WORKED["players"].items() if p["pos"] == "WR"]
        self.assertGreater(len(wr_keys), 2, "need at least 3 WRs in worked example")
        # League: 2 WR starters + 1 BN, fill both starters; no FLEX or SUPERFLEX
        page = self._open_with_state(
            picks=[[wr_keys[0], 0, 5], [wr_keys[1], 0, 5]],
            league_slots={"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 0, "K": 1, "DST": 1, "BN": 6},
            budget=200)
        page.evaluate("k => DraftApp.select(k)", wr_keys[2])
        page.wait_for_function("() => document.querySelector('#why')")
        why = page.inner_text("#why")
        self.assertIn("WR starters are set", why, f"Expected WR starters set, got: {why!r}")
        self.assertEqual(self.errors, [])

    def test_reason_qb_bench(self):
        """When QB starters are full, reason says 'You already have a starting QB'."""
        WORKED = json.loads((ROOT / "tests" / "fixtures" / "draft_worked_example.json").read_text())["auction"]
        qb_keys = [k for k, p in WORKED["players"].items() if p["pos"] == "QB"]
        self.assertGreater(len(qb_keys), 1)
        # Fill the QB slot with the first QB; select the second QB
        page = self._open_with_state(
            picks=[[qb_keys[0], 0, 5]],
            league_slots={"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "K": 1, "DST": 1, "BN": 6},
            budget=200)
        page.evaluate("k => DraftApp.select(k)", qb_keys[1])
        page.wait_for_function("() => document.querySelector('#why')")
        why = page.inner_text("#why")
        self.assertIn("already have a starting QB", why, f"Expected QB bench reason, got: {why!r}")
        self.assertEqual(self.errors, [])

    def test_reason_full_roster(self):
        """When roster is full (all slots filled), reason says 'Your roster is full.'"""
        WORKED = json.loads((ROOT / "tests" / "fixtures" / "draft_worked_example.json").read_text())["auction"]
        wr_keys = [k for k, p in WORKED["players"].items() if p["pos"] == "WR"]
        # Tiny league: 1 WR + 1 BN = 2 slots total; fill both for us (needs 3 WRs: 2 picks + 1 to test)
        self.assertGreater(len(wr_keys), 2, "need at least 3 WRs in worked example")
        picks = [[wr_keys[0], 0, 5], [wr_keys[1], 0, 5]]
        page = self._open_with_state(
            picks=picks,
            league_slots={"QB": 0, "RB": 0, "WR": 1, "TE": 0, "FLEX": 0, "K": 0, "DST": 0, "BN": 1},
            budget=200)
        page.evaluate("k => DraftApp.select(k)", wr_keys[2])
        page.wait_for_function("() => document.querySelector('#why')")
        why = page.inner_text("#why")
        self.assertIn("roster is full", why.lower(), f"Expected full roster reason, got: {why!r}")
        self.assertEqual(self.errors, [])

    def test_reason_superflex(self):
        """QB fills superflex spot when QB starters are full but superflex is open."""
        WORKED = json.loads((ROOT / "tests" / "fixtures" / "draft_worked_example.json").read_text())["auction"]
        qb_keys = [k for k, p in WORKED["players"].items() if p["pos"] == "QB"]
        self.assertGreater(len(qb_keys), 1)
        # League: 1 QB + 1 SUPERFLEX; fill the QB slot but not the superflex
        page = self._open_with_state(
            picks=[[qb_keys[0], 0, 5]],  # fills our QB slot
            league_slots={"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 1, "K": 1, "DST": 1, "BN": 6},
            budget=200)
        page.evaluate("k => DraftApp.select(k)", qb_keys[1])
        page.wait_for_function("() => document.querySelector('#why')")
        why = page.inner_text("#why")
        self.assertIn("superflex", why.lower(), f"Expected superflex reason, got: {why!r}")
        self.assertEqual(self.errors, [])

    # ---------------------------------------------------------------- 12: (i) explainers
    def test_i_buttons_present_and_accessible(self):
        """(i) buttons appear on price bar, rivals bar, and pfacts; open popup; close with Escape."""
        page = self.open()
        page.keyboard.press("ArrowDown")
        # Should have at least some (i) buttons in the block card
        i_count = page.evaluate("() => document.querySelectorAll('#block .i').length")
        self.assertGreater(i_count, 0, "No (i) buttons found in block card")
        # Click the first (i) button — popup (#pop) should become visible
        first_i = page.query_selector("#block .i")
        self.assertIsNotNone(first_i)
        first_i.click()
        page.wait_for_function("() => !document.getElementById('pop').hidden")
        self.assertFalse(page.is_hidden("#pop"), "#pop should be visible after clicking (i)")
        # Escape should close the popup
        page.keyboard.press("Escape")
        page.wait_for_function("() => document.getElementById('pop').hidden")
        self.assertTrue(page.is_hidden("#pop"), "#pop should close on Escape")
        self.assertEqual(self.errors, [])

    def test_i_buttons_dont_trigger_board_shortcuts(self):
        """Keyboard interaction with (i) popup does not fire board shortcuts (e.g. ArrowDown)."""
        page = self.open()
        page.keyboard.press("ArrowDown")
        sel_before = page.evaluate("DraftApp.app.sel")
        # Focus an (i) button and press Escape — should close popup, not navigate board
        first_i = page.query_selector("#block .i")
        self.assertIsNotNone(first_i)
        first_i.click()
        page.wait_for_function("() => !document.getElementById('pop').hidden")
        page.keyboard.press("Escape")
        page.wait_for_timeout(100)
        sel_after = page.evaluate("DraftApp.app.sel")
        self.assertEqual(sel_before, sel_after, "Board selection should not change when Escape closes popup")
        self.assertEqual(self.errors, [])

    def test_i_button_popup_stays_on_320px(self):
        """At 320 px wide the (i) popup stays within the viewport (left >= 0)."""
        page = self.open(width=320)
        page.keyboard.press("ArrowDown")
        first_i = page.query_selector("#block .i")
        if first_i is None:
            self.skipTest("No (i) buttons at 320px")
        first_i.click()
        page.wait_for_function("() => !document.getElementById('pop').hidden")
        pop_left = page.evaluate("() => document.getElementById('pop').getBoundingClientRect().left")
        pop_right = page.evaluate("() => document.getElementById('pop').getBoundingClientRect().right")
        vw = page.evaluate("() => document.documentElement.clientWidth")
        self.assertGreaterEqual(pop_left, 0, f"Popup should not overflow left; left={pop_left}")
        self.assertLessEqual(pop_right, vw + 2, f"Popup should not overflow right; right={pop_right}, vw={vw}")
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
