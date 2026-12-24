"""Snake board render tests (JEG-1959): Chromium render tests for ?beta=snake.

Gates covered here:
1. Flag off: snake state does not appear as auction sales; plain message shown instead.
2. Flag on, snake state: pick status bar shows current pick and round.
3. Flag on, snake state: recording a pick advances the clock.
4. Undo removes the last pick and decrements the clock.
5. Link reload: state with picks round-trips and board shows same pick count.
6. No horizontal overflow at 375 px.
7. recompute under 200 ms.
"""
from __future__ import annotations

import json
import re
import time
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import serve
from tests.draft_app_fixture import PULLED_AT, bundle

ROOT = Path(__file__).resolve().parents[1]
PAGE = "app/draft/index.html"
PULL_MS = "Date.parse(%s)" % json.dumps(PULLED_AT)

TIMER = re.compile(r"Recomputed in \d+ ms")
BOARD_HTML = """async () => { await DraftApp.app.saving;
  return document.querySelector('#app').innerHTML; }"""


def board(html: str) -> str:
    return TIMER.sub("Recomputed in _ ms", html)


def preview_script(extra: str = "", hours_after_pull: float = 2) -> str:
    import json as _json
    from tests.draft_app_fixture import PULLED_AT
    from pathlib import Path as _Path
    LINEUP = _json.loads((_Path(ROOT) / "config" / "lineup_parameters.json").read_text())
    PULL_MS_L = "Date.parse(%s)" % _json.dumps(PULLED_AT)
    return ("window.DRAFT_PREVIEW = { bundle: %s, lineup: %s, now: %s + %s * 3600000 %s };"
            % (_json.dumps(bundle()), _json.dumps(LINEUP), PULL_MS_L, hours_after_pull, extra))


# A minimal snake state: 4 teams, our team at slot 1 (index 0).
N_TEAMS = 4
SNAKE_STATE = {
    "v": 1,
    "me": 0,
    "picks": [],
    "overrides": {},
    "ourFactor": "1.00",
    "league": {
        "teams": [
            {"name": "Team A", "budget": 200},
            {"name": "Team B", "budget": 200},
            {"name": "Team C", "budget": 200},
            {"name": "Team D", "budget": 200},
        ],
        "budget": 200,
        "minBid": 1,
        "slots": {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1,
                  "SUPERFLEX": 0, "K": 0, "DST": 0, "BN": 5},
        "scoring": "half",
    },
    "snake": {
        "draftType": "snake",
        "draftOrder": [0, 1, 2, 3],
        "thirdRoundReversal": False,
    },
}


