"""JEG-2171, JEG-2194: League settings waits for the reader's league, and every page works with browser storage blocked (built dist/, Chromium).

Until the value engine loads, League settings holds its built-in form. Before this fix the form could be changed and Continue
moved on without saving; now the form is locked and dimmed and Continue waits. The public build has the same tests in
tests/test_public_site_render.py. The data files are held at the network, one at a time, as a slow connection holds them.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests import _render_env  # noqa: E402

# Every value differs from the standard league (PPR, 12 teams, 2 WR, 1 FLEX, no SUPERFLEX, 7 bench).
ROSTER = {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "FLEX": 2, "SUPERFLEX": 1, "K": 1, "DST": 1, "BENCH": 9}
SAVED_LEAGUE = {"v": 1, "scoring": "half_ppr", "teams": 10, "roster": ROSTER}
FORM = ["Half PPR", "10", "3", "2", "1", "9"]   # what the form shows for it
READ_FORM = "() => ['scoring', 'teams', 'lineup-wr', 'lineup-flex', 'lineup-sf', 'lineup-bench'].map(id => document.getElementById(id).value)"
SAVED = "() => JSON.parse(localStorage.getItem('ddf.v2.league-settings') || 'null')"
REASON = "document.getElementById('gate-reason').textContent"
LOCKED = "() => document.getElementById('editor').inert && getComputedStyle(document.getElementById('editor')).opacity === '0.5'"
CONTINUE = ".ddf-actionbar__next"   # the one on screen; it clicks #finish-setup
MORE_BENCH = "button[aria-label='Increase BENCH']"
SCRIPTS = ("site.js", "ddf-engine.js", "v2/finder.js")
FILES = ("comparison-sources-data.json", "lineup-parameters.json", "history/index.json")
LOADING, FAILED = "Loading your league settings", "Your league settings did not load. Reload the page to try again."

PAGES = ("values", "settings", "setup", "teams", "find", "build", "team", "explore", "partners", "waivers", "learn", "connect")
BLOCK = "Object.defineProperty(window, '%s', {get() { throw new DOMException('storage is blocked', 'SecurityError'); }});"
# A league with one team entered this visit: the pages then look for a fuller one saved in this browser.
ONE_TEAM = "sessionStorage.setItem('ddf:pasted', %s);" % json.dumps(json.dumps(
    {"v": 1, "source": "manual", "me": 0, "teams": [{"name": "Mine", "players": [{"name": "Josh Allen", "pos": "QB"}]}]}))
NOT_KEPT = "This browser is blocking site storage, so changes here will not carry over to other pages."


class Rendered(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _render_env.ensure_built()
        try:
            from playwright.sync_api import Error as PlaywrightError, sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        from tests._dist_server import serve
        server = serve()
        cls.base = server.__enter__().rstrip("/")
        cls.addClassCleanup(server.__exit__, None, None, None)
        manager = sync_playwright()
        cls.pw = manager.__enter__()
        cls.addClassCleanup(manager.__exit__, None, None, None)
        try:
            cls.browser = cls.pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
        except PlaywrightError as exc:
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc
        cls.addClassCleanup(cls.browser.close)

    def page(self, script: str = "", width: int = 1280):
        context = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(context.close)
        page = context.new_page()
        page.errors, page.held, page.waiting = [], [], True
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        if script:
            page.add_init_script(script)
        return page

    def until(self, page, what, message: str):
        """Wait until `what()` holds, letting the page's routes run."""
        for _ in range(200):
            if what():
                return
            page.wait_for_timeout(100)
        self.fail(message)


