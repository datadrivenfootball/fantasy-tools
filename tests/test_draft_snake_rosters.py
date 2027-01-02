"""Rosters in a snake draft (JEG-2289): app/draft/index.html in headless Chromium.

Value gained is a player's value minus what the pick used on him is worth: pick N is worth the Nth most valuable
player on the same list, before the draft.
1. The table, the total under each roster and the rows of that roster agree with `truth` below, which works everything
   out from the picks and the two value lists: 10, 12 and 14 teams, third-round reversal, superflex, no kicker,
   keepers, no picks, part of a draft, a full one.
2. Never a zero for a missing value: kickers, picks past the end of a list, a keeper who uses up no pick.
3. Undo, a draft order that does not match the picks, more picks than spots, another draft type.
4. Sorting: every column both ways with us on top, ties, the keyboard and focus.
5. Words: an explainer for every value, one sentence, nothing about money but our value.
6. As drawn: nothing past the edge or on top of a neighbour, long names, three digits.
"""
from __future__ import annotations

import json
import math
import random
import unittest

from tests.draft_app_fixture import bundle
from tests import test_draft_snake_board_render as board
from tests.test_draft_rosters import OVERLAPS
from tests.test_draft_snake_board_render import KEYS, snake_order
from tests.test_draft_snake_keepers import label, make, seat

PLAYERS = {p["key"]: p for p in bundle()["players"]}
POS = {k: p["pos"] for k, p in PLAYERS.items()}
COLUMNS = ["name", "filled", "open", "bench", "value", "ours", "cons"]
STANDARD = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 0, "K": 1, "DST": 1, "BN": 6}
SUPER = {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "FLEX": 1, "SUPERFLEX": 1, "K": 0, "DST": 0, "BN": 5}
FITS = {"FLEX": ("RB", "WR", "TE"), "SUPERFLEX": ("QB", "RB", "WR", "TE"), "BN": tuple(KEYS)}
SHORT = {"SUPERFLEX": "S-FLEX"}
DASH, MINUS = "\u2013", "\u2212"
AUCTION_WORDS = r"(?i)\b(pric|bid|budget|sale|sold|paid|pay|auction|dollar|money|spen[dt])"


def assign(keys, slots, ours):
    """{player: slot}: his own position first, then flex, superflex and bench, best player first."""
    left, out = dict(slots), {}
    best = sorted(keys, key=lambda k: (-(ours.get(k) or 0), k))
    for slot in ["QB", "RB", "WR", "TE", "K", "DST", "FLEX", "SUPERFLEX", "BN"]:
        for k in best:
            if k not in out and left[slot] > 0 and POS[k] in FITS.get(slot, (slot,)):
                out[k], left[slot] = slot, left[slot] - 1
    return {k: out.get(k, "OVER") for k in keys}, left


def play(n, live=None, keepers=(), slots=STANDARD, reversal=False, order=None, me=0, seed=1):
    """A draft in progress: each team on the clock takes about the best player by market rank who has a spot."""
    rng, rounds = random.Random(seed), sum(slots.values())
    seq = snake_order(n, rounds, order, reversal)
    kept = {seat(t, r, seq, n) for _k, t, r in keepers if r <= rounds}
    rosters = [[k for k, t, _r in keepers if t == i] for i in range(n)]
    gone = {k for k, _t, _r in keepers}
    pool = sorted(PLAYERS, key=lambda k: (PLAYERS[k]["ecr"].get("HALF") or {"rank": 999})["rank"] * rng.uniform(0.7, 1.3))
    picks = []
    for team in [t for i, t in enumerate(seq) if i + 1 not in kept][:live]:
        key = next(k for k in pool if k not in gone and (POS[k] not in ("K", "DST") or POS[k] not in [POS[x] for x in rosters[team]]) and "OVER" not in assign(rosters[team] + [k], slots, {})[0].values())
        gone.add(key); rosters[team].append(key); picks.append([key, team, 0])
    return make(n, keepers, order=order, reversal=reversal, me=me, slots=slots, picks=picks)


