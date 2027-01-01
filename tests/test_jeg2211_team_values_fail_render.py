"""JEG-2211: Team, Pick players and Pick trading partners when the player values do not load (the built private pages; the
public ones are in test_public_site_render.py). A reader who has a league is told that the values did not load, not to add
a league; without a league the pages say what they always said; values that come late give the page a normal load gives.
"""
from __future__ import annotations

import contextlib
import json
import unittest

from tests import _render_env
from tests._dist_server import chromium_executable
from tests.test_hung_data_file import LATE, LIMITS, server
from tests.test_waiver_open_spots import sized_league

FAILED = "The values did not load. Reload the page to try again."
PAGES = ("team.html", "explore.html", "partners.html")
READY = "engineReady && performance.now() > 3500,"
# The same page, with an engine that is ready only once the test says so: a clock would depend on how fast the machine is.
WHEN_TOLD = {**LATE, "assets/curve-widget.js": [(old, new.replace(READY, "engineReady && !!window.__go,")) for old, new in LATE["assets/curve-widget.js"]]}
NEVER = WHEN_TOLD
# JEG-2223: the row on each page that is for a team's players, hidden when there are none.
ROW = {"team.html": ".next-end", "explore.html": ".roster-heading"}
NOTE = {"team.html": "#values-fail-note", "explore.html": "#no-league", "partners.html": "#no-league"}

# What a reader is told: "failed", "add" (add your league), or null. It counts only what is on the screen.
SAID = r"""(() => { const text = [...document.querySelectorAll('main, .ddf-actionbar')].map(e => e.innerText).join(' ');
  return /did not load/.test(text) ? 'failed' : /add your league/i.test(text) ? 'add' : null; })()"""
WATCH = """window.__said = []; (function look() { try { const s = %s; if (s && !window.__said.some(x => x[0] === s)) window.__said.push([s, performance.now()]); }
  catch (e) {} setTimeout(look, 50); })();""" % SAID
# Every element of the page and its action bar that is not hidden, with its attributes (sorted) and its text, one per line.
# A link that was off keeps tabindex=0, which a link has anyway.
WHOLE = r"""() => { const out = ['body ' + [...document.body.classList].sort()];
  const walk = (e, deep) => { if (e.nodeType === 3) { if (e.data.trim()) out.push(deep + e.data.trim()); return; }
    if (e.nodeType !== 1 || e.hidden || /^(SCRIPT|STYLE)$/.test(e.tagName)) return;
    out.push(deep + e.tagName + ' ' + [...e.attributes].filter(a => !(a.name === 'tabindex' && a.value === '0' && e.hasAttribute('href'))).map(a => a.name + '=' + a.value).sort().join(' ')); e.childNodes.forEach(c => walk(c, deep + ' ')); };
  document.querySelectorAll('main, .ddf-actionbar').forEach(e => { out.push('shown: ' + getComputedStyle(e).visibility); walk(e, ''); });
  return out; }"""


def league(kind):
    """Storage for the league the reader has: saved in the browser, or pasted this visit."""
    pasted = sized_league(13)
    if kind == "pasted":
        return "sessionStorage", "ddf:pasted", pasted
    teams = [{"id": f"t{i}", "name": t["name"], "entries": t["players"]} for i, t in enumerate(pasted["teams"])]
    return "localStorage", "ddf.v2.workspaces", {"v": 1, "activeId": "w", "workspaces": [{"id": "w", "name": "L", "myTeamId": "t0", "teams": teams}]}


class LeaguePages(unittest.TestCase):
    """The browser and the pages, for a reader with a league or without one. No tests of its own (JEG-2222 uses it too)."""
    maxDiff = 4000

    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = cls.playwright.chromium.launch(executable_path=chromium_executable(cls.playwright), args=_render_env.HERMETIC_ARGS)
        cls.addClassCleanup(cls.browser.close)

    @contextlib.contextmanager
    def pages(self, limits, kind=None, width=1280, names=PAGES, **broken):
        """The pages at once, each with its own server and storage: {name: page}. Nothing may throw."""
        with contextlib.ExitStack() as stack:
            out, thrown = {}, []
            for name in names:
                base = stack.enter_context(server(limits, **broken))[0]
                context = self.browser.new_context(viewport={"width": width, "height": 900}, reduced_motion="reduce")
                stack.callback(context.close)
                page = out[name] = context.new_page()
                page.on("pageerror", lambda e, name=name: thrown.append(f"{name}: {e}"))
                page.route(lambda u, base=base: not u.startswith(base), lambda r: r.abort())
                if kind:
                    store, key, value = league(kind)
                    page.add_init_script(f"if (!sessionStorage.getItem('seeded')) {{ {store}.setItem({json.dumps(key)}, {json.dumps(json.dumps(value))}); sessionStorage.setItem('seeded', '1'); }}")
                page.add_init_script(WATCH)
                page.goto(f"{base}/{name}", wait_until="commit")
            yield out
            self.assertEqual(thrown, [])

    def until(self, page, js, what, timeout=20000):
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        try:
            page.wait_for_function(f"() => {{ try {{ return {js}; }} catch (e) {{ return false; }} }}", timeout=timeout)
        except PlaywrightTimeout:
            self.fail(f"{page.url}: {what}; it says {page.evaluate(SAID)!r}: {page.inner_text('main')[:300]!r}")