class SettingsWaits(Rendered):
    def settings(self, *, hold: str = "", fail: str = "", width: int = 1280, link: str = "", clock: bool = False, script: str = ""):
        """League settings for a reader with SAVED_LEAGUE. `hold`: a file whose request waits in page.held; `fail`: one that
        answers 503. Continue leaves the page only as far as an empty answer, so what was saved can be read."""
        page = self.page("if (!localStorage.getItem('ddf.v2.league-settings')) localStorage.setItem('ddf.v2.league-settings', %s);"
                         % json.dumps(json.dumps(SAVED_LEAGUE)) + script, width)
        page.route("**/team.html*", lambda route: route.fulfill(status=204, body=b""))
        if hold:
            page.route(lambda url: f"/{hold}" in url, lambda route: page.held.append(route) if page.waiting else route.continue_())
        if fail:
            page.route(lambda url: f"/{fail}" in url, lambda route: route.fulfill(status=503, body=b""))
        if clock:
            page.clock.install()
        page.goto(f"{self.base}/settings.html{link}", wait_until="commit", timeout=60000)
        page.wait_for_selector("#finish-setup", state="attached", timeout=30000)
        return page

    def release(self, page):
        """Let the held file through, and every later request for it."""
        page.waiting = False
        for route in page.held:
            route.continue_()

    def press(self, page, selector: str):
        """A mouse click where the element is, whether or not it takes clicks."""
        page.locator(selector).scroll_into_view_if_needed()
        box = page.locator(selector).bounding_box()
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    def nothing_happens(self, page):
        """Neither Continue nor the form does anything."""
        form = page.evaluate(READ_FORM)
        self.press(page, CONTINUE)
        self.press(page, MORE_BENCH)
        page.wait_for_timeout(900)   # Continue's own delay is 700 ms
        self.assertEqual(page.evaluate(READ_FORM), form, "the form changed")
        self.assertEqual(page.evaluate(SAVED), SAVED_LEAGUE, "a league was saved")
        self.assertTrue(page.url.endswith("/settings.html"))
        self.assertEqual(page.get_attribute("#finish-setup", "aria-disabled"), "true")

    def saved_by_continue(self, page) -> dict:
        page.click(CONTINUE)
        page.wait_for_function("() => (JSON.parse(localStorage.getItem('ddf.v2.league-settings')) || {}).savedAt", timeout=5000)
        saved = page.evaluate(SAVED)
        return {k: saved[k] for k in ("scoring", "teams", "roster")}

    def test_the_form_waits_for_the_league(self):
        """With any one file slow, nothing can be changed or saved; then the form is the reader's league and Continue saves it."""
        pages = [(name, self.settings(hold=name, width=width)) for name, width in zip(FILES, (1280, 375, 1280))]
        for name, page in pages:
            with self.subTest(name):
                self.until(page, lambda: page.held, f"{name} was never asked for")
                page.wait_for_function(f"() => {REASON} === {json.dumps(LOADING)}", timeout=20000)
                page.wait_for_function(LOCKED, timeout=5000)
                self.nothing_happens(page)
                self.release(page)
                page.wait_for_function("() => !document.getElementById('editor').inert", timeout=60000)
                self.assertEqual(page.evaluate(READ_FORM), FORM)
                self.assertEqual(page.evaluate(REASON), "")
                self.assertEqual(page.evaluate("getComputedStyle(document.getElementById('editor')).opacity"), "1")
                self.assertEqual(self.saved_by_continue(page), {k: SAVED_LEAGUE[k] for k in ("scoring", "teams", "roster")})
                self.assertEqual(page.errors, [])

    def test_a_slow_script_locks_the_form_and_says_so(self):
        """JEG-2194: the lock and its reason do not wait for the page's scripts."""
        for name, page in [(name, self.settings(hold=name)) for name in SCRIPTS]:
            with self.subTest(name):
                self.until(page, lambda: page.held, f"{name} was never asked for")
                page.wait_for_function(f"() => (document.querySelector('.ddf-actionbar') || {{innerText: ''}}).innerText.includes({json.dumps(LOADING)})",
                                       timeout=5000)
                page.wait_for_function(LOCKED, timeout=5000)
                self.press(page, "#lineup-bench")
                page.keyboard.type("15")
                self.press(page, CONTINUE)
                page.wait_for_timeout(300)
                self.assertEqual(page.input_value("#lineup-bench"), "7", "the form took a change")
                self.assertEqual((page.evaluate(SAVED), page.url.endswith("/settings.html")), (SAVED_LEAGUE, True))
                self.release(page)
                page.wait_for_function("() => !document.getElementById('editor').inert", timeout=60000)
                self.assertEqual(page.evaluate(READ_FORM), FORM)
                self.assertEqual(page.locator(".ddf-actionbar").count(), 1)
                self.assertEqual(page.errors, [])

    def test_a_suspended_tab_still_loads(self):
        """JEG-2194: two minutes asleep do not use up the minute the engine waits for its data."""
        page = self.settings(hold=FILES[0], clock=True)
        self.until(page, lambda: page.held, "the file was never asked for")
        page.wait_for_function("() => window.DDF && DDF.league", timeout=30000)
        page.clock.fast_forward(120000)
        page.wait_for_timeout(500)
        self.assertNotEqual(page.evaluate(REASON), FAILED)
        self.release(page)
        page.wait_for_function("() => !document.getElementById('editor').inert", timeout=60000)
        self.assertEqual(page.evaluate(READ_FORM), FORM)

    def test_a_browser_without_inert_still_waits(self):
        """JEG-2194: an older browser knows the attribute only as text; Continue still waits and the dimming still ends."""
        page = self.settings(hold=FILES[0], script="delete HTMLElement.prototype.inert;")
        page.wait_for_function(f"() => {REASON} === {json.dumps(LOADING)}", timeout=30000)
        page.wait_for_selector(CONTINUE, timeout=20000)
        self.press(page, CONTINUE)
        page.wait_for_timeout(300)
        self.assertEqual((page.evaluate(SAVED), page.url.endswith("/settings.html")), (SAVED_LEAGUE, True))
        self.assertIsNone(page.evaluate("sessionStorage.getItem('ddf:league')"))
        self.release(page)
        page.wait_for_function("() => !document.getElementById('editor').inert", timeout=60000)
        page.wait_for_timeout(600)
        self.assertEqual(page.evaluate("getComputedStyle(document.getElementById('editor')).opacity"), "1")
        self.assertEqual(page.evaluate(READ_FORM), FORM)

    def test_a_clock_set_back_still_gives_up(self):
        page = self.settings(hold=FILES[0], clock=True)
        self.until(page, lambda: page.held, "the file was never asked for")
        page.wait_for_function("() => window.DDF && DDF.league", timeout=30000)
        now = page.evaluate("Date.now()")
        page.clock.set_system_time(now / 1000 - 3600)   # seconds here, not milliseconds
        self.assertLess(page.evaluate("Date.now()"), now)
        page.clock.run_for(125000)   # a file that never arrives is asked for three times (15, 30 and 60 s), then the engine gives up
        page.wait_for_function(f"() => {REASON} === {json.dumps(FAILED)}", timeout=10000)
        self.release(page)

    def test_a_damaged_saved_league_still_loads(self):
        damaged = {"v": 1, "activeId": "w", "workspaces": [{"id": "w", "name": "L", "myTeamId": "t1", "teams": [
            None, {"id": "t1", "name": "Mine", "entries": [{"name": "Josh Allen", "pos": "QB"}]}]}]}
        page = self.settings(script="localStorage.setItem('ddf.v2.workspaces', %s);" % json.dumps(json.dumps(damaged)))
        page.wait_for_function("() => !document.getElementById('editor').inert", timeout=60000)
        self.assertEqual(page.evaluate(READ_FORM), FORM)
        self.assertEqual(page.evaluate("DDF.league.current().me"), 1)
        self.assertEqual(page.evaluate("DDF.engine.league().mine"), "t1")

    def test_a_locked_form_confirms_nothing(self):
        """A submit from a script, the only way to one while locked, does not become the visit's league."""
        page = self.settings(hold=FILES[0])
        page.wait_for_function(LOCKED, timeout=20000)
        page.evaluate("document.getElementById('editor').requestSubmit()")
        self.assertIsNone(page.evaluate("sessionStorage.getItem('ddf:league')"))

    def test_an_edit_right_after_loading_is_saved(self):
        page = self.settings()
        page.click(MORE_BENCH, timeout=60000)   # waits until the button takes clicks
        self.assertEqual(page.input_value("#lineup-bench"), "10")
        page.wait_for_timeout(500)
        self.assertEqual(page.evaluate(READ_FORM), FORM[:5] + ["10"], "a late fill undid the change")
        self.assertEqual(self.saved_by_continue(page), {"scoring": "half_ppr", "teams": 10, "roster": {**ROSTER, "BENCH": 10}})

    def test_a_league_that_never_loads(self):
        """The page says so, and still saves nothing: when a script does not arrive, and when the values never do."""
        page = self.settings(fail="ddf-league.js")
        page.wait_for_function(f"() => {REASON} === {json.dumps(FAILED)}", timeout=20000)
        self.nothing_happens(page)

        page = self.settings(fail=FILES[0], clock=True)
        page.wait_for_function("() => window.DDF && DDF.league", timeout=30000)
        self.assertNotEqual(page.evaluate(REASON), FAILED)
        page.clock.run_for(61000)   # the engine gives up after a minute
        page.wait_for_function(f"() => {REASON} === {json.dumps(FAILED)}", timeout=10000)
        self.assertTrue(page.evaluate("document.getElementById('editor').inert"))
        self.assertEqual(page.evaluate(SAVED), SAVED_LEAGUE)

    def test_a_league_link_still_wins(self):
        page = self.settings()
        page.wait_for_function("() => DDF.link && !document.getElementById('editor').inert", timeout=60000)
        token = page.evaluate("""() => DDF.link.encodeToken({v: 1, view: 'team', settings: {scoring: 'standard', teams: 14,
            superflex: false, slots: [1, 2, 2, 1, 1, 6]}, teams: []})""")
        page = self.settings(hold=FILES[1], link="#" + token if token.startswith("s=") else "#s=" + token)
        page.wait_for_function(LOCKED, timeout=20000)
        self.release(page)
        page.wait_for_function("() => !document.getElementById('editor').inert", timeout=60000)
        self.assertEqual(page.evaluate(READ_FORM), ["Standard", "14", "2", "1", "0", "6"])


