"""More league settings in the draft tool (JEG-2305): RB/WR and WR/TE flex, IR, points per carry, and settings kept but not priced.

The math is in draft_flex_slots.js and draft_extra_scoring.js; here they run on the page's test players, and Setup and the
screens that show slots are checked in a browser.
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests import test_draft_snake_board_render as board
from tests.draft_app_fixture import bundle
from tests.test_draft_drafted import KEY
from tests.test_draft_snake_keepers import make
from tests.test_draft_teams_paste import AUCTION_WORDS, WIDE

ROOT = Path(__file__).resolve().parents[1]


SLOTS = {"QB": 1, "RB": 1, "WR": 1, "TE": 0, "FLEX": 0, "SUPERFLEX": 0, "K": 0, "DST": 0, "BN": 2}
EXTRA = {"rush_att": 0.2, "pass_fd": 1, "rush_fd": 1, "rec_fd": 1, "pass_300": 3, "rush_100": 3, "rec_100": 3, "two_pt": 2, "bonus_rec_te": 0.5}
SCORING = {"pass_yds": 0.04, "pass_tds": 4, "ints": -2, "rush_yds": 0.1, "rush_tds": 6, "rec": 0.5, "rec_yds": 0.1, "rec_tds": 6, "fum_lost": -2}
NUMBERS = "() => JSON.stringify([DraftApp.app.model.prices, DraftApp.app.model.values, DraftApp.app.calc.board.rows, DraftApp.app.calc.board.maxBids])"


def node(test, script):
    exe = shutil.which("node")
    if not exe:
        test.skipTest("node not found")
    with tempfile.TemporaryDirectory() as tmp:
        players = Path(tmp) / "players.json"
        players.write_text(json.dumps(bundle()))
        return subprocess.run([exe, script, str(players)], capture_output=True, text=True, cwd=ROOT)


class Math(unittest.TestCase):
    def test_flex_slots_and_ir(self):
        res = node(self, "tests/draft_flex_slots.js")
        self.assertEqual((res.returncode, res.stdout.strip()), (0, "flex slots ok"), res.stderr[-3000:])

    def test_points_per_carry_kept_settings_and_importers(self):
        res = node(self, "tests/draft_extra_scoring.js")
        self.assertEqual((res.returncode, res.stdout.strip()), (0, "extra scoring ok"), res.stderr[-3000:])


SIM = """
import { simulate, POLICIES } from './tools/draft_sim.mjs';
const players = {}, ours = {}, market = {}, values = {};
let n = 0;
for (const [pos, count, top] of [['QB', 30, 40], ['RB', 70, 60], ['WR', 90, 58], ['TE', 45, 35]]) {
  for (let i = 0; i < count; i += 1) {
    const k = String(1000 + (n += 1)), v = Math.max(0, top * Math.pow(0.93, i) - 1);
    players[k] = { pos, name: pos + i };
    if (v > 0.5) { ours[k] = 1 + v; market[k] = 1 + v * (i % 3 ? 1.05 : 0.9); values[k] = v; }
  }
}
const prices = { players, ours, market, platform: market, values, source: Object.fromEntries(Object.keys(ours).map(k => [k, 'proj'])) };
const slots = { QB: 1, RB: 2, WR: 1, TE: 1, FLEX: 0, RBWR: 2, WRTE: 1, K: 1, DST: 1, BN: 0 }, out = [];
for (const policy of [POLICIES.find(p => p.name === 'B'), { name: 'p', rule: 'plan', factor: 'personal', benchWeight: 1 }]) for (const draft of [0, 1, 2]) {
  const r = simulate({ prices, league: { teams: 12, budget: 200, minBid: 1, slots }, policy, draft, seed: 7 });
  const mine = r.saleLog.filter(s => s.mine).map(s => players[s.key].pos);
  out.push([r.filled, r.saleLog.length, mine.filter(p => p === 'QB').length, mine.filter(p => p === 'RB').length <= 4, mine.filter(p => p === 'TE').length <= 2,
    Math.abs(r.starterValue - r.saleLog.filter(s => s.mine).reduce((t, s) => t + (values[s.key] || 0), 0)) < 1e-9]);
}
process.stdout.write(JSON.stringify(out));
"""


class Simulator(unittest.TestCase):
    def test_every_team_fills_its_flex_slots_with_players_who_start(self):
        exe = shutil.which("node")
        if not exe:
            self.skipTest("node not found")
        res = subprocess.run([exe, "--input-type=module", "-e", SIM], capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(res.returncode, 0, res.stderr[-2000:])
        self.assertEqual(json.loads(res.stdout), [[True, 96, 1, True, True, True]] * 6)  # no bench: 8 starters each, all counted


def auction(picks=(), slots=None, scoring=None, **league):
    return {"v": 1, "me": 0, "overrides": {}, "picks": [[KEY[p[0]], *p[1:]] for p in picks],
            "league": {"name": "L", "budget": 100, "minBid": 1, "slots": {**SLOTS, **(slots or {})}, "scoring": {**SCORING, **(scoring or {})},
                       "teams": [{"name": "Team %d" % (i + 1), "budget": 100} for i in range(4)], **league}}


class Screens(unittest.TestCase):
    setUpClass = classmethod(board.SnakeBoardPage.setUpClass.__func__)
    tearDownClass = classmethod(board.SnakeBoardPage.tearDownClass.__func__)
    open = board.SnakeBoardPage.open
    state = board.SnakeBoardPage.state
    saved = board.SnakeBoardPage.saved

    def view(self, page, name):
        page.evaluate("document.activeElement.blur()")
        page.click("nav [data-view=%s]" % name)

    def tag(self, page, key):
        return page.inner_text("label:has(#set-%s) span" % key)

    def test_settings_fit_and_say_what_is_not_in_our_values(self):
        every = {"slot." + k: "imported" for k in ("RBWR", "WRTE", "IR")} | {"scoring." + k: "imported" for k in [*EXTRA, *SCORING]}
        for snake in (False, True):
            for width in (390, 1366):
                with self.subTest(snake=snake, width=width):
                    st = auction(slots={"RBWR": 1, "WRTE": 1, "IR": 2}, scoring=EXTRA, provenance=every)
                    if snake:
                        st = make(4)
                        st["league"].update(slots={**SLOTS, "RBWR": 1, "WRTE": 1, "IR": 2}, scoring={**SCORING, **EXTRA}, provenance=every)
                    page = self.open(state=st, width=width)
                    self.view(page, "setup")
                    self.assertEqual(page.evaluate(WIDE), [])
                    cut = page.evaluate("() => [...document.querySelectorAll('#settings label')].filter(e => e.scrollWidth > e.clientWidth + 1 || e.querySelector('input,select').clientWidth < 50).map(e => e.innerText)")
                    self.assertEqual(cut, [])
                    for key in ("pass_fd", "rush_fd", "rec_fd", "pass_300", "rush_100", "rec_100", "two_pt"):
                        self.assertIn("(not in our values yet)", self.tag(page, key))
                    for key in ("RBWR", "bonus_rec_te", "rush_yds", "IR"):
                        self.assertNotIn("not in", self.tag(page, key))
                    # The test players have no carries, as the live view until it has the column.
                    self.assertIn("(not in our values yet)", self.tag(page, "rush_att"))
                    self.assertIn("don\u2019t list carries yet", page.inner_text("#carry-note"))
                    self.assertIn("never count as spots to draft", page.inner_text("#ir-note"))
                    if snake:
                        self.assertIsNone(AUCTION_WORDS.search(page.inner_text("#settings")))

    def test_tight_ends_carries_are_named_when_the_rest_are_projected(self):
        page = self.open(state=auction())
        self.view(page, "setup")
        page.evaluate("DraftApp.app.bundle.players.forEach(p => { if (p.pos !== 'TE' && p.proj) p.proj.rush_att = p.proj.rush_yds / 4; })")
        self.assertEqual(page.locator("#carry-note").count(), 0)
        before = page.evaluate("DraftApp.app.model.prices.ours[%s]" % json.dumps(KEY["RB Player 05"]))
        page.fill("#set-rush_att", "0.25")
        page.keyboard.press("Tab")
        page.wait_for_selector("#carry-note")
        self.assertEqual(page.inner_text("#carry-note"), "Our projections have no carries for tight ends, so their values leave points per carry out.")
        self.assertNotIn("not in", self.tag(page, "rush_att"))
        self.assertGreater(page.evaluate("DraftApp.app.model.prices.ours[%s]" % json.dumps(KEY["RB Player 05"])), before)
        # One back without carries is marked in the price list; tight ends are not, one by one.
        page.evaluate("k => { delete DraftApp.app.bundle.players.find(p => p.key === k).proj.rush_att; }", KEY["RB Player 05"])
        page.fill("#set-rush_att", "0.2")
        page.keyboard.press("Tab")
        page.wait_for_timeout(50)
        self.view(page, "values")
        self.assertEqual(page.evaluate("[...document.querySelectorAll('[data-carries]')].map(e => e.closest('tr').dataset.key)"), [KEY["RB Player 05"]])

    def test_edits_are_kept_and_the_focus_lands_where_it_was_going(self):
        for width in (390, 1366):
            page = self.open(state=auction(), width=width)
            self.view(page, "setup")
            first = page.evaluate(NUMBERS)
            for field, value, lands in (("pass_300", "3", "set-rush_yds"), ("two_pt", "2", None), ("IR", "2", "set-pass_yds")):
                page.fill("#set-" + field, value)
                page.keyboard.press("Tab")
                page.wait_for_timeout(50)
                self.assertEqual(page.input_value("#set-" + field), value)
                if lands:
                    self.assertEqual(page.evaluate("document.activeElement.id"), lands)
            self.assertEqual(page.evaluate(NUMBERS), first)  # none of them moves a number
            page.fill("#set-RBWR", "1")
            page.click("#set-WRTE")  # the press that leaves the field keeps the field it lands on
            page.wait_for_timeout(50)
            self.assertEqual(page.evaluate("document.activeElement.id"), "set-WRTE")
            self.assertNotEqual(page.evaluate(NUMBERS), first)
            page.fill("#set-pass_yds", "20")
            page.keyboard.press("Tab")
            page.wait_for_timeout(50)
            league = self.saved(page)["league"]
            self.assertEqual((league["slots"]["RBWR"], league["slots"]["IR"], league["scoring"]["pass_300"], league["scoring"]["two_pt"]), (1, 2, 3, 2))
            self.assertAlmostEqual(league["scoring"]["pass_yds"], 0.05)
            self.assertEqual(league["provenance"], {k: "edited" for k in ("slot.RBWR", "slot.IR", "scoring.pass_300", "scoring.two_pt", "scoring.pass_yds")})
            page.fill("#set-IR", "0")
            page.keyboard.press("Tab")
            page.wait_for_timeout(50)
            self.assertNotIn("IR", self.saved(page)["league"]["slots"])

    def test_slots_on_every_screen(self):
        # Team 1 has a receiver in its own spot and one in RB/WR or WR/TE, whichever leaves more room.
        st = auction([["WR Player 01", 0, 30], ["WR Player 02", 0, 20], ["RB Player 02", 1, 20]], slots={"RBWR": 1, "WRTE": 1, "IR": 2})
        for width in (390, 1366):
            page = self.open(state=st, width=width)
            self.view(page, "rosters")
            self.assertEqual(page.evaluate(WIDE), [])
            row = page.inner_text(".teams [data-team='0']")
            self.assertIn("2 of 7", row)
            self.assertIn("WR/TE", row)
            self.assertNotIn("RB/WR", row)
            self.view(page, "roster")
            self.assertEqual(page.inner_text("#r-ir"), "2")
            self.assertEqual(page.inner_text("#r-spots"), "5")
            page.evaluate("k => DraftApp.app.sel = k", KEY["TE Player 01"])
            self.view(page, "board")
            self.assertEqual(page.inner_text("#why"), "He would fill your WR/TE spot.")

    def test_a_starter_who_can_move_makes_room(self):
        st = auction([["RB Player 01", 0, 30], ["WR Player 01", 0, 20], ["WR Player 02", 0, 10]], slots={"RBWR": 1, "WRTE": 1})
        page = self.open(state=st)
        page.evaluate("k => DraftApp.app.sel = k", KEY["RB Player 03"])
        self.view(page, "board")
        self.assertEqual(page.inner_text("#why"), "He would start for you: a starter you have can move to your open WR/TE spot.")


if __name__ == "__main__":
    unittest.main()
