"""values.html: the chart's value boxes show their whole number on phones (JEG-1718 "Phone layout").

Before (2026-12-09, emulated phone at 320px): the top value box cut off "100.0".

Checked as a phone at 320, 360 and 375px: the max and min value boxes are wide enough for the
number they hold, they stay inside the value column, and they don't run under the chart.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests._served_weeks import pinned_documents

BOXES = """() => {
  const ctx = document.createElement('canvas').getContext('2d');
  const chart = document.querySelector('.chart-layout .chart-box').getBoundingClientRect();
  const column = document.querySelector('.chart-layout .value-range').getBoundingClientRect();
  return ['max-value', 'min-value'].map(id => {
    const el = document.getElementById(id), cs = getComputedStyle(el), r = el.getBoundingClientRect();
    ctx.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
    const room = el.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    return {id, value: el.value, text: ctx.measureText(el.value).width, room,
            left: r.left, right: r.right, colLeft: column.left, colRight: column.right, chartLeft: chart.left};
  });
}"""


def setUpModule():
    _render_env.ensure_built()


class ValuesRangeBoxRenderTest(unittest.TestCase):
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

    @classmethod
    def tearDownClass(cls):
        cls.browser.close(); cls._pw.stop(); cls._serve.__exit__(None, None, None)

    def check(self, width):
        ctx = self.browser.new_context(viewport={"width": width, "height": 800}, is_mobile=True, has_touch=True)
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"{self.base}/values.html", wait_until="load", timeout=60000)
        page.wait_for_selector("#max-value", timeout=30000)
        page.wait_for_timeout(1500)
        for box in page.evaluate(BOXES):
            self.assertTrue(box["value"], box)
            self.assertLessEqual(box["text"], box["room"] + 0.5, f"{box['id']} cuts off {box['value']!r}: {box}")
            self.assertGreaterEqual(box["left"], box["colLeft"] - 0.5, f"{box['id']} starts left of its column: {box}")
            self.assertLessEqual(box["right"], box["colRight"] + 0.5, f"{box['id']} runs past its column: {box}")
            self.assertLessEqual(box["right"], box["chartLeft"] + 0.5, f"{box['id']} runs under the chart: {box}")
        self.assertEqual(errors, [])

    def test_320(self):
        self.check(320)

    def test_360(self):
        self.check(360)

    def test_375(self):
        self.check(375)


if __name__ == "__main__":
    unittest.main()
