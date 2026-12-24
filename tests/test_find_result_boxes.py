"""JEG-1763: Find a trade shows three boxes, Natural fit trades, Partner-neutral trades and Waiver pickups.

Jeremy, 2026-11-30: "include check boxes for natural fit trades, partner neutral trades and waivers, so you can unselect
trades to get to waivers if you want to."

What we guard (find.html, the seeded 12-team league, 390 and 1280 wide):
- The three boxes are there and checked by default; "Waiver pickups" is the old #see-waivers box (same id).
- Unchecking both trade boxes hides both trade sections and leaves Waiver pickups as the first results section shown.
- The Fit select and the trade boxes stay in step both ways (Fit: Natural fit checks only Natural; boxes back to both = All offers).
- Unchecking Waiver pickups hides its section. No sideways scroll, no page errors.
- Drift: the checks fail when find-page.js is served with the Natural box no longer hiding its section.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_ddf_why import _launch
from tests.test_team_engine_parity import seed_script, seeded_league

READY = ("() => window.DDF && DDF.league && DDF.league.current && DDF.league.current() !== null"
         " && !document.querySelector('#sec-natural').hidden")
STATE = r"""() => {
  const q = s => document.querySelector(s), shown = id => !q('#' + id).hidden;
  const order = [...document.querySelectorAll('details.section')].filter(d => !d.hidden).map(d => d.id);
  return {natural: shown('sec-natural'), neutral: shown('sec-neutral'), waivers: shown('sec-waivers'), first: order[0] || null,
    boxes: ['show-natural', 'show-neutral', 'see-waivers'].map(id => q('#' + id) && q('#' + id).checked), fit: q('#fit').value,
    labels: [...document.querySelectorAll('.wvrow .wvcheck')].map(l => l.textContent.trim()),
    overflow: document.documentElement.scrollWidth > innerWidth + 1};
}"""


def box_errors(page) -> list[str]:
    errors = []
    s = page.evaluate(STATE)
    if s["labels"] != ["Natural fit trades", "Partner-neutral trades", "Waiver pickups"] or s["boxes"] != [True, True, True]:
        errors.append(f"three boxes, all checked by default: {s['labels']} {s['boxes']}")
    page.uncheck("#show-natural")
    page.uncheck("#show-neutral")
    s = page.evaluate(STATE)
    if s["natural"] or s["neutral"] or not s["waivers"] or s["first"] != "sec-waivers":
        errors.append(f"both trade boxes off must leave Waiver pickups first: {s}")
    cont = page.evaluate("() => document.querySelector('#continue').getAttribute('href')")
    if "give=" in cont or "get=" in cont:
        errors.append(f"with both trade boxes off, Continue must not open a hidden offer: {cont}")
    page.check("#show-natural")
    page.check("#show-neutral")
    s = page.evaluate(STATE)
    if not (s["natural"] and s["neutral"]) or s["fit"] != "all":
        errors.append(f"both trade boxes on show both sections and Fit All offers: {s}")
    page.select_option("#fit", "natural")
    s = page.evaluate(STATE)
    if s["boxes"][:2] != [True, False] or not s["natural"] or s["neutral"]:
        errors.append(f"Fit: Natural fit checks only the Natural box: {s}")
    page.select_option("#fit", "all")
    page.uncheck("#see-waivers")
    s = page.evaluate(STATE)
    if s["waivers"] or not s["natural"]:
        errors.append(f"unchecking Waiver pickups hides only its section: {s}")
    if s["overflow"]:
        errors.append("the page scrolls sideways")
    return errors


class FindResultBoxesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        if not (DIST / "find.html").exists():
            raise _render_env.unavailable("dist/find.html is not built")
        cls.sync_playwright = staticmethod(sync_playwright)

    def _page(self, browser, base, width):
        page = browser.new_page(viewport={"width": width, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(seed_script(seeded_league()))
        page.goto(f"{base}/find.html", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function(READY, timeout=120000)
        return page, errors

    def test_boxes_at_phone_and_desktop(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for width in (390, 1280):
                    page, errors = self._page(browser, base, width)
                    found = box_errors(page)
                    self.assertEqual(found, [], f"{width}: " + "\n".join(found))
                    self.assertEqual(errors, [], width)
                    page.close()
            finally:
                browser.close()

    def test_guard_fails_on_drift(self):
        src = (DIST / "find-page.js").read_text()
        needle = '$("sec-natural").hidden = blocked() || !$("show-natural").checked;'
        self.assertIn(needle, src)
        with serve(DIST, {"find-page.js": src.replace(needle, '$("sec-natural").hidden = blocked();').encode()}) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, _ = self._page(browser, base, 1280)
                self.assertTrue(any("Waiver pickups first" in e for e in box_errors(page)), "the Natural box no longer hiding its section was not caught")
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
