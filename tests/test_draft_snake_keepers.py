"""Keepers in a snake draft (JEG-2296): app/draft/index.html in headless Chromium.

A keeper uses up his team's pick in the round he costs, and the draft skips that pick.
1. Full drafts for 10, 12 and 14 teams, with and without third-round reversal, random keepers, checked pick by pick
   against a reference written here: who is on the clock, the label, our next picks, the picks in between.
2. The chances and suggestions are DraftSnake.recompute's on the order without the kept picks, with real pick numbers.
3. Special cases: our current round, back to back, a whole round, the last round, superflex, no kicker, all kept.
4. Setup card: keyboard, paste, edit, each refusal, delete and Undo, no auction words, widths.
5. Undo, Clear all, order, reversal, slot, teams, rounds, draft type, league load, links.
"""
from __future__ import annotations

import json
import random
import re
import unittest

from tests.draft_app_fixture import bundle
from tests import test_draft_snake_board_render as board
from tests.test_draft_snake_board_render import KEYS, SLOTS, snake_order

NAME = {p["key"]: p["name"] for p in bundle()["players"]}
ROUNDS = sum(SLOTS.values())
RB, WR, QB, TE = (KEYS[p] for p in ("RB", "WR", "QB", "TE"))


def label(no: int, n: int) -> str:
    return "%d.%02d" % ((no - 1) // n + 1, (no - 1) % n + 1)


def seat(team: int, rnd: int, order: list[int], n: int) -> int:
    """The overall number of a team's pick in a round, by looking for it."""
    return next(i + 1 for i in range((rnd - 1) * n, rnd * n) if order[i] == team)


def make(n=4, keepers=(), live=0, order=None, reversal=False, me=0, slots=None, names=None, picks=None) -> dict:
    """A snake state: keepers [(key, team, round)], then `live` picks (receivers, then backs) on the picks left."""
    slots = slots or SLOTS
    seq = snake_order(n, sum(slots.values()), order, reversal)
    kept = {seat(t, r, seq, n) for _k, t, r in keepers if r <= sum(slots.values())}
    free = [t for i, t in enumerate(seq) if i + 1 not in kept]
    used = {k for k, _t, _r in keepers}
    pool = [k for k in WR + RB if k not in used]
    if picks is None:
        picks = [[pool[i], free[i], 0] for i in range(live)]
    return {"v": 1, "me": me, "picks": [[k, t, r, 2] for k, t, r in keepers] + picks, "overrides": {},
            "league": {"teams": [{"name": x, "budget": 200} for x in names or ["Team %d" % (i + 1) for i in range(n)]], "budget": 200, "minBid": 1, "slots": slots},
            "snake": {"draftType": "snake", "draftOrder": list(order or range(n)), "thirdRoundReversal": reversal}}


# Everything the board says about the pick on the clock, read off the page and off the calculation behind it.
STEP = """() => { const a = DraftApp.app, c = a.snakeCalc, t = s => (document.querySelector(s) || {}).textContent || '';
  const cell = document.querySelector('.sg-clock');
  return { done: c.done, now: c.now, team: c.done ? null : c.order[c.now - 1], label: t('#snake-now'), said: t('#snake-on'), count: t('#app #pick-count'), last: t('#last-pick'),
    cell: cell ? Number(cell.dataset.no) : null, our: c.rec.ourPick, after: c.rec.afterPick, next: c.rec.nextPick, before: c.rec.picksBefore, window: c.rec.window,
    goneBy: t('#snake-gone-by'), button: t('#snake-pick'), reasons: c.rec.recs.map(r => r.reason) }; }"""

# The model as a caller outside the page would ask for it, on an order given to it.
DIRECT = """([order, now]) => {
  const s = DraftApp.app.state, m = DraftApp.app.model, d = DraftCore.derive(s, m);
  const r = DraftSnake.recompute({ order, me: s.me, now, slots: s.league.slots,
    teams: d.teams.map(t => { const bench = {}; t.roster.filter(x => x.slot === 'BN').forEach(x => { bench[m.pos[x.key]] = (bench[m.pos[x.key]] || 0) + 1; }); return { id: t.id, open: t.open, bench }; }),
    players: DraftSnake.playersFromModel(m, d.available) });
  const cut = x => ({ rows: x.rows, window: x.window, recs: x.recs.map(q => { const o = Object.assign({}, q); o.reason = o.reason.replace(/at pick [0-9]+/, 'at pick N'); return o; }) });
  return JSON.stringify(cut(r)) === JSON.stringify(cut(DraftApp.app.snakeCalc.rec)); }"""


class SnakeKeepers(unittest.TestCase):
    setUpClass = classmethod(board.SnakeBoardPage.setUpClass.__func__)
    tearDownClass = classmethod(board.SnakeBoardPage.tearDownClass.__func__)
    open = board.SnakeBoardPage.open
    picks = board.SnakeBoardPage.picks
    state = board.SnakeBoardPage.state
    saved = board.SnakeBoardPage.saved

    def setup_page(self, state, **kw):
        page = self.open(state=state, **kw)
        page.click("nav [data-view=setup]")
        page.wait_for_selector("#keepers-card")
        return page

    def kept(self, page):
        return [p[:3] for p in self.picks(page) if len(p) > 3]

    def live(self, page):
        return [p for p in self.picks(page) if len(p) == 3]

    def note(self, page):
        at = page.locator("#kp-wrong, .dmsg span")
        return at.first.inner_text() if at.count() else ""

    def focus(self, page):
        return page.evaluate("document.activeElement.id")

    def paste(self, page, text):
        page.evaluate("() => { document.querySelector('#kp-more').open = true; }")
        page.fill("#kp-paste", text)
        page.click("#kp-paste-add")

    # ------------------------------------------------------------------ 1
    def check_step(self, page, seq, kept, j, me, n, direct=False):
        """The board after j picks made, against the pick order with the kept picks crossed out."""
        left = [no for no in range(1, len(seq) + 1) if no not in kept]
        got = page.evaluate(STEP)
        self.assertEqual(got["count"], "%d of %d picks made" % (j, len(left)))
        if j:
            self.assertIn("Last pick: " + label(left[j - 1], n) + " ", got["last"])
        if j == len(left):
            self.assertTrue(got["done"])
            return
        now = left[j]
        ours = [no for no in left[j:] if seq[no - 1] == me]
        us = seq[now - 1] == me
        our, after = (ours + [None, None])[:2]
        until = (after if us else our) or len(seq) + 1
        between = [seq[no - 1] for no in left[j:] if no < until and seq[no - 1] != me]
        self.assertEqual((got["done"], got["now"], got["cell"], got["team"], got["label"]), (False, now, now, seq[now - 1], label(now, n)))
        self.assertEqual((got["our"], got["after"], got["next"]), (our, after, after if us else our))
        self.assertEqual((got["before"], got["window"]), (len(between), between))
        self.assertIn("Pick %d of %d." % (now, len(seq)), got["said"])
        if us:
            self.assertIn("Our next pick is %s." % label(after, n) if after else "This is our last pick.", got["said"])
        else:
            self.assertIn("We pick at %s, after %d more pick%s." % (label(our, n), len(between), "" if len(between) == 1 else "s") if our else "We have no picks left.", got["said"])
        self.assertEqual(got["goneBy"], "Gone by " + label(until, n) if until <= len(seq) else "Gone")
        for text in got["reasons"]:
            for no in re.findall(r"at pick (\d+)", text):
                self.assertEqual(int(no), after)
        if direct:
            self.assertTrue(page.evaluate(DIRECT, [[seq[no - 1] for no in left], j + 1]), "chances differ at pick %d" % now)

    def run_draft(self, page, keepers, n, order, reversal, me, rounds):
        seq = snake_order(n, rounds, order, reversal)
        kept = {seat(t, r, seq, n): k for k, t, r in keepers}
        total = len(seq) - len(kept)
        for j in range(total + 1):
            self.check_step(page, seq, kept, j, me, n, direct=j % 9 == 0)
            if j < total:
                page.keyboard.press("Enter")
        left = [no for no in range(1, len(seq) + 1) if no not in kept]
        self.assertEqual([p[1] for p in self.live(page)], [seq[no - 1] for no in left])
        # the grid: every pick on its usual number, kept ones marked
        grid = page.evaluate("[...document.querySelectorAll('#snake-grid td')].map(c => [Number(c.dataset.no), c.querySelector('.sg-no b').textContent, c.querySelector('.sg-name').textContent, !!c.querySelector('.sg-keep')])")
        who = {**{no: NAME[k] for no, k in kept.items()}, **{no: NAME[p[0]] for no, p in zip(left, self.live(page))}}
        self.assertEqual(sorted(grid), [[no, label(no, n), who[no], no in kept] for no in range(1, len(seq) + 1)])
        self.assertEqual({len(t["roster"]) for t in page.evaluate("DraftApp.app.calc.derived.teams")}, {rounds})

    def full(self, n, reversal):
        rng = random.Random(100 * n + reversal)
        slots = dict(SLOTS, BN=2)
        rounds = sum(slots.values())
        order = rng.sample(range(n), n)
        me = rng.randrange(n)
        cells = rng.sample([(t, r) for t in range(n) for r in range(1, rounds + 1)], 3 * n // 2)
        pool = rng.sample(RB[:40] + WR[:40], len(cells))
        keepers = [(k, t, r) for k, (t, r) in zip(pool, cells)]
        page = self.open(state=make(n, keepers, order=order, reversal=reversal, me=me, slots=slots))
        self.run_draft(page, keepers, n, order, reversal, me, rounds)

    def test_full_draft_10_teams(self):
        self.full(10, False)

    def test_full_draft_10_teams_reversal(self):
        self.full(10, True)

    def test_full_draft_12_teams(self):
        self.full(12, False)

    def test_full_draft_12_teams_reversal(self):
        self.full(12, True)

    def test_full_draft_14_teams(self):
        self.full(14, False)

    def test_full_draft_14_teams_reversal(self):
        self.full(14, True)

    # ------------------------------------------------------------------ 3
    def test_special_keeper_sets(self):
        small = {"QB": 1, "RB": 1, "WR": 1, "TE": 0, "FLEX": 1, "SUPERFLEX": 0, "K": 0, "DST": 0, "BN": 1}
        superflex = dict(small, SUPERFLEX=1)
        kicker = dict(small, K=1)
        cases = {
            "our current round": ([(RB[0], 1, 1)], small),
            "back to back, across the turn": ([(RB[0], 3, 1), (RB[1], 3, 2), (WR[0], 2, 2)], small),
            "all of round 1": ([(RB[i], i, 1) for i in range(4)], small),
            "all of round 3": ([(RB[i], i, 3) for i in range(4)], small),
            "the last round": ([(RB[0], 1, 5), (RB[1], 0, 5)], small),
            "all of the last round": ([(RB[i], i, 5) for i in range(4)], small),
            "every pick of ours": ([(k, 1, i + 1) for i, k in enumerate([RB[0], RB[1], WR[0], QB[0], WR[1]])], small),
            "superflex": ([(QB[0], 1, 2), (QB[1], 1, 3), (QB[2], 0, 1)], superflex),
            "a kicker": ([(KEYS["K"][0], 1, 6), (KEYS["K"][1], 2, 6)], kicker),
        }
        for reversal in (False, True):
            for name, (keepers, slots) in cases.items():
                with self.subTest(name, reversal=reversal):
                    page = self.open(state=make(4, keepers, me=1, reversal=reversal, slots=slots))
                    self.run_draft(page, keepers, 4, None, reversal, 1, sum(slots.values()))

    def test_every_pick_kept(self):
        slots = {k: 0 for k in SLOTS} | {"RB": 1, "WR": 1}
        page = self.open(state=make(2, [(RB[0], 0, 1), (RB[1], 1, 1), (WR[0], 0, 2), (WR[1], 1, 2)], slots=slots))
        self.assertEqual(page.inner_text("#snake-now"), "Done")
        self.assertEqual(page.inner_text("#app #pick-count"), "0 of 0 picks made")
        page.keyboard.press("Enter")
        page.keyboard.press("u")
        self.assertEqual(len(self.kept(page)), 4)

    def test_no_keepers_nothing_is_left_out(self):
        # The order without keepers is the plain one, and the model gets the same input as before.
        page = self.open(state=make(4, live=9))
        got = page.evaluate("""() => { const s = DraftApp.app.state, x = DraftCore.snakeSeats(s), real = DraftSnake.recompute; let sent; DraftSnake.recompute = i => (sent = i, real(i));
          document.querySelector('.chip[data-pos=ALL]').click(); DraftSnake.recompute = real;
          return { open: x.open, order: x.order, now: x.now, last: x.last, loose: x.loose.length, sent: [sent.order, sent.numbers, sent.now], keep: document.querySelectorAll('.sg-keep, #kept-count, #snake-loose').length }; }""")
        n = 4 * ROUNDS
        self.assertEqual(got, {"open": list(range(1, n + 1)), "order": snake_order(4, ROUNDS), "now": 10, "last": 9, "loose": 0, "keep": 0,
                               "sent": [{"teams": 4, "rounds": ROUNDS, "draftOrder": [0, 1, 2, 3], "thirdRoundReversal": False}, None, 10]})

    def test_a_round_is_never_money(self):
        page = self.open(state=make(4, [(RB[0], 0, 9), (WR[0], 0, 2), (QB[0], 1, 11)], live=3))
        teams = page.evaluate("DraftApp.app.calc.derived.teams.map(t => [t.spent, t.budgetLeft, ...t.roster.map(r => r.price)])")
        self.assertEqual({x for t in teams for x in t}, {0, 200})
        self.assertNotIn(RB[0], page.evaluate("DraftApp.app.calc.derived.available"))

    # ------------------------------------------------------------------ 4
    def test_keyboard_add(self):
        page = self.setup_page(make(4, names=["Us", "Bravo", "Charlie", "Delta"]))
        kb = page.keyboard
        page.focus("#kp-pl")
        for key, team, rnd in ((RB[1], "brav", "3"), (WR[2], "you", "Rd 1"), (QB[0], "char", "12th")):
            kb.type(NAME[key].lower()); kb.press("Enter")
            self.assertEqual(self.focus(page), "kp-tm")
            kb.type(team); kb.press("Tab")
            self.assertEqual(self.focus(page), "kp-round")
            kb.type(rnd); kb.press("Enter")
            self.assertEqual((self.focus(page), page.input_value("#kp-pl"), page.input_value("#kp-round")), ("kp-pl", "", ""))
        self.assertEqual(self.picks(page), [[RB[1], 1, 3, 2], [WR[2], 0, 1, 2], [QB[0], 2, 12, 2]])
        self.assertEqual(page.input_value("#kpc-" + RB[1]), "Rd 3")
        self.assertIn("pick\u00a03.02", page.inner_text(".kp-row[data-key='%s']" % RB[1]))
        page.click("nav [data-view=board]")
        self.assertEqual(page.inner_text("#snake-now"), "1.02")

    def add(self, page, key, team, rnd):
        page.fill("#kp-pl", NAME[key]); page.keyboard.press("Enter")
        page.fill("#kp-tm", team); page.keyboard.press("Enter")
        page.fill("#kp-round", rnd); page.keyboard.press("Enter")

    def test_refusals(self):
        # Picks through 2.03 (team 2); team 3 keeps in round 5; team 4 is out of running back spots but not full.
        slots = {"QB": 1, "RB": 1, "WR": 3, "TE": 0, "FLEX": 0, "SUPERFLEX": 0, "K": 1, "DST": 0, "BN": 0}
        page = self.setup_page(make(4, [(RB[0], 3, 4), (RB[1], 2, 5)], live=7, slots=slots, me=1))
        page.click("#kp-save")
        self.assertEqual((self.note(page), self.focus(page)), ("Pick a player.", "kp-pl"))
        page.fill("#kp-pl", NAME[QB[0]]); page.keyboard.press("Enter")
        page.click("#kp-save")
        self.assertEqual((self.note(page), self.focus(page)), ("Pick his team.", "kp-tm"))
        before = self.picks(page)
        for key, team, rnd, why in (
                (QB[0], "Team 3", "", "Type the round."), (QB[0], "Team 3", "0", "The draft has rounds 1 to 6."), (QB[0], "Team 3", "7", "The draft has rounds 1 to 6."),
                (QB[0], "Team 3", "4.5", "Type a round from 1 to 6."), (QB[0], "Team 3", "$4", "Type a round from 1 to 6."),
                (QB[0], "Team 3", "5", "Team 3 already keeps %s in round 5." % NAME[RB[1]]),
                (QB[0], "Team 3", "2", "Team 3 has already picked in round 2."), (QB[0], "You", "2", "You have already picked in round 2."),
                (RB[2], "Team 4", "5", "Team 4 has no open spot for a RB.")):
            self.add(page, key, team, rnd)
            self.assertEqual((self.note(page), self.focus(page)), (why, "kp-round"))
        self.assertEqual(self.picks(page), before)
        # taken: shown with where he went, and Enter does not choose him
        page.fill("#kp-pl", ""); page.keyboard.type(NAME[RB[0]])
        self.assertIn("kept by Team 4 at 4.01", page.inner_text("#kp-pl-list"))
        page.keyboard.press("Enter")
        self.assertEqual(self.focus(page), "kp-pl")
        # the round on the clock and later are open: 2.04 is team 1's
        self.add(page, QB[0], "Team 1", "2")
        self.assertEqual(self.kept(page)[-1], [QB[0], 0, 2])
        page.click("nav [data-view=board]")
        self.assertEqual(page.inner_text("#snake-now"), "3.01")

    def test_undo_when_his_spot_is_gone(self):
        slots = {k: 0 for k in SLOTS} | {"RB": 1, "WR": 1, "K": 1}
        page = self.setup_page(make(2, [(RB[0], 1, 3)], slots=slots))
        page.click("#kpx-" + RB[0]); page.click("#del-yes")
        page.evaluate("k => DraftApp.app.state.picks.push([k, 1, 1, 2])", RB[1])
        page.click("#kp-undelete")
        self.assertEqual(self.note(page), "Team 2 has no open spot for a RB. %s was not put back." % NAME[RB[0]])
        self.assertEqual(self.kept(page), [[RB[1], 1, 1]])

    def test_a_full_roster_is_refused(self):
        slots = {k: 0 for k in SLOTS} | {"RB": 1, "WR": 1}
        # A pick from a link past its slots: team 2 has both of its spots filled and round 2 still to come.
        page = self.setup_page(make(2, slots=slots, picks=[[RB[0], 0, 0], [RB[1], 1, 0], [WR[0], 1, 0]]))
        self.add(page, WR[3], "You", "2")
        self.assertEqual(self.kept(page), [[WR[3], 0, 2]])
        self.paste(page, NAME[WR[4]] + ", Team 2, 2")
        self.assertIn("already picked in round 2", page.inner_text("#kp-paste-errors"))

    def test_paste(self):
        page = self.setup_page(make(12))
        self.paste(page, "\n".join([NAME[RB[1]] + ", Team 1, 3", NAME[WR[2]] + "\tteam 12\tRound 5", NAME[QB[0]] + ", me, 4", NAME[TE[0]] + ", Team 2, rd 1",
                                    NAME[WR[3]] + ", Team, 3", NAME[WR[4]] + ", , 3", NAME[WR[5]] + ", Team 2,", NAME[WR[6]] + ", Team 2, 13", NAME[WR[7]] + ", Team 2, 1",
                                    NAME[RB[1]] + ", Team 3, 3", NAME[WR[8]] + ", 3", "Nobody Smith, Team 3, 3"]))
        self.assertEqual(self.kept(page), [[RB[1], 0, 3], [WR[2], 11, 5], [QB[0], 0, 4], [TE[0], 1, 1]])
        why = page.inner_text("#kp-paste-errors")
        for text in ("More than one team matches", "The team is missing.", "Type the round.", "The draft has rounds 1 to 12.", "Team 2 already keeps %s in round 1." % NAME[TE[0]],
                     "is already taken.", "Needs a player, a team and a round.", "No player called"):
            self.assertIn(text, why)
        self.assertIn("4 keepers added. 8 lines need a fix:", page.inner_text("#kp-paste-msg"))
        page.keyboard.type("x")  # typing never wipes the lines left to fix
        self.assertIn(NAME[WR[3]] + ", Team, 3", page.input_value("#kp-paste"))

    def test_paste_our_real_name(self):
        page = self.setup_page(make(4, me=2, names=["Alpha", "Alpha Two", "Tiny Hands", "Delta"]))
        self.paste(page, NAME[RB[1]] + ", tiny hands, 3\n" + NAME[RB[2]] + ", us, 4\n" + NAME[RB[3]] + ", Alpha, 4")
        self.assertEqual([p[1] for p in self.kept(page)], [2, 2, 0])

    def test_change_a_round(self):
        page = self.setup_page(make(4, [(RB[0], 1, 2), (WR[0], 1, 6)]))
        cell = "#kpc-" + RB[0]
        for typed, want, why in (("4", 4, ""), ("Rd 5", 5, ""), ("6", 5, "Team 2 already keeps %s in round 6. Nothing changed." % NAME[WR[0]]), ("99", 5, "The draft has rounds 1 to 12. Nothing changed."), ("x", 5, "Type a round")):
            page.fill(cell, typed); page.keyboard.press("Enter")
            self.assertEqual(self.kept(page)[0][2], want)
            self.assertIn(why, self.note(page))
            self.assertEqual((page.input_value(cell), self.focus(page)), ("Rd %d" % want, "kpc-" + RB[0]))
        # Backspace edits the cell: Rd 12 -> Rd 1
        page.fill(cell, "12"); page.keyboard.press("Enter")
        page.focus("#kp-pl"); page.click(cell); page.keyboard.press("ArrowRight"); page.keyboard.press("Backspace"); page.keyboard.press("Enter")
        self.assertFalse(page.evaluate("document.getElementById('del').open"))
        self.assertEqual(self.kept(page)[0][2], 1)
        page.fill(cell, "9"); page.keyboard.press("Escape")
        self.assertEqual((self.kept(page)[0][2], page.input_value(cell)), (1, "Rd 1"))

    def test_leaving_a_round_by_keyboard_lands_on_the_next_control(self):
        for key, want in (("Tab", "kpx-" + RB[0]), ("ArrowDown", "kpc-" + WR[0])):
            page = self.setup_page(make(4, [(RB[0], 1, 2), (WR[0], 1, 6)]))
            page.click("#kpc-" + RB[0]); page.keyboard.type("4"); page.keyboard.press(key)
            page.wait_for_timeout(30)
            self.assertEqual((self.kept(page)[0][2], self.focus(page)), (4, want))

    def test_delete_undo_and_cancel(self):
        start = make(4, [(RB[0], 1, 2), (WR[0], 0, 6)])
        page = self.setup_page(start)
        page.click("#kpx-" + RB[0])
        self.assertEqual(page.inner_text("#del-text"), "Keeper, Team 2, round 2. He goes back to available, and the team picks in round 2 again.")
        page.keyboard.press("Escape")
        page.click("#kpx-" + WR[0])
        self.assertIn("you pick in round 6 again", page.inner_text("#del-text"))
        page.keyboard.press("Enter")
        self.assertEqual(self.kept(page), [[RB[0], 1, 2]])  # the cancelled one stays
        self.assertEqual((self.note(page), self.focus(page)), ("Deleted %s, round 6, You." % NAME[WR[0]], "kp-undelete"))
        page.keyboard.press("Enter")
        self.assertEqual(sorted(self.picks(page)), sorted(start["picks"]))
        # Undo checks the rules again: the round is used, or too late
        page.click("#kpx-" + RB[0]); page.click("#del-yes")
        page.evaluate("k => DraftApp.app.state.picks.push([k, 1, 2, 2])", RB[5])
        page.click("#kp-undelete")
        self.assertEqual(self.note(page), "Team 2 already keeps %s in round 2. %s was not put back." % (NAME[RB[5]], NAME[RB[0]]))
        page.click("#kpx-" + WR[0]); page.click("#del-yes")
        page.click("nav [data-view=board]"); page.click("nav [data-view=setup]")
        self.assertEqual(page.locator("#kp-undelete").count(), 0)

    def test_a_keeper_the_draft_has_passed_stays(self):
        # 1.02 is kept and picks were made after it: freeing it would hand every later pick to another team.
        page = self.setup_page(make(4, [(RB[0], 1, 1), (RB[1], 1, 8)], live=3))
        before = self.picks(page)
        page.click("#kpx-" + RB[0])
        self.assertFalse(page.evaluate("document.getElementById('del').open"))
        why = "The draft is past his pick, 1.02. Undo back to it first. Nothing changed."
        self.assertEqual((self.note(page), self.focus(page)), (why, "kpx-" + RB[0]))
        page.fill("#kpc-" + RB[0], "9"); page.keyboard.press("Enter")
        self.assertEqual(self.note(page), why)
        self.assertEqual(self.picks(page), before)
        page.click("#kpx-" + RB[1]); page.click("#del-yes")  # still to come: free to go
        page.click("nav [data-view=board]")
        page.keyboard.press("u"); page.keyboard.press("u")
        page.click("nav [data-view=setup]")
        page.click("#kpx-" + RB[0]); page.click("#del-yes")
        page.click("nav [data-view=board]")
        self.assertEqual(page.inner_text("#snake-now"), "1.02")

    def test_no_auction_words(self):
        page = self.open(state=make(4, [(RB[0], 1, 2), (WR[0], 0, 6)], live=5))
        bad = re.compile(r"auction|\bbid|budget|\bprice|\bsale|\bsold|\bmoney", re.I)
        for view in ("board", "roster", "sold", "values"):
            page.click("nav [data-view=%s]" % view)
            text = page.inner_text("#app")
            if view != "values":
                self.assertIsNone(bad.search(text), view)
        page.click("nav [data-view=setup]")
        page.evaluate("() => { document.querySelector('#kp-more').open = true; }")
        seen = [page.inner_text("#keepers-card"), page.get_attribute("#kp-paste", "placeholder")]
        for field in ("#kp-pl", "#kp-tm"):
            page.focus(field); page.keyboard.press("ArrowDown")
            seen.append(page.inner_text(".ac-list"))
        page.click("#kpx-" + RB[0]); seen.append(page.inner_text("#del")); page.click("#del-yes")
        seen += [self.note(page)] + page.evaluate("[...document.querySelectorAll('#keepers-card [aria-label]')].map(e => e.getAttribute('aria-label'))")
        for text in seen:
            self.assertIsNone(bad.search(text), text)
            self.assertNotIn("$", text)
        unlabelled = page.evaluate("[...document.querySelectorAll('#keepers-card :is(input,textarea,select)')].filter(e => !(e.labels && e.labels.length) && !e.getAttribute('aria-label')).map(e => e.id)")
        self.assertEqual(unlabelled, [])

    def test_widths(self):
        long = ["The Extraordinarily Long Team Name %d" % i for i in range(12)]
        for width in (1440, 390, 320):
            page = self.setup_page(make(12, [(RB[0], 1, 2), (WR[0], 0, 6), (QB[0], 5, 12)], names=long, live=3), width=width)
            page.fill("#kp-pl", NAME[WR[9]]); page.keyboard.press("Enter")
            page.keyboard.press("Escape")
            out = page.evaluate("""() => { const c = document.getElementById('keepers-card').getBoundingClientRect();
              return { bad: [...document.querySelectorAll('#keepers-card *')].filter(e => e.offsetParent && !e.closest('.ac-list')).filter(e => { const r = e.getBoundingClientRect(); return r.right > c.right + 1 || r.left < c.left - 1; }).map(e => e.id || e.className),
                wide: document.documentElement.scrollWidth > innerWidth }; }""")
            self.assertEqual(out, {"bad": [], "wide": False}, width)
            for view in ("board", "sold", "roster"):
                page.click("nav [data-view=%s]" % view)
                self.assertFalse(page.evaluate("document.documentElement.scrollWidth > innerWidth"), (width, view))
            page.click("nav [data-view=board]")
            mark = page.evaluate("[...document.querySelectorAll('.sg-kept')].map(c => { const k = c.querySelector('.sg-keep').getBoundingClientRect(), b = c.getBoundingClientRect(); return k.right <= b.right && k.bottom <= b.bottom; })")
            self.assertEqual(mark, [True] * 3, width)

    # ------------------------------------------------------------------ 5
    def test_undo_and_clear_all_leave_keepers(self):
        keepers = [(RB[0], 2, 1), (WR[0], 1, 2)]
        page = self.open(state=make(4, keepers))
        for _ in range(4):
            page.keyboard.press("Enter")
        self.assertEqual([p[1] for p in self.live(page)], [0, 1, 3, 3])
        page.keyboard.press("u")
        self.assertIn("Undid 2.01: ", page.inner_text("#toast"))
        page.keyboard.press("u")
        self.assertIn("Undid 1.04: ", page.inner_text("#toast"))
        for _ in range(4):
            page.keyboard.press("u")
        self.assertIn("Nothing to undo", page.inner_text("#toast"))
        self.assertEqual(self.picks(page), [[k, t, r, 2] for k, t, r in keepers])
        page.keyboard.press("Enter"); page.keyboard.press("Enter")
        page.click("nav [data-view=setup]")
        page.click("[data-act=reset-draft]")
        self.assertIn("This clears all 2 picks. Keepers stay.", page.inner_text("#league-msg"))
        page.click("[data-act=reset-draft]")
        self.assertEqual(self.picks(page), [[k, t, r, 2] for k, t, r in keepers])

    def test_order_changes_move_a_kept_pick_with_its_team(self):
        page = self.setup_page(make(4, [(RB[0], 0, 1), (WR[0], 0, 3)]))
        spot = lambda: page.evaluate("() => { const s = DraftCore.snakeSeats(DraftApp.app.state); return [s.no['%s'], s.no['%s'], s.loose.length]; }" % (RB[0], WR[0]))
        self.assertEqual(spot(), [1, 9, 0])
        page.click("#snake-trr-1")
        self.assertEqual(spot(), [1, 12, 0])
        page.select_option("#snake-slot", "4")
        self.assertEqual(spot(), [4, 9, 0])
        page.select_option("#snake-at-0", "0")
        self.assertEqual(spot(), [1, 12, 0])
        self.assertEqual((page.locator("#snake-ask").count(), len(self.kept(page))), (0, 2))
        page.select_option("[data-lg=me]", "2")
        self.assertEqual(self.kept(page), [[RB[0], 0, 1], [WR[0], 0, 3]])

    def test_order_change_that_moves_a_made_pick_asks_and_keeps_keepers(self):
        page = self.setup_page(make(4, [(RB[0], 2, 1), (WR[0], 0, 5)], live=2))
        page.click("#snake-trr-1")  # rounds 1 and 2 do not move
        self.assertEqual((page.locator("#snake-ask").count(), len(self.live(page))), (0, 2))
        page.select_option("#snake-slot", "3")
        ask = page.inner_text("#snake-ask")
        self.assertIn("it clears all 2 picks. Keepers stay.", ask)
        page.click("[data-act=snake-keep]")
        self.assertEqual(len(self.live(page)), 2)
        page.select_option("#snake-slot", "3")
        page.click("#snake-sure")
        self.assertEqual((self.live(page), self.kept(page)), ([], [[RB[0], 2, 1], [WR[0], 0, 5]]))

    def test_team_count(self):
        page = self.setup_page(make(6, [(RB[0], 1, 2), (WR[0], 5, 3)]))
        def teams(n):
            page.fill("[data-lg=teamCount]", str(n)); page.keyboard.press("Tab")
        teams(8)
        self.assertEqual(len(self.kept(page)), 2)  # more teams: nobody loses anything, no question
        teams(4)
        self.assertIn("Removing teams clears 1 keeper of the teams removed: %s (Team 6)." % NAME[WR[0]], page.inner_text("#league-msg"))
        self.assertEqual((len(self.kept(page)), len(self.state(page)["league"]["teams"])), (2, 8))
        teams(4)
        self.assertEqual(self.kept(page), [[RB[0], 1, 2]])
        self.assertIn("Cleared 1 keeper of the teams removed: %s (Team 6)." % NAME[WR[0]], page.inner_text("#league-msg"))
        page.click("nav [data-view=board]"); page.keyboard.press("Enter"); page.click("nav [data-view=setup]")
        teams(5); teams(5)
        self.assertEqual((self.live(page), self.kept(page)), ([], [[RB[0], 1, 2]]))

    def test_fewer_rounds_keep_him_and_say_so(self):
        page = self.setup_page(make(4, [(RB[0], 1, 12), (WR[0], 0, 11)]))
        page.fill("[data-slot=BN]", "4"); page.keyboard.press("Tab"); page.wait_for_timeout(50)
        self.assertIn("The draft has 11 rounds, so he uses up no pick. Change his round.", page.inner_text(".kp-row[data-key='%s']" % RB[0]))
        self.assertEqual(page.locator(".kp-loose").count(), 1)
        page.click("nav [data-view=board]")
        self.assertIn("uses up no pick: " + NAME[RB[0]], page.inner_text("#snake-loose"))
        self.assertEqual(page.locator("#snake-grid tbody tr").count(), 11)
        self.assertNotIn(RB[0], page.evaluate("DraftApp.app.calc.derived.available"))
        for view in ("sold", "values", "roster"):
            page.click("nav [data-view=%s]" % view)
        page.click("nav [data-view=setup]")
        page.fill("#kpc-" + RB[0], "10"); page.keyboard.press("Enter")
        self.assertEqual((self.kept(page)[0], page.locator(".kp-loose").count()), ([RB[0], 1, 10], 0))
        page.fill("[data-slot=BN]", "2"); page.keyboard.press("Tab"); page.wait_for_timeout(50)
        page.fill("[data-slot=BN]", "5"); page.keyboard.press("Tab"); page.wait_for_timeout(50)
        self.assertEqual((len(self.kept(page)), page.locator(".kp-loose").count()), (2, 0))  # the rounds came back, and so did his pick

    def test_fewer_rounds_after_the_draft_got_there(self):
        # A finished draft with a keeper in the last round, then a slot fewer: every pick stays where it was made.
        slots = {k: 0 for k in SLOTS} | {"RB": 1, "WR": 2}
        page = self.setup_page(make(2, [(RB[0], 1, 3)], live=5, slots=slots))
        page.fill("[data-slot=WR]", "1"); page.keyboard.press("Tab"); page.wait_for_timeout(50)
        page.click("nav [data-view=board]")
        self.assertEqual(page.locator("#snake-clash").count(), 0)
        self.assertEqual([page.inner_text("td[data-no='%d'] .sg-name" % no) for no in (5, 6)], [NAME[self.live(page)[4][0]], NAME[RB[0]]])
        self.assertIn("1 pick more than", page.inner_text("#snake-extra"))

    def test_draft_type_switch_clears_and_says_so(self):
        page = self.setup_page(make(4, [(RB[0], 1, 2), (WR[0], 0, 3)], live=1))
        page.click("#snake-type-auction")
        self.assertIn("Switching to auction clears the 1 pick and 2 keepers recorded so far.", page.inner_text("#snake-msg"))
        self.assertEqual(len(self.picks(page)), 3)
        page.click("#snake-type-auction")
        self.assertEqual(self.picks(page), [])
        self.assertIn("2 keepers cleared: add them again with a price.", page.inner_text("#snake-msg"))
        self.assertEqual(page.locator("#kp-price").count(), 1)
        self.paste(page, NAME[RB[0]] + ", Team 2, 7")
        page.click("#snake-type-snake"); page.click("#snake-type-snake")
        self.assertEqual(self.picks(page), [])
        self.assertIn("1 keeper cleared: add him again with a round.", page.inner_text("#snake-msg"))
        self.assertEqual(page.locator("#kp-round").count(), 1)

    def test_loading_a_league_says_keepers_go_too(self):
        page = self.setup_page(make(4, [(RB[0], 1, 2)], live=1))
        page.evaluate("""() => { const L = DraftLeague, was = L.parsePaste; L.parsePaste = () => ({ ok: true, league: Object.assign(DraftCore.defaultLeague(), { name: 'New' }) }); }""")
        page.click("[data-act=read-paste]")
        self.assertIn("clears the 2 picks, keepers included, recorded so far", page.inner_text("#league-msg"))
        self.assertEqual(len(self.picks(page)), 2)
        page.click("[data-act=read-paste]")
        self.assertEqual((self.picks(page), page.locator(".kp-row").count()), ([], 0))

    def test_link_round_trip(self):
        state = make(4, [(RB[0], 1, 2), (WR[0], 0, 6)], live=6, reversal=True, order=[2, 0, 3, 1])
        page = self.open(state=state)
        self.assertEqual(self.saved(page)["picks"], state["picks"])
        token = page.evaluate("DraftApp.app.latestSave()")
        again = self.open(fragment="#s=" + token)
        self.assertEqual(self.picks(again), state["picks"])
        self.assertEqual(again.evaluate("DraftApp.app.latestSave()"), token)
        self.assertEqual(again.inner_text("#snake-now"), page.inner_text("#snake-now"))
        page.click("nav [data-view=setup]")
        page.fill("#open-link", "#s=" + token); page.click("[data-act=open-link]")
        page.wait_for_selector("#link-msg")
        self.assertEqual(page.inner_text("#link-msg"), "Draft restored: 6 picks and 2 keepers.")

    def test_old_links_round_trip_byte_for_byte(self):
        # Snake and auction states as saved before snake keepers existed: the JSON in the link does not change.
        page = self.open()
        snake = make(4, live=7)
        auction = dict(make(4), picks=[[RB[0], 1, 30], [RB[1], 2, 9, 2], [RB[2], 3, 8, True], [RB[3], 0, 7, 3]])
        del auction["snake"]
        for state in (snake, auction):
            same = page.evaluate("""async s => { const once = DraftCore.normalizeState(s), token = await DraftCore.encodeState(once), back = await DraftCore.decodeLink('#s=' + token);
              return [JSON.stringify(back) === JSON.stringify(once), await DraftCore.encodeState(back) === token, once.picks]; }""", state)
            self.assertEqual(same, [True, True, state["picks"]])

    def test_a_link_no_page_would_make(self):
        # Two keepers in one seat, a round far past the end, a keeper with no round: drawn, and said.
        state = make(4, live=2)
        state["picks"] += [[RB[0], 1, 2, 2], [RB[1], 1, 2, 2], [RB[2], 1, 90000, 2]]
        page = self.open(state=state)
        self.assertIn("use up no pick: %s, %s" % (NAME[RB[1]], NAME[RB[2]]), page.inner_text("#snake-loose"))
        self.assertEqual(page.locator("#snake-grid tbody tr").count(), ROUNDS)
        page.click("nav [data-view=setup]")
        self.assertIn("Another keeper has that pick", page.inner_text(".kp-row[data-key='%s']" % RB[1]))
        page.click("#kpx-" + RB[1]); page.click("#del-yes")
        page.fill("#kpc-" + RB[2], "7"); page.keyboard.press("Enter")
        self.assertEqual(page.locator(".kp-loose").count(), 0)
        state = make(4)
        state["picks"] = [[RB[0], 0, 0, 2]]
        self.assertEqual(self.picks(self.open(state=state)), [[RB[0], 0, 0]])

    def test_clash_keeps_keepers(self):
        state = make(4, [(RB[0], 1, 1)])
        state["picks"] += [[WR[0], 0, 0], [WR[1], 3, 0], [WR[2], 3, 0]]  # 1.03 is team 3's
        page = self.open(state=state)
        self.assertIn("Pick 1.03, %s, is recorded for Team 4, but the draft order gives that pick to Team 3." % NAME[WR[1]], page.inner_text("#snake-clash"))
        page.click("#snake-trim")
        self.assertIn("This clears 2 picks, from 1.03 on. Keepers stay.", page.inner_text("#toast"))
        page.click("#snake-trim")
        self.assertEqual((self.kept(page), self.live(page)), ([[RB[0], 1, 1]], [[WR[0], 0, 0]]))
        self.assertEqual(page.inner_text("#snake-now"), "1.03")

    def test_flag_off(self):
        page = self.open("?beta=none", state=make(4, [(RB[0], 1, 1)], live=2))
        self.assertIn("All 2 picks and 1 keeper in this link are kept.", page.inner_text("#snake-off"))
        page.click("nav [data-view=setup]")
        self.assertEqual(page.input_value("#kpc-" + RB[0]), "Rd 1")

    def test_drafted_and_values_show_the_real_pick(self):
        page = self.open(state=make(4, [(RB[0], 1, 1), (RB[1], 0, 9)], live=3))
        page.click("nav [data-view=sold]")
        rows = page.evaluate("[...document.querySelectorAll('#sold-table tbody tr')].map(r => [r.children[0].textContent, /Keeper/.test(r.textContent)])")
        score = page.evaluate("[...document.querySelectorAll('#sold-table tbody tr')].filter(r => /Keeper/.test(r.textContent)).map(r => r.lastElementChild.textContent)")
        self.assertTrue(score and set(score) == {"\u2013"}, score)  # a keeper was not drafted, so he has no Vs rank
        self.assertIn("Keepers aren\u2019t scored.", page.inner_text("#sold-note"))
        self.assertEqual(rows, [["1.04", False], ["1.03", False], ["1.01", False], ["9.01", True], ["1.02", True]])
        page.click("nav [data-view=values]")
        page.fill("#vq", NAME[RB[1]])
        self.assertIn("kept 9.01 by Team 1", page.inner_text("tr[data-key='%s']" % RB[1]))


if __name__ == "__main__":
    unittest.main()
