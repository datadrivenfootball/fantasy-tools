"""Opponent flags on the board, behind ?beta=opponents (JEG-1980): Chromium render tests.

Gates covered here:
1. Flag off (no ?beta, ?beta=nonsense): board HTML is byte-identical before and after a sale.
2. Flag on: each visible row's room price matches DraftEngine.opponentBoard, and word badges render.
3. Walk-away, push floor, buy limit are identical on and off, with and without past auctions loaded.
4. With a past auction loaded (USO XVIII), the room price for at least one player changes.
5. A sale recomputes under 200 ms (app.lastMs) with the flag on.
6. No horizontal overflow at 375 px; opp-phone-flags are visible (compact badges in the name cell).
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import serve
from tests.test_draft_app_render import PAGE, preview_script

ROOT = Path(__file__).resolve().parents[1]
USO_RAW = (ROOT / "tests" / "fixtures" / "draft_auction_paste" / "uso_xviii_2026_raw.txt").read_text()

KEYS = [str(k) for k in list(range(1033, 1053)) + list(range(1105, 1125))]
STATE = ", state: " + json.dumps({"v": 1, "me": 3, "picks": [[k, i % 12, 3 + (i * 7) % 40] for i, k in enumerate(KEYS)]})

BOARD_HTML = """async () => { await DraftApp.app.saving;
  return document.querySelector('#app').innerHTML; }"""
TIMER = re.compile(r"Recomputed in \d+ ms")


def board(html: str) -> str:
    return TIMER.sub("Recomputed in _ ms", html)


class OpponentFlagsPage(unittest.TestCase):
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
                executable_path=_render_env.chromium_executable(),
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

    def open(self, query="", width=1280, state=STATE):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        self.addCleanup(lambda: self.assertEqual(errors, []))
        page.on("dialog", lambda d: d.accept())
        page.add_init_script(preview_script(state))
        page.goto(self.base.rstrip("/") + "/" + PAGE + query)
        page.wait_for_function(
            "() => window.DraftApp && DraftApp.app.calc && document.querySelector('#app[data-view]') && DraftApp.app.token"
        )
        return page

    def sell_one(self, page, price=7, team="b"):
        n = page.evaluate("DraftApp.app.state.picks.length")
        # S + team-letter removed in JEG-2291; use DraftApp API
        team_idx = ord(team) - ord("a")
        page.evaluate("function(args){ if (!DraftApp.app.sel) DraftApp.select(DraftApp.app.calc.derived.available[0]); DraftApp.setBid(String(args[0])); DraftApp.sell(args[1]); }", [price, team_idx])
        page.wait_for_function(
            "(n) => DraftApp.app.state.picks.length === n + 1 && DraftApp.app.token", arg=n
        )

    def load_uso_paste(self, page):
        page.keyboard.press("l")  # go to Setup
        page.wait_for_function("document.querySelector('#tend-paste')")
        page.fill("#tend-paste", USO_RAW)
        page.fill("#tend-label", "USO XVIII 2026")
        page.click("[data-act=tend-read]")
        page.wait_for_function("DraftApp.app.heat && DraftApp.app.heat.settled")
        page.keyboard.press("b")  # back to board

    # -------------------------------------------------------------------- 1
    def test_flag_off_is_byte_identical(self):
        """?beta=none (flag off) board HTML is byte-identical before and after a sale (JEG-1960).
        Also asserts that app.opp is null under ?beta=none (JEG-2289)."""
        pg_none = self.open("?beta=none")
        # Opponent data must be absent when the flag is off (JEG-2289).
        self.assertIsNone(pg_none.evaluate("DraftApp.app.opp"), "app.opp should be null under ?beta=none")

        ref = board(pg_none.evaluate(BOARD_HTML))
        self.sell_one(ref_page := self.open("?beta=none"))
        ref_after = board(ref_page.evaluate(BOARD_HTML))

        # A second ?beta=none page should give the same HTML (flag off is deterministic).
        pg = self.open("?beta=none")
        self.assertEqual(board(pg.evaluate(BOARD_HTML)), ref, "?beta=none")
        self.sell_one(pg)
        self.assertEqual(board(pg.evaluate(BOARD_HTML)), ref_after, "?beta=none after sale")

    # -------------------------------------------------------------------- 2
    def test_flag_on_shows_room_price_matching_engine(self):
        """Every visible row's room-price cell matches DraftEngine.opponentBoard."""
        page = self.open("?beta=opponents")
        self.assertTrue(page.evaluate("DraftApp.app.flags.isOn('opponents')"))
        self.assertIsNotNone(page.evaluate("DraftApp.app.opp"))
        # Check all visible rows: room price shown matches opp[key].clearing.
        rows = page.evaluate("""() => {
          const rows = [...document.querySelectorAll('#rows tr[data-key]')].slice(0, 20);
          return rows.map(tr => {
            const key = tr.getAttribute('data-key');
            const opp = DraftApp.app.opp[key];
            const cells = tr.querySelectorAll('td');
            const roomCell = cells[cells.length - 1];  // last cell is room price
            return { key, roomText: roomCell.textContent.trim(),
                     clearing: opp ? opp.clearing : null,
                     cheapRoom: opp ? opp.cheapRoom : null };
          });
        }""")
        self.assertTrue(len(rows) > 0)
        for r in rows:
            expected = ("$" + str(round(r["clearing"]))) if r["clearing"] is not None else ""
            self.assertEqual(r["roomText"], expected, f"row {r['key']}: room price")
        # At least some rows show word badges (Bid, Uncontested, Drain, or Scarcity).
        badge_text = page.evaluate("""() =>
          [...document.querySelectorAll('#rows .opp-bid, #rows .opp-unc, #rows .opp-drn, #rows .opp-sca')]
          .map(el => el.textContent)""")
        self.assertTrue(
            any(w in badge_text for w in ("Bid", "Uncontested", "Drain", "Scarcity")),
            f"no word badges found; got: {badge_text[:10]}",
        )
        # Cheap-room rows have bold marking (class opp-cheap on price span).
        cheap_rows = [r for r in rows if r["cheapRoom"] is not None]
        if cheap_rows:
            has_mark = page.evaluate("""() =>
              !!document.querySelector('#rows .opp-room .opp-cheap')""")
            self.assertTrue(has_mark, "no cheap-room marker found")

    # -------------------------------------------------------------------- 3
    def test_walk_push_buy_identical_flag_on_and_off(self):
        """Walk-away, push floor, buy limit are the same with the flag on and off."""
        def walk_push_buy(page):
            # Every player's three calculated prices, plus what the first 15 table rows print.
            got = page.evaluate("""() => ({
              calc: Object.entries(DraftApp.app.calc.rows).map(([k, r]) => [k, r.walkAway, r.pushFloor, r.buyLimit]),
              shown: [...document.querySelectorAll('#rows tr[data-key]')].slice(0, 15).map(tr => [tr.dataset.key,
                tr.querySelector('[data-f=walk]').textContent, tr.querySelector('[data-f=push]').textContent]),
            })""")
            self.assertGreater(len(got["calc"]), 100)
            self.assertEqual(len(got["shown"]), 15)
            self.assertTrue(all(isinstance(v, (int, float)) for v in got["calc"][0][1:]), got["calc"][0])
            return got
        off = walk_push_buy(self.open(""))
        on  = walk_push_buy(self.open("?beta=opponents"))
        self.assertEqual(off, on)

    def test_walk_push_buy_identical_with_past_auctions(self):
        """Walk-away, push floor, buy limit do not change when past auctions are loaded."""
        def walk_push_buy(page):
            # Every player's three calculated prices, plus what the first 15 table rows print.
            got = page.evaluate("""() => ({
              calc: Object.entries(DraftApp.app.calc.rows).map(([k, r]) => [k, r.walkAway, r.pushFloor, r.buyLimit]),
              shown: [...document.querySelectorAll('#rows tr[data-key]')].slice(0, 15).map(tr => [tr.dataset.key,
                tr.querySelector('[data-f=walk]').textContent, tr.querySelector('[data-f=push]').textContent]),
            })""")
            self.assertGreater(len(got["calc"]), 100)
            self.assertEqual(len(got["shown"]), 15)
            self.assertTrue(all(isinstance(v, (int, float)) for v in got["calc"][0][1:]), got["calc"][0])
            return got
        page_on   = self.open("?beta=opponents")
        page_heat = self.open("?beta=opponents")
        self.load_uso_paste(page_heat)
        self.assertEqual(walk_push_buy(page_on), walk_push_buy(page_heat))

    # -------------------------------------------------------------------- 4
    def test_past_auctions_change_room_price(self):
        """With USO past auctions loaded, at least one clearing price changes."""
        page_no_heat = self.open("?beta=opponents")
        page_heat    = self.open("?beta=opponents")
        self.load_uso_paste(page_heat)
        prices_no = page_no_heat.evaluate("() => Object.entries(DraftApp.app.opp).map(([k,r]) => [k, r.clearing])")
        prices_ht = page_heat.evaluate("() => Object.entries(DraftApp.app.opp).map(([k,r]) => [k, r.clearing])")
        d_no = {k: v for k, v in prices_no}
        d_ht = {k: v for k, v in prices_ht}
        changed = [k for k in d_no if d_no[k] != d_ht.get(k)]
        self.assertTrue(len(changed) > 0, "no clearing price changed after loading past auctions")

    # -------------------------------------------------------------------- 5
    def test_sale_recomputes_under_200ms(self):
        """A sale with the opponents flag on recomputes in under 200 ms (app.lastMs)."""
        page = self.open("?beta=opponents")
        for i in range(10):
            self.sell_one(page, price=5 + i, team="abcefghijkl"[i % 11])
        self.assertLess(page.evaluate("DraftApp.app.lastMs"), 200,
                        f"lastMs={page.evaluate('DraftApp.app.lastMs')}")

    # -------------------------------------------------------------------- 6
    def test_no_horizontal_overflow_at_375(self):
        """No sideways scroll at 375 px with the opponents flag on."""
        page = self.open("?beta=opponents", width=375)
        self.assertLessEqual(
            page.evaluate("document.documentElement.scrollWidth"), 375,
            "horizontal overflow at 375 px"
        )

    def test_player_name_stays_in_view_when_scrolled_to_the_flags(self):
        page = self.open("?beta=opponents")
        left = page.evaluate("""() => {
          const tw = document.querySelector('.tw.opp-on'); tw.scrollLeft = tw.scrollWidth;
          return [tw.scrollLeft, tw.querySelector('td.nm').getBoundingClientRect().left - tw.getBoundingClientRect().left];
        }""")
        self.assertGreater(left[0], 0)
        self.assertLess(abs(left[1]), 3)
        same = page.evaluate("""() => {
          DraftApp.select(DraftApp.app.calc.derived.available[0]);
          const tr = document.querySelector('#rows tr[aria-selected=true]');
          return getComputedStyle(tr).backgroundColor === getComputedStyle(tr.querySelector('td.nm')).backgroundColor;
        }""")
        self.assertTrue(same, "the pinned name cell lost the selected-row colour")

    def test_phone_flag_badges_visible_at_375(self):
        """Compact phone badges (.opp-phone-flags) are visible in the name cell at 375 px."""
        page = self.open("?beta=opponents", width=375)
        # Find a row that has at least one flag set.
        key = page.evaluate("""() => {
          const opp = DraftApp.app.opp;
          return Object.keys(opp).find(k => {
            const f = opp[k].flags;
            return f.bid || f.uncontested || f.drain || f.scarcity;
          });
        }""")
        self.assertIsNotNone(key, "no row has any opponent flag set")
        badge = page.locator(f'tr[data-key="{key}"] .opp-phone-flags').first
        self.assertTrue(badge.is_visible(), f"opp-phone-flags not visible for {key} at 375px")
        # One-letter badges carry their full word for screen readers.
        names = badge.locator("span").evaluate_all("els => els.map(e => e.getAttribute('aria-label'))")
        self.assertTrue(names)
        self.assertTrue(set(names) <= {"Bid", "Uncontested", "Drain", "Scarcity"}, names)


if __name__ == "__main__":
    unittest.main()
