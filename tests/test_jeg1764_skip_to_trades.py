"""JEG-1764: "Skip to trades" button in the sticky action bar; Pick players and
Pick trading partners marked optional in the workspace step menu.

What we guard:
- Skip button (.ddf-actionbar__skip) is present in the sticky bar on
  team.html, explore.html, and partners.html (but not on find.html or build.html).
- Optional badges (.ws-opt) appear on the Pick players and Pick trading partners
  items in ws-steps on explore.html and partners.html.
- Clicking Skip on explore.html navigates to find.html.
- After skip with no prior picks: DDF.league.held() is empty and
  DDF.league.skipped() is empty (all players and partners included by default).
- After skip with prior held players set: those held keys are still present on
  find.html (earlier picks not cleared).
- No sideways scroll at 390 and 1280 wide on team.html, explore.html, partners.html.
- No page errors on any of these pages.

Drift: the button check fails if data-skip-href is removed from team-next / #continue.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_team_engine_parity import seed_script, seeded_league

# Serve from dist/next/ (private preview, built directly from app/next/ without
# the engine injection) when the swapped-in root pages are not yet built.
# In CI the full build runs first; locally dist/next/ suffices for these tests
# since team/explore/partners/find do not need the engine page.
_NEXT = DIST / "next"
_SERVE_DIR = _NEXT  # always use dist/next/ — pages there are built from app/next/ 1-to-1

# Confirm ddf-league.js has attached its API (held/skipped work before current() is non-null)
LEAGUE_FNS_READY = "() => window.DDF && DDF.league && typeof DDF.league.held === 'function'"
OVERFLOW = "() => document.documentElement.scrollWidth > innerWidth + 1"

HELD_KEYS = ["player_key_1", "player_key_2"]
SKIPPED_TEAMS = ["Team 02", "Team 03"]


def _launch(pw):
    from tests.test_ddf_why import _launch as _do_launch
    return _do_launch(pw)


class SkipToTradesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        # ensure dist/next/ has the pages (build_next_preview is cheap and
        # does not need the engine page — it just copies app/next/).
        import sys
        import subprocess
        from pathlib import Path
        ROOT = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, str(ROOT / "pipelines" / "build_next_preview.py")],
            capture_output=True, text=True, timeout=120, cwd=str(ROOT)
        )
        if result.returncode != 0:
            raise _render_env.unavailable(
                f"build_next_preview failed: {result.stderr[-400:]}")
        for page in ("team.html", "explore.html", "partners.html", "find.html"):
            if not (_SERVE_DIR / page).exists():
                raise _render_env.unavailable(f"dist/next/{page} is not built")
        cls.league = seeded_league()

    def _page(self, browser, base, url, width=1280):
        """Open a page with the seeded league and block external requests."""
        page = browser.new_page(viewport={"width": width, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(seed_script(self.league))
        page.goto(f"{base}/{url}", wait_until="domcontentloaded", timeout=60_000)
        return page, errors

    def _wait_league_fns(self, page):
        """Wait until ddf-league.js has attached held()/skipped() — no need for current() != null."""
        page.wait_for_function(LEAGUE_FNS_READY, timeout=15_000)

    # ------------------------------------------------------------------
    # Skip button presence
    # ------------------------------------------------------------------

    def test_skip_button_on_team_explore_partners(self):
        """Skip button is in the sticky bar on team, explore, and partners."""
        from playwright.sync_api import sync_playwright
        with serve(_SERVE_DIR) as base, sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for url in ("team.html", "explore.html", "partners.html"):
                    page, errors = self._page(browser, base, url)
                    # actionbar.js runs synchronously; bar built on DOMContentLoaded at the latest
                    page.wait_for_selector(".ddf-actionbar__skip", timeout=10_000,
                                          state="attached")
                    skip = page.query_selector(".ddf-actionbar__skip")
                    self.assertIsNotNone(skip, f"{url}: .ddf-actionbar__skip not found")
                    self.assertIn("find.html", skip.get_attribute("href") or "",
                                  f"{url}: skip href does not point to find.html")
                    self.assertEqual(errors, [], f"{url}: page errors: {errors}")
            finally:
                browser.close()

    def test_skip_button_absent_on_find_and_build(self):
        """Skip button must not appear on find.html or build.html."""
        from playwright.sync_api import sync_playwright
        with serve(_SERVE_DIR) as base, sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for url in ("find.html", "build.html"):
                    page, errors = self._page(browser, base, url)
                    # brief wait for the bar to build
                    page.wait_for_timeout(2000)
                    skip = page.query_selector(".ddf-actionbar__skip")
                    self.assertIsNone(skip, f"{url}: unexpected skip button")
            finally:
                browser.close()

    # ------------------------------------------------------------------
    # Optional marks in ws-steps
    # ------------------------------------------------------------------

    def test_optional_marks_on_explore(self):
        """explore.html ws-steps has Optional badges on Pick players and Pick trading partners."""
        from playwright.sync_api import sync_playwright
        with serve(_SERVE_DIR) as base, sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "explore.html")
                badges = page.query_selector_all(".ws-steps .ws-opt")
                self.assertGreaterEqual(len(badges), 2,
                                        "explore.html: expected >=2 .ws-opt badges in ws-steps")
                self.assertEqual(errors, [], f"explore.html: page errors: {errors}")
            finally:
                browser.close()

    def test_optional_marks_on_partners(self):
        """partners.html ws-steps has Optional badges on both Pick players and Pick trading partners."""
        from playwright.sync_api import sync_playwright
        with serve(_SERVE_DIR) as base, sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "partners.html")
                badges = page.query_selector_all(".ws-steps .ws-opt")
                self.assertGreaterEqual(len(badges), 2,
                                        "partners.html: expected >=2 .ws-opt badges in ws-steps")
                self.assertEqual(errors, [], f"partners.html: page errors: {errors}")
            finally:
                browser.close()

    # ------------------------------------------------------------------
    # Skip navigates to find.html with correct state
    # ------------------------------------------------------------------

    def test_skip_from_explore_lands_on_find_all_included(self):
        """Skip from explore.html with no prior picks: find.html shows all players and partners."""
        from playwright.sync_api import sync_playwright
        with serve(_SERVE_DIR) as base, sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "explore.html")
                page.wait_for_selector(".ddf-actionbar__skip", timeout=10_000)
                # Click skip — it's an anchor so navigation happens immediately
                with page.expect_navigation(timeout=30_000):
                    page.click(".ddf-actionbar__skip")
                self.assertIn("find.html", page.url, "skip did not land on find.html")
                self._wait_league_fns(page)
                held = page.evaluate("() => DDF.league.held()")
                skipped = page.evaluate("() => DDF.league.skipped()")
                self.assertEqual(held, [], "held players after skip: expected empty (all included)")
                self.assertEqual(skipped, [], "skipped partners after skip: expected empty (all included)")
                self.assertEqual(errors, [], f"page errors: {errors}")
            finally:
                browser.close()

    def test_skip_preserves_prior_held_players(self):
        """Skip from explore.html preserves held players the reader already set."""
        from playwright.sync_api import sync_playwright
        with serve(_SERVE_DIR) as base, sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "explore.html")
                page.wait_for_selector(".ddf-actionbar__skip", timeout=10_000)
                # Pre-set held players in sessionStorage (simulating prior picks)
                page.evaluate(
                    "keys => sessionStorage.setItem('ddf:hold', JSON.stringify(keys))",
                    HELD_KEYS
                )
                with page.expect_navigation(timeout=30_000):
                    page.click(".ddf-actionbar__skip")
                self.assertIn("find.html", page.url)
                self._wait_league_fns(page)
                held = page.evaluate("() => DDF.league.held()")
                self.assertEqual(sorted(held), sorted(HELD_KEYS),
                                 "held players were cleared by skip — must be preserved")
            finally:
                browser.close()

    def test_skip_preserves_prior_skipped_partners(self):
        """Skip from partners.html preserves partner teams the reader already excluded."""
        from playwright.sync_api import sync_playwright
        with serve(_SERVE_DIR) as base, sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "partners.html")
                page.wait_for_selector(".ddf-actionbar__skip", timeout=10_000)
                # Pre-set skipped partners in sessionStorage (simulating prior exclusions)
                page.evaluate(
                    "teams => sessionStorage.setItem('ddf:skip', JSON.stringify(teams))",
                    SKIPPED_TEAMS
                )
                with page.expect_navigation(timeout=30_000):
                    page.click(".ddf-actionbar__skip")
                self.assertIn("find.html", page.url)
                self._wait_league_fns(page)
                skipped = page.evaluate("() => DDF.league.skipped()")
                self.assertEqual(sorted(skipped), sorted(SKIPPED_TEAMS),
                                 "skipped partners were cleared by skip — must be preserved")
            finally:
                browser.close()

    # ------------------------------------------------------------------
    # No sideways scroll
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Disabled gate: skip mirrors next's disabled state
    # ------------------------------------------------------------------

    def test_skip_disabled_when_next_disabled(self):
        """When Next is disabled (gate), Skip is also disabled and does not navigate."""
        from playwright.sync_api import sync_playwright
        with serve(_SERVE_DIR) as base, sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "explore.html")
                page.wait_for_selector(".ddf-actionbar__skip", timeout=10_000)
                # Disable via the live API (mirrors the page-script gate)
                page.evaluate("() => DDF.actionBar.setDisabled(true, 'No players to trade')")
                skip = page.query_selector(".ddf-actionbar__skip")
                self.assertEqual(skip.get_attribute("aria-disabled"), "true",
                                 "skip: aria-disabled should be true when gate is closed")
                self.assertIn("is-disabled", skip.get_attribute("class") or "",
                              "skip: is-disabled class missing when gate is closed")
                # Dispatching click on disabled skip must NOT navigate
                url_before = page.url
                page.dispatch_event(".ddf-actionbar__skip", "click")
                page.wait_for_timeout(500)
                self.assertEqual(page.url, url_before, "skip navigated despite being disabled")
                self.assertEqual(errors, [], f"page errors: {errors}")
            finally:
                browser.close()

    # ------------------------------------------------------------------
    # Bar height on mobile (must stay ≤ 2 tight rows)
    # ------------------------------------------------------------------

    def test_bar_height_at_375(self):
        """Skip button must not add a third row: bar stays ≤ 100 px at 375 wide."""
        from playwright.sync_api import sync_playwright
        with serve(_SERVE_DIR) as base, sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for url in ("team.html", "explore.html", "partners.html"):
                    page, errors = self._page(browser, base, url, width=375)
                    page.wait_for_selector(".ddf-actionbar.is-ready", timeout=10_000)
                    h = page.eval_on_selector(".ddf-actionbar", "e => e.getBoundingClientRect().height")
                    self.assertLessEqual(h, 100, f"{url}: bar height {h}px > 100px at 375")
                    self.assertEqual(errors, [], f"{url}: page errors: {errors}")
            finally:
                browser.close()

    # ------------------------------------------------------------------
    # ws-opt tags on find.html and build.html
    # ------------------------------------------------------------------

    def test_ws_opt_on_find_html(self):
        """find.html ws-steps has Optional badges on Pick players and Pick trading partners."""
        from playwright.sync_api import sync_playwright
        with serve(_SERVE_DIR) as base, sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "find.html")
                page.wait_for_timeout(1000)
                badges = page.query_selector_all(".ws-steps .ws-opt")
                self.assertGreaterEqual(len(badges), 2,
                                        "find.html: expected >=2 .ws-opt badges in ws-steps")
                self.assertEqual(errors, [], f"find.html: page errors: {errors}")
            finally:
                browser.close()

    def test_ws_opt_on_build_html(self):
        """build.html ws-steps has Optional badges on Pick players and Pick trading partners."""
        from playwright.sync_api import sync_playwright
        with serve(_SERVE_DIR) as base, sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "build.html")
                page.wait_for_timeout(1000)
                badges = page.query_selector_all(".ws-steps .ws-opt")
                self.assertGreaterEqual(len(badges), 2,
                                        "build.html: expected >=2 .ws-opt badges in ws-steps")
                self.assertEqual(errors, [], f"build.html: page errors: {errors}")
            finally:
                browser.close()

    # ------------------------------------------------------------------
    # No sideways scroll
    # ------------------------------------------------------------------

    def test_no_sideways_scroll_at_390(self):
        """team, explore, partners fit at 390 wide with skip button visible."""
        from playwright.sync_api import sync_playwright
        with serve(_SERVE_DIR) as base, sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for url in ("team.html", "explore.html", "partners.html"):
                    page, errors = self._page(browser, base, url, width=390)
                    page.wait_for_selector(".ddf-actionbar__skip", timeout=10_000)
                    overflow = page.evaluate(OVERFLOW)
                    self.assertFalse(overflow, f"{url}: sideways scroll at 390")
                    self.assertEqual(errors, [], f"{url}: page errors: {errors}")
            finally:
                browser.close()

    def test_no_sideways_scroll_at_1280(self):
        """team, explore, partners fit at 1280 wide."""
        from playwright.sync_api import sync_playwright
        with serve(_SERVE_DIR) as base, sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for url in ("team.html", "explore.html", "partners.html"):
                    page, errors = self._page(browser, base, url, width=1280)
                    page.wait_for_selector(".ddf-actionbar__skip", timeout=10_000)
                    overflow = page.evaluate(OVERFLOW)
                    self.assertFalse(overflow, f"{url}: sideways scroll at 1280")
                    self.assertEqual(errors, [], f"{url}: page errors: {errors}")
            finally:
                browser.close()


# ---------------------------------------------------------------------------
# Real-flow test: Hold a player, Skip a partner, click Skip to trades,
# assert on find.html that the picks were preserved and the held player is
# absent from every listed offer.
# ---------------------------------------------------------------------------

# LEAGUE_READY waits for the engine page (embedded in dist/) to boot and
# populate DDF.league.current().  Also waits for the find page's natural-fit
# section to appear, so offers are present before we inspect them.
_LEAGUE_READY = (
    "() => window.DDF && DDF.league && DDF.league.current"
    " && DDF.league.current() !== null"
)
_FIND_READY = (
    "() => window.DDF && DDF.league && DDF.league.current"
    " && DDF.league.current() !== null"
    " && !document.querySelector('#sec-natural').hidden"
)


class RealFlowTest(unittest.TestCase):
    """Click-through flow: Hold → Skip partner → Skip to trades → assert."""

    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        # Full build (engine-embedded dist/) is required so DDF.league.current() works.
        _render_env.ensure_built()
        for page in ("explore.html", "partners.html", "find.html"):
            if not (DIST / page).exists():
                raise _render_env.unavailable(f"dist/{page} is not built")
        cls.league = seeded_league()

    def _page(self, browser, base, url, width=1280):
        page = browser.new_page(viewport={"width": width, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(seed_script(self.league))
        page.goto(f"{base}/{url}", wait_until="domcontentloaded", timeout=60_000)
        return page, errors

    def test_real_flow_hold_and_skip(self):
        """Hold a player, skip a partner, click Skip to trades, assert on find.html."""
        from playwright.sync_api import sync_playwright

        with serve(DIST) as base, sync_playwright() as pw:
            browser = _launch(pw)
            try:
                # --- explore.html: Hold one player ---
                page, errors = self._page(browser, base, "explore.html")
                # Wait for engine + roster rows to populate
                page.wait_for_function(_LEAGUE_READY, timeout=120_000)
                page.wait_for_selector("#roster-rows tr", timeout=30_000)

                # Click first player's toggle (checked = Evaluate → uncheck = Hold).
                # Use force=True: the .trk span overlaps the input and intercepts clicks.
                first_input = page.query_selector("#roster-rows .sw input[type=checkbox]")
                self.assertIsNotNone(first_input, "No player toggle found in #roster-rows")
                first_input.click(force=True)
                # Read which key was held
                held = page.evaluate("() => DDF.league.held()")
                self.assertGreater(len(held), 0, "No held key after clicking Hold")
                held_key = held[0]

                # --- partners.html: Skip one team ---
                # Navigate via the page (keeps sessionStorage for same origin)
                page.goto(f"{base}/partners.html", wait_until="domcontentloaded",
                          timeout=60_000)
                page.wait_for_function(_LEAGUE_READY, timeout=120_000)
                # Wait for partner rows
                page.wait_for_selector(".sw[role=switch]", timeout=30_000)

                first_sw = page.query_selector(".sw[role=switch]")
                self.assertIsNotNone(first_sw, "No Include/Skip toggle on partners.html")
                first_sw.click()
                skipped = page.evaluate("() => DDF.league.skipped()")
                self.assertGreater(len(skipped), 0, "No skipped team after clicking Skip")
                skipped_team = skipped[0]

                # --- Click "Skip to trades" → find.html ---
                page.wait_for_selector(".ddf-actionbar__skip", timeout=10_000)
                with page.expect_navigation(timeout=30_000):
                    page.click(".ddf-actionbar__skip")
                self.assertIn("find.html", page.url, "Skip to trades did not land on find.html")

                # --- find.html assertions ---
                # Wait for engine + offers to appear
                page.wait_for_function(_FIND_READY, timeout=120_000)

                # 1. Held key still in DDF.league.held() (sessionStorage preserved)
                find_held = page.evaluate("() => DDF.league.held()")
                self.assertIn(held_key, find_held,
                              f"Held key {held_key!r} was cleared by Skip to trades")

                # 2. Skipped team still in DDF.league.skipped()
                find_skipped = page.evaluate("() => DDF.league.skipped()")
                self.assertIn(skipped_team, find_skipped,
                              f"Skipped team {skipped_team!r} was cleared by Skip to trades")

                # 3. Held player key does not appear in any listed offer link
                offer_links = page.eval_on_selector_all(
                    "a[href*='build.html']",
                    "els => els.map(e => e.getAttribute('href'))"
                )
                bad = [h for h in offer_links if held_key in h]
                self.assertEqual(bad, [],
                                 f"Held player {held_key!r} still appears in offer links: {bad[:3]}")

                self.assertEqual(errors, [], f"page errors: {errors}")
            finally:
                browser.close()
