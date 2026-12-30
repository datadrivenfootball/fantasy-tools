"""The auction's Drafted screen (JEG-2291 part 2, JEG-2296): entry row, edits, keepers.

1. Rows: newest first, NFL team and position, price, our value and consensus with the difference.
2. Entry from the keyboard alone: three keepers, a kicker, same-name players, a drafted player.
3. Edits: refused when the team can't pay or he is already drafted; money adds up after every change.
4. Delete: popup, Enter, Escape, Undo.
5. Links: an old link opens as it was; keepers survive a round trip.
6. Half-typed text belongs to one player, one row and one league.
7. The board: nobody is up after a sale.
"""
from __future__ import annotations

import json
import unittest

from tests.draft_app_fixture import bundle
from tests import test_draft_new_card as new_card
from tests.test_draft_new_card import preview_script

NAMES = ["Us", "Bravo", "Charlie", "<b>Delta</b>"]
SLOTS = {"QB": 1, "RB": 1, "WR": 1, "TE": 0, "FLEX": 0, "SUPERFLEX": 0, "K": 1, "DST": 0, "BN": 1}  # five spots
KEY = {p["name"]: p["key"] for p in bundle()["players"]}


def state(picks, budget=100, names=NAMES, **more):
    out = {"v": 1, "me": 0, "pie": "per_team", "overrides": {}, "picks": [[KEY.get(p[0], p[0])] + p[1:] for p in picks],
           "league": {"name": "L", "budget": budget, "minBid": 1, "slots": SLOTS, "teams": [{"name": n, "budget": budget} for n in names]}}
    out.update(more)
    return out


SALES = [["RB Player 01", 1, 60], ["WR Player 01", 2, 40], ["QB Player 01", 0, 20]]
MONEY = """() => { const a = DraftApp.app, d = a.calc.derived.teams; return d.map((t, i) => {
  const spent = a.state.picks.filter(p => p[1] === i).reduce((s, p) => s + p[2], 0), open = Object.values(t.open).reduce((s, n) => s + n, 0);
  return { ok: t.budgetLeft === t.budget - spent && a.calc.board.maxBids[i] === (open ? t.budget - spent - (open - 1) : 0), left: t.budgetLeft }; }); }"""


