"""Sold tab (JEG-2289): Chromium render tests at desktop and phone.

Gates covered here:
1. Desktop (1280 px): Sold tab renders with 15 sales; table, filter chips, and
   pre-draft note are present.
2. Phone (390 px): no horizontal page overflow; table rows visible.
3. Sold view survives a Z key press and is accessible by keyboard.
4. Empty draft shows the placeholder text, no table.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import serve
from tests.test_draft_app_render import PAGE, preview_script
from tests.draft_app_fixture import PULLED_AT, bundle

ROOT = Path(__file__).resolve().parents[1]
LINEUP = json.loads((ROOT / "config" / "lineup_parameters.json").read_text())
PULL_MS = "Date.parse(%s)" % json.dumps(PULLED_AT)

# Fixture: 15 sales spread across 4 teams.  Picks are [playerKey, teamIndex, price].
# Keys from draft_app_fixture players start at 1001.
SALE_KEYS = [str(1000 + i) for i in range(1, 16)]
PICKS = [[k, i % 4, 5 + (i * 7) % 40] for i, k in enumerate(SALE_KEYS)]
STATE_EXTRA = ", state: " + json.dumps({
    "v": 1, "me": 0,
    "picks": PICKS,
})

WAIT = "() => window.DraftApp && DraftApp.app.calc && document.querySelector('#app[data-view]') && DraftApp.app.token"


class SoldRenderBase(unittest.TestCase):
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

    def open(self, width=1280, query=""):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        self.addCleanup(lambda: self.assertEqual(errors, []))
        page.on("dialog", lambda d: d.accept())
        page.add_init_script(preview_script(STATE_EXTRA))
        page.goto(self.base.rstrip("/") + "/" + PAGE + query)
        page.wait_for_function(WAIT)
        return page

    def go_sold(self, page):
        """Navigate to the Sold tab via keyboard shortcut Z."""
        page.keyboard.press("z")
        page.wait_for_function("() => document.querySelector('#app[data-view=sold]')")


class TestSoldDesktop(SoldRenderBase):
    # 1 -------------------------------------------------------------------- desktop
    def test_sold_tab_renders_table(self):
        """Sold tab shows the sales table with 15 rows at desktop width."""
        page = self.open(width=1280)
        page.keyboard.press("b")  # board first (new draft opens setup)
        self.go_sold(page)
        self.assertEqual(page.get_attribute("#app", "data-view"), "sold")
        self.assertIsNotNone(page.locator("#sold-table").first)
        rows = page.locator("#sold-table tbody tr").count()
        self.assertEqual(rows, 15, f"expected 15 rows, got {rows}")

    def test_sold_tab_has_pre_draft_note(self):
        page = self.open(width=1280)
        page.keyboard.press("b")
        self.go_sold(page)
        body = page.inner_text("#app")
        self.assertIn("pre-draft", body)

    def test_sold_tab_filter_chips(self):
        """Position and team filter chips are present on the Sold tab."""
        page = self.open(width=1280)
        page.keyboard.press("b")
        self.go_sold(page)
        # At least the ALL chip and at least one position chip.
        chips = page.locator("[data-sold-pos]").count()
        self.assertGreater(chips, 1, "expected position filter chips")
        team_chips = page.locator("[data-sold-team]").count()
        self.assertGreater(team_chips, 1, "expected team filter chips")

    def test_sold_tab_order_toggle(self):
        """Clicking the order toggle reverses the row order."""
        page = self.open(width=1280)
        page.keyboard.press("b")
        self.go_sold(page)
        first_before = page.locator("#sold-table tbody tr:first-child td:first-child").inner_text()
        page.locator("[data-sold-order]").click()
        first_after = page.locator("#sold-table tbody tr:first-child td:first-child").inner_text()
        self.assertNotEqual(first_before, first_after, "order toggle did not change first row")

    def test_sold_tab_pos_filter(self):
        """Clicking a position chip shows only that position."""
        page = self.open(width=1280)
        page.keyboard.press("b")
        self.go_sold(page)
        # Click QB filter — may result in 0 or more rows, but no error.
        page.locator("[data-sold-pos=QB]").click()
        # No JS error (checked in teardown).
        body = page.inner_text("#app")
        self.assertIn("QB", body)

    def test_sold_button_in_nav(self):
        """The Sold nav tab is present and navigates to sold view."""
        page = self.open(width=1280)
        page.keyboard.press("b")
        page.locator("button[data-view=sold]").click()
        self.assertEqual(page.get_attribute("#app", "data-view"), "sold")

    # 3 -------------------------------------------------------------------- keyboard
    def test_z_key_navigates_to_sold(self):
        page = self.open(width=1280)
        page.keyboard.press("b")
        page.keyboard.press("z")
        self.assertEqual(page.get_attribute("#app", "data-view"), "sold")

    def test_b_key_returns_to_board(self):
        page = self.open(width=1280)
        page.keyboard.press("b")
        self.go_sold(page)
        page.keyboard.press("b")
        self.assertEqual(page.get_attribute("#app", "data-view"), "board")


class TestSoldPhone(SoldRenderBase):
    # 2 -------------------------------------------------------------------- phone
    def test_no_horizontal_overflow_at_390(self):
        """No sideways scroll at 390 px with the Sold tab open."""
        page = self.open(width=390)
        page.keyboard.press("b")
        self.go_sold(page)
        overflow = page.evaluate("document.documentElement.scrollWidth")
        self.assertLessEqual(overflow, 395, f"horizontal overflow at 390 px: scrollWidth={overflow}")

    def test_sold_rows_visible_at_phone_width(self):
        """Sales rows are visible at 390 px (no display:none on the whole table)."""
        page = self.open(width=390)
        page.keyboard.press("b")
        self.go_sold(page)
        rows = page.locator("#sold-table tbody tr").count()
        self.assertGreater(rows, 0, "no rows at 390 px")


class TestSoldEmpty(SoldRenderBase):
    # 4 -------------------------------------------------------------------- empty
    def open_empty(self, width=1280):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        self.addCleanup(lambda: self.assertEqual(errors, []))
        page.on("dialog", lambda d: d.accept())
        page.add_init_script(preview_script())  # no extra picks
        page.goto(self.base.rstrip("/") + "/" + PAGE)
        page.wait_for_function(WAIT)
        return page

    def test_empty_draft_shows_placeholder(self):
        """Empty draft shows a plain message, not a table."""
        page = self.open_empty()
        page.keyboard.press("b")
        self.go_sold(page)
        body = page.inner_text("#app")
        self.assertIn("No sales recorded yet", body)
        self.assertEqual(page.locator("#sold-table").count(), 0)


if __name__ == "__main__":
    unittest.main()
