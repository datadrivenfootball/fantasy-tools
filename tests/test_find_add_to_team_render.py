"""JEG-1864: "Add to my team" on find.html's waiver pickup cards once a league is loaded.

find-page.js pickup cards had only "Evaluate pickup"; waivers.html had "Add to my team" (JEG-1539). Once a league is loaded the
site sends readers to find.html#sec-waivers, so they never saw it.

The league: full rosters with a spare DEF on my team (tests/test_waiver_kdef_jump.py), so every pickup names a drop, and the
available players are a list entered on Waivers (ddf:available), as a reader who pasted the waiver wire has.

What we guard, on the rendered pages:
- find.html: every pickup card has "Add to my team". Clicking it on the second card asks about that card's players (the confirm
  names the add and the drop); confirming stores that card's data-add / data-drop in ddf:moves, applies the move to my team,
  takes the player off the entered available list (as waivers.html does) and says so in the status and moves lines; undo
  empties ddf:moves and says so.
- With "Include kickers and defenses" on, a card whose drop is a kicker or defense offers no "Add to my team" (a roster move
  here cannot drop one: ddf-league.js applyMoves only drops priced players) and says to make the move on the league site;
  find.html and waivers.html alike.
- No page errors.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_ddf_why import _launch
from tests.test_team_engine_parity import seed_script
from tests.test_waiver_kdef_jump import FIND_DRAWN, spare_def_league
from tests.test_waiver_open_spots import LEAGUE_READY

ENTER_AVAILABLE = ("() => { const list = DDF.league.current().waivers.slice(0, 40).map(r => ({n: r.n, pos: r.pos}));"
                   " DDF.state.set('available', {source: 'list', players: list}); return list.length; }")
STATE = ("() => ({moves: DDF.state.get('moves', []), available: (DDF.state.get('available', {}).players || []).map(p => p.n),"
         " mine: DDF.league.myTeam().players.filter(p => !p.unpriced).map(p => String(p.key)),"
         " status: document.querySelector('#pk-moves-status').textContent, line: document.querySelector('#pk-moves-line').textContent,"
         " undoHidden: document.querySelector('#pk-undo-move').hidden, confirmHidden: document.querySelector('#pk-confirm-move').hidden})")
# Each card: [drop key, has "Add to my team", has the league-site note].
CARD_BUTTONS = ("(sel) => [...document.querySelectorAll(sel + ' [data-pickup]')].map(c => [c.dataset.drop,"
                " !!c.querySelector('button[data-add-move]'), !!c.querySelector('[data-kdef-drop]')])")


class FindAddToTeamRenderTest(unittest.TestCase):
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

    def _page(self, browser, base, url, width):
        page = browser.new_page(viewport={"width": width, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(seed_script(spare_def_league()))
        page.goto(f"{base}/{url}", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function(LEAGUE_READY, timeout=120000)
        return page, errors

    def test_add_to_my_team_on_the_second_card(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for width in (1280, 390):
                    tag = f"{width} wide: "
                    page, errors = self._page(browser, base, "find.html", width)
                    self.assertGreater(page.evaluate(ENTER_AVAILABLE), 2)
                    page.reload(wait_until="domcontentloaded")
                    page.wait_for_function(LEAGUE_READY, timeout=120000)
                    page.wait_for_function(FIND_DRAWN, timeout=120000)
                    self.assertEqual(page.text_content("#pickup-source"), "From the available players you entered on Waivers.")
                    page.evaluate("() => { const b = document.querySelector('#pickup-basis'), m = document.querySelector('#minimum-gain');"
                                  " b.value = 'both'; m.value = '0'; m.dispatchEvent(new Event('change', {bubbles: true})); }")
                    cards = page.locator("#pickup-cards [data-pickup]")
                    self.assertGreaterEqual(cards.count(), 2, tag + "the flow needs a second card")
                    buttons = page.evaluate(CARD_BUTTONS, "#pickup-cards")
                    self.assertTrue(all(b for _, b, _ in buttons), tag + f"every card offers Add to my team: {buttons}")

                    card = cards.nth(1)
                    add_key, drop_key = card.get_attribute("data-add"), card.get_attribute("data-drop")
                    drop_name, add_text = [b.text_content() for b in card.locator(".pk-side b").all()]
                    add_name = add_text.rsplit(" · ", 1)[0]
                    self.assertTrue(drop_key, tag + "a full roster's pickup names a drop")
                    card.locator("button[data-add-move]").click()
                    self.assertFalse(page.evaluate(STATE)["confirmHidden"], tag + "the confirm opens")
                    confirm = page.text_content("#pk-confirm-text")
                    self.assertIn(add_name, confirm, tag + "the confirm names the clicked card's add")
                    self.assertIn(drop_name, confirm, tag + "the confirm names the clicked card's drop")

                    page.click("#pk-confirm-yes")
                    page.wait_for_function(FIND_DRAWN, timeout=120000)
                    s = page.evaluate(STATE)
                    self.assertTrue(s["confirmHidden"])
                    self.assertEqual([(m["add"], m["drop"]) for m in s["moves"]], [(add_key, drop_key)], tag + "ddf:moves holds the clicked card")
                    self.assertIn(add_key, s["mine"], tag + "the add joins my team")
                    self.assertNotIn(drop_key, s["mine"], tag + "the drop leaves my team")
                    self.assertNotIn(add_name, s["available"], tag + "the add leaves the entered available list")
                    self.assertEqual(s["status"], f"{add_name} moved to your team.")
                    self.assertEqual(s["line"], "1 roster move kept in this browser.")
                    self.assertFalse(s["undoHidden"])

                    page.click("#pk-undo-move")
                    page.wait_for_function(FIND_DRAWN, timeout=120000)
                    s = page.evaluate(STATE)
                    self.assertEqual(s["moves"], [], tag + "undo empties ddf:moves")
                    self.assertNotIn(add_key, s["mine"])
                    self.assertIn(drop_key, s["mine"])
                    self.assertEqual(s["status"], "Last move undone.")
                    self.assertEqual(s["line"], "")
                    self.assertTrue(s["undoHidden"])
                    self.assertEqual(errors, [], tag)
                    page.close()
            finally:
                browser.close()

    def test_kdef_drop_offers_no_add_to_my_team(self):
        toggle = ("() => { const c = document.querySelector('#include-kdef'); c.checked = true;"
                  " c.dispatchEvent(new Event('change', {bubbles: true})); }")
        any_kdef = "(sel) => [...document.querySelectorAll(sel + ' [data-pickup]')].some(c => c.dataset.drop.startsWith('x:'))"
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for url, sel in (("find.html", "#pickup-cards"), ("waivers.html", "#adds")):
                    page, errors = self._page(browser, base, url, 1280)
                    if url == "find.html":
                        page.wait_for_function(FIND_DRAWN, timeout=120000)
                    else:
                        page.wait_for_function("() => DDF.waiversPage && DDF.waiversPage.last()", timeout=120000)
                    page.evaluate(toggle)
                    page.wait_for_function(any_kdef, arg=sel, timeout=120000)
                    cards = page.evaluate(CARD_BUTTONS, sel)
                    for drop, has_button, has_note in cards:
                        kdef = drop.startswith("x:")
                        self.assertEqual(has_button, not kdef, f"{url}: Add to my team only when the drop can be applied: {drop}")
                        self.assertEqual(has_note, kdef, f"{url}: a kicker or defense drop says to use the league site: {drop}")
                    self.assertEqual(errors, [], url)
                    page.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