class StorageBlocked(Rendered):
    """Blocked: reading window.localStorage throws, as Chrome does when a reader blocks site data."""
    ENGINE = "() => window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls() && DDF.engine.players().length > 100"

    def open_all(self, script: str, names=PAGES):
        """The pages by name, loaded four at a time."""
        for at in range(0, len(names), 4):
            batch = []
            for name in names[at:at + 4]:
                page = self.page(script)
                page.goto(f"{self.base}/{name}.html", wait_until="commit", timeout=60000)
                batch.append((name, page))
            for name, page in batch:
                page.wait_for_load_state("load", timeout=60000)
                if name != "setup":   # the one page without the value engine
                    page.wait_for_function(self.ENGINE, timeout=60000)
                page.wait_for_timeout(300)
                yield name, page
                page.context.close()

    def test_no_page_reports_an_error(self):
        local = BLOCK % "localStorage"
        for label, script in (("all storage", local + BLOCK % "sessionStorage"), ("localStorage, one team entered", ONE_TEAM + local)):
            for name, page in self.open_all(script):
                with self.subTest(label, page=name):
                    self.assertEqual(page.errors, [])

    def test_settings_says_changes_are_not_kept(self):
        for name, page in self.open_all(BLOCK % "localStorage", ("settings",)):
            page.wait_for_function("() => !document.getElementById('editor').inert", timeout=60000)
            status = "document.getElementById('settings-status').textContent"
            self.assertEqual(page.evaluate(status), NOT_KEPT)
            page.click(MORE_BENCH)
            page.evaluate("() => { document.getElementById('settings-status').textContent = ''; document.getElementById('editor').requestSubmit(); }")
            self.assertEqual(page.evaluate(status), NOT_KEPT)
            self.assertEqual(page.evaluate("DDF.engine.settings().roster.BENCH"), 8, "the change applies for this visit")
            self.assertEqual(page.evaluate("() => { const p = DDF.engine.players()[0]; DDF.engine.overrides.set(p.key, 50); return DDF.engine.overrides.get(p.key); }"),
                             50, "a reader's own value applies for this visit")
            self.assertEqual(page.errors, [])

    def test_start_fresh_clears_the_visit(self):
        for name, page in self.open_all(ONE_TEAM + BLOCK % "localStorage", ("settings",)):
            page.evaluate("() => DDF.startFresh.wipe({overrides: true})")
            self.assertIsNone(page.evaluate("sessionStorage.getItem('ddf:pasted')"))
            self.assertTrue(page.evaluate("document.title").startswith("Add your league rosters"), "it stopped half way")


if __name__ == "__main__":
    unittest.main()
