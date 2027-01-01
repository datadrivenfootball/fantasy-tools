"""JEG-2215: Values > the ranks on show come back when a search or a position filter is cleared. The range was cut to the
number of players the search left and stayed there, so 25 players became 1. Built private page here; the public one is in
test_public_site_render.py, with the same steps.

JEG-2227: a text search has a range of its own, which starts at its best hit and is gone when the search is cleared.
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


def drag_over_the_chart(page, share=1):
    page.locator("#vchart").scroll_into_view_if_needed()
    box = page.locator("#vchart").bounding_box()
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 2, y)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * share / 2, y)
    page.mouse.move(box["x"] + box["width"] * share - 2, y)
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
    for last in (40, hits + 1):
        page.fill("#high-number", str(last))
        page.fill("#search", text)
        test.assertEqual(page.evaluate(RANGE)[:4], [1, 1, hits, hits], "the search's own range: every hit (JEG-2227)")
        drag_over_the_chart(page)
        test.assertEqual(page.evaluate(RANGE)[:4], [1, 1, hits, hits], "dragged over the whole chart")
        page.fill("#search", "")
        shows(5, last, "the reader's own range, after the drag")
        page.press("#high", "ArrowLeft")
        shows(5, last - 1, "it can still be made smaller")
        page.fill("#search", text)
        page.press("#high", "ArrowLeft")
        page.fill("#search", "")
        shows(5, last - 1, "made smaller during the search: that was the search's range (JEG-2227)")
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


NUDGE = """([id, by]) => document.querySelector(`.rank-nudge [data-t="${id}"][data-d="${by}"]`)
  .dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}))"""
MANY = "a"   # a search with more hits than any count that is tried here


def check_search_range(test, page):
    """JEG-2227: what a reader does to the range during a search is gone with the search."""
    def shows(first, last, why):
        test.assertEqual(page.evaluate(RANGE), [first, first, last, last, last - first + 1], why)

    def search(text, first, last, why):   # the chart also lists hits without a value, so only the range is checked
        page.fill("#search", text)
        test.assertEqual(page.evaluate(RANGE)[:4], [first, first, last, last], why)

    def own(first, last):
        page.fill("#search", "")
        page.fill("#low-number", str(first))
        page.fill("#high-number", str(last))
        shows(first, last, "the reader's own range")

    page.wait_for_function(LIVE, timeout=60000)
    text, hits = page.evaluate(SHARED)
    ways = (("the first slider", lambda: page.press("#low", "ArrowRight"), 2, hits),
            ("the last slider", lambda: page.press("#high", "ArrowLeft"), 1, hits - 1),
            ("one down and one up", lambda: (page.press("#high", "ArrowLeft"), page.press("#high", "ArrowRight")), 1, hits),
            ("the first number", lambda: page.fill("#low-number", "3"), 3, hits),
            ("the last number", lambda: page.fill("#high-number", "4"), 1, 4),
            ("a nudge of the first rank", lambda: page.evaluate(NUDGE, ["low-number", 1]), 2, hits),
            ("a nudge of the last rank", lambda: page.evaluate(NUDGE, ["high-number", -1]), 1, hits - 1),
            ("a drag over a part of the chart", lambda: drag_over_the_chart(page, 0.4), 1, None))
    for first, last in ((1, 40), (5, 40), (5, 12), (30, 60)):
        for name, change, low, high in ways:
            with test.subTest(own=(first, last), way=name):
                own(first, last)
                search(text, 1, hits, "a search shows its best hits")
                change()
                got = page.evaluate(RANGE)[:4]
                if high is None:
                    test.assertLess(got[3], hits, "the drag made the range smaller")
                    high = got[3]
                test.assertEqual(got, [low, low, high, high], "the search's range")
                page.fill("#search", "")
                shows(first, last, "the reader's own range is back")

    own(5, 12)
    search(MANY, 1, 25, "as many hits as the count that is switched on, not the reader's 12")
    page.fill("#high-number", "3")
    search(text, 1, hits, "another text starts again")
    page.fill("#low-number", "3")
    page.fill("#search", text[:-1])   # its own number of hits, read after the search: it can have more than the longer one
    search(text[:-1], 1, min(25, page.evaluate("+document.getElementById('high').max")), "and so does a shorter one")
    page.fill("#search", "")
    shows(5, 12, "after three searches in a row")

    search(MANY, 1, 25, "the count that is switched on")
    page.click("[data-count='50']")
    test.assertEqual(page.evaluate(RANGE)[:4], [1, 1, 50, 50], "a count button during a search")
    page.fill("#search", "")
    shows(1, 50, "sets the reader's range too")
    own(5, 12)
    search(text, 1, hits, "a search")
    page.fill("#low-number", "3")
    page.click("#reset")
    test.assertEqual(page.evaluate(RANGE)[:4], [1, 1, hits, hits], "reset during a search")
    page.fill("#search", "")
    shows(1, 50, "resets the reader's range too")

    own(13, 24)
    page.select_option("#position", "RB")
    shows(13, 24, "running backs 13 to 24: a position is no search")
    page.fill("#high-number", "20")
    search(MANY, 1, min(50, page.evaluate("+document.getElementById('high').max")), "a search among the running backs")
    page.fill("#search", "")
    shows(13, 20, "and the range among them")
    page.select_option("#position", "All positions")
    shows(13, 20, "a range chosen under a filter is kept")


# A last name with 5 to 20 hits with a value and at least two without: [name, with a value, on the chart].
SOME_WITHOUT_A_VALUE = """() => { const box = document.getElementById('search'), high = document.getElementById('high');
  const search = text => { box.value = text; box.dispatchEvent(new Event('input', {bubbles: true}));
    return [text, +high.max, document.querySelectorAll('#vchart .values-hit').length]; };
  const names = [...new Set(DDFValues.unpriced().map(p => p.n.split(' ')[1]).filter(n => n && n.length > 2))];
  const found = names.map(search).find(([, priced, all]) => priced >= 5 && priced <= 20 && all >= priced + 2);
  search(''); return found || null; }"""
# Two fingers around a player on the full-screen chart (the last one for -1), `apart[0]` pixels apart, that move to each next
# distance. The view of a phone held upright is turned a quarter. It returns once the chart is drawn again.
PINCH = """async ([player, apart]) => { const chart = document.getElementById('vchart'), hits = [...chart.querySelectorAll('.values-hit')];
  const box = hits.at(player).getBoundingClientRect(), turned = document.getElementById('vfs').classList.contains('vfs-rot');
  const send = (type, finger, distance) => { const off = (finger ? 1 : -1) * distance / 2;
    chart.dispatchEvent(new PointerEvent(type, {pointerId: 70 + finger, pointerType: 'touch', bubbles: true, cancelable: true,
      clientX: box.x + box.width / 2 + (turned ? 0 : off), clientY: box.y + box.height / 2 + (turned ? off : 0)})); };
  for (const [i, distance] of apart.entries()) for (const finger of [0, 1]) send(i ? 'pointermove' : 'pointerdown', finger, distance);
  for (const finger of [0, 1]) send('pointerup', finger, apart.at(-1));
  await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))); }"""


def check_pinch(test, page):
    """JEG-2227: in full screen, during a search that also lists players without a value, pinching out ends on every hit."""
    page.wait_for_function(LIVE, timeout=60000)
    found = page.evaluate(SOME_WITHOUT_A_VALUE)
    test.assertIsNotNone(found, "no last name has hits with and without a value: this test needs another search")
    text, priced, everyone = found
    every_hit = [1, 1, priced, priced, everyone]
    page.fill("#high-number", "40")
    page.fill("#search", text)
    page.evaluate("DDFValues.fs.open()")
    test.assertEqual(page.evaluate(RANGE), every_hit, "in full screen")
    for name, player in (("the last player without a value", -1), ("the first one without a value", priced),
                         ("the last hit with a value", priced - 1), ("the first hit", 0)):
        with test.subTest(fingers=name):
            page.evaluate(PINCH, [player, [100, 200, 100, 25]])
            test.assertEqual(page.evaluate(RANGE), every_hit, "in and out without letting go")
            page.evaluate(PINCH, [priced // 2, [100, 300]])
            low, _, high, _, _ = page.evaluate(RANGE)
            test.assertTrue(1 < low < high < priced, f"pinched in on the middle of the hits: {low} to {high}")
            now = {-1: -1, priced: high - low + 1, priced - 1: high - low, 0: 0}[player]
            page.evaluate(PINCH, [now, [200, 10]])
            test.assertEqual(page.evaluate(RANGE), every_hit, "and out again, there")
    page.evaluate("DDFValues.fs.close()")
    page.fill("#search", "")
    test.assertEqual(page.evaluate(RANGE), [1, 1, 40, 40, 40], "the reader's own range is back")


class ValuesRangeRenderTest(unittest.TestCase):
    def test_the_ranks_on_show_come_back_after_a_search_or_a_filter(self):
        self.on_the_page(check_range)

    def test_a_search_has_a_range_of_its_own(self):
        self.on_the_page(check_search_range)

    def test_a_pinch_out_during_a_search_ends_on_every_hit(self):
        self.on_the_page(check_pinch)

    def on_the_page(self, check):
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
                        check(self, page)
                        self.assertEqual(thrown, [])
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
