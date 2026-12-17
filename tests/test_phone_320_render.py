"""Narrowest phones, 320px (JEG-1718 "Phone layout").

Before (2026-12-09, emulated phone at 320px):
  * Build a Trade, My league picker: the name column was 37px, so names broke every
    few letters ("Ja / hm / yr / Gib / bs"). A shared workspace rule kept the card at
    20px padding over the picker's own 12px, and max-width:100% stopped the table's
    -12px margins from reaching the card edges.
  * values.html scrolled 17-21px sideways: the rank-range row (label, two number
    boxes, a slider with a 120px minimum) did not fit, so the last box hung out.

Checked here at 320px as a phone (overlay scrollbars) and at 375px:
  * the picker's name column is at least 90px and no word of a name is split
    across lines; the + buttons stay at least 44px and inside the card;
  * neither page scrolls sideways.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests._served_weeks import pinned_documents
from tests.test_build_offer_render import KEYS_JS, LIVE, SEED_JS

OVERFLOW = "() => Math.max(document.body.scrollWidth, document.documentElement.scrollWidth) - innerWidth"

PICKER = """() => {
  const rows = [...document.querySelectorAll('#give-picker tr[data-key]')].slice(0, 20);
  const box = document.querySelector('#give-picker').closest('.player-scroll');
  const card = box.closest('section').getBoundingClientRect();
  const split = [];
  for (const r of rows) {
    const node = r.cells[0].firstChild;
    const text = node.textContent;
    let at = 0;
    for (const word of text.split(/\\s+/).filter(Boolean)) {
      const start = text.indexOf(word, at); at = start + word.length;
      const range = document.createRange(); range.setStart(node, start); range.setEnd(node, at);
      const tops = new Set([...range.getClientRects()].map(x => Math.round(x.top)));
      if (tops.size > 1) split.push(word);
    }
  }
  const btns = rows.map(r => r.querySelector('button').getBoundingClientRect());
  return {
    nameCol: box.querySelector('thead th').getBoundingClientRect().width,
    split,
    minBtn: Math.min(...btns.map(b => Math.min(b.width, b.height))),
    btnOutside: btns.filter(b => b.right > card.right - 1).length,
  };
}"""


def setUpModule():
    _render_env.ensure_built()


class Phone320RenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright, Error as PlaywrightError
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        cls._serve = serve(DIST, {path: text.encode() for path, text in pinned_documents(DIST).items()})
        cls.base = cls._serve.__enter__()
        cls._pw = sync_playwright().start()
        try:
            cls.browser = cls._pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable(cls._pw))
        except PlaywrightError as exc:
            cls._pw.stop(); cls._serve.__exit__(None, None, None)
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc
        page = cls.browser.new_page()
        page.add_init_script(f"({SEED_JS})(null)")
        page.goto(f"{cls.base}/build.html", wait_until="load", timeout=60000)
        cls.keys = [p["key"] for p in page.evaluate(KEYS_JS)[:32]]
        page.close()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close(); cls._pw.stop(); cls._serve.__exit__(None, None, None)

    def phone(self, width):
        ctx = self.browser.new_context(viewport={"width": width, "height": 800}, is_mobile=True, has_touch=True)
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        return page, errors

    def check_picker(self, width):
        page, errors = self.phone(width)
        page.add_init_script(f"({SEED_JS})({self.keys!r})".replace("'", '"'))
        page.goto(f"{self.base}/build.html?mode=league", wait_until="load", timeout=60000)
        page.wait_for_function(LIVE, timeout=60000)
        page.wait_for_selector("#give-picker tr[data-key]", timeout=20000)
        got = page.evaluate(PICKER)
        self.assertGreaterEqual(got["nameCol"], 90, got)
        self.assertEqual(got["split"], [], "a name word broke across lines")
        self.assertGreaterEqual(got["minBtn"], 43.5, got)
        self.assertEqual(got["btnOutside"], 0, "a + button reaches past the card edge")
        self.assertLessEqual(page.evaluate(OVERFLOW), 1, "build.html scrolls sideways")
        self.assertEqual(errors, [])

    def check_values(self, width):
        page, errors = self.phone(width)
        page.goto(f"{self.base}/values.html", wait_until="load", timeout=60000)
        page.wait_for_selector("#high-number", timeout=30000)
        page.wait_for_timeout(1500)
        self.assertLessEqual(page.evaluate(OVERFLOW), 1, "values.html scrolls sideways")
        hi = page.evaluate("() => document.querySelector('#high-number').getBoundingClientRect().right")
        self.assertLessEqual(hi, width, "the last-rank box hangs off the screen")
        self.assertEqual(errors, [])

    def test_build_picker_320(self):
        self.check_picker(320)

    def test_build_picker_375(self):
        self.check_picker(375)

    def test_values_320(self):
        self.check_values(320)

    def test_values_375(self):
        self.check_values(375)


if __name__ == "__main__":
    unittest.main()