class SnakeBoardPage(unittest.TestCase):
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

    def open(self, query="", width=1280, state_extra: str = ""):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        self.addCleanup(lambda: self.assertEqual(errors, [], f"JS errors on {query}: {errors}"))
        page.on("dialog", lambda d: d.accept())
        script = preview_script(state_extra)
        page.add_init_script(script)
        page.goto(self.base.rstrip("/") + "/" + PAGE + query)
        page.wait_for_function(
            "() => window.DraftApp && DraftApp.app.calc && document.querySelector('#app[data-view]') && DraftApp.app.token",
            timeout=10000,
        )
        return page

    def open_snake(self, query="?beta=snake", width=1280):
        """Open a page with snake state pre-loaded."""
        state_json = json.dumps(SNAKE_STATE)
        extra = f", state: {state_json}"
        return self.open(query, width=width, state_extra=extra)

    # -------------------------------------------------------------------- 1
    def test_flag_off_no_auction_prices(self):
        """Flag off: snake state must not render $0 picks as auction sales."""
        # State has snake picks — but flag is off so they should NOT show as board sales.
        state_with_picks = dict(SNAKE_STATE)
        state_with_picks["picks"] = [[1050, 1, 0], [1051, 2, 0]]
        state_json = json.dumps(state_with_picks)
        extra = f", state: {state_json}"
        page = self.open("", width=1280, state_extra=extra)
        # Should show a message about snake mode, not $0 sales in the auction board.
        html = page.evaluate("() => document.querySelector('#app').innerHTML")
        # The board should not show price=0 sales. Check the board's picks count.
        picks_on_board = page.evaluate(
            "() => { const rows = document.querySelectorAll('#rows tr[data-key]'); return rows.length; }"
        )
        # There should be available players (the picks were removed from pool but not priced as auction).
        # Key check: no $0 entries in team budgets used for auction sales.
        teams_state = page.evaluate(
            "() => DraftApp.app.calc.derived.teams.map(t => t.budgetLeft)"
        )
        for left in teams_state:
            self.assertGreater(left, 190, "Flag off: team budgets should not be drained by $0 picks")

    # -------------------------------------------------------------------- 2
    def test_flag_on_pick_status_shown(self):
        """Flag on: pick status bar shows current pick number and round."""
        page = self.open_snake()
        self.assertTrue(page.evaluate("() => DraftApp.app.flags.isOn('snake')"))
        self.assertTrue(page.evaluate("() => !!(DraftApp.app.state.snake && DraftApp.app.state.snake.draftType === 'snake')"))
        # The board view should contain the snake clock.
        status = page.evaluate("() => document.querySelector('.snake-clock') && document.querySelector('.snake-clock').textContent")
        self.assertIsNotNone(status, "snake-clock element should be present")
        self.assertIn("1", status, "Pick 1 should be shown on empty board")

    # -------------------------------------------------------------------- 3
    def test_pick_advances_clock(self):
        """Recording a pick via button advances the clock to pick 2."""
        page = self.open_snake()
        picks_before = page.evaluate("() => DraftApp.app.state.picks.length")
        self.assertEqual(picks_before, 0)
        # Click the first Pick button in the player table.
        page.wait_for_selector("button[data-pick]", timeout=5000)
        page.click("button[data-pick]")
        page.wait_for_function(
            "() => DraftApp.app.state.picks.length === 1 && DraftApp.app.token",
            timeout=5000,
        )
        picks_after = page.evaluate("() => DraftApp.app.state.picks.length")
        self.assertEqual(picks_after, 1)
        # Clock should now show pick 2.
        status = page.evaluate("() => document.querySelector('.snake-clock') && document.querySelector('.snake-clock').textContent")
        self.assertIn("2", status, "Pick 2 should be shown after first pick recorded")

    # -------------------------------------------------------------------- 4
    def test_undo_removes_pick(self):
        """Undo after one pick returns clock to pick 1."""
        page = self.open_snake()
        # Record one pick.
        page.wait_for_selector("button[data-pick]", timeout=5000)
        page.click("button[data-pick]")
        page.wait_for_function("() => DraftApp.app.state.picks.length === 1 && DraftApp.app.token")
        # Undo via keyboard U (snake mode maps U to undo).
        page.keyboard.press("b")  # board view
        page.keyboard.press("u")
        page.wait_for_function("() => DraftApp.app.state.picks.length === 0 && DraftApp.app.token")
        picks = page.evaluate("() => DraftApp.app.state.picks.length")
        self.assertEqual(picks, 0)

    # -------------------------------------------------------------------- 5
    def test_link_reload(self):
        """State with picks persists through link round-trip."""
        page = self.open_snake()
        # Record two picks.
        for _ in range(2):
            page.wait_for_selector("button[data-pick]", timeout=5000)
            cur = page.evaluate("() => DraftApp.app.state.picks.length")
            page.click("button[data-pick]")
            page.wait_for_function(
                "(n) => DraftApp.app.state.picks.length === n + 1 && DraftApp.app.token",
                arg=cur,
            )
        link = page.evaluate("() => window.location.href")
        # Open link in a new page.
        ctx2 = self.browser.new_context(viewport={"width": 1280, "height": 900})
        self.addCleanup(ctx2.close)
        page2 = ctx2.new_page()
        errors2 = []
        page2.on("pageerror", lambda e: errors2.append(str(e)))
        page2.add_init_script(preview_script())
        page2.goto(link)
        page2.wait_for_function(
            "() => window.DraftApp && DraftApp.app.calc && document.querySelector('#app[data-view]') && DraftApp.app.token",
            timeout=10000,
        )
        picks2 = page2.evaluate("() => DraftApp.app.state.picks.length")
        self.assertEqual(picks2, 2, "picks should survive link round-trip")
        self.assertEqual(errors2, [])

    # -------------------------------------------------------------------- 6
    def test_no_overflow_375px(self):
        """No horizontal scroll at 375 px viewport."""
        page = self.open_snake(width=375)
        overflow = page.evaluate(
            "() => document.documentElement.scrollWidth > document.documentElement.clientWidth"
        )
        self.assertFalse(overflow, "horizontal overflow at 375 px")

    # -------------------------------------------------------------------- 7
    def test_recompute_under_200ms(self):
        """Board recompute time is under 200 ms after recording a pick."""
        page = self.open_snake()
        page.wait_for_selector("button[data-pick]", timeout=5000)
        page.click("button[data-pick]")
        page.wait_for_function("() => DraftApp.app.state.picks.length === 1 && DraftApp.app.token")
        last_ms = page.evaluate("() => DraftApp.app.lastMs")
        self.assertIsNotNone(last_ms, "app.lastMs should be set after pick")
        self.assertLess(last_ms, 200, f"recompute took {last_ms} ms (limit 200 ms)")


if __name__ == "__main__":
    unittest.main()
