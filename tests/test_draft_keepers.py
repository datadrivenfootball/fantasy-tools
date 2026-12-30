"""Keepers card on auction Setup (JEG-2296): entry row, paste, edit, delete,
link round trip, budget math, a round in snake, three widths.

1. Keyboard add: tab through Player → Team → Price → Enter adds the keeper.
2. Refusals: each of the six error conditions stops the add.
3. Paste: good lines added, bad lines (unknown player, unknown team, bad price,
   same-name player, DST, already in draft) stay in the box with a reason.
4. Edit: price editable in place, refusals and correction-down.
5. Delete and Undo.
6. Link round trip: keepers survive encode/decode.
7. Board Undo does not remove keepers.
8. Money, max bids and open spots add up for 10, 12, 14 teams; superflex;
   league with no kicker.
9. In snake the card asks for a round (tests/test_draft_snake_keepers.py).
10. Three widths (1440, 390, 320): no sideways scroll.
"""
from __future__ import annotations

import json
import unittest

from tests.draft_app_fixture import bundle
from tests import test_draft_new_card as new_card
from tests.test_draft_new_card import preview_script

NAMES = ["Us", "Bravo", "Charlie", "Delta"]
SLOTS = {"QB": 1, "RB": 1, "WR": 1, "TE": 0, "FLEX": 0, "SUPERFLEX": 0, "K": 1, "DST": 0, "BN": 1}
KEY = {p["name"]: p["key"] for p in bundle()["players"]}


def state(picks=None, budget=100, names=NAMES, slots=None, **more):
    s = {"v": 1, "me": 0, "pie": "per_team", "overrides": {},
         "picks": [[KEY.get(p[0], p[0])] + list(p[1:]) for p in (picks or [])],
         "league": {"name": "L", "budget": budget, "minBid": 1,
                    "slots": slots if slots is not None else SLOTS,
                    "teams": [{"name": n, "budget": budget} for n in names]}}
    s.update(more)
    return s


MONEY = """() => { const a = DraftApp.app, d = a.calc.derived.teams; return d.map((t, i) => {
  const spent = a.state.picks.filter(p => p[1] === i).reduce((s, p) => s + p[2], 0),
        open = Object.values(t.open).reduce((s, n) => s + n, 0);
  return { ok: t.budgetLeft === t.budget - spent && a.calc.board.maxBids[i] === (open ? t.budget - spent - (open - 1) : 0),
           left: t.budgetLeft, maxBid: a.calc.board.maxBids[i] }; }); }"""


