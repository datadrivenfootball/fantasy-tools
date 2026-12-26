"""JEG-2215: Values > the ranks on show come back when a search or a position filter is cleared. The range was cut to the
number of players the search left and stayed there, so 25 players became 1. Built private page here; the public one is in
test_public_site_render.py, with the same steps.

JEG-2227 adds two fixes that change the expected values here:
  Bug 1 — when a search or filter is active, lo is shown as 1 (best hits first) unless the reader explicitly moved lo in
           that filter context. Assertions that previously checked lo=5 during a search now check lo=1.
  Bug 2 — fsPinch.mid is clamped to curHi, so pinching in the U-player zone cannot collapse hi below the priced count.
           Tested in check_fullscreen_pinch_bug2.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import chromium_executable, serve

LIVE = "() => document.body.classList.contains('values-live') && !!window.DDFValues && DDFValues.D.length > 100"
# The first and last rank on both controls, and the number of players on the chart.
RANGE = """() => ['low', 'low-number', 'high', 'high-number'].map(i => +document.getElementById(i).value)
  .concat(document.querySelectorAll('#vchart .values-hit').length)"""

# A last name that 7 to 20 players with a value share, fewer than the 25 on show at the start. The chart also lists the ones
# without a value, whatever the range is, so the number of players on it is not checked during this search.
SHARED = """() => { const box = document.getElementById('search'), high = document.getElementById('high');
  const names = [...new Set(DDFValues.D.map(p => p.n.split(' ')[1]).filter(Boolean))];
  const search = text => { box.value = text; box.dispatchEvent(new Event('input', {bubbles: true})); return +high.max; };
  const found = names.find(n => { const hits = search(n); return hits >= 7 && hits <= 20; });
  const hits = search(found); search(''); return [found, hits]; }"""


def drag_over_the_chart(page):
    page.locator("#vchart").scroll_into_view_if_needed()
    box = page.locator("#vchart").bounding_box()
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 2, y)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2, y)
    page.mouse.move(box["x"] + box["width"] - 2, y)
    page.mouse.up()


def check_range(test, page):
    """The steps of a reader. Every one draws the page at once, so nothing here waits."""
    def shows(first, last, why):
        test.assertEqual(page.evaluate(RANGE), [first, first, last, last, last - first + 1], why)

    page.wait_for_function(LIVE, timeout=60000)
    total = page.evaluate("DDFValues.D.length")
    name = page.evaluate("DDFValues.D.reduce((a, b) => b.ddf > a.ddf ? b : a).n")
    quarterbacks = page.evaluate("DDFValues.D.filter(p => p.pos === 'QB').length")

    shows(1, 25, "at the start")
    text, hits = page.evaluate(SHARED)
    page.fill("#search", name)
    shows(1, 1, "one player found")
    page.fill("#search", "")
    shows(1, 25, "the search is cleared")

    page.fill("#low-number", "5")
    page.fill("#high-number", "12")
    page.fill("#search", name)
    shows(1, 1, "one player found")
    page.fill("#search", "")
    shows(5, 12, "the reader's own range, after the search")

    # The whole of a short list is not a number: the reader's own last rank stays, past the 25 that are switched on or below.
    # JEG-2227 bug 1: lo is forced to 1 when a search is active (best hits first), so the loop now checks lo=1 not lo=5.
    for last in (40, hits + 1):
        page.fill("#high-number", str(last))
        page.fill("#search", text)
        test.assertEqual(page.evaluate(RANGE)[:4], [1, 1, hits, hits], "JEG-2227 bug 1: best hits shown from rank 1")
        drag_over_the_chart(page)
        test.assertEqual(page.evaluate(RANGE)[:4], [1, 1, hits, hits], "dragged over the whole chart")
        page.fill("#search", "")
        shows(1, last, "the reader's own range, after the drag")
        page.press("#high", "ArrowLeft")
        shows(1, last - 1, "it can still be made smaller")
        page.fill("#search", text)
        page.press("#high", "ArrowLeft")
        page.fill("#search", "")
        shows(1, hits - 1, "made smaller during the search")
    page.click("#reset")
    shows(1, 25, "reset")

    page.click("[data-count='All']")
    page.select_option("#position", "QB")
    shows(1, quarterbacks, "every quarterback")
    page.press("#high", "ArrowLeft")
    shows(1, quarterbacks - 1, "all but the last one")
    page.select_option("#position", "All positions")
    shows(1, quarterbacks - 1, "a range chosen under a filter is kept")
    page.select_option("#position", "QB")
    page.press("#high", "ArrowRight")
    page.select_option("#position", "All positions")
    shows(1, total, "the end of the short list was the end, not a number")

    page.fill("#search", name)
    page.fill("#search", "")
    shows(1, total, "all players")


# JEG-2227 bug 2: search with priced AND unpriced hits whose count is >= 4 (needed for the collapse to show).
FIND_U_SEARCH = """() => {
  const D = DDFValues.D, U = DDFValues.unpriced();
  const names = [...new Set(D.map(p => p.n.split(' ')[1]).filter(Boolean))];
  const box = document.getElementById('search'), high = document.getElementById('high');
  for (const nm of names) {
    if (nm.length < 2) continue;
    box.value = nm;
    box.dispatchEvent(new Event('input', {bubbles: true}));
    const priced = +high.max;
    if (priced < 4) continue;
    const u_hits = U.filter(p => p.n.toLowerCase().includes(nm.toLowerCase())).length;
    if (u_hits >= 1) { return {name: nm, priced}; }
  }
  box.value = ''; box.dispatchEvent(new Event('input', {bubbles: true}));
  return null; }"""

PINCH_AT = """([cx, cy]) => {
  const chart = document.getElementById('vchart');
  const fire = (t, id, x, y) => chart.dispatchEvent(new PointerEvent(t, {
    pointerId: id, clientX: x, clientY: y, bubbles: true, cancelable: true, pointerType: 'touch'
  }));
  /* Two fingers 20px apart centered on the U-player zone (right edge); then collapse to the same point.
     d0=20, d→1 (||1 guard), f=1/20=0.05 (hard pinch-in = zoom-in direction).
     Old code: mid.rank > priced, hi = round(mid+(priced-mid)/0.05) → collapses to ≤ 3.
     New code: mid = min(U_rank, curHi=priced), hi = round(priced+0) = priced. */
  fire('pointerdown', 20, cx - 10, cy);
  fire('pointerdown', 21, cx + 10, cy);
  fire('pointermove', 20, cx, cy);
  fire('pointermove', 21, cx, cy);
  fire('pointerup', 20, cx, cy);
  fire('pointerup', 21, cx, cy);
}"""


def check_fullscreen_pinch_bug2(test, page):
    """JEG-2227 bug 2: fsPinch.mid clamped to curHi; pinching at U-player zone cannot collapse hi below priced count."""
    result = page.evaluate(FIND_U_SEARCH)
    if result is None:
        return  # no search with U players + priced >= 4; nothing to test
    priced = result['priced']

    page.evaluate("() => DDFValues.fs.open()")
    page.wait_for_function("() => DDFValues.fs.isOpen()", timeout=5000)

    chart_box = page.locator('#vchart').bounding_box()
    # Place center at right edge of chart — idxAt clamps, so it reliably lands on the last shown player (a U player).
    cx = chart_box['x'] + chart_box['width'] - 1
    cy = chart_box['y'] + chart_box['height'] / 2

    page.evaluate(PINCH_AT, [cx, cy])

    hi_after = page.evaluate("() => +document.getElementById('high').value")
    test.assertGreaterEqual(
        hi_after, priced,
        f"JEG-2227 bug 2: hi must not collapse below priced count ({priced}) after pinch in U-player zone, got {hi_after}",
    )

    page.evaluate("() => DDFValues.fs.close()")


class ValuesRangeRenderTest(unittest.TestCase):
    def test_the_ranks_on_show_come_back_after_a_search_or_a_filter(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        with serve() as base, sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chromium_executable(pw), args=_render_env.HERMETIC_ARGS)
            try:
                for width in (1280, 375):
                    with self.subTest(width=width):
                        page = browser.new_page(viewport={"width": width, "height": 900})
                        thrown = []
                        page.on("pageerror", lambda e: thrown.append(str(e)))
                        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
                        page.goto(f"{base}/values.html", wait_until="load")
                        check_range(self, page)
                        self.assertEqual(thrown, [])
            finally:
                browser.close()


    def test_fullscreen_pinch_does_not_collapse_range_during_search(self):
        """JEG-2227 bug 2: fsPinch.mid is clamped to curHi, so a pinch in the U-player zone cannot collapse hi."""
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        with serve() as base, sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chromium_executable(pw), args=_render_env.HERMETIC_ARGS)
            try:
                for width in (1280, 375):
                    with self.subTest(width=width):
                        page = browser.new_page(viewport={"width": width, "height": 900})
                        thrown = []
                        page.on("pageerror", lambda e: thrown.append(str(e)))
                        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
                        page.goto(f"{base}/values.html", wait_until="load")
                        page.wait_for_function(LIVE, timeout=60000)
                        check_fullscreen_pinch_bug2(self, page)
                        self.assertEqual(thrown, [])
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