def counts(slots):
    return ", ".join(SHORT.get(k, k) + (" \u00d7%d" % n if n > 1 else "") for k, n in slots if n)


def with_zeros(prices):
    """Our values, with $0 for a skill player whose DDF Value is known but too low for a price."""
    return {**{k: 0 for k, v in prices["ddf"].items() if v is not None and POS[k] in ("QB", "RB", "WR", "TE")}, **prices["ours"]}


def truth(state, prices):
    """What each team's row must say, from the picks and the two value lists alone."""
    league, n, slots = state["league"], len(state["league"]["teams"]), state["league"]["slots"]
    rounds = sum(slots.values())
    seq = snake_order(n, rounds + 5, state["snake"]["draftOrder"], state["snake"]["thirdRoundReversal"])
    number, used = {}, set()
    for k, t, *rest in state["picks"]:
        if len(rest) > 1 and rest[0] <= rounds and seat(t, rest[0], seq, n) not in used:
            number[k] = seat(t, rest[0], seq, n); used.add(number[k])
    free = iter(i for i in range(1, len(seq) + 1) if i not in used)
    for p in state["picks"]:
        if len(p) == 3:
            number[p[0]] = next(free)
    priced = prices["ours"]
    prices = {"market": prices["market"], "ours": with_zeros(prices)}
    lists = {k: sorted(prices[k].values(), reverse=True) for k in ("ours", "market")}

    def gain(key, which):
        no = number.get(key)
        if key not in prices[which] or no is None or no > len(lists[which]):
            return None
        return math.floor(prices[which][key] - lists[which][no - 1] + 0.5)

    def total(values):
        known = [v for v in values if v is not None]
        return None if values and not known else sum(known)

    out = []
    for i, team in enumerate(league["teams"]):
        keys = [p[0] for p in state["picks"] if p[1] == i]
        slot, left = assign(keys, slots, priced)
        value = total([prices["ours"].get(k) for k in keys])
        bench = [POS[k] for k in keys if slot[k] == "BN"]
        out.append({"name": "You" if i == state["me"] else team["name"], "filled": "%d of %d" % (rounds - sum(left.values()), rounds),
                    "open": counts((k, left[k]) for k in ("QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX")) or "Set",
                    "bench": counts((k, bench.count(k)) for k in ("QB", "RB", "WR", "TE", "K", "DST")),
                    "value": None if value is None else math.floor(value + 0.5),
                    "ours": total([gain(k, "ours") for k in keys]), "cons": total([gain(k, "market") for k in keys]),
                    "out": [sum(gain(k, w) is None for k in keys) for w in ("ours", "market")],
                    "rows": {k: [SHORT.get(slot[k], slot[k]), label(number[k], n) if k in number else DASH, gain(k, "ours"), gain(k, "market")] for k in keys}})
    return out


READ = """() => { const num = e => !e ? undefined : e.textContent === '\u2013' ? null : Number(e.textContent.replace('\u2212', '-').replace(/[$+]/g, ''));
  const words = e => { if (!e) return ''; const c = e.cloneNode(true); c.querySelectorAll('.short,.long').forEach(x => x.remove()); return c.textContent; };
  return { table: [...document.querySelectorAll('.rt[data-team]')].map(r => { const q = c => r.querySelector('.c-' + c), bar = c => num(q(c).querySelector('b') || q(c).lastChild);
      return { team: Number(r.dataset.team), name: q('name').textContent, filled: q('filled').textContent, open: words(q('open')), bench: words(q('bench')), value: num(q('value')), ours: bar('ours'), cons: bar('cons') }; }),
    cards: [...document.querySelectorAll('[data-roster]')].map(r => { const q = c => r.querySelector('.t-' + c);
      return { team: Number(r.dataset.roster), name: r.querySelector('h3').textContent, filled: q('filled').textContent, open: words(q('open')) || 'Set', bench: words(q('bench')), value: num(q('value')), ours: num(q('ours')), cons: num(q('cons')),
        out: q('out') ? q('out').textContent : '', rows: [...r.querySelectorAll('.sl[data-key]')].map(s => [s.dataset.key, s.children[0].textContent, s.children[2].textContent, num(s.children[3]), num(s.children[4]), !!s.querySelector('.kept')]) }; }) }; }"""