class KeepersCard(unittest.TestCase):
    setUpClass = classmethod(new_card.NewCardPage.setUpClass.__func__)
    tearDownClass = classmethod(new_card.NewCardPage.tearDownClass.__func__)
    open_page = new_card.NewCardPage.open

    def setup_page(self, picks=None, budget=100, names=NAMES, slots=None, extra_state=None, **size):
        kw = {}
        if extra_state:
            kw.update(extra_state)
        script = preview_script(", state: " + json.dumps(state(picks, budget, names, slots, **kw)))
        page = self.open_page(script, **size)
        page.keyboard.press("l")
        page.wait_for_selector("#keepers-card")
        self.addCleanup(lambda: self.assertEqual(self.errors, []))
        return page

    def picks(self, page):
        page.wait_for_timeout(30)
        ok = all(t["ok"] for t in page.evaluate(MONEY))
        self.assertTrue(ok, "budgets or max bids do not add up")
        return page.evaluate("DraftApp.app.state.picks")

    def focus(self, page):
        return page.evaluate("document.activeElement.id")

    def note(self, page):
        at = page.locator("#kp-wrong, .dmsg span")
        return at.first.inner_text() if at.count() else ""

    def open_paste(self, page):
        """Open the 'Paste several' details element so the textarea is visible."""
        page.evaluate("() => { const d = document.querySelector('#kp-more'); if (d && !d.open) d.open = true; }")

    # ------------------------------------------------------------------ 1
    def test_keyboard_add_three_keepers(self):
        page = self.setup_page()
        kb = page.keyboard
        page.focus("#kp-pl")
        for name, team, price in (("rb player 02", "brav", "9"), ("k player 03", "you", "2"), ("wr player 04", "char", "11")):
            kb.type(name); kb.press("Enter")
            self.assertEqual(self.focus(page), "kp-tm")
            kb.type(team); kb.press("Enter")
            self.assertEqual(self.focus(page), "kp-price")
            kb.type(price); kb.press("Enter")
            self.assertEqual((self.focus(page), page.input_value("#kp-pl"), page.locator(".ac-list").count()),
                             ("kp-pl", "", 0), name)
        picks = self.picks(page)
        self.assertEqual(picks[0], [KEY["RB Player 02"], 1, 9, 2])
        self.assertEqual(picks[1], [KEY["K Player 03"], 0, 2, 2])
        self.assertEqual(picks[2], [KEY["WR Player 04"], 2, 11, 2])
        # pick count should reflect 3 spots consumed by keepers
        cnt = page.inner_text("#pick-count")
        self.assertIn("Pick 1 of", cnt)

    def test_team_stays_filled_after_add(self):
        page = self.setup_page()
        kb = page.keyboard
        page.focus("#kp-pl")
        kb.type("rb player 02"); kb.press("Enter")
        kb.type("brav"); kb.press("Enter")
        kb.type("9"); kb.press("Enter")
        self.assertEqual(self.focus(page), "kp-pl")
        # team field still shows Bravo (stays filled for keepers)
        self.assertEqual(page.input_value("#kp-tm"), "Bravo")

    def test_no_checkbox_no_k_hint_on_setup(self):
        page = self.setup_page()
        self.assertIsNone(page.query_selector("#keepers-card #add-keeper"))
        self.assertNotIn("K on a price marks keepers", page.inner_text("#keepers-card"))
        self.assertEqual(page.inner_text("#kp-save"), "Add keeper")

    # ------------------------------------------------------------------ 2
    def test_refusal_no_player(self):
        page = self.setup_page()
        page.click("#kp-save")
        self.assertEqual(self.note(page), "Pick a player.")
        self.assertEqual(self.focus(page), "kp-pl")

    def test_refusal_no_team(self):
        page = self.setup_page()
        page.focus("#kp-pl")
        page.fill("#kp-pl", "RB Player 02"); page.keyboard.press("Enter")
        page.click("#kp-save")
        self.assertEqual(self.note(page), "Pick his team.")
        self.assertEqual(self.focus(page), "kp-tm")

    def test_refusal_bad_price(self):
        page = self.setup_page()
        page.focus("#kp-pl")
        page.fill("#kp-pl", "RB Player 02"); page.keyboard.press("Enter")
        page.keyboard.type("brav"); page.keyboard.press("Enter")
        page.fill("#kp-price", "0"); page.keyboard.press("Enter")
        self.assertEqual(self.note(page), "The lowest price is $1.")
        page.fill("#kp-price", "4.5"); page.keyboard.press("Enter")
        self.assertEqual(self.note(page), "Whole dollars only.")
        self.assertEqual(len(self.picks(page)), 0)

    def test_refusal_over_budget(self):
        # Bravo: RB and WR sold ($60+$20=$80 spent), $20 left, 3 open slots → max bid = $20-2 = $18
        page = self.setup_page([["RB Player 01", 1, 60], ["WR Player 01", 1, 20]])
        page.focus("#kp-pl")
        page.fill("#kp-pl", "QB Player 02"); page.keyboard.press("Enter")
        page.keyboard.type("brav"); page.keyboard.press("Enter")
        page.fill("#kp-price", "19"); page.keyboard.press("Enter")
        note = self.note(page)
        self.assertIn("can keep him for $18 at most.", note)
        page.fill("#kp-price", "18"); page.keyboard.press("Enter")
        self.assertEqual(len(self.picks(page)), 3)

    def test_refusal_no_open_slot(self):
        # Fill all RB slots for Bravo; a second RB is refused.
        slots = {"QB": 1, "RB": 1, "WR": 1, "TE": 0, "FLEX": 0, "SUPERFLEX": 0, "K": 1, "DST": 0, "BN": 0}
        page = self.setup_page([["RB Player 01", 1, 10], ["WR Player 01", 1, 10], ["QB Player 01", 1, 10], ["K Player 01", 1, 10]], slots=slots)
        # Bravo: all 4 slots filled
        page.focus("#kp-pl")
        page.fill("#kp-pl", "RB Player 02"); page.keyboard.press("Enter")
        page.keyboard.type("brav"); page.keyboard.press("Enter")
        page.fill("#kp-price", "1"); page.keyboard.press("Enter")
        self.assertIn("roster is full", self.note(page))
        self.assertEqual(len(self.picks(page)), 4)

    def test_refusal_already_drafted(self):
        # A keeper already in the picks list should show as taken in the dropdown
        page = self.setup_page([["RB Player 01", 1, 10, 2]])  # mark=2 means keeper
        page.focus("#kp-pl")
        page.fill("#kp-pl", "RB Player 01"); page.keyboard.press("Enter")
        # Player should show as taken in dropdown (kept by...) and pressing Enter should not add it
        list_text = page.inner_text("#kp-pl-list")
        self.assertTrue("Bravo" in list_text or "taken" in list_text or "kept" in list_text.lower(),
                        "player should show as taken: " + list_text)
        # Cannot pick a taken player: pressing Enter should not advance to team
        page.keyboard.press("Enter")
        self.assertEqual(self.focus(page), "kp-pl")  # did not advance

    # ------------------------------------------------------------------ 3
    def test_paste_good_lines(self):
        page = self.setup_page()
        self.open_paste(page)
        page.fill("#kp-paste", "RB Player 02, Bravo, 9\nWR Player 03, Charlie, 11")
        page.click("#kp-paste-add")
        self.assertEqual(len(self.picks(page)), 2)
        self.assertIn("2 keepers added.", self.note(page) or page.inner_text("#kp-paste-msg"))
        self.assertEqual(page.input_value("#kp-paste"), "")

    def test_paste_with_dollar_sign(self):
        page = self.setup_page()
        self.open_paste(page)
        page.fill("#kp-paste", "RB Player 02, Bravo, $9")
        page.click("#kp-paste-add")
        self.assertEqual(self.picks(page), [[KEY["RB Player 02"], 1, 9, 2]])

    def test_paste_me_you_us_map_to_our_team(self):
        page = self.setup_page()
        self.open_paste(page)
        for alias in ("me", "you", "us", "Us"):
            page.fill("#kp-paste", "RB Player 02, " + alias + ", 9")
            page.click("#kp-paste-add")
            picks = self.picks(page)
            self.assertEqual(picks[-1][1], 0, alias)  # team 0 = us
            page.evaluate("DraftApp.app.state.picks.length = 0")
            page.wait_for_timeout(50)
            self.open_paste(page)

    def test_paste_bad_price_stays_in_box(self):
        page = self.setup_page()
        self.open_paste(page)
        page.fill("#kp-paste", "RB Player 02, Bravo, 0")
        page.click("#kp-paste-add")
        self.assertEqual(len(self.picks(page)), 0)
        self.assertIn("needs a fix", page.inner_text("#kp-paste-msg"))
        self.assertIn("RB Player 02, Bravo, 0", page.input_value("#kp-paste"))

    def test_paste_unknown_player_stays_in_box(self):
        page = self.setup_page()
        self.open_paste(page)
        page.fill("#kp-paste", "Nobody Smith, Bravo, 5")
        page.click("#kp-paste-add")
        self.assertEqual(len(self.picks(page)), 0)
        errors = page.inner_text("#kp-paste-errors")
        self.assertIn("No player called", errors)

    def test_paste_unknown_team_stays_in_box(self):
        page = self.setup_page()
        self.open_paste(page)
        page.fill("#kp-paste", "RB Player 02, NoTeam, 5")
        page.click("#kp-paste-add")
        self.assertEqual(len(self.picks(page)), 0)
        self.assertIn("No team called", page.inner_text("#kp-paste-errors"))

    def test_paste_already_in_draft(self):
        page = self.setup_page([["RB Player 01", 1, 10]])
        self.open_paste(page)
        page.fill("#kp-paste", "RB Player 01, Bravo, 5")
        page.click("#kp-paste-add")
        self.assertEqual(len(self.picks(page)), 1)
        self.assertIn("already taken", page.inner_text("#kp-paste-errors"))
        self.assertIn("RB Player 01", page.input_value("#kp-paste"))

    def test_paste_same_name_player_not_guessed(self):
        data = bundle()
        # Give two players the same name
        twins = [p for p in data["players"] if p["name"] in ("RB Player 05", "WR Player 05")]
        for p in twins:
            p["name"] = "Josh Allen"
        script = preview_script(", state: " + json.dumps(state())).replace(json.dumps(bundle()), json.dumps(data))
        page = self.open_page(script)
        page.keyboard.press("l")
        page.wait_for_selector("#keepers-card")
        self.open_paste(page)
        page.fill("#kp-paste", "Josh Allen, Bravo, 10")
        page.click("#kp-paste-add")
        self.assertEqual(len(self.picks(page)), 0)
        self.assertIn("More than one player is called", page.inner_text("#kp-paste-errors"))
        self.assertIn("Josh Allen", page.input_value("#kp-paste"))

    def test_paste_dst_player(self):
        page = self.setup_page(slots={"QB": 1, "RB": 1, "WR": 1, "TE": 0, "FLEX": 0, "SUPERFLEX": 0, "K": 1, "DST": 1, "BN": 1})
        dst_name = next(p["name"] for p in bundle()["players"] if p["pos"] == "DST")
        self.open_paste(page)
        page.fill("#kp-paste", dst_name + ", You, 1")
        page.click("#kp-paste-add")
        self.assertEqual(len(self.picks(page)), 1)
        self.assertEqual(page.input_value("#kp-paste"), "")

    def test_paste_good_and_bad_mixed(self):
        page = self.setup_page()
        self.open_paste(page)
        page.fill("#kp-paste", "RB Player 02, Bravo, 9\nNobody, Bravo, 5\nWR Player 03, Charlie, 11")
        page.click("#kp-paste-add")
        self.assertEqual(len(self.picks(page)), 2)
        self.assertIn("2 keepers added", page.inner_text("#kp-paste-msg"))
        self.assertIn("1 line needs a fix", page.inner_text("#kp-paste-msg"))
        self.assertIn("Nobody", page.input_value("#kp-paste"))
        self.assertNotIn("RB Player 02", page.input_value("#kp-paste"))

    # ------------------------------------------------------------------ 4
    def test_edit_price_in_place(self):
        page = self.setup_page([["RB Player 02", 1, 9, 2]])
        page.click("#kpc-" + KEY["RB Player 02"])
        page.keyboard.press("ControlOrMeta+a"); page.keyboard.type("15")
        page.keyboard.press("Enter")
        self.assertEqual(self.picks(page)[0][2], 15)

    def test_edit_price_refusal_over_budget(self):
        # Bravo: RB01 $80 + RB02 $10; budget=100. Excluding RB02: $20 left, 4 open, max bid=$17.
        # Trying to raise RB02 to $18 must be refused.
        page = self.setup_page([["RB Player 01", 1, 80, 2], ["RB Player 02", 1, 10, 2]])
        page.click("#kpc-" + KEY["RB Player 02"])
        page.keyboard.press("ControlOrMeta+a"); page.keyboard.type("18")
        page.keyboard.press("Enter")
        self.assertEqual(self.picks(page)[1][2], 10)
        self.assertIn("Nothing changed", self.note(page))

    def test_edit_price_correction_down_allowed(self):
        page = self.setup_page([["RB Player 01", 1, 60, 2], ["RB Player 02", 1, 38, 2]])
        # Second keeper may be over limit, but lowering it must succeed
        page.click("#kpc-" + KEY["RB Player 02"])
        page.keyboard.press("ControlOrMeta+a"); page.keyboard.type("2")
        page.keyboard.press("Enter")
        self.assertEqual(self.picks(page)[1][2], 2)

    # ------------------------------------------------------------------ 5
    def test_delete_and_undo(self):
        page = self.setup_page([["RB Player 02", 1, 9, 2]])
        page.click("#kpx-" + KEY["RB Player 02"])
        page.keyboard.press("Enter")
        self.assertEqual(len(self.picks(page)), 0)
        self.assertIn("Deleted RB Player 02", self.note(page))
        page.click("#kp-undelete")
        self.assertEqual(self.picks(page), [[KEY["RB Player 02"], 1, 9, 2]])

    def test_delete_cancel(self):
        page = self.setup_page([["RB Player 02", 1, 9, 2]])
        page.click("#kpx-" + KEY["RB Player 02"])
        page.keyboard.press("Escape")
        self.assertEqual(len(self.picks(page)), 1)

    def test_delete_uses_existing_popup(self):
        page = self.setup_page([["RB Player 02", 1, 9, 2]])
        page.click("#kpx-" + KEY["RB Player 02"])
        self.assertTrue(page.evaluate("document.getElementById('del').open"))
        self.assertIn("RB Player 02", page.inner_text("#del-title"))
        page.keyboard.press("Enter")
        self.assertEqual(len(self.picks(page)), 0)

    def test_backspace_edits_a_price_and_never_asks_to_delete(self):
        page = self.setup_page([["RB Player 02", 1, 95, 2]])
        page.click("#kpc-" + KEY["RB Player 02"])
        page.keyboard.press("ArrowRight"); page.keyboard.press("Backspace")
        self.assertFalse(page.evaluate("document.getElementById('del').open"))
        page.keyboard.press("Enter")
        self.assertEqual(self.picks(page)[0][2], 9)

    def test_a_cancelled_delete_never_comes_back(self):
        # Cancel a delete on Drafted, then delete a keeper on Setup: only the keeper goes. And the other way round.
        page = self.setup_page([["RB Player 02", 1, 9, 2], ["WR Player 03", 2, 11], ["WR Player 04", 3, 4, 2]])
        page.click("nav [data-view=sold]")
        page.click("#dx-" + KEY["WR Player 03"]); page.keyboard.press("Escape")
        page.click("nav [data-view=setup]")
        page.click("#kpx-" + KEY["RB Player 02"]); page.click("#del-yes")
        self.assertEqual([p[0] for p in self.picks(page)], [KEY["WR Player 03"], KEY["WR Player 04"]])
        page.click("#kpx-" + KEY["WR Player 04"]); page.keyboard.press("Escape")
        page.click("nav [data-view=sold]")
        page.click("#dx-" + KEY["WR Player 03"]); page.click("#del-yes")
        self.assertEqual([p[0] for p in self.picks(page)], [KEY["WR Player 04"]])

    def test_price_typed_then_another_keepers_delete_clicked(self):
        page = self.setup_page([["RB Player 02", 1, 9, 2], ["WR Player 03", 2, 11, 2]])
        page.fill("#kpc-" + KEY["RB Player 02"], "15")
        page.click("#kpx-" + KEY["WR Player 03"]); page.click("#del-yes")
        self.assertEqual(self.picks(page), [[KEY["RB Player 02"], 1, 15, 2]])

    def test_undo_never_overspends_a_team(self):
        page = self.setup_page([["RB Player 02", 1, 90, 2]])
        page.click("#kpx-" + KEY["RB Player 02"]); page.click("#del-yes")
        page.click("nav [data-view=board]"); page.click("nav [data-view=setup]")
        self.assertEqual(page.locator("#kp-undelete").count(), 0)  # left the screen: too late to undo
        page = self.setup_page([["RB Player 02", 1, 90, 2]])
        page.click("#kpx-" + KEY["RB Player 02"]); page.click("#del-yes")
        page.evaluate("DraftApp.app.state.picks.push(['%s', 1, 90])" % KEY["WR Player 03"])
        page.click("#kp-undelete")
        self.assertEqual(page.evaluate("DraftApp.app.state.picks.map(p => p[0])"), [KEY["WR Player 03"]])
        self.assertIn("RB Player 02 was not put back.", self.note(page))

    def test_leaving_a_price_by_keyboard_lands_on_the_next_control(self):
        a, b = KEY["RB Player 02"], KEY["WR Player 03"]
        for key, want in (("Tab", "kpx-" + a), ("ArrowDown", "kpc-" + b)):
            page = self.setup_page([["RB Player 02", 1, 9, 2], ["WR Player 03", 1, 11, 2]])
            page.click("#kpc-" + a); page.keyboard.type("15"); page.keyboard.press(key)
            self.assertEqual(self.picks(page)[0][2], 15)
            self.assertEqual(self.focus(page), want, key)
        page.keyboard.type("12"); page.keyboard.press("Enter")
        self.assertEqual(self.picks(page)[1][2], 12)

    def test_clear_all_sales_keeps_the_keepers(self):
        page = self.setup_page([["RB Player 02", 1, 9, 2], ["WR Player 03", 2, 11]])
        page.click("[data-act=reset-draft]")
        self.assertIn("1 sales. Keepers stay.", page.evaluate("DraftApp.app.setup.msg"))
        page.click("[data-act=reset-draft]")
        self.assertEqual(self.picks(page), [[KEY["RB Player 02"], 1, 9, 2]])

    def test_paste_reads_default_names_and_our_own(self):
        # "Team 1" is also the start of Team 10, 11 and 12.
        page = self.setup_page(names=["Team %d" % n for n in range(1, 13)])
        self.open_paste(page)
        page.fill("#kp-paste", "RB Player 02, Team 1, 9\nWR Player 03\tteam 12\t$11\nWR Player 04, Team, 3\nWR Player 05, , 3\nWR Player 05, Team 2,")
        page.click("#kp-paste-add")
        self.assertEqual([p[1:3] for p in self.picks(page)], [[0, 9], [11, 11]])
        why = page.inner_text("#kp-paste-errors")
        for text in ("More than one team matches", "The team is missing.", "Type the price."):
            self.assertIn(text, why)
        self.assertEqual(page.input_value("#kp-paste").count("\n"), 2)
        page.keyboard.type("x")  # typing never wipes the lines left to fix
        self.assertIn("WR Player 04, Team, 3", page.input_value("#kp-paste"))

    def test_paste_over_the_limit_or_no_spot(self):
        page = self.setup_page()
        self.open_paste(page)
        page.fill("#kp-paste", "RB Player 02, Bravo, 97\nRB Player 03, Delta, 5\nRB Player 04, Delta, 5\nRB Player 05, Delta, 5")
        page.click("#kp-paste-add")
        self.assertEqual([p[1] for p in self.picks(page)], [3, 3])
        self.assertIn("Bravo can keep him for $96 at most.", page.inner_text("#kp-paste-errors"))
        self.assertIn("Delta has no open spot for a RB.", page.inner_text("#kp-paste-errors"))

    def test_fields_stay_inside_the_card(self):
        # The "$" and position tags are placed against their own field, not the page.
        for width in (1440, 390, 320):
            page = self.setup_page([["RB Player 02", 1, 9, 2]], width=width, height=900)
            page.fill("#kp-pl", "WR Player 03"); page.keyboard.press("Enter")
            out = page.evaluate("""() => { const c = document.getElementById('keepers-card').getBoundingClientRect();
              const bad = [...document.querySelectorAll('#keepers-card *')].filter(e => e.offsetParent && !e.closest('.ac-list')).filter(e => { const r = e.getBoundingClientRect(); return r.right > c.right + 1 || r.left < c.left - 1 || r.top < c.top - 1; }).map(e => e.id || e.className);
              const m = document.querySelector('#kp-entry .money');
              return { bad, own: getComputedStyle(m).position, wide: document.documentElement.scrollWidth > innerWidth }; }""")
            self.assertEqual(out, {"bad": [], "own": "relative", "wide": False}, width)

    # ------------------------------------------------------------------ 6
    def test_link_round_trip(self):
        page = self.setup_page([["RB Player 02", 1, 9, 2], ["WR Player 03", 2, 11, 2]])
        # Encode the state, decode it back, check keepers survive
        back = page.evaluate("""async () => {
          const token = await DraftCore.encodeState(DraftApp.app.state);
          const decoded = await DraftCore.decodeLink('#s=' + token);
          return decoded.picks.filter(p => p[3] === 2 || p[3] === 3).length; }""")
        self.assertEqual(back, 2)

    # ------------------------------------------------------------------ 7
    def test_board_undo_leaves_keepers_alone(self):
        page = self.setup_page([["RB Player 02", 1, 9, 2]])
        # Add a regular sale from the board
        page.keyboard.press("b")
        page.evaluate("k => { DraftApp.select(k); DraftApp.setBid('5'); DraftApp.sell(2); }", KEY["WR Player 01"])
        self.assertEqual(len(self.picks(page)), 2)
        page.keyboard.press("u")
        picks = self.picks(page)
        self.assertEqual(len(picks), 1)
        self.assertEqual(picks[0], [KEY["RB Player 02"], 1, 9, 2])

    # ------------------------------------------------------------------ 8
    def _team_math_ok(self, page):
        return all(t["ok"] for t in page.evaluate(MONEY))

    def _budget_math_paste(self, page, t1, t2):
        """Add two keepers via paste using non-ambiguous team names."""
        self.open_paste(page)
        page.fill("#kp-paste", "RB Player 02, " + t1 + ", 50\nWR Player 03, " + t2 + ", 30")
        page.click("#kp-paste-add")

    def test_budget_math_12_teams(self):
        # team 0 = our team ("You" in parseTeam), team 1 = Beta.
        teams = ["Us", "Beta", "Ceta", "Deta", "Echo", "Foxt", "Golf", "Hotel", "Ind", "Jul", "Kil", "Lima"]
        page = self.setup_page(names=teams, budget=200)
        self._budget_math_paste(page, "you", "Beta")
        self.assertEqual(len(self.picks(page)), 2)
        self.assertTrue(self._team_math_ok(page))

    def test_budget_math_10_teams(self):
        teams = ["Us", "Beta", "Ceta", "Deta", "Echo", "Foxt", "Golf", "Hotel", "Ind", "Jul"]
        page = self.setup_page(names=teams, budget=200)
        self._budget_math_paste(page, "you", "Beta")
        self.assertTrue(self._team_math_ok(page))

    def test_budget_math_14_teams(self):
        teams = ["Us", "Beta", "Ceta", "Deta", "Echo", "Foxt", "Golf", "Hotel", "Ind", "Jul",
                 "Kil", "Lima", "Mike", "Nov"]
        page = self.setup_page(names=teams, budget=200)
        self._budget_math_paste(page, "you", "Beta")
        self.assertTrue(self._team_math_ok(page))

    def test_budget_math_superflex(self):
        slots = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 1, "K": 1, "DST": 1, "BN": 6}
        page = self.setup_page(slots=slots, budget=200)
        self._budget_math_paste(page, "Bravo", "Charlie")
        self.assertTrue(self._team_math_ok(page))

    def test_budget_math_no_kicker_league(self):
        slots = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 0, "K": 0, "DST": 1, "BN": 6}
        page = self.setup_page(slots=slots, budget=200)
        self._budget_math_paste(page, "Bravo", "Charlie")
        self.assertTrue(self._team_math_ok(page))

    # ------------------------------------------------------------------ 9
    def test_snake_card_has_a_round_and_no_price(self):
        # snake state: state.snake must be {"draftType": "snake", "draftOrder": [...]}
        teams = [{"name": "T" + str(i), "budget": 200} for i in range(12)]
        script = preview_script(", state: " + json.dumps({"v": 1, "me": 0, "pie": "per_team", "overrides": {}, "picks": [],
            "league": {"name": "L", "budget": 200, "minBid": 1,
                       "slots": {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 0, "K": 1, "DST": 1, "BN": 6},
                       "teams": teams},
            "snake": {"draftType": "snake", "draftOrder": list(range(12)), "thirdRoundReversal": False}}))
        page = self.open_page(script)
        page.keyboard.press("l")
        page.wait_for_function("() => document.querySelector('#app[data-view=\"setup\"]')", timeout=3000)
        self.assertEqual((page.locator("#kp-round").count(), page.locator("#kp-price").count()), (1, 0))
        self.assertNotIn("$", page.inner_text("#keepers-card"))

    # ------------------------------------------------------------------ 10
    def test_three_widths_no_sideways_scroll(self):
        for w, h in ((1440, 900), (390, 844), (320, 700)):
            page = self.setup_page([["RB Player 02", 1, 9, 2]], width=w, height=h)
            overflow = page.evaluate("""() => {
                const bad = [];
                if (document.documentElement.scrollWidth > innerWidth + 1) bad.push('page wider than viewport');
                document.querySelectorAll('#keepers-card *').forEach(e => {
                  const r = e.getBoundingClientRect();
                  if (r.width && r.right > innerWidth + 2) bad.push(e.id || e.className || e.tagName);
                });
                return bad; }""")
            self.assertEqual(overflow, [], "width " + str(w))


if __name__ == "__main__":
    unittest.main()
