"""League tendencies on the draft page (JEG-1838): app/draft/index.html in headless Chromium.

Gates covered here:
1. No past auction: the board (block card, rows) and the saved link are byte-identical to the page with the
   tendencies script not loaded at all.
2. Setup section 5 reads the real USO XVIII Yahoo paste: the heat table shows every band with past sales, the share
   still from history is 100% before any sale, and the board card shows the league-history note with the room's
   expected price; a sale at the position lowers the share from history; the link reopens with the history; removing
   it brings the board back to the no-history card; reading a league's settings keeps the history; 40 sales with
   history loaded; each recompute within tight speed limits (JEG-2346): median and p90 must stay
   below the limits in tests/draft_speed.py; one slow outlier (up to ~480 ms) is tolerated.
3. No horizontal scroll at 375 px with the table drawn.
4. Setup says what is done with keepers and K/DEF, and the read summary counts a kept K/DEF once (JEG-2206).
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import serve
from tests.draft_speed import check_speed, CALIB_SETUP_JS, CALIB_RUN_JS
from tests.test_draft_app_render import PAGE, preview_script

ROOT = Path(__file__).resolve().parents[1]
USO_RAW = (ROOT / "tests" / "fixtures" / "draft_auction_paste" / "uso_xviii_2026_raw.txt").read_text()

BOARD_JS = """() => ({ block: document.querySelector('#block').innerHTML, rows: document.querySelector('#rows').innerHTML,
  state: JSON.stringify(DraftApp.app.state) })"""


class TendenciesPage(unittest.TestCase):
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
        except Exception as exc:  # no browser on this machine
            cls._pwcm.__exit__(None, None, None)
            cls._server.__exit__(None, None, None)
            raise _render_env.unavailable(f"chromium could not start: {exc}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pwcm.__exit__(None, None, None)
        cls._server.__exit__(None, None, None)

    def open(self, width=1280, fragment="", without_tendencies=False):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        self.addCleanup(lambda: self.assertEqual(errors, []))
        page.on("dialog", lambda d: d.accept())
        if without_tendencies:
            page.route("**/draft-tendencies.js", lambda route: route.fulfill(status=200, content_type="text/javascript", body=""))
        page.add_init_script(preview_script())
        page.goto(self.base.rstrip("/") + "/" + PAGE + fragment)
        page.wait_for_function("() => window.DraftApp && DraftApp.app.calc && document.querySelector('#app[data-view]')")
        return page

    def sell_first(self, page, pos, price, team_letter="B"):
        """Sell the top available player at pos for price to a team, by keyboard."""
        key = page.evaluate("(pos) => DraftApp.app.calc.derived.available.find(k => DraftApp.app.model.pos[k] === pos)", pos)
        name = page.evaluate("(k) => DraftApp.app.model.players[k].name", key)
        page.keyboard.press("/")
        page.keyboard.type(name)
        page.keyboard.press("Enter")
        # S + team-letter removed in JEG-2291; use DraftApp API
        team_idx = ord(team_letter.lower()) - ord("a")
        page.evaluate("function(args){ DraftApp.setBid(String(args[0])); DraftApp.sell(args[1]); }", [price, team_idx])
        page.wait_for_function("(k) => DraftApp.app.calc.derived.sold[k]", arg=key)
        return key

    def test_no_paste_board_is_byte_identical(self):
        shots = []
        for without in (False, True):
            page = self.open(without_tendencies=without)
            page.keyboard.press("b")
            self.sell_first(page, "RB", 30)
            self.sell_first(page, "WR", 25, "C")
            shots.append(page.evaluate(BOARD_JS))
            tok = page.evaluate("DraftApp.app.saving.then(() => DraftApp.app.token)")
            shots[-1]["token"] = tok
        self.assertEqual(shots[0], shots[1])
        self.assertNotIn("tend-line", shots[0]["block"])
        self.assertNotIn('"tend"', shots[0]["state"])

    def test_paste_heat_fade_link_and_remove(self):
        page = self.open()
        page.keyboard.press("l")
        page.fill("#tend-label", "USO XVIII 2026")
        page.fill("#tend-paste", USO_RAW)
        page.click("[data-act=tend-read]")
        msg = page.text_content("#tend-msg")
        self.assertIn("Read 159 sales (QB 20, RB 54, WR 67, TE 18)", msg)
        self.assertIn("21 K/DEF", msg)
        rows = page.evaluate("[...document.querySelectorAll('#tend-table tbody tr')].map(r => [...r.cells].map(c => c.textContent))")
        self.assertGreaterEqual(len(rows), 14)
        self.assertTrue(all(r[-1] == "100%" for r in rows), rows)  # no sale yet: all from history
        # board card: the first player whose band is at least 5% off market shows the note
        key = page.evaluate("""() => { const a = DraftApp.app; return a.calc.derived.available.find(k => { const t = a.heat.at(k); return t && t.line; }); }""")
        self.assertIsNotNone(key)
        page.keyboard.press("b")
        name = page.evaluate("(k) => DraftApp.app.model.players[k].name", key)
        page.keyboard.press("/")
        page.keyboard.type(name)
        page.keyboard.press("Enter")
        line = page.text_content("#tend-line")
        self.assertIn("League history (1 draft):", line)
        self.assertIn("100% from league history", line)
        self.assertIn("the room is expected to pay about $", line)
        pos = page.evaluate("(k) => DraftApp.app.model.pos[k]", key)
        # a sale at his position moves a quarter of the heat to the room
        self.sell_first(page, pos, 5)
        share = page.evaluate("(k) => DraftApp.app.heat.at(k) ? DraftApp.app.heat.at(k).fromPrior : null",
                              page.evaluate("(pos) => DraftApp.app.calc.derived.available.find(k => DraftApp.app.model.pos[k] === pos)", pos))
        self.assertLessEqual(share, 0.75 + 1e-9)
        # the link reopens with the history
        tok = page.evaluate("DraftApp.app.saving.then(() => DraftApp.app.token)")
        again = self.open(fragment="#s=" + tok)
        self.assertEqual(again.evaluate("DraftApp.app.state.tend.length"), 1)
        self.assertEqual(again.evaluate("DraftApp.app.state.tend[0].label"), "USO XVIII 2026")
        # removing it clears the history and the note
        again.keyboard.press("l")
        again.click("[data-tend-drop='0']")
        self.assertFalse(again.evaluate("'tend' in DraftApp.app.state"))
        self.assertIsNone(again.evaluate("DraftApp.app.heat"))
        self.assertEqual(again.query_selector("#tend-table"), None)

    def test_setup_text_says_what_happens_to_keepers_and_kdef(self):
        page = self.open()
        page.keyboard.press("l")
        text = page.text_content("#tend-card")
        self.assertNotIn("Keepers and K/DEF are left out", text)
        self.assertIn("K/DEF sales are left out.", text)
        self.assertIn("he holds his market rank and his cost comes off the money the room had left", text)
        self.assertIn("For a kept K or DEF only the cost counts.", text)
        kept = USO_RAW
        for player in ("Jahmyr Gibbs (Det - RB)", "Brandon Aubrey (Dal - K)"):
            self.assertEqual(kept.count(player + "\t"), 1, player)
            kept = kept.replace(player + "\t", player + " K\t")
        page.fill("#tend-paste", kept)
        page.click("[data-act=tend-read]")
        msg = page.text_content("#tend-msg")
        self.assertIn("Left out: 20 K/DEF. 2 keepers: prices not compared, costs taken off the money left.", msg)

    def test_league_reload_keeps_history_and_recompute_stays_fast(self):
        page = self.open()
        page.keyboard.press("l")
        page.fill("#tend-paste", USO_RAW)
        page.click("[data-act=tend-read]")
        page.wait_for_selector("#tend-table")
        page.fill("#league-paste", (ROOT / "tests" / "fixtures" / "draft_league" / "yahoo_settings_paste-real.txt").read_text())
        page.click("[data-act=read-paste]")
        self.assertEqual(page.evaluate("DraftApp.app.state.tend.length"), 1)
        page.keyboard.press("b")
        # Install real-now reference before any performance.now override could apply.
        page.evaluate(CALIB_SETUP_JS)
        timings = []
        calib_timings = []
        for i in range(40):
            pos = ("RB", "WR", "QB", "TE")[i % 4]
            self.sell_first(page, pos, 3, "BCDEFGHIJKL"[i % 11])
            timings.append(page.evaluate("DraftApp.app.lastMs"))
            calib_timings.append(page.evaluate(CALIB_RUN_JS))
        check_speed(timings, "tendencies", self, calib_samples=calib_timings)
        self.assertTrue(page.evaluate("DraftApp.app.heat.settled"))

    def test_phone_width_has_no_horizontal_scroll(self):
        page = self.open(width=375)
        page.keyboard.press("l")
        page.fill("#tend-paste", USO_RAW)
        page.click("[data-act=tend-read]")
        page.wait_for_selector("#tend-table")
        over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        self.assertLessEqual(over, 0)

    def test_tend_share_table_renders_with_history(self):
        """#tend-share appears with a past auction and shows all four positions with room, market and gap."""
        page = self.open()
        page.keyboard.press("l")
        page.fill("#tend-label", "USO XVIII 2026")
        page.fill("#tend-paste", USO_RAW)
        page.click("[data-act=tend-read]")
        page.wait_for_selector("#tend-share")
        rows = page.evaluate("[...document.querySelectorAll('#tend-share tbody tr')].map(r => ({ pos: r.cells[0].textContent.trim().split(' ')[0], room: r.cells[1].textContent.trim(), market: r.cells[2].textContent.trim(), gap: r.cells[3].textContent.trim() }))")
        self.assertEqual(len(rows), 4)
        positions = [r["pos"] for r in rows]
        self.assertEqual(positions, ["QB", "RB", "WR", "TE"])
        for row in rows:
            with self.subTest(pos=row["pos"]):
                # room and market are percentages
                self.assertTrue(row["room"].endswith("%"), row)
                self.assertTrue(row["market"].endswith("%"), row)
                # gap: "+" or unicode minus "−" (U+2212) or nothing, then digits
                g = row["gap"]
                self.assertRegex(g, r"^[+\u2212-]?\d+$", row)
        # room percentages sum to 100 (rounded integers)
        total = sum(int(r["room"].rstrip("%")) for r in rows)
        self.assertAlmostEqual(total, 100, delta=2)

    def test_tend_share_absent_without_history(self):
        """#tend-share does not appear when no past auction is loaded."""
        page = self.open()
        page.keyboard.press("l")
        self.assertIsNone(page.query_selector("#tend-share"))

    def test_390px_no_horizontal_scroll_with_share_table(self):
        """Card fits at 390px with no sideways page scroll, with #tend-share rendered."""
        page = self.open(width=390)
        page.keyboard.press("l")
        page.fill("#tend-paste", USO_RAW)
        page.click("[data-act=tend-read]")
        page.wait_for_selector("#tend-share")
        over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        self.assertLessEqual(over, 0)


if __name__ == "__main__":
    unittest.main()