class TeamValuesFailRenderTest(LeaguePages):
    def loaded(self, page):
        self.until(page, "!!DDF.league.current() || (DDF.engine.controls() && !DDF.engine.league())", "the values never came")
        page.wait_for_timeout(800)
        return page.evaluate(WHOLE)

    def test_a_reader_with_a_league_is_told_the_values_did_not_load(self):
        for kind, width in (("saved", 1280), ("saved", 375), ("pasted", 1280)):
            with self.pages(NEVER, kind, width) as pages:
                for name, page in pages.items():
                    with self.subTest(page=name, league=kind, width=width):
                        self.until(page, f"{SAID} === 'failed'", "it does not say the values did not load", 8000)
                        page.wait_for_timeout(200)
                        self.assertEqual([s for s, _ in page.evaluate("window.__said")], ["failed"], "never told to add a league")
                        self.assertEqual(page.inner_text(NOTE[name]).strip(), FAILED)
                        self.assertTrue(page.is_visible(NOTE[name]))
                        self.assertFalse(page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"))
                        if name == "partners.html":   # with waivers there is something to go on with; without, the button says why not
                            page.evaluate("DDF.league.setSkipped(['Team 05'])")
                            page.uncheck("#waivers-switch")
                            self.assertEqual(page.evaluate("DDF.league.skipped()"), ["Team 05"], "the reader's skipped teams are kept")
                        if name in ROW:
                            self.assertEqual(page.locator(ROW[name]).count(), 1)
                            self.assertFalse(page.is_visible(ROW[name]), f"{ROW[name]} is marked hidden")
                        if name == "explore.html":   # with no players to include, the button still says why
                            page.evaluate("document.getElementById('select-all').click()")
                        self.assertEqual(page.inner_text(".ddf-actionbar__sum").strip(), FAILED)
                        self.assertEqual(page.get_attribute(".ddf-actionbar__next", "aria-disabled"), "true")

    def test_include_everyone_before_the_first_draw(self):
        """Pick players shows the button from the start. With no players yet it changes nothing: Next keeps working as it
        did, and the players the reader held stay held."""
        with self.pages(WHEN_TOLD, "saved", names=("explore.html",)) as pages:
            page = pages["explore.html"]
            self.until(page, "!!document.getElementById('select-all').onclick && !!DDF.league", "the page's script never ran")
            page.evaluate("DDF.league.setHeld(['x'])")
            state = "[document.getElementById('continue').outerHTML, document.getElementById('gate-reason').textContent, DDF.league.held().join()]"
            before = page.evaluate(state)
            page.evaluate("document.getElementById('select-all').click()")
            self.assertEqual(page.evaluate(state), before)

    def test_without_a_league_the_pages_say_what_they_said(self):
        with self.pages(NEVER) as pages:
            for name, page in pages.items():
                with self.subTest(page=name):
                    self.until(page, f"{SAID} === 'add'", "it does not say to add a league", 8000)
                    page.wait_for_timeout(200)
                    self.assertEqual([s for s, _ in page.evaluate("window.__said")], ["add"])
                    self.assertTrue(page.is_visible("#no-league"))
                    self.assertTrue(page.is_visible("#no-league a[href='connect.html']"))
                    if name in ROW:
                        self.assertFalse(page.is_visible(ROW[name]), f"{ROW[name]} is marked hidden")
                    if name == "partners.html":
                        page.uncheck("#waivers-switch")
                    self.assertEqual(page.inner_text(".ddf-actionbar__sum").strip(), "Add your league first")

    def test_values_that_come_late_give_the_normal_page(self):
        for kind in ("saved", None):
            with self.pages({}, kind) as normal, self.pages(WHEN_TOLD, kind) as late:
                for name in PAGES:
                    with self.subTest(page=name, league=kind):
                        self.until(late[name], f"{SAID} === '{'failed' if kind else 'add'}'", "no message before the values came")
                        late[name].evaluate("window.__go = true")
                        now = self.loaded(late[name])
                        self.assertEqual(now, self.loaded(normal[name]))
                        if not kind:
                            continue
                        # The reader's league goes away on the open page (another tab cleared it): the page says so itself again.
                        for page in (late[name], normal[name]):
                            page.evaluate("localStorage.removeItem('ddf.v2.workspaces'); dispatchEvent(new StorageEvent('storage', {key: 'ddf.v2.workspaces'}))")
                            self.assertEqual(page.evaluate(SAID), "add")
                            self.assertTrue(page.is_visible("#no-league a[href='connect.html']"))
                        self.assertEqual(late[name].evaluate(WHOLE), normal[name].evaluate(WHOLE))

    def test_no_message_while_a_file_is_still_on_its_way(self):
        """The data file hangs every time. The site asks three times (1.5, 3 and 6 s here); neither message comes before that."""
        for kind in ("saved", None):
            with self.pages(LIMITS, kind, how="hang", times=99) as pages:
                for name, page in pages.items():
                    with self.subTest(page=name, league=kind):
                        self.until(page, "window.__said.length > 0", "no message at all")
                        said, at = page.evaluate("window.__said")[0]
                        self.assertEqual(said, "failed" if kind else "add")
                        self.assertGreater(at, 10500)


if __name__ == "__main__":
    unittest.main()
