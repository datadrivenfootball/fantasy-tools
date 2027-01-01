"""JEG-2109, PR 2: what a reader sees once the season's values are final, in the real pages.

The build under test is on some earlier week. So the page's own constants (LAST_WEEK, FINAL_AT in site.js; a Python test
ties them to the pipeline) are set to the week it does show and to a moment before that build: no date and no data is assumed.
"""
from __future__ import annotations

import re
import unittest

from tests import test_source_freshness_render as freshness

LINE = "() => { const p = document.getElementById('vfinal'); return p.offsetParent === null ? null : p.textContent; }"
CHIP = "() => (document.getElementById('vchip-week') || {}).textContent || ''"
SITE_CONSTANTS = re.compile(r"var LAST_WEEK = \d+, FINAL_AT = '[^']+';")
setUpModule = freshness.setUpModule


class FinalWeekPages(unittest.TestCase):
    setUpClass = classmethod(freshness.SourceFreshnessTest.setUpClass.__func__)
    tearDownClass = classmethod(freshness.SourceFreshnessTest.tearDownClass.__func__)

    def page(self, name, last=None, width=1280):
        """values.html or learn.html; `last` = (week, day of the cutoff) for the page's constants."""
        context = self.browser.new_context(viewport={"width": width, "height": 812})
        self.addCleanup(context.close)
        page = context.new_page()
        page.route(lambda u: not u.startswith("http://127.0.0.1"), lambda r: r.abort())
        if last:
            def site(route):
                text, n = SITE_CONSTANTS.subn(f"var LAST_WEEK = {last[0]}, FINAL_AT = '{last[1]}T01:15:00Z';", route.fetch().text())
                self.assertEqual(n, 1)
                route.fulfill(status=200, content_type="text/javascript", body=text)
            page.route(re.compile(r"/site\.js(\?|$)"), site)
        page.goto(f"{self.base}/{name}", wait_until="networkidle", timeout=60000)
        return page

    def chip(self, page):
        page.wait_for_function("() => /WEEK \\d+/.test((document.getElementById('vchip-week') || {}).textContent || '')", timeout=30000)
        return page.evaluate(CHIP)

    def test_values_and_the_numbers_page_say_final(self):
        before = self.chip(self.page("values.html", (1, "2999-01-01")))   # not final, also on a build that already is
        self.assertRegex(before, r"^WEEK \d+")
        week = int(re.match(r"WEEK (\d+)", before).group(1))
        for width in (375, 1280):
            page = self.page("values.html", (week, "2026-09-01"), width)
            self.assertEqual(self.chip(page), "FINAL: " + before)
            self.assertEqual(page.evaluate(LINE), f"Final: Week {week}. DDF Value uses projections saved before Monday's kickoff.")   # 2026-08-31 in Chicago
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
        for last in ((week, "2999-01-01"), (week + 1, "2026-09-01")):   # data from before the cutoff; another week
            page = self.page("values.html", last)
            self.assertEqual(self.chip(page), before)
            self.assertIsNone(page.evaluate(LINE))
        page = self.page("learn.html#numbers", (week, "2026-09-01"))
        page.wait_for_function("() => /Week \\d+/.test((document.getElementById('nx-snapshot') || {}).textContent || '')", timeout=30000)
        self.assertRegex(page.evaluate("() => document.getElementById('nx-snapshot').textContent"), rf"^Final: Week {week} · ")

    def test_the_freshness_page(self):
        body = freshness.status({"espn": 17, "cbsros": 17, "razzball": 17, "cbs": 13}, stale_after=freshness.ALREADY_STALE, expected=17)
        for key, week in (("espn", 17), ("cbsros", 17), ("razzball", 17), ("cbs", 13)):
            body["source_weeks"][key].update({"state": "final", "final_week": week, "stale": False, "stale_after": None})
        page = freshness.SourceFreshnessTest.open(self, "freshness", body)
        for key, name in (("espn", "ESPN"), ("cbsros", "CBS rest-of-season"), ("razzball", "Razzball")):
            item = page.locator(f'.fresh-item[data-source="{key}"]')
            self.assertEqual(item.locator(".fresh-chip").inner_text().strip(), "Final: Week 17")
            text = item.inner_text()
            self.assertIn(f"Final: Week 17. DDF Value keeps the projections from {name} saved before the first Week 17 kickoff.", text)
            self.assertIn("None, final for the season", text)
            for word in ("Stale", "stopped publishing", "leaves it out", "season over"):
                self.assertNotIn(word, text)
        self.assertIn("stopped publishing its chart for the season", page.locator('.fresh-item[data-source="cbs"]').inner_text())
        self.assertEqual(" ".join(page.inner_text("#fresh-sum").split()),
                         "All sources fresh (4 final for the season) 3 of 3 are on Week 17. 4 are final for the season.")


if __name__ == "__main__":
    unittest.main()
