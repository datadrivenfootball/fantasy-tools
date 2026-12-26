"""JEG-2222: Build a Trade while the player values load, when they do not load, and when they come late (the built private
page; the public one is in test_public_site_render.py). A reader who has a league is never told to add it; without a league
the page says what it always said; values that come late give the page a normal load gives.
JEG-2223: on every page, private and public, an element that is marked hidden does not show.
"""
from __future__ import annotations

import time
import unittest

from tests._dist_server import DIST
from tests.test_jeg2211_team_values_fail_render import FAILED, NEVER, WHEN_TOLD, WHOLE, LeaguePages

PAGE = "build.html"
ENGINE_FAILED = "The value engine did not load. Reload the page to try again."
# The parts of the page that ask for a league, and those of them that are on the screen.
CARDS = ["league-off", "any-noleague", "roster-off"]
ASKS = r"""(() => [...document.querySelectorAll('main *')].filter(e => e.checkVisibility() && !e.children.length
  && /add your (league|roster)|paste my league|add my roster/i.test(e.textContent)).map(e => e.textContent.trim()))()"""
WATCH = """window.__asked = []; (function look() { try { %s.forEach(t => window.__asked.includes(t) || window.__asked.push(t)); }
  catch (e) {} requestAnimationFrame(look); })();""" % ASKS
SHOWN_CARDS = "[...document.querySelectorAll('.lock-card')].filter(e => e.checkVisibility()).map(e => e.dataset.only)"
STATUS = "document.getElementById('build-status').textContent"
LIVE = "document.body.classList.contains('build-live')"
PRESSED = "[...document.querySelectorAll('#mode-bar [aria-pressed=true]')].map(b => b.dataset.pickKind || b.dataset.mode)"

# Marks each element hidden in turn; returns those that still have a box. A slide of a slideshow keeps its box on purpose
# (.connect .slideshow .slide[hidden]: every slide has the same height) and is made invisible instead. Find's filters are always open
# (.find-page #find-filters): the button that hid them is gone.
STILL_SHOWN = r"""() => { const out = new Set();
  for (const e of document.querySelectorAll('body *')) {
    if (e.closest('svg') && e.localName !== 'svg' || /^(option|optgroup|script|style|template)$/.test(e.localName)) continue;
    const was = e.hasAttribute('hidden'); e.setAttribute('hidden', '');
    const s = getComputedStyle(e);
    if (s.display !== 'none' && !(e.matches('.slideshow .slide') && s.visibility === 'hidden') && !e.matches('.find-page #find-filters')) out.add(e.localName + (e.id ? '#' + e.id : '') + '.' + e.classList.value);
    if (!was) e.removeAttribute('hidden');
  }
  return [...out]; }"""


class BuildTradeLoadRenderTest(LeaguePages):
    def open(self, limits, kind=None, width=1280):
        return self.pages(limits, kind, width, names=(PAGE,))

    def watch(self, page):
        page.add_init_script(WATCH)
        page.wait_for_load_state("load")   # a reload during the first load can hang
        page.reload(wait_until="load")

    def same(self, late, normal, what):
        """Both pages settle on the same content. Notes that come after the first draw (injuries, news) need no fixed wait."""
        end = time.monotonic() + 25
        while (now := late.evaluate(WHOLE)) != (want := normal.evaluate(WHOLE)) and time.monotonic() < end:
            late.wait_for_timeout(100)
        self.assertEqual(now, want, what)

    def test_a_reader_with_a_league_is_never_told_to_add_it(self):
        for kind, width in (("saved", 1280), ("saved", 375), ("pasted", 1280)):
            with self.subTest(league=kind, width=width), self.open(NEVER, kind, width) as pages:
                page = pages[PAGE]
                self.watch(page)
                self.until(page, f"{STATUS} !== ''", "it does not say that the values did not load")
                self.assertEqual(page.evaluate("window.__asked"), [], "told to add a league")
                self.assertEqual(page.evaluate(STATUS), FAILED)
                self.assertTrue(page.is_visible("#build-status"))
                self.assertFalse(page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"))

    def test_nothing_asks_for_a_league_before_the_scripts_run(self):
        """Whether there is a league is known only then."""
        with self.open(NEVER) as pages:
            context = self.browser.new_context(java_script_enabled=False)
            self.addCleanup(context.close)
            page = context.new_page()
            page.goto(pages[PAGE].url, wait_until="load")
            for selector in [f'[data-only="{c}"]' for c in CARDS] + ["#wv-roster-entry"]:
                self.assertEqual(page.locator(selector).count(), 1, selector)
                self.assertFalse(page.is_visible(selector), selector)

    def test_without_a_league_the_page_says_what_it_said(self):
        with self.open(NEVER) as pages:
            page = pages[PAGE]
            self.until(page, f"{SHOWN_CARDS}.length > 0", "it does not ask for a league")
            self.until(page, f"{STATUS} !== ''", "it does not say that the values did not load")
            self.assertEqual(page.evaluate(STATUS), ENGINE_FAILED)
            self.assertEqual(page.evaluate(SHOWN_CARDS), CARDS)
            self.assertTrue(page.is_visible("#wv-roster-entry"))

    def test_values_that_come_late_give_the_normal_page(self):
        for kind in ("saved", "pasted", None):
            with self.subTest(league=kind), self.open({}, kind) as normal, self.open(WHEN_TOLD, kind) as late:
                self.until(late[PAGE], f"{STATUS} !== ''", "no message before the values came")
                late[PAGE].evaluate("window.__go = true")
                for page in (late[PAGE], normal[PAGE]):
                    self.until(page, LIVE, "the page never started")
                self.same(late[PAGE], normal[PAGE], "not the page a normal load gives")
                self.assertEqual(late[PAGE].evaluate(STATUS), "")

    def test_a_choice_made_during_the_wait_is_kept(self):
        """The buttons work before the values are in: nothing throws (self.pages checks), and the page opens as chosen."""
        for button, pressed in (("[data-pick-kind=waivers]", ["waivers", "league"]), ("[data-mode=league]", ["trade", "league"])):
            with self.subTest(button=button), self.open(WHEN_TOLD, "saved") as pages:
                page = pages[PAGE]
                self.until(page, "!!window.DDFBuild", "the page's script never ran")
                page.click(button)
                self.assertEqual(page.get_attribute(button, "aria-pressed"), "true")
                page.evaluate("window.__go = true")
                self.until(page, LIVE, "the page never started")
                self.assertEqual(page.evaluate(PRESSED), pressed)


class HiddenIsHiddenTest(LeaguePages):
    """JEG-2223: a rule that sets display (.row, .next-step) must not win over the hidden attribute, on any page."""

    def test_no_element_of_a_page_shows_when_it_is_marked_hidden(self):
        names = sorted(p.name for p in DIST.glob("*.html") if "styles.css" in p.read_text(encoding="utf-8"))
        self.assertIn("team.html", names)
        self.assertGreater(len(names), 12)
        for name in names:
            with self.subTest(page=name), self.pages({}, "saved", names=(name,)) as pages:
                page = pages[name]
                page.wait_for_load_state("load")
                self.until(page, "!window.DDF || !DDF.league || !!DDF.league.current()", "the league never came")
                self.assertEqual(page.evaluate(STILL_SHOWN), [])


if __name__ == "__main__":
    unittest.main()
