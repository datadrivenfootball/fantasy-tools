"""JEG-1864: "Add to my team" missing from waiver pickup cards on find.html with a league loaded.

find-page.js pickup cards had only "Evaluate pickup"; waivers-page.js had both "Add to my team" and
"Evaluate pickup". Once a league is loaded users are directed to find.html#sec-waivers, so they never
saw the "Add to my team" button.

What we guard, on find.html with the seeded league at 1440x900 and 390x844:
- Every rendered pickup card in #pickup-cards carries a button[data-add-move] ("Add to my team").
- Clicking "Add to my team" on the first card shows the confirm dialog (pk-confirm-move visible).
- The confirm dialog has a text, Cancel and Confirm buttons; Cancel hides it again.
- No page errors.

Discrimination: without the fix, button[data-add-move] does not exist in #pickup-cards and the first
assertion fails.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_find_engine_parity import APPLY, READY
from tests.test_team_engine_parity import seed_script, seeded_league

READ = r"""() => {
  const cards = [...document.querySelectorAll('#pickup-cards [data-pickup]')];
  const addBtns = [...document.querySelectorAll('#pickup-cards button[data-add-move]')];
  const confirmEl = document.getElementById('pk-confirm-move');
  return {
    cards: cards.length,
    addBtns: addBtns.length,
    confirmHidden: !confirmEl || confirmEl.hidden,
    confirmText: confirmEl ? confirmEl.querySelector('#pk-confirm-text').textContent : '',
    wide: document.documentElement.scrollWidth - window.innerWidth
  };
}"""

CLICK_FIRST_ADD = r"""() => {
  const b = document.querySelector('#pickup-cards button[data-add-move]');
  if (!b) return false;
  b.click();
  return true;
}"""

CLICK_CANCEL = r"""() => {
  const b = document.getElementById('pk-confirm-no');
  if (b) b.click();
  return true;
}"""


class FindAddToTeamRenderTest(unittest.TestCase):
    def test_add_to_team_button(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        if not (DIST / "find.html").exists():
            raise _render_env.unavailable("dist/find.html is not built")
        with serve(DIST) as base, sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(
                    args=_render_env.HERMETIC_ARGS,
                    executable_path=_render_env.chromium_executable(),
                )
            except Exception as exc:  # noqa: BLE001
                raise _render_env.unavailable(f"Chromium not available: {exc}") from exc
            try:
                for w, h in ((1440, 900), (390, 844)):
                    tag = f"{w}x{h}: "
                    page = browser.new_page(viewport={"width": w, "height": h})
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.route(lambda u: not u.startswith(base), lambda r: r.abort())
                    lg = seeded_league()
                    del lg["teams"][lg["me"]]["players"][1:3]  # remove 2 from my team so waiver cards appear
                    page.add_init_script(seed_script(lg))
                    page.goto(f"{base}/find.html", wait_until="domcontentloaded", timeout=60000)
                    page.evaluate(APPLY, ["ppr", 12, False])
                    page.wait_for_timeout(300)
                    page.wait_for_function(READY, timeout=120000)
                    # Wait for at least one pickup card to appear.
                    page.wait_for_function(
                        "() => document.querySelectorAll('#pickup-cards [data-pickup]').length > 0",
                        timeout=30000,
                    )
                    state = page.evaluate(READ)
                    self.assertGreater(state["cards"], 0, tag + "no pickup cards found")
                    self.assertEqual(
                        state["addBtns"], state["cards"],
                        tag + f"expected one [data-add-move] button per card; cards={state['cards']}, buttons={state['addBtns']}",
                    )
                    # Click the first "Add to my team" button and confirm the dialog appears.
                    clicked = page.evaluate(CLICK_FIRST_ADD)
                    self.assertTrue(clicked, tag + "button[data-add-move] not found after render")
                    after_click = page.evaluate(READ)
                    self.assertFalse(after_click["confirmHidden"], tag + "confirm dialog did not appear after click")
                    self.assertTrue(after_click["confirmText"], tag + "confirm text is empty")
                    # Cancel hides the dialog.
                    page.evaluate(CLICK_CANCEL)
                    after_cancel = page.evaluate(READ)
                    self.assertTrue(after_cancel["confirmHidden"], tag + "confirm dialog still visible after Cancel")
                    self.assertFalse(errors, tag + f"page errors: {errors}")
                    page.close()
            finally:
                browser.close()
