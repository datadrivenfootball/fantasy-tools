"""The auction's Rosters and My roster screens (JEG-2291 part 3, JEG-2289).

1. The table: one row per team, every number checked against the picks and prices, our team on top.
2. A team's row, the total under its roster, Drafted's own sum and My roster always agree, after a sale,
   an edit, a delete and a keeper mark.
3. Sorting: every column both ways, from the mouse and the keyboard, with aria-sort.
4. My roster: the mockup's cards, and what the old page had.
5. Leagues: 32 teams, superflex, no sales, every spot filled, unequal money, over the limit; snake has none of it.
6. As drawn: nothing past the edge or on top of a neighbour; names escaped.
"""
from __future__ import annotations

import json
import unittest

from tests.draft_app_fixture import bundle
from tests import test_draft_drafted as drafted
from tests.test_draft_drafted import KEY, NAMES, SALES, state
from tests.test_draft_new_card import preview_script

SIZES = ((1300, 900), (1040, 800), (768, 900), (390, 844), (375, 700), (320, 700))
MORE = SALES + [["RB Player 02", 1, 9, 2], ["TE Player 05", 3, 2], ["K Player 01", 3, 4], ["WR Player 03", 3, 70, 2]]
COLUMNS = ["name", "filled", "left", "bid", "open", "bench", "ours", "cons"]
# What each team's numbers must be, worked out here from the picks, not from the page's code.
TRUTH = """() => { const a = DraftApp.app, s = a.state, L = s.league, size = Object.values(L.slots).reduce((x, y) => x + y, 0), P = a.model.prices;
  return L.teams.map((t, i) => { const mine = s.picks.filter(p => p[1] === i), spent = mine.reduce((n, p) => n + p[2], 0), open = size - mine.length;
    const gain = m => { const known = mine.filter(p => m[p[0]] != null); return mine.length && !known.length ? null : known.reduce((n, p) => n + Math.round(m[p[0]]) - p[2], 0); };
    return { name: i === s.me ? 'You' : t.name, filled: mine.length + ' of ' + size, left: t.budget - spent, bid: open > 0 ? Math.max(0, t.budget - spent - (open - 1) * L.minBid) : 0, ours: gain(P.ours), cons: gain(P.market), spent }; }); }"""
NUM = "const num = e => e.textContent === '\u2013' ? null : Number(e.textContent.replace('\u2212', '-').replace(/[$+]/g, ''));"
ROWS = "() => { " + NUM + """ return [...document.querySelectorAll('.rt[data-team]')].map(r => { const q = c => r.querySelector('.c-' + c), bold = c => num(q(c).querySelector('b') || q(c).lastChild);
  const words = c => { const e = q(c).cloneNode(true); e.querySelectorAll('.short,.long').forEach(x => x.remove()); return e.textContent; };
  return { team: Number(r.dataset.team), name: q('name').textContent, filled: q('filled').textContent, left: num(q('left')), bid: num(q('bid')), open: words('open'), bench: words('bench'), ours: bold('ours'), cons: bold('cons') }; }); }"""
TOTALS = "() => { " + NUM + """ return [...document.querySelectorAll('[data-roster]')].map(r => { const q = c => r.querySelector('.t-' + c), text = c => q(c) ? q(c).textContent : '';
  const sums = [3, 4, 5].map(n => { const all = [...r.querySelectorAll('.sl[data-key] > :nth-child(' + n + ')')].map(num), known = all.filter(v => v !== null); return all.length && !known.length ? null : known.reduce((a, v) => a + v, 0); });
  return { team: Number(r.dataset.roster), name: r.querySelector('h3').textContent, filled: text('filled'), left: num(q('left')), bid: num(q('bid')), open: text('open') || 'Set', bench: text('bench'), ours: num(q('ours')), cons: num(q('cons')), sums }; }); }"""