class SnakeRosters(unittest.TestCase):
    setUpClass = classmethod(board.SnakeBoardPage.setUpClass.__func__)
    tearDownClass = classmethod(board.SnakeBoardPage.tearDownClass.__func__)
    open = board.SnakeBoardPage.open
    picks = board.SnakeBoardPage.picks
    state = board.SnakeBoardPage.state

    def rosters(self, state, **kw):
        page = self.open(state=state, **kw)
        page.click("nav [data-view=rosters]")
        page.wait_for_selector("#rosters")
        return page

    def agree(self, page):
        """Table = cards = truth, and each card's rows add up to its total. Returns the rows by team."""
        state, prices = self.state(page), page.evaluate("Object.assign({}, DraftApp.app.model.prices, { ddf: DraftApp.app.model.values })")
        want, got = truth(state, prices), page.evaluate(READ)
        kept = {p[0] for p in state["picks"] if len(p) > 3}
        self.assertEqual([r["team"] for r in got["table"]], [c["team"] for c in got["cards"]], "rosters run in the table's order")
        self.assertEqual(sorted(r["team"] for r in got["table"]), list(range(len(want))))
        for row, card in zip(got["table"], got["cards"]):
            w = want[row["team"]]
            rows, out = card.pop("rows"), card.pop("out")
            self.assertEqual(row, card)
            self.assertEqual({k: row[k] for k in COLUMNS}, {k: w[k] for k in COLUMNS})
            self.assertEqual({r[0]: [{"Extra": "OVER"}.get(r[1], r[1])] + r[2:5] for r in rows}, w["rows"])
            self.assertEqual({r[0] for r in rows if r[5]}, kept & set(w["rows"]))
            for at, k in ((3, "ours"), (4, "cons")):
                known = [r[at] for r in rows if r[at] is not None]
                self.assertEqual(sum(known) if known or not rows else None, row[k], "the players listed do not add up to the total")
            parts = [("%d %s" % (n, by)) for n, by in zip(w["out"], ("by our values", "by consensus")) if n]
            self.assertEqual(out, "Not counted in value gained: " + ", ".join(parts) if parts else "")
        return {r["team"]: r for r in got["table"]}

    # ------------------------------------------------------------------ 1
    def test_every_number_in_every_kind_of_draft(self):
        rb, wr, qb = KEYS["RB"], KEYS["WR"], KEYS["QB"]
        kept = [(rb[0], 1, 3), (wr[2], 0, 6), (qb[1], 4, 1), (rb[30], 1, 9)]
        cases = [(n, slots, reversal, keepers) for n in (10, 12, 14) for slots, reversal, keepers in
                 ((STANDARD, False, ()), (SUPER, True, kept), (board.SLOTS, True, ()), (STANDARD, True, kept))]
        for at, (n, slots, reversal, keepers) in enumerate(cases):
            full = n * sum(slots.values()) - len(keepers)
            for live in (0, full // 2 + at, full):
                with self.subTest(teams=n, slots=slots, reversal=reversal, keepers=len(keepers), live=live):
                    order = random.Random(at).sample(range(n), n)
                    page = self.rosters(play(n, live, keepers, slots, reversal, order, me=at % n, seed=at))
                    rows = self.agree(page)
                    if live == full:
                        self.assertEqual({r["filled"] for r in rows.values()}, {"%d of %d" % ((sum(slots.values()),) * 2)})
                        self.assertEqual({r["open"] for r in rows.values()}, {"Set"})
                    page.context.close()

    def test_worked_by_hand(self):
        """Four picks. The first is worth the best player, so the best player there gains 0."""
        page = self.open(state=make(4))
        prices = page.evaluate("DraftApp.app.model.prices")
        best = sorted(prices["ours"], key=lambda k: -prices["ours"][k])
        page = self.rosters(make(4, picks=[[best[0], 0, 0], [best[7], 1, 0], [best[1], 2, 0], [best[2], 3, 0]]))
        worth = [prices["ours"][k] for k in best]
        rows = self.agree(page)
        self.assertEqual(rows[0]["ours"], 0)
        self.assertEqual(rows[1]["ours"], math.floor(worth[7] - worth[1] + 0.5))
        self.assertLess(rows[1]["ours"], 0)
        self.assertGreaterEqual(rows[2]["ours"], 0)
        self.assertEqual(rows[0]["value"], math.floor(worth[0] + 0.5))
        self.assertEqual(page.locator("[data-roster='1'] .sl[data-key] > :nth-child(3)").inner_text(), "1.02")

    def test_no_picks(self):
        page = self.rosters(make(12))
        rows = self.agree(page)
        self.assertEqual({(r["value"], r["ours"], r["cons"]) for r in rows.values()}, {(0, 0, 0)})
        self.assertEqual(page.inner_text("#rosters .say"), "No picks yet. Every team starts even.")
        self.assertEqual(page.locator("[data-roster] .sl[data-key]").count(), 0)

    # ------------------------------------------------------------------ 2
    def test_a_missing_value_is_never_a_zero(self):
        k = KEYS["K"]
        page = self.rosters(make(4, slots=STANDARD, picks=[[k[0], 0, 0], [KEYS["RB"][0], 1, 0], [k[1], 2, 0], [KEYS["WR"][0], 3, 0], [KEYS["WR"][1], 3, 0], [KEYS["DST"][0], 2, 0], [k[2], 1, 0]]))
        rows = self.agree(page)
        self.assertEqual([(rows[t]["value"], rows[t]["ours"], rows[t]["cons"]) for t in (0, 2)], [(None,) * 3] * 2)
        self.assertEqual(page.inner_text("[data-roster='2'] .t-out"), "Not counted in value gained: 2 by our values, 2 by consensus")
        self.assertEqual(page.inner_text("[data-roster='1'] .t-out"), "Not counted in value gained: 1 by our values, 1 by consensus")
        self.assertEqual(page.inner_text("#rosters .say"), "You have no rank by our values yet and have no rank by consensus yet.")
        self.assertEqual(page.inner_text(".rt.me .c-value"), DASH)

    def test_a_pick_past_the_end_of_a_list(self):
        page = self.rosters(play(12))
        ends = page.evaluate("['ours', 'market'].map(k => Object.keys(DraftApp.app.model.prices[k]).length)")
        self.assertLess(max(ends), 180, "every pick is on both lists, so this checks nothing")
        # A valued player taken with one of the last picks: worth nothing by our values, unknown by consensus.
        state = self.state(page)
        late = page.evaluate("() => { const a = DraftApp.app; return Object.keys(a.model.prices.ours).filter(k => !a.calc.derived.sold[k])[0]; }")
        at = next(i for i in range(179, ends[0], -1) if POS[state["picks"][i][0]] == POS[late])
        state["picks"][at][0] = late
        page = self.rosters(state)
        self.agree(page)
        self.assertEqual(page.locator(".sl[data-key='%s'] > :nth-child(5)" % late).inner_text(), DASH)
        self.assertRegex(page.locator(".sl[data-key='%s'] > :nth-child(4)" % late).inner_text(), r"^\+\d+$")

    def test_an_early_pick_on_a_player_worth_nothing_costs_what_the_pick_was_worth(self):
        page = self.open(state=make(4))
        poor = page.evaluate("(() => { const m = DraftApp.app.model; return Object.keys(m.values).filter(k => m.values[k] != null && m.prices.ours[k] == null && ['RB', 'WR'].includes(m.pos[k]))[0]; })()")
        first = page.evaluate("Math.max(...Object.values(DraftApp.app.model.prices.ours))")
        page = self.rosters(make(4, picks=[[poor, 0, 0]]))
        rows = self.agree(page)
        self.assertEqual((rows[0]["value"], rows[0]["ours"]), (0, math.floor(-first + 0.5)))

    def test_keepers_count_against_their_pick_and_a_loose_one_does_not(self):
        rb, wr = KEYS["RB"], KEYS["WR"]
        keepers = [(rb[0], 1, 12), (wr[0], 1, 40), (rb[1], 2, 2)]
        page = self.rosters(play(12, 20, keepers, board.SLOTS))
        rows = self.agree(page)
        cell = lambda k, n: page.locator(".sl[data-key='%s'] > :nth-child(%d)" % (k, n)).inner_text()
        self.assertEqual((cell(rb[0], 3), cell(wr[0], 3), cell(rb[1], 3)), ("12.11", DASH, "2.10"))
        self.assertGreater(rows[1]["ours"], 30)  # the best back for a last-round pick
        self.assertEqual((cell(wr[0], 4), cell(wr[0], 5)), (DASH, DASH))
        self.assertGreater(rows[1]["value"], page.evaluate("k => DraftApp.app.model.prices.ours[k]", wr[0]))
        self.assertEqual(page.locator("#rosters .kept").all_inner_texts(), ["Keeper"] * 3)

    # ------------------------------------------------------------------ 3
    def test_undo_and_a_new_pick(self):
        page = self.rosters(play(12, 30, [(KEYS["RB"][3], 5, 3)]))
        before = self.agree(page)
        page.keyboard.press("b"); page.click("#snake-pick"); page.keyboard.press("t")
        self.assertEqual(len(self.picks(page)), 32)
        self.assertNotEqual(self.agree(page), before)
        page.keyboard.press("b"); page.keyboard.press("u"); page.keyboard.press("t")
        self.assertEqual(self.agree(page), before)
        page.keyboard.press("b"); page.keyboard.press("u"); page.keyboard.press("t")
        self.assertEqual(len(self.picks(page)), 30)
        self.agree(page)

    def test_picks_that_do_not_match_the_order(self):
        page = self.rosters(make(4, picks=[[KEYS["RB"][0], 2, 0], [KEYS["RB"][1], 2, 0], [KEYS["RB"][2], 0, 0]]))
        self.agree(page)
        self.assertIn("do not match the draft order", page.inner_text("#rosters .warn"))
        page = self.rosters(make(4, live=3))
        self.assertEqual(page.locator("#rosters .warn").count(), 0)

    def test_more_picks_than_spots(self):
        slots = dict.fromkeys(board.SLOTS, 0) | {"RB": 1, "WR": 1}
        page = self.rosters(make(4, slots=slots, picks=[[k, t, 0] for k, t in zip(KEYS["RB"], [0, 1, 2, 3, 3, 2, 1, 0, 0])]))
        self.agree(page)
        self.assertEqual(page.locator("[data-roster='0'] .sl[data-slot=OVER]").count(), 2)

    def test_without_the_snake_setting(self):
        page = self.rosters(make(4, live=6), query="?beta=none")
        self.agree(page)

    def test_the_tab_and_the_other_draft_type(self):
        page = self.open(state=make(4, live=6))
        tabs = lambda: page.evaluate("[...document.querySelectorAll('nav [data-view]')].filter(b => b.offsetWidth).map(b => b.dataset.view)")
        self.assertEqual(tabs(), ["board", "roster", "sold", "rosters", "setup", "values"])
        page.keyboard.press("?")
        self.assertIn("Rosters (all teams)", page.inner_text("#help"))
        page.keyboard.press("Escape")
        page.keyboard.press("t")
        self.assertEqual(page.get_attribute("nav [data-view=rosters]", "aria-pressed"), "true")
        page.click("#sort-value")  # an auction has no such column
        auction = {k: v for k, v in make(4).items() if k != "snake"}
        load = "async s => { await DraftApp.openLink('#s=' + await DraftCore.encodeState(s)); }"
        page.evaluate(load, auction)
        page.keyboard.press("t")
        self.assertEqual((page.get_attribute(".hh .c-ours", "aria-sort"), page.locator("#sort-left").count(), page.locator("#sort-value").count()), ("descending", 1, 0))
        page.click("#sort-left")
        page.evaluate(load, make(4, live=6))
        page.keyboard.press("t")
        self.assertEqual(page.get_attribute(".hh .c-ours", "aria-sort"), "descending")
        self.agree(page)

    def test_my_roster_is_the_snake_one(self):
        page = self.rosters(make(4, live=6))
        page.keyboard.press("r")
        self.assertEqual((page.locator("#mine").count(), page.locator("#r-slots .slot").count()), (0, sum(board.SLOTS.values())))

    # ------------------------------------------------------------------ 4
    def test_every_column_sorts_both_ways_with_us_on_top(self):
        state = play(12, 67, me=5)
        for team in state["league"]["teams"][:8]:
            team["name"] = "Same"  # then only value gained and the seat tell them apart
        page = self.rosters(state)
        size = lambda text: 0 if text in ("Set", "") else sum(int(p.split("\u00d7")[1]) if "\u00d7" in p else 1 for p in text.split(", "))
        measure = {"name": lambda r: r["name"].lower(), "filled": lambda r: int(r["filled"].split()[0]), "open": lambda r: size(r["open"]), "bench": lambda r: size(r["bench"])}
        self.assertEqual(page.evaluate("[...document.querySelectorAll('[data-sort]')].map(b => b.dataset.sort)"), COLUMNS)
        self.assertEqual(page.get_attribute(".hh .c-ours", "aria-sort"), "descending")
        page.click("#sort-name"); page.click("#sort-name")  # leave the default, so each column below starts fresh
        for key in COLUMNS[1:] + ["name"]:
            seen = []
            for _ in range(2):
                page.click("#sort-" + key)
                ways = page.evaluate("[...document.querySelectorAll('[role=columnheader]')].map(h => h.getAttribute('aria-sort'))")
                self.assertEqual([w for i, w in enumerate(ways) if COLUMNS[i] != key], ["none"] * 6)
                way = ways[COLUMNS.index(key)]
                seen.append(way)
                rows = page.evaluate(READ)["table"]
                self.assertEqual((rows[0]["team"], rows[0]["name"]), (5, "You"), key)
                want = sorted(rows[1:], key=lambda r: (-r["ours"], r["name"].lower(), r["team"]))
                want.sort(key=measure.get(key, lambda r: r[key]), reverse=way == "descending")  # keeps the order of equals
                self.assertEqual([r["team"] for r in rows[1:]], [r["team"] for r in want], (key, way))
                self.assertEqual(page.evaluate("document.activeElement.id"), "sort-" + key)
            self.assertEqual(seen, ["ascending", "descending"] if key == "name" else ["descending", "ascending"])

    def test_a_team_with_no_total_sorts_last_both_ways(self):
        page = self.rosters(make(4, slots=STANDARD, picks=[[KEYS["RB"][0], 0, 0], [KEYS["RB"][1], 1, 0], [KEYS["K"][0], 2, 0], [KEYS["RB"][2], 3, 0]]))
        for key in ("ours", "cons", "value"):
            for _ in range(2):
                page.click("#sort-" + key)
                self.assertEqual(page.evaluate(READ)["table"][-1]["team"], 2, key)

    def test_sorting_from_the_keyboard(self):
        page = self.rosters(play(12, 40))
        page.focus("#sort-value")
        for key, way in (("Enter", "descending"), ("Space", "ascending"), ("Enter", "descending")):
            page.keyboard.press(key)
            self.assertEqual((page.get_attribute(".hh .c-value", "aria-sort"), page.evaluate("document.activeElement.id")), (way, "sort-value"))
        page.keyboard.press("Tab"); page.keyboard.press("Tab")
        self.assertEqual(page.evaluate("document.activeElement.id"), "sort-ours")
        tree = page.evaluate("[...document.querySelectorAll('.teams > [role=row]')].map(r => [...r.children].map(c => c.getAttribute('role')).join())")
        self.assertEqual(tree[0], ",".join(["columnheader"] * 7))
        self.assertEqual(set(tree[1:]), {"rowheader" + ",cell" * 6})

    # ------------------------------------------------------------------ 5
    def test_the_sentence_ranks_us(self):
        for me in (0, 7):
            page = self.rosters(play(12, me=me, seed=4))
            rows, parts = self.agree(page), []
            for k, by in (("ours", "by our values"), ("cons", "by consensus")):
                mine = rows[me][k]
                place = 1 + sum(r[k] > mine for r in rows.values())
                parts.append("%s %s (%s%d)" % (page.evaluate("n => DraftRosters.ordinal(n)", place), by, MINUS if mine < 0 else "+", abs(mine)))
            self.assertEqual(page.inner_text("#rosters .say"), "You rank %s and %s." % tuple(parts))

    def test_explainers_and_words(self):
        page = self.rosters(play(12, 100, [(KEYS["RB"][3], 5, 3), (KEYS["WR"][3], 5, 40)]))
        said = []
        for key in COLUMNS[1:]:
            page.click(".hh .c-%s [data-info]" % key)
            said.append(page.inner_text("#pop"))
            self.assertGreater(len(said[-1]), 30, key)
        for text in said[-2:]:
            self.assertIn("Example", text)
        page.keyboard.press("Escape")
        texts = said + [page.inner_text("#rosters")] + page.evaluate("[...document.querySelectorAll('#rosters [aria-label], #rosters [title]')].flatMap(e => [e.getAttribute('aria-label') || '', e.title])")
        page.set_viewport_size({"width": 390, "height": 844})
        page.click(".what-all")
        texts += [page.inner_text("#pop"), page.inner_text("#rosters")]
        for text in texts:
            self.assertNotRegex(text, AUCTION_WORDS)
        # Dollars only on our value.
        page.evaluate("document.querySelectorAll('.c-value,.t-value').forEach(e => e.remove())")
        self.assertNotIn("$", page.inner_text("#rosters"))
        self.assertNotIn("$", said[-1])

    # ------------------------------------------------------------------ 6
    def test_nothing_past_the_edge_or_on_top_of_a_neighbour(self):
        long = ["A Rather Long Team Name For One Phone %02d" % i for i in range(14)]
        long[3] = "Unbroken" * 8
        states = [play(14, slots=SUPER), play(12, 80, [(KEYS["RB"][3], 5, 3), (KEYS["WR"][3], 5, 40)])]
        # One team keeps the best players for late picks, the next one the worst for early ones: three digits both ways.
        best = [k for ps in ("RB", "WR") for k in KEYS[ps][:6]]
        poor = [k for ps in ("RB", "WR") for k in KEYS[ps][36:42]]
        states.append(play(12, None, [(k, 1, 15 - i) for i, k in enumerate(best[:11])] + [(k, 2, 1 + i) for i, k in enumerate(poor[:11])]))
        states.append(json.loads(json.dumps(play(12))))  # an ordinary draft in a $1,000 league: four digits of value
        for t in [states[3]["league"]] + states[3]["league"]["teams"]:
            t["budget"] = 1000
        for at, state in enumerate(states):
            for i, team in enumerate(state["league"]["teams"]):
                team["name"] = long[i]
            page = self.rosters(state)
            rows = self.agree(page)
            if at == 3:
                self.assertGreater(max(r["value"] for r in rows.values()), 999)
            if at == 2:
                self.assertGreater(min(rows[1]["ours"], rows[1]["cons"], rows[1]["value"]), 99)
                self.assertLess(min(rows[2]["ours"], rows[2]["cons"]), -99)
            for width in (1440, 1100, 900, 768, 390, 320):
                page.set_viewport_size({"width": width, "height": 844})
                self.assertEqual(page.evaluate(OVERLAPS), [], (at, width))
                self.assertEqual(page.evaluate("[...document.querySelectorAll('nav.tabs button')].filter(b => !b.hidden).filter(b => { const r = b.getBoundingClientRect(); return !r.width || r.left < 0 || r.right > innerWidth; }).length"), 0, width)
                clipped = page.evaluate("""[...document.querySelectorAll('.rt > :not(.c-name), .sl > :nth-child(n+3)')].filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.className + ' ' + e.textContent)""")
                self.assertEqual(clipped, [], (at, width))

    def test_names_are_escaped(self):
        state = make(4, live=6)
        state["league"]["teams"][1]["name"] = "<b id=x>Delta</b>"
        page = self.rosters(state)
        self.agree(page)
        self.assertEqual(page.locator("#x").count(), 0)


if __name__ == "__main__":
    unittest.main()