class DraftedPage(unittest.TestCase):
    setUpClass = classmethod(new_card.NewCardPage.setUpClass.__func__)
    tearDownClass = classmethod(new_card.NewCardPage.tearDownClass.__func__)
    open_page = new_card.NewCardPage.open

    def drafted(self, picks=SALES, query="", more=None, **size):
        page = self.open_page(preview_script(", state: " + json.dumps(state(picks, **(more or {})))), query=query, **size)
        page.keyboard.press("z")
        page.wait_for_selector("#drafted")
        self.addCleanup(lambda: self.assertEqual(self.errors, []))
        return page

    def picks(self, page):
        page.wait_for_timeout(30)  # a price is saved a moment after its cell is left
        self.assertTrue(all(t["ok"] for t in page.evaluate(MONEY)), "budgets or max bids do not add up")
        return page.evaluate("DraftApp.app.state.picks")

    def rows(self, page):
        return page.evaluate("""() => [...document.querySelectorAll('#drafted-list .dr[data-key]')].map(r => [r.querySelector('.nm').value,
          r.querySelector('.tm input').value, r.querySelector('.pd input').value])""")

    def focus(self, page):
        return page.evaluate("document.activeElement.id")

    def note(self, page):
        at = page.locator("#add-wrong, .dmsg span")
        return at.first.inner_text() if at.count() else ""

    def type_over(self, page, selector, text, key="Enter"):
        page.click(selector)
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.type(text)
        page.keyboard.press(key)

    # ------------------------------------------------------------------ 1
    def test_rows_newest_first_with_both_values(self):
        page = self.drafted()
        self.assertEqual(self.rows(page), [["QB Player 01", "You", "$20"], ["WR Player 01", "Charlie", "$40"], ["RB Player 01", "Bravo", "$60"]])
        got = page.evaluate("""() => { const a = DraftApp.app, k = a.state.picks[1][0], r = document.querySelector('.dr[data-key="' + k + '"]'), n = s => r.querySelectorAll(s);
          return { tag: r.querySelector('.tg').textContent, team: a.model.players[k].team, shown: [...n('.v')].map(e => e.textContent), diff: [...n('.d b')].map(e => e.textContent),
            value: ['ours', 'market', 'platform'].map(s => Math.round(a.model.prices[s][k])) }; }""")
        self.assertEqual(got["tag"], "WR " + got["team"])
        self.assertEqual(got["shown"], ["$%d" % v for v in got["value"][:2]])
        signed = lambda d: "0" if d == 0 else ("+" if d > 0 else "\u2212") + str(abs(d))
        self.assertEqual(got["diff"], [signed(v - 40) for v in got["value"]])
        self.assertNotIn("Fix", page.inner_text("#drafted"))
        self.assertEqual(page.inner_text(".tabs [data-view=sold]"), "Drafted")

    def test_a_missing_value_is_never_a_zero(self):
        page = self.drafted(SALES + [["K Player 01", 3, 2]])
        text = lambda: page.inner_text("#drafted-sum")
        self.assertIsNone(page.evaluate("k => { const v = DraftApp.app.model.prices.ours[k]; return v == null ? null : v; }", KEY["K Player 01"]))
        self.assertIn("Not counted: 1 with no value of ours", text())
        self.assertRegex(text(), r"vs ours [+\u2212]?\d")
        page.click("#show-K")
        self.assertIn("1 player for $2 \u00b7 vs ours \u2013 \u00b7", text())
        page.click("#show-RB")
        self.assertNotIn("Not counted", text())
        page.click("#show-TE")  # nobody at all is a real nothing, not a missing value
        self.assertIn("0 players for $0 \u00b7 vs ours 0 \u00b7 vs consensus 0", text())

    def test_team_names_are_escaped(self):
        page = self.drafted(SALES + [["TE Player 01", 3, 5]])
        self.assertEqual(self.rows(page)[0][1], "<b>Delta</b>")
        self.type_over(page, ".dr[data-key] .tm input >> nth=0", "bravo", "ArrowDown")
        self.assertEqual(page.locator("#drafted b b").count(), 0)
        page.keyboard.press("Escape")
        page.click("[data-del] >> nth=0")
        self.assertIn("<b>Delta</b>, $5.", page.inner_text("#del-text"))

    # ------------------------------------------------------------------ 2
    def test_three_keepers_from_the_keyboard(self):
        page = self.drafted()
        page.focus("#add-pl")
        kb = page.keyboard
        for i, (name, team, price) in enumerate((("rb player 02", "brav", "9"), ("k player 03", "", "2"), ("wr player 04", "charl", "11"))):
            kb.type(name); kb.press("Enter")
            self.assertEqual(self.focus(page), "add-tm")
            kb.type(team); kb.press("Tab" if team == "charl" else "Enter")  # untouched, the last keeper's team stays
            self.assertEqual(self.focus(page), "add-price")
            kb.type(price + ("k" if i == 0 else ""))  # K turns keepers on, and they stay on
            self.assertEqual(page.inner_text("#add-save"), "Add keeper")
            kb.press("Enter")
            self.assertEqual((self.focus(page), page.input_value("#add-pl"), page.locator(".ac-list").count()), ("add-pl", "", 0))
        self.assertEqual(self.picks(page)[3:], [[KEY["RB Player 02"], 1, 9, 2], [KEY["K Player 03"], 1, 2, 2], [KEY["WR Player 04"], 2, 11, 2]])
        self.assertEqual(self.rows(page)[0], ["WR Player 04", "Charlie", "$11"])
        self.assertIn("3 keepers", page.inner_text("#drafted-sum"))
        self.assertEqual(page.inner_text("#pick-count"), "Pick 4 of 17")  # 20 spots, 3 of them kept

    def test_missed_sale_and_drafted_players_cannot_be_picked(self):
        page = self.drafted()
        page.fill("#add-pl", "RB Player 01")
        self.assertIn("drafted by Bravo, $60", page.inner_text("#add-pl-list .nom-drafted"))
        page.keyboard.press("Enter")
        self.assertEqual(self.focus(page), "add-pl")
        page.keyboard.press("ControlOrMeta+a"); page.keyboard.type("dst player 02"); page.keyboard.press("Enter")
        page.keyboard.type("you"); page.keyboard.press("Enter")
        page.keyboard.type("1"); page.click("#add-save")
        self.assertEqual(self.picks(page)[-1], [KEY["DST Player 02"], 0, 1])
        self.assertEqual(page.input_value("#add-tm"), "")

    def test_same_name_players_show_team_and_position(self):
        data = bundle()
        twins = [p for p in data["players"] if p["name"] in ("RB Player 05", "WR Player 05")]
        for p in twins:
            p["name"] = "Josh Allen"
        script = preview_script(", state: " + json.dumps(state(SALES))).replace(json.dumps(bundle()), json.dumps(data))
        page = self.open_page(script)
        page.keyboard.press("z")
        page.fill("#add-pl", "josh")
        notes = page.evaluate("[...document.querySelectorAll('#add-pl-list small')].map(s => s.textContent.split(' \u00b7')[0])")
        self.assertEqual(sorted(notes), sorted(p["pos"] + " " + p["team"] for p in twins))
        page.click("#add-pl-list li >> nth=1")
        self.assertEqual(page.inner_text(".add .tg"), notes[1])

    def test_only_whole_dollars(self):
        for text in ("4.5", "-3", "1e2", "0", ""):
            page = self.drafted()
            page.fill("#add-pl", "RB Player 02"); page.keyboard.press("Enter")
            page.keyboard.type("bravo"); page.keyboard.press("Enter")
            page.keyboard.type(text); page.keyboard.press("Enter")
            self.assertEqual((len(self.picks(page)), self.focus(page)), (3, "add-price"), text)
            self.assertTrue(self.note(page), text)
            self.type_over(page, ".pd input >> nth=0", text or " ")
            self.assertEqual(self.picks(page)[2][2], 20, text)
            self.assertIn("Nothing changed", self.note(page))
            self.assertEqual(page.input_value(".pd input >> nth=0"), "$20")

    def test_keeper_over_budget_is_refused(self):
        page = self.drafted()
        page.check("#add-keeper")
        page.fill("#add-pl", "RB Player 02"); page.keyboard.press("Enter")
        page.keyboard.type("bravo"); page.keyboard.press("Enter")
        page.keyboard.type("38"); page.keyboard.press("Enter")  # $40 left, three more spots after him
        self.assertEqual(len(self.picks(page)), 3)
        self.assertEqual(self.note(page), "Bravo can keep him for $37 at most.")
        self.type_over(page, "#add-price", "37")
        self.assertEqual(self.picks(page)[-1], [KEY["RB Player 02"], 1, 37, 2])

    # ------------------------------------------------------------------ 3
    def test_edit_player_team_and_price(self):
        page = self.drafted()
        self.type_over(page, ".pd input >> nth=1", "33")
        self.type_over(page, ".dr .nm >> nth=1", "wr player 07")
        self.type_over(page, ".dr .tm input >> nth=1", "bravo")
        self.assertEqual(self.picks(page), [[KEY["RB Player 01"], 1, 60], [KEY["WR Player 07"], 1, 33], [KEY["QB Player 01"], 0, 20]])
        self.assertIn(KEY["WR Player 01"], page.evaluate("DraftApp.app.calc.derived.available"))

    def test_edit_to_a_team_that_cannot_pay(self):
        page = self.drafted()
        self.type_over(page, ".dr .tm input >> nth=1", "bravo")  # $40 against $37
        self.assertEqual(self.note(page), "Bravo could pay $37 at most. Nothing changed.")
        self.assertEqual(self.picks(page), [[KEY[n], t, p] for n, t, p in SALES])
        self.assertEqual(self.rows(page)[1], ["WR Player 01", "Charlie", "$40"])
        self.type_over(page, ".pd input >> nth=1", "97")
        self.assertIn("Charlie could pay $96 at most.", self.note(page))
        self.type_over(page, ".pd input >> nth=1", "96")
        self.assertEqual(self.picks(page)[1][2], 96)

    def test_edit_to_a_drafted_player_is_not_offered(self):
        page = self.drafted()
        self.type_over(page, ".dr .nm >> nth=0", "RB Player 01")
        self.assertEqual(self.picks(page)[2][0], KEY["QB Player 01"])
        page.click("#add-price")
        page.wait_for_timeout(30)
        self.assertEqual(self.rows(page)[0][0], "QB Player 01")

    def test_enter_in_an_untouched_cell_changes_nothing(self):
        page = self.drafted()
        for cell in (".dr .nm", ".dr .tm input", ".pd input"):
            page.click(cell + " >> nth=0")
            page.keyboard.press("Enter")
        self.assertEqual(self.picks(page), [[KEY[n], t, p] for n, t, p in SALES])

    def test_a_sale_over_the_limit_can_be_corrected_down(self):
        page = self.drafted([["RB Player 01", 1, 120, True], ["WR Player 01", 1, 10]])
        self.type_over(page, ".pd input >> nth=0", "8")
        self.assertEqual(self.picks(page)[1], [KEY["WR Player 01"], 1, 8])
        self.type_over(page, ".pd input >> nth=1", "110")
        self.assertEqual(self.picks(page)[0], [KEY["RB Player 01"], 1, 110, True])
        self.type_over(page, ".pd input >> nth=1", "50")
        self.assertEqual(self.picks(page)[0], [KEY["RB Player 01"], 1, 50])

    def test_keeper_mark_on_any_row(self):
        page = self.drafted()
        page.click("[data-keeper] >> nth=1")
        self.assertEqual(self.picks(page)[1], [KEY["WR Player 01"], 2, 40, 2])
        self.assertEqual((page.get_attribute("[data-keeper] >> nth=1", "aria-pressed"), page.inner_text("#pick-count")), ("true", "Pick 3 of 19"))
        page.focus(".pd input >> nth=1")
        page.keyboard.press("k")
        self.assertEqual(self.picks(page)[1], [KEY["WR Player 01"], 2, 40])
        page.keyboard.press("ArrowDown")
        self.assertEqual(self.focus(page), "dc-" + KEY["RB Player 01"])

    def test_a_click_right_after_typing_a_price_is_not_lost(self):
        page = self.drafted()
        page.click(".pd input >> nth=2"); page.keyboard.type("55")
        page.click("[data-keeper] >> nth=0", delay=80)
        self.assertEqual([p[2:] for p in self.picks(page)], [[55], [40], [20, 2]])
        page.click(".pd input >> nth=2"); page.keyboard.type("4.5")
        page.click("[data-keeper] >> nth=0", delay=80)
        self.assertEqual([p[2:] for p in self.picks(page)], [[55], [40], [20]])
        self.assertIn("Whole dollars only.", self.note(page))
        page.click(".pd input >> nth=0"); page.keyboard.type("21"); page.keyboard.press("Tab")
        self.assertEqual((self.picks(page)[2][2], self.focus(page)), (21, "dk-" + KEY["QB Player 01"]))

    # ------------------------------------------------------------------ 4
    def test_delete_a_middle_sale(self):
        page = self.drafted()
        page.hover("[data-del] >> nth=1")
        self.assertEqual(page.evaluate("getComputedStyle(document.querySelectorAll('[data-del]')[1], '::after').content"), '"Delete"')
        page.focus("[data-del] >> nth=1")
        page.keyboard.press("Enter")
        self.assertEqual(page.inner_text("#del-title"), "Delete WR Player 01?")
        page.keyboard.press("Escape")
        self.assertEqual((len(self.picks(page)), self.focus(page)), (3, "dx-" + KEY["WR Player 01"]))
        page.keyboard.press("Enter"); page.keyboard.press("b"); page.keyboard.press("Enter")  # no shortcut fires behind the popup
        self.assertEqual([p[0] for p in self.picks(page)], [KEY["RB Player 01"], KEY["QB Player 01"]])
        self.assertEqual(self.focus(page), "dx-" + KEY["RB Player 01"])
        self.assertIn("Deleted WR Player 01", self.note(page))
        page.click("#undelete")
        self.assertEqual(self.picks(page), [[KEY[n], t, p] for n, t, p in SALES])

    def test_a_held_enter_does_not_confirm(self):
        page = self.drafted()
        page.focus("[data-del] >> nth=0")
        for _ in range(4):
            page.keyboard.down("Enter")  # repeats while held
        self.assertTrue(page.evaluate("document.getElementById('del').open"))
        self.assertEqual(len(self.picks(page)), 3)

    # ------------------------------------------------------------------ 5
    def test_old_link_opens_and_keepers_survive_a_link(self):
        old = state([["RB Player 01", 1, 60], ["WR Player 01", 2, 140, True]])
        page = self.drafted([])
        opened = page.evaluate("""async s => { const raw = new TextEncoder().encode(JSON.stringify(s)), C = DraftCore;
          const packed = new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new CompressionStream('deflate-raw'))).arrayBuffer());
          const own = await C.encodeState(s), head = Uint8Array.from(atob(own.slice(0, 4).replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0))[0];
          const all = new Uint8Array(packed.length + 1); all[0] = head; all.set(packed, 1);
          const token = btoa(String.fromCharCode(...all)).replace(/\\+/g, '-').replace(/\\//g, '_').replace(/=+$/, '');
          await DraftApp.openLink('#s=' + token + '+' + C.checkChars(token)); return DraftApp.app.state.picks; }""", old)
        self.assertEqual(opened, old["picks"])
        self.assertEqual([r[2] for r in self.rows(page)], ["$140", "$60"])
        self.assertEqual(page.locator("[data-keeper][aria-pressed=true]").count(), 0)  # over the limit is not a keeper
        page.click("[data-keeper] >> nth=0"); page.click("[data-keeper] >> nth=1")
        back = page.evaluate("async () => (await DraftCore.decodeLink('#s=' + await DraftApp.app.latestSave())).picks")
        self.assertEqual([p[3] for p in back], [2, 3])

    def test_kill_switch_keeps_the_screen_working(self):
        page = self.drafted(query="?beta=none")
        page.fill("#add-pl", "RB Player 02"); page.keyboard.press("Enter")
        page.keyboard.type("charl"); page.keyboard.press("Enter")
        page.keyboard.type("7"); page.keyboard.press("Enter")
        self.assertEqual(self.picks(page)[-1], [KEY["RB Player 02"], 2, 7])

    # ------------------------------------------------------------------ 6
    def other_league(self, page):
        """A link opened while this page is up, the way a pasted address does it."""
        page.evaluate("""async s => { const token = await DraftCore.encodeState(s); await DraftApp.openLink('#s=' + token); }""",
                      state(SALES, names=["Us", "Xray", "Yankee", "Zulu"]))

    def test_a_league_change_drops_everything_half_typed(self):
        page = self.drafted()
        page.check("#add-keeper")
        page.fill("#add-pl", "RB Player 02"); page.keyboard.press("Enter")
        page.keyboard.type("bravo"); page.keyboard.press("Enter"); page.keyboard.type("9")
        self.other_league(page)
        self.assertEqual([page.input_value(s) for s in ("#add-pl", "#add-tm", "#add-price")], ["", "", ""])
        self.assertFalse(page.is_checked("#add-keeper"))
        for cell, text in ((".pd input", "7"), (".dr .nm", "wr player 09"), (".dr .tm input", "yan")):
            page.click(cell + " >> nth=0"); page.keyboard.press("ControlOrMeta+a"); page.keyboard.type(text)
            self.other_league(page)
            self.assertEqual(self.picks(page), [[KEY[n], t, p] for n, t, p in SALES], cell)
            self.assertNotIn(self.focus(page)[:3], ("dc-", "dp-", "dt-"), "the next key would edit the new league")
            self.assertEqual((self.note(page), page.locator(".ac-list").count()), ("", 0))
        page.click("[data-del] >> nth=0")
        self.other_league(page)
        self.assertFalse(page.evaluate("document.getElementById('del').open"))
        page.click("[data-del] >> nth=0"); page.keyboard.press("Enter")
        self.other_league(page)
        self.assertEqual((page.locator("#undelete").count(), len(self.picks(page))), (0, 3))

    def test_a_row_left_open_while_a_sale_is_deleted_and_undone(self):
        page = self.drafted()
        page.click(".dr .tm input >> nth=2"); page.keyboard.press("ControlOrMeta+a"); page.keyboard.type("char")  # not picked
        page.click("[data-del] >> nth=1"); page.keyboard.press("Enter")
        self.assertEqual(self.rows(page), [["QB Player 01", "You", "$20"], ["RB Player 01", "Bravo", "$60"]])
        page.click(".dr .nm >> nth=1"); page.keyboard.press("ControlOrMeta+a"); page.keyboard.type("rb pl")
        page.click("#undelete")
        self.assertEqual(self.picks(page), [[KEY[n], t, p] for n, t, p in SALES])
        page.click(".pd input >> nth=1"); page.keyboard.type("31")  # typed into the row that is then deleted
        page.click("[data-del] >> nth=1")
        self.assertIn("$31", page.inner_text("#del-text"))
        page.keyboard.press("Enter"); page.click("#undelete")
        self.assertEqual([p[2] for p in self.picks(page)], [60, 31, 20])

    def test_a_typed_price_and_team_belong_to_one_player(self):
        page = self.drafted()
        page.fill("#add-pl", "RB Player 02"); page.keyboard.press("Enter")
        page.keyboard.type("bravo"); page.keyboard.press("Enter"); page.keyboard.type("9")
        self.type_over(page, "#add-pl", "rb player 03")
        self.assertEqual((page.input_value("#add-tm"), page.input_value("#add-price")), ("", ""))
        page.keyboard.type("bravo"); page.keyboard.press("Enter"); page.keyboard.type("9")
        page.evaluate("k => { DraftApp.select(k); DraftApp.setBid('5'); DraftApp.sell(2); }", KEY["RB Player 03"])  # sold on the board meanwhile
        page.keyboard.press("Escape")
        page.evaluate("document.activeElement.blur()")
        page.keyboard.press("b"); page.keyboard.press("z")
        self.assertEqual([page.input_value(s) for s in ("#add-pl", "#add-tm", "#add-price")], ["", "", ""])

    # ------------------------------------------------------------------ 7
    def test_nobody_is_up_after_a_sale(self):
        page = self.drafted()
        page.keyboard.press("b")
        self.assertEqual(page.inner_text("#up-now-hdr"), "No one is up")
        page.click("#rows tr:nth-child(1) .nom-row-btn")
        self.assertIn("Up now", page.inner_text("#up-now-hdr"))
        page.fill("#sold-price", "5"); page.keyboard.press("Enter")
        page.keyboard.type("bravo"); page.keyboard.press("Enter")
        self.assertEqual(len(self.picks(page)), 4)
        self.assertEqual((page.inner_text("#up-now-hdr"), page.locator("#rows tr[aria-selected=true]").count(), page.locator("#nominations [aria-pressed=true]").count()), ("No one is up", 0, 0))
        self.assertIn("No one is up", page.inner_text("#nom-hint"))
        page.fill("#q", "wr")
        self.assertEqual(page.inner_text("#up-now-hdr"), "No one is up")

    def test_undo_on_the_board_passes_over_keepers(self):
        page = self.drafted(SALES + [["TE Player 01", 3, 5, 2]])
        page.keyboard.press("b")
        self.assertIn("QB Player 01", page.inner_text("#last-sale"))
        page.keyboard.press("u")
        self.assertEqual([p[0] for p in self.picks(page)], [KEY["RB Player 01"], KEY["WR Player 01"], KEY["TE Player 01"]])

    # ------------------------------------------------------------------ as drawn
    def test_a_refusal_shows_beside_the_entry_row_on_a_phone(self):
        for wide in (False, True):  # the gate's Linux font is wider and takes a second row of tabs
            page = self.drafted(width=320, height=700)
            if wide:
                page.add_style_tag(content="nav.tabs button{letter-spacing:2px !important}")
            page.click("#add-save")
            self.assertEqual(self.note(page), "Pick a player.")
            note, save = page.locator("#add-wrong").bounding_box(), page.locator("#add-save").bounding_box()
            self.assertLess(max(note["y"] - save["y"] - save["height"], save["y"] - note["y"] - note["height"]), 24, "right beside the entry row")
            self.assertGreaterEqual(note["y"], 0)
            self.assertLessEqual(note["y"] + note["height"], 700, "on screen without scrolling")

    def test_nothing_past_the_edge_or_on_top_of_a_neighbour(self):
        for w, h in ((1300, 900), (1040, 800), (768, 900), (390, 844), (320, 700)):
            page = self.drafted(SALES + [["TE Player 01", 3, 5, 2]], width=w, height=h)
            bad = page.evaluate("""() => { const out = [], hit = (a, b) => a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1;
              if (document.documentElement.scrollWidth > innerWidth) out.push('page is wider than the screen');
              document.querySelectorAll('#drafted *').forEach(e => { const r = e.getBoundingClientRect(); if (r.width && r.right > innerWidth + 1) out.push(e.className || e.id); });
              document.querySelectorAll('.dr').forEach(r => { const c = [...r.children].map(e => [e.className, e.getBoundingClientRect()]).filter(x => x[1].width);
                c.forEach((a, i) => c.slice(i + 1).forEach(b => { if (hit(a[1], b[1])) out.push(a[0] + ' over ' + b[0]); })); });
              return out; }""")
            self.assertEqual(bad, [], w)
            page.click("[data-info]:visible")
            self.assertIn("Our value minus the price paid" if w < 900 else "The price he sold for", page.inner_text("#pop"))


if __name__ == "__main__":
    unittest.main()
