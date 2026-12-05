"""JEG-1867: waiver pickups leave kickers and defenses out by default; a toggle brings them back; "Jump to waivers".

Jeremy, 2026-12-05: "Don't start waiver recommendations with trading out defenses and kickers, but you can have a toggle
to include them noting we aren't evaluating their value yet. ... We should also have a button so the page just scrolls to
the waivers."

The league: 12 full 15-player rosters (13 skill players, a K and a DEF). My team's K and DEF lines are on the roster as
players, plus a spare DEF: 16 lines, so no open spot. A surplus kicker or defense is worth 0 when removed, so it ranks first
as every add's drop. The rule must choose another drop, not hide the pickup.

What we guard, on the rendered pages:
- find.html, default: pickups are shown, every one names a drop, and none adds or drops a K or DEF.
- find.html, "Include kickers and defenses" on: a DEF comes back as the drop; off again: gone again.
- waivers.html, default: adds are shown and none adds or drops a K or DEF; the toggle brings the DEF drop back.
- find.html "Jump to waivers" scrolls #sec-waivers into view, including when the Waiver pickups box was unchecked
  (the section hidden): the box is checked again and the section's top lands in the viewport.
- No page errors.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_ddf_why import _launch
from tests.test_team_engine_parity import seed_script
from tests.test_waiver_open_spots import LEAGUE_READY, full_paste_league

SPARE_DEF = "Spare Defense"


def spare_def_league() -> dict:
    """My team's kicker and defense lines read as players (as a chat link or a paste that keeps them on the roster does), plus
    the spare DEF: 16 lines against the league's 15, so no open spot, and one DEF more than the one slot needs."""
    league = full_paste_league()
    me = league["teams"][0]
    me["players"] += [{"name": u["name"], "key": None, "pos": u["pos"], "line": u["line"]} for u in me["unmatched"]]
    me["players"].append({"name": SPARE_DEF, "key": None, "pos": "DEF", "line": f"DEF {SPARE_DEF}"})
    me["unmatched"] = []
    return league


# Cards on either page: [add key, drop key, drop text, add text].
FIND_CARDS = ("() => [...document.querySelectorAll('#pickup-cards [data-pickup]')].map(c => [c.dataset.add, c.dataset.drop,"
              " c.querySelectorAll('.pk-side b')[0].textContent, c.querySelectorAll('.pk-side b')[1].textContent])")
WAIVER_CARDS = ("() => [...document.querySelectorAll('#adds [data-pickup]')].map(c => [c.dataset.add, c.dataset.drop,"
                " c.querySelectorAll('.wa-move b')[1].textContent, c.querySelectorAll('.wa-move b')[0].textContent])")
# find.html sets the pickup count once the search has finished and the pickups are drawn.
FIND_DRAWN = "() => document.querySelector('#pickup-count').textContent !== '' && !/^Searching/.test(document.querySelector('#search-status').textContent)"
KDEF = ("K", "DEF", "DST")


def kdef_cards(cards) -> list:
    """Cards that add or drop a kicker or defense (their keys are x:K:..., x:DEF:...; their text ends in the position)."""
    def is_kdef(key, text):
        return (key or "").startswith(("x:K:", "x:DEF:", "x:DST:")) or text.rsplit(" · ", 1)[-1] in KDEF or SPARE_DEF in text
    return [c for c in cards if is_kdef(c[0], c[3]) or is_kdef(c[1], c[2])]


class WaiverKDefJumpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        for page in ("find.html", "waivers.html"):
            if not (DIST / page).exists():
                raise _render_env.unavailable(f"dist/{page} is not built")
        cls.sync_playwright = staticmethod(sync_playwright)

    def _page(self, browser, base, url, width=1280, height=900):
        page = browser.new_page(viewport={"width": width, "height": height})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(seed_script(spare_def_league()))
        page.goto(f"{base}/{url}", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function(LEAGUE_READY, timeout=120000)
        return page, errors

    @staticmethod
    def _toggle(page, on: bool):
        page.evaluate("(on) => { const c = document.querySelector('#include-kdef'); c.checked = on;"
                      " c.dispatchEvent(new Event('change', {bubbles: true})); }", on)

    def _find_cards(self, page):
        page.wait_for_function(FIND_DRAWN, timeout=120000)
        return page.evaluate(FIND_CARDS)

    def test_find_default_shows_pickups_without_kdef_and_toggle_brings_them_back(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "find.html")
                self.assertFalse(page.is_checked("#include-kdef"), "kickers and defenses are off by default")
                cards = self._find_cards(page)
                self.assertTrue(cards, "a spare DEF must not hide every pickup: each add gets its best non-K/DEF drop")
                self.assertEqual(kdef_cards(cards), [], "by default no pickup adds or drops a kicker or defense")
                for add, drop, drop_text, _ in cards:
                    self.assertTrue(drop, f"a full roster's pickup names a drop: {drop_text}")
                note = page.text_content("#pickup-note")
                self.assertNotIn("Defense", note)

                self._toggle(page, True)
                page.wait_for_function("() => [...document.querySelectorAll('#pickup-cards [data-pickup]')].some(c => c.dataset.drop.startsWith('x:DEF:'))",
                                       timeout=120000)
                on = self._find_cards(page)
                self.assertTrue(any(c[1].startswith("x:DEF:") for c in on), f"the toggle brings a DEF back as the drop: {on[:3]}")

                self._toggle(page, False)
                page.wait_for_function("() => ![...document.querySelectorAll('#pickup-cards [data-pickup]')].some(c => c.dataset.drop.startsWith('x:'))",
                                       timeout=120000)
                off = self._find_cards(page)
                self.assertTrue(off)
                self.assertEqual(kdef_cards(off), [])
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_waivers_page_default_and_toggle(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "waivers.html", width=390)
                page.wait_for_function("() => DDF.waiversPage && DDF.waiversPage.last()", timeout=120000)
                self.assertFalse(page.is_checked("#include-kdef"))
                cards = page.evaluate(WAIVER_CARDS)
                self.assertTrue(cards, "a spare DEF must not hide every add on waivers.html")
                self.assertEqual(kdef_cards(cards), [])
                self.assertTrue(all(c[1] for c in cards), "a full roster's add names a drop")
                self._toggle(page, True)
                on = page.evaluate(WAIVER_CARDS)
                self.assertTrue(any(c[1].startswith("x:DEF:") for c in on), f"the toggle brings the DEF drop back: {on[:3]}")
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_jump_to_waivers_scrolls_to_the_section_even_when_hidden(self):
        in_view = ("() => { const s = document.querySelector('#sec-waivers'), r = s.getBoundingClientRect();"
                   " return !s.hidden && r.height > 0 && r.top >= -1 && r.top < innerHeight / 2; }")
        rect = "() => { const r = document.querySelector('#sec-waivers').getBoundingClientRect(); return [r.top, r.height, scrollY]; }"
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "find.html", height=700)
                self._find_cards(page)
                for hide in (False, True):
                    if hide:
                        page.uncheck("#see-waivers")
                        self.assertEqual(page.evaluate(rect)[1], 0, "unchecking Waiver pickups hides the section")
                    page.evaluate("() => scrollTo(0, 0)")
                    self.assertFalse(page.evaluate(in_view), f"the section starts below the fold: {page.evaluate(rect)}")
                    page.click("#jump-to-waivers")
                    page.wait_for_function(in_view, timeout=10000)
                    self.assertTrue(page.is_checked("#see-waivers"), "Jump to waivers turns the Waiver pickups box back on")
                    self.assertGreater(page.evaluate(rect)[2], 0, "the page scrolled")
                self.assertEqual(errors, [])
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
