"""JEG-1862: analyst tier badges must not fire off a 0 value during week transition.

When CBS/usatoday/fantasypros all serve an older week than the engine's current week (the
week-transition state from JEG-1853), ddf-league.js must skip the analyst column rankings so every
team shows '—' instead of STRONG/AVERAGE/WEAK (which would be computed from uniformly-zero values).

test_no_strong_badge_when_analyst_charts_lagging: seeds a 4-team league on the actual built
  dist/ (data/history/index.json: CBS week 13, usatoday/fantasypros week 12, ESPN week 14) and
  asserts that the analyst columns show '—' placeholders, never a STRONG/AVERAGE/WEAK badge.

test_tiers_appear_when_analyst_charts_current: same league with weeks pinned (route_pinned_weeks);
  asserts that analyst columns do have tier badges.

Needs Chromium (Playwright). Skips locally without it; CI sets RENDER_TESTS_REQUIRED.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import serve
from tests._served_weeks import route_pinned_weeks

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
FIXTURES = ROOT / "tests" / "fixtures" / "league"

# 4-team fixture seeded into sessionStorage as ddf:pasted so team.html loads a league.
_FX = json.loads((FIXTURES / "fixture-4team.json").read_text(encoding="utf-8"))
_PASTED = json.dumps({
    "name": "Test League",
    "me": 0,
    "teams": [{"name": t.get("name", f"Team {i + 1}"),
               "players": [{"key": p["key"], "name": p["name"], "pos": p["pos"]}
                           for p in t["players"]],
               "unmatched": []}
              for i, t in enumerate(_FX["teams"])],
})
SEED = (
    "(() => { if (sessionStorage.getItem('ddf:seeded-1862')) return;"
    + " sessionStorage.setItem('ddf:pasted', " + json.dumps(_PASTED) + ");"
    + " sessionStorage.setItem('ddf:seeded-1862', '1'); })()"
)

ENGINE_READY = "() => window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls()"
LEAGUE_READY = "() => window.TradeValueLeague && window.TradeValueLeague.ui.ready"

# Tier badges in the analyst starter column (3rd td in each league row, 1-indexed).
ANALYST_TIER_JS = """() => {
  const rows = [...document.querySelectorAll('#league-rows tr')];
  return rows.map(tr => {
    const cells = tr.querySelectorAll('td');
    const analystCell = cells[1];  // 0=starter, 1=analystStarter, 2=roster, 3=analystRoster
    if (!analystCell) return null;
    const badge = analystCell.querySelector('b.tier');
    return badge ? badge.textContent.trim() : null;
  });
}"""


def setUpModule():
    _render_env.ensure_built()


class AnalystTierLaggingTest(unittest.TestCase):
    """team.html analyst tier with real week-transition data (3 charts lagging)."""

    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright, Error as PlaywrightError
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        cls._serve = serve()
        cls.base = cls._serve.__enter__()
        cls._pwcm = sync_playwright()
        cls.pw = cls._pwcm.__enter__()
        try:
            cls.browser = cls.pw.chromium.launch(
                args=_render_env.HERMETIC_ARGS,
                executable_path=_render_env.chromium_executable(),
            )
        except PlaywrightError as exc:
            cls._pwcm.__exit__(None, None, None)
            cls._serve.__exit__(None, None, None)
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pwcm.__exit__(None, None, None)
        cls._serve.__exit__(None, None, None)

    def _page(self, pin_weeks=False):
        ctx = self.browser.new_context(viewport={"width": 1366, "height": 768})
        self.addCleanup(ctx.close)
        errors = []
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.errors = errors
        page.add_init_script(SEED)
        if pin_weeks:
            route_pinned_weeks(page, DIST)
        page.route(
            lambda u: not u.startswith("http://127.0.0.1"),
            lambda route, *_: route.abort(),
        )
        return page

    def _load_team(self, page):
        page.goto(f"{self.base}/team.html", wait_until="networkidle", timeout=60000)
        page.wait_for_function(ENGINE_READY, timeout=60000)
        page.wait_for_function(LEAGUE_READY, timeout=20000)

    def test_no_strong_badge_when_analyst_charts_lagging(self):
        """When all 3 analyst charts are behind the engine week, analyst columns show '—', not STRONG."""
        page = self._page(pin_weeks=False)
        self._load_team(page)
        tiers = page.evaluate(ANALYST_TIER_JS)
        self.assertGreater(len(tiers), 0, "league table must have rows")
        self.assertFalse(
            any(errors := page.errors),
            f"page errors: {errors}",
        )
        # Before the fix: all teams rank 1st on a 0 analyst value → all 'Strong'.
        # After the fix: analyst columns are suppressed → badge shows '—'.
        strong = [t for t in tiers if t == "Strong"]
        self.assertEqual(
            strong, [],
            f"analyst column must not show STRONG badges during week transition; got tiers={tiers}",
        )
        placeholder = [t for t in tiers if t == "—"]
        self.assertEqual(
            len(placeholder), len(tiers),
            f"all analyst cells must show '—' during week transition; got tiers={tiers}",
        )

    def test_tiers_appear_when_analyst_charts_current(self):
        """With all sources on the same week, analyst columns carry tier badges."""
        page = self._page(pin_weeks=True)
        self._load_team(page)
        tiers = page.evaluate(ANALYST_TIER_JS)
        self.assertGreater(len(tiers), 0, "league table must have rows")
        badge_values = set(tiers) - {None}
        self.assertTrue(
            badge_values <= {"Strong", "Average", "Weak"},
            f"unexpected tier values: {badge_values}",
        )
        self.assertTrue(
            badge_values,
            "analyst column must carry tier badges when sources are current",
        )