OVERLAPS = """() => { const out = [], hit = (a, b) => a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1;
  if (document.documentElement.scrollWidth > innerWidth) out.push('page is wider than the screen');
  document.querySelectorAll('#app *').forEach(e => { const r = e.getBoundingClientRect(); if (r.width && r.right > innerWidth + 1) out.push('past the edge: ' + e.className); });
  document.querySelectorAll('.rt,.sl,.mr,.kv,.tb dl').forEach(r => { const c = [...r.children].flatMap(e => e.matches('[role=columnheader],.hh>span') ? [...e.childNodes] : [e]).map(e => {
      const g = document.createRange(); g.selectNodeContents(e); const box = e.nodeType === 1 && getComputedStyle(e).overflow !== 'visible' ? e.getBoundingClientRect() : g.getBoundingClientRect(); return [e.textContent, box]; }).filter(x => x[1].width);
    c.forEach((a, i) => c.slice(i + 1).forEach(b => { if (hit(a[1], b[1])) out.push(a[0] + ' over ' + b[0]); })); });
  return out; }"""


class RostersPage(unittest.TestCase):
    setUpClass = classmethod(drafted.DraftedPage.setUpClass.__func__)
    tearDownClass = classmethod(drafted.DraftedPage.tearDownClass.__func__)
    open_page = drafted.DraftedPage.open_page
    type_over = drafted.DraftedPage.type_over

    def rosters(self, picks=MORE, more=None, key="t", script=None, **size):
        page = self.open_page(script or preview_script(", state: " + json.dumps(state(picks, **(more or {})))), **size)
        page.keyboard.press(key)
        page.wait_for_selector("#rosters" if key == "t" else "#mine")
        self.addCleanup(lambda: self.assertEqual(self.errors, []))
        return page

    def agree(self, page):
        """Every row is right, and says what the total under that roster says. Returns the rows by team."""
        page.wait_for_timeout(30)  # an edit is saved a moment after its cell is left
        if not page.is_visible("#rosters"):
            page.evaluate("document.activeElement.blur()")
        page.keyboard.press("t")
        truth, rows, totals = page.evaluate(TRUTH), page.evaluate(ROWS), page.evaluate(TOTALS)
        self.assertEqual([r["team"] for r in rows], [t["team"] for t in totals], "rosters run in the table's order")
        self.assertEqual(sorted(r["team"] for r in rows), list(range(len(truth))))
        for row, total in zip(rows, totals):
            want = truth[row["team"]]
            self.assertEqual({k: row[k] for k in want if k != "spent"}, {k: v for k, v in want.items() if k != "spent"})
            self.assertEqual(total.pop("sums"), [want["spent"], want["ours"], want["cons"]], "players listed do not add up to the total")
            self.assertEqual(row, total)
        return {r["team"]: r for r in rows}

    # ------------------------------------------------------------------ 1, 2
    def test_row_and_total_agree_through_every_change(self):
        page = self.rosters()
        before = self.agree(page)
        self.assertEqual(before[1]["bench"], "RB")
        self.assertEqual((before[1]["filled"], before[1]["open"]), ("2 of 5", "QB, WR"))
        page.evaluate("k => { DraftApp.select(k); DraftApp.setBid('6'); DraftApp.sell(2); }", KEY["TE Player 02"])  # a sale
        after = self.agree(page)
        self.assertEqual((after[2]["left"], after[2]["bench"]), (before[2]["left"] - 6, "TE"))
        page.keyboard.press("z")
        self.type_over(page, "#dc-" + KEY["WR Player 01"], "33")  # an edit
        self.assertEqual(self.agree(page)[2]["ours"], after[2]["ours"] + 7)
        page.keyboard.press("z")
        self.type_over(page, "#dt-" + KEY["TE Player 05"], "you")  # to another team
        moved = self.agree(page)
        self.assertEqual((moved[3]["filled"], moved[0]["filled"]), ("2 of 5", "2 of 5"))
        page.keyboard.press("z")
        page.click("#dx-" + KEY["RB Player 01"]); page.keyboard.press("Enter")  # a delete
        self.assertEqual(self.agree(page)[1]["filled"], "1 of 5")
        page.keyboard.press("z")
        kept = page.evaluate("DraftApp.app.state.picks.filter(DraftCore.isKeeper).length")
        page.click("#dk-" + KEY["WR Player 01"])  # a keeper counts like a sale
        rows = self.agree(page)
        self.assertEqual(page.evaluate("DraftApp.app.state.picks.filter(DraftCore.isKeeper).length"), kept + 1)
        self.assertEqual(rows[2]["left"], 100 - 33 - 6)

    def test_drafted_and_my_roster_show_the_same_value_gained(self):
        page = self.rosters()
        rows = self.agree(page)
        shown = lambda n: "\u2013" if n is None else "0" if n == 0 else ("+" if n > 0 else "\u2212") + str(abs(n))
        for team, name in enumerate(["you", "bravo", "charlie", "delta"]):
            page.keyboard.press("z")
            page.fill("#show-tm", name); page.keyboard.press("Enter"); page.keyboard.press("Escape")
            text = page.inner_text("#drafted-sum")
            self.assertIn("vs ours %s \u00b7 vs consensus %s" % (shown(rows[team]["ours"]), shown(rows[team]["cons"])), text)
            page.evaluate("document.activeElement.blur()")
        page.keyboard.press("r")
        self.assertEqual([page.inner_text("#" + i) for i in ("r-ours", "r-cons", "r-left", "r-max", "r-open")],
                         [shown(rows[0]["ours"]), shown(rows[0]["cons"]), "$%d" % rows[0]["left"], "$%d" % rows[0]["bid"], rows[0]["open"]])

    def test_a_missing_value_is_never_a_zero(self):
        page = self.rosters([["RB Player 01", 1, 60], ["K Player 02", 1, 3], ["K Player 01", 0, 4]])
        self.assertEqual([page.inner_text("[data-roster='%d'] .t-ours" % t) for t in (0, 2)], ["\u2013", "0"])  # only a kicker; nobody
        self.assertEqual(page.inner_text(".rt.me .c-ours"), "\u2013")
        self.assertIn("1 with no value of ours", page.inner_text("[data-roster='0'] .t-out"))
        self.assertIn("1 with no value of ours", page.inner_text("[data-roster='1'] .t-out"))
        self.assertRegex(page.inner_text("[data-roster='1'] .t-ours"), r"^[+\u2212]?\d+$")
        self.assertEqual(page.locator("[data-roster='2'] .t-out").count(), 0)
        self.assertIn("You have no rank by our prices yet", page.inner_text("#rosters .say"))
        page.keyboard.press("r")
        self.assertEqual(page.inner_text("#r-ours"), "\u2013")
        self.assertIn("1 with no value of ours", page.inner_text("#r-out"))

    def test_no_price_below_the_minimum_bid(self):
        # Three teams far over their limit: the room has less money than open spots.
        page = self.rosters([["WR Player 01", 1, 99, True], ["RB Player 02", 2, 99, True], ["RB Player 03", 3, 99, True], ["RB Player 01", 0, 99, True]])
        self.assertLess(page.evaluate("DraftApp.app.calc.board.inflation.market.factor"), 0)
        page.keyboard.press("b")
        page.click("#rows .nom-row-btn >> nth=0")
        self.assertNotRegex(page.inner_text("#block") + page.inner_text("#rows"), r"\$?[-\u2212]\$?\d")

    def test_a_team_with_no_total_sorts_last_both_ways(self):
        page = self.rosters([["RB Player 01", 1, 60], ["K Player 01", 3, 4]])
        order = lambda: page.evaluate("[...document.querySelectorAll('.rt[data-team]')].map(r => Number(r.dataset.team))")
        for _ in range(2):
            self.assertEqual((order()[0], order()[-1]), (0, 3))
            page.click("#sort-ours")

    def test_the_sentence_ranks_us(self):
        for us in (0, 1):  # in the sample, our team 0 has no player with a consensus value
            page = self.rosters(more={"me": us})
            truth, parts = page.evaluate(TRUTH), []
            for k, by in (("ours", "by our prices"), ("cons", "by consensus")):
                mine = truth[us][k]
                place = 1 + sum(t[k] is not None and mine is not None and t[k] > mine for t in truth)
                parts.append("have no rank %s yet" % by if mine is None else "rank %s %s (%s$%d)" % (page.evaluate("n => DraftRosters.ordinal(n)", place), by, "\u2212" if mine < 0 else "+", abs(mine)))
            if None not in (truth[us]["ours"], truth[us]["cons"]):
                parts[1] = parts[1].replace("rank ", "")
            self.assertEqual(page.inner_text("#rosters .say"), "You %s and %s." % tuple(parts))
        self.assertIsNotNone(truth[1]["cons"])
        self.assertEqual(page.evaluate("[1, 2, 3, 4, 11, 12, 13, 21, 22, 32].map(DraftRosters.ordinal).join(' ')"), "1st 2nd 3rd 4th 11th 12th 13th 21st 22nd 32nd")

    # ------------------------------------------------------------------ 3
    def test_every_column_sorts_both_ways_with_us_on_top(self):
        page = self.rosters(more={"me": 2})
        first = {"name": "ascending"}
        size = lambda text: 0 if text in ("Set", "") else sum(int(p.split("\u00d7")[1]) if "\u00d7" in p else 1 for p in text.split(", "))
        measure = {"name": lambda r: r["name"].lower().lstrip("<b>"), "filled": lambda r: int(r["filled"].split()[0]), "open": lambda r: size(r["open"]), "bench": lambda r: size(r["bench"])}
        self.assertEqual(page.evaluate("[...document.querySelectorAll('[data-sort]')].map(b => b.dataset.sort)"), COLUMNS)
        self.assertEqual(page.get_attribute(".hh .c-ours", "aria-sort"), "descending")
        page.click("#sort-name"); page.click("#sort-name")  # leave the default, so each column below starts fresh
        for key in COLUMNS[1:] + ["name"]:
            seen = []
            for _ in range(2):
                page.click("#sort-" + key)
                state_now = page.evaluate("[...document.querySelectorAll('[role=columnheader]')].map(h => h.getAttribute('aria-sort'))")
                self.assertEqual([s for i, s in enumerate(state_now) if COLUMNS[i] != key], ["none"] * 7)
                way = state_now[COLUMNS.index(key)]
                seen.append(way)
                rows = page.evaluate(ROWS)
                self.assertEqual((rows[0]["team"], rows[0]["name"]), (2, "You"), key)
                got = [measure.get(key, lambda r: r[key])(r) for r in rows[1:]]
                known = [v for v in got if v is not None]  # a team with no total is last, whichever way it runs
                self.assertEqual(got, sorted(known, reverse=way == "descending") + [None] * (len(got) - len(known)), (key, way))
                self.assertEqual(page.evaluate("document.activeElement.id"), "sort-" + key)
                self.agree(page)
            self.assertEqual(seen, ["ascending", "descending"] if key in first else ["descending", "ascending"])

    def test_sorting_from_the_keyboard(self):
        page = self.rosters()
        page.focus("#sort-left")
        page.keyboard.press("Enter")
        self.assertEqual(page.get_attribute(".hh .c-left", "aria-sort"), "descending")
        page.keyboard.press("Space")
        self.assertEqual((page.get_attribute(".hh .c-left", "aria-sort"), page.evaluate("document.activeElement.id")), ("ascending", "sort-left"))
        tree = page.evaluate("[...document.querySelectorAll('.teams > [role=row]')].map(r => [...r.children].map(c => c.getAttribute('role')).join())")
        self.assertEqual(set(tree[1:]), {"rowheader" + ",cell" * 7})
        self.assertEqual(tree[0], ",".join(["columnheader"] * 8))

    def test_an_explainer_beside_every_value(self):
        page = self.rosters()
        for key in COLUMNS[1:]:
            page.click(".hh .c-%s [data-info]" % key)
            self.assertGreater(len(page.inner_text("#pop")), 30, key)
        self.assertIn("consensus values", page.inner_text("#pop"))
        page.keyboard.press("b")
        self.assertFalse(page.is_visible("#pop"), "the explainer outlived its screen")
        page.keyboard.press("r")
        for name in ("Left", "Most you can bid", "By our prices", "By consensus", "Paid", "Ours", "Cons."):
            self.assertEqual(page.locator("#mine :is(dt, .hh > span)", has_text=name).locator("[data-info]").count(), 1, name)

    # ------------------------------------------------------------------ 4
    def test_my_roster(self):
        page = self.rosters([["RB Player 01", 0, 40], ["RB Player 02", 0, 12, 2], ["K Player 01", 0, 3]], key="r")
        got = page.evaluate("""() => { const a = DraftApp.app, P = a.model.prices, k = a.state.picks[0][0], p = a.model.players[k], r = document.querySelector('.mr[data-key="' + k + '"]');
          return { cells: [...r.children].slice(2).map(e => e.textContent), want: [P.ours[k], P.market[k]].map(v => Math.round(v) - 40), text: r.textContent, team: p.team, bye: p.bye, ddf: a.model.values[k].toFixed(1),
            slots: [...document.querySelectorAll('#r-slots .mr')].map(e => [e.dataset.slot, !!e.dataset.key]) }; }""")
        signed = ["%s%d" % ("+" if d > 0 else "\u2212" if d < 0 else "", abs(d)) for d in got["want"]]
        self.assertEqual(got["cells"], ["$40"] + signed)
        for part in ("RB " + got["team"], "bye %d" % got["bye"], "DDF " + got["ddf"]):
            self.assertIn(part, got["text"])
        self.assertEqual(got["slots"], [["QB", False], ["RB", True], ["WR", False], ["K", True], ["BN", True]])
        kicker = page.evaluate("[...document.querySelectorAll('.mr[data-slot=K] > *')].map(e => e.textContent)")
        self.assertEqual(kicker[2:], ["$3", "\u2013", "\u2013"])
        self.assertEqual([page.inner_text("#" + i) for i in ("r-left", "r-max", "r-spots", "r-average", "r-spent", "r-open")],
                         ["$45", "$44", "2", "$23", "$43 of $55", "QB, WR"])
        self.assertTrue(page.is_visible("#r-share"))
        self.assertNotIn("Plan", page.inner_text("#mine"))  # the planner is not approved

    def test_bye_weeks(self):
        data = bundle()
        for p in data["players"]:
            p["bye"] = 7
        script = preview_script(", state: " + json.dumps(state([["RB Player 01", 0, 9], ["WR Player 01", 0, 9]]))).replace(json.dumps(bundle()), json.dumps(data))
        page = self.rosters(script=script, key="r")
        self.assertEqual(page.inner_text("#r-byes"), "Week 7: RB Player 01 and WR Player 01 are both off.")
        page.evaluate("k => { DraftApp.select(k); DraftApp.setBid('1'); DraftApp.sell(0); }", KEY["QB Player 01"])
        self.assertRegex(page.inner_text("#r-byes"), r"^Week 7: .+, .+ and .+ are all off\.$")

    # ------------------------------------------------------------------ 5
    def big_league(self, full):
        slots = {"QB": 1, "RB": 1, "WR": 1, "TE": 1, "FLEX": 0, "SUPERFLEX": 1, "K": 0, "DST": 0, "BN": 1}
        names = ["A Rather Long Team Name For One Phone %02d" % i for i in range(32)]
        picks = [[KEY["%s Player %02d" % (pos, 1 + i + 32 * turn)], i, 3 + i % 5] for turn, group in enumerate((("QB", "RB", "WR", "TE"), ("RB", "WR"))) for pos in group for i in range(32)]
        league = {"name": "Big", "budget": 100, "minBid": 1, "slots": slots, "teams": [{"name": n, "budget": 100} for n in names]}
        return state(picks if full else picks[:40], league=league)

    def test_a_32_team_superflex_league_filling_up_and_full(self):
        for full in (False, True):
            page = self.rosters(script=preview_script(", state: " + json.dumps(self.big_league(full))))
            rows = self.agree(page)
            self.assertEqual(len(rows), 32)
            if full:
                self.assertEqual({(r["filled"], r["bid"], r["open"]) for r in rows.values()}, {("6 of 6", 0, "Set")})
                self.assertLessEqual({r["bench"] for r in rows.values()}, {"RB", "WR"})
                self.assertNotIn("Still open", page.inner_text("#rosters"))
            else:
                self.assertEqual(rows[31]["open"], "RB, WR, TE, S-FLEX")
            for w, h in SIZES:
                page.set_viewport_size({"width": w, "height": h})
                self.assertEqual(page.evaluate(OVERLAPS), [], (full, w))

    def test_before_any_sale(self):
        page = self.rosters([])
        rows = self.agree(page)
        self.assertEqual(page.inner_text("#rosters .say"), "No sales yet. Every team starts even.")
        self.assertEqual({r["ours"] for r in rows.values()}, {0})
        self.assertEqual(page.locator("[data-roster] .sl[data-key]").count(), 0)
        page.keyboard.press("r")
        self.assertEqual((page.inner_text("#r-share"), page.inner_text("#r-spent")), ("\u2013", "$0 of $0"))

    def test_unequal_money_and_a_team_over_its_limit(self):
        league = state([])["league"]
        league["teams"][1]["budget"] = 50
        page = self.rosters([["RB Player 01", 1, 60, True]], more={"league": league})
        rows = self.agree(page)
        self.assertEqual((rows[1]["left"], rows[1]["bid"], rows[2]["left"]), (-10, 0, 100))
        self.assertIn("\u2212$10", page.inner_text(".rt[data-team='1']"))

    def test_a_player_with_no_spot_is_listed_and_counted_in_value_only(self):
        page = self.rosters([["RB Player 0%d" % n, 1, 5] for n in (1, 2, 3)])
        self.assertEqual(page.locator("[data-roster='1'] .sl[data-slot=OVER]").inner_text().split()[0], "Extra")
        row = [r for r in page.evaluate(ROWS) if r["team"] == 1][0]
        self.assertEqual((row["filled"], row["left"], row["bid"]), ("2 of 5", 85, 83))  # three spots still to fill
        self.assertEqual(row["ours"], page.evaluate(TRUTH)[1]["ours"])

    def test_another_league_leaves_nothing_behind(self):
        page = self.rosters()
        page.click(".hh .c-bid [data-info]")
        page.evaluate("async s => DraftApp.openLink('#s=' + await DraftCore.encodeState(s))", state(SALES, names=["Us", "Xray", "Yankee", "Zulu"]))
        self.assertFalse(page.is_visible("#pop"))
        self.agree(page)
        self.assertNotIn("Bravo", page.inner_text("#rosters"))

    def test_a_snake_draft_has_no_rosters_screen(self):
        page = self.rosters()
        tabs = lambda: page.evaluate("[...document.querySelectorAll('nav [data-view]')].filter(b => !b.hidden).map(b => b.dataset.view)")
        self.assertEqual(tabs(), ["board", "sold", "rosters", "roster", "setup", "values"])
        snake = state([["RB Player 01", 0, 0]], snake={"draftType": "snake", "draftOrder": [0, 1, 2, 3], "thirdRoundReversal": False})
        page.evaluate("async s => DraftApp.openLink('#s=' + await DraftCore.encodeState(s))", snake)
        self.assertEqual(tabs(), ["board", "roster", "sold", "setup", "values"])
        self.assertEqual((page.get_attribute("#app", "data-view"), page.is_visible("[data-view=rosters]")), ("board", False))
        page.keyboard.press("t")
        self.assertEqual(page.get_attribute("#app", "data-view"), "board")
        page.keyboard.press("r")
        self.assertEqual((page.locator("#mine").count(), page.locator("#r-slots .slot").count()), (0, 5))

    # ------------------------------------------------------------------ 6
    def test_names_are_escaped(self):
        page = self.rosters()
        self.assertEqual(page.evaluate("[...document.querySelectorAll('.rt .c-name')].slice(1).map(e => e.textContent).sort()"), sorted(["You"] + NAMES[1:]))
        self.assertEqual(page.locator("#rosters .c-name b, #rosters h3 b").count(), 0)
        league = state([])["league"]
        league["teams"][0]["name"] = "<i>Us</i>"
        page = self.rosters(more={"league": league}, key="r")
        self.assertIn("<i>Us</i>", page.inner_text("#mine h3"))

    def test_nothing_past_the_edge_or_on_top_of_a_neighbour(self):
        for w, h in SIZES:
            for key in ("t", "r"):
                page = self.rosters(MORE + [["RB Player 09", 0, 12], ["RB Player 10", 0, 11]], key=key, width=w, height=h)
                self.assertEqual(page.evaluate(OVERLAPS), [], (w, key))
                self.assertLessEqual(page.evaluate("(n => n.scrollWidth - n.clientWidth)(document.querySelector('nav.tabs'))"), 0, f"a tab is cut off at {w}")
                page.click("[data-info]:visible")
                self.assertTrue(page.is_visible("#pop"))

    def test_bars_match_the_numbers(self):
        page = self.rosters()
        bars = page.evaluate("() => { " + NUM + """ return [...document.querySelectorAll('.rt .dv')].map(d => { const w = s => { const e = d.querySelector(s + ' > span'); return e ? e.getBoundingClientRect().width / e.parentNode.clientWidth : 0; };
          return [num(d.querySelector('b') || d.lastChild), w('.up-side') - w('.dn-side')]; }); }""")
        most = max(abs(n or 0) for n, _ in bars)
        for n, width in bars:
            self.assertAlmostEqual(width, (n or 0) / most,  # no total, no bar
                                   delta=0.03)


if __name__ == "__main__":
    unittest.main()
