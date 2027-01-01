"""Game plan tab for auction drafts (JEG-2303): browser tests.

Coverage:
1. Tab visible for auction, hidden for snake.
2. G key switches to game plan view (auction only).
3. Pre-draft state: spot table renders, no JS errors.
4. Two-QB league shows unavailable message.
5. No horizontal scroll at 375px (phone).
6. Tab renders in dark mode without errors.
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
        over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        self.assertLessEqual(over, 0, f"Horizontal scroll at 375px: overflow={over}px")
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


if __name__ == "__main__":
    unittest.main()
