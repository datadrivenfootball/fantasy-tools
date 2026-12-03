"""JEG-1795: the Values page's week label is the week the engine is pricing.

On 2026-12-02 the Values header read "WEEK 13" while the engine priced the
Week 12 view: a red-held ESPN left 3 of 6 sources on Week 13, so the week rule
(JEG-1177) stayed on 12, but the label read the build's reference week.
ddf-engine.js meta().week now follows the engine's week view.

The scenario replays a transition with 3 of 7 sources on the newer week
(the 43% case of test_week_selector_render), where the default view is the
older week while the build's reference week is the newer one.
"""
from __future__ import annotations

import json
import unittest

from tests.test_week_history import _fixture_today
from tests.test_week_selector_render import (
    BEFORE_NOON, NEWER, OLDER, launch, served_dist, sync_playwright, transition_index,
)

LAGGING = ("espn", "cbsros", "razzball", "cbs")  # 3 of 7 on the newer week
READY = ("() => window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls()"
         " && window.TradeValueCurveControls && TradeValueCurveControls.getWeekState()")
PROBE = """() => ({
  engineWeek: TradeValueCurveControls.getWeekState().week,
  referenceWeek: TradeValueCurveControls.getReferenceWeek(),
  metaWeek: DDF.engine.meta().week,
  chip: (document.getElementById('vchip-week') || {}).textContent || '',
})"""


def header_week_checks() -> list[str]:
    errors: list[str] = []
    with sync_playwright() as playwright:
        browser = launch(playwright)
        try:
            with served_dist({"assets/history/index.json": transition_index(LAGGING)}) as (base, _dist):
                page = browser.new_page(viewport={"width": 1366, "height": 768})
                page.add_init_script(f"window.TRADE_VALUE_TODAY = {json.dumps(_fixture_today())};"
                                     f"window.TRADE_VALUE_NOW = {json.dumps(BEFORE_NOON)};")
                page.route(lambda u: not u.startswith("http://127.0.0.1"), lambda route: route.abort())
                page.goto(base.replace("/v2/", "/") + "values.html", wait_until="networkidle", timeout=120000)
                page.wait_for_function(READY, timeout=60000)
                page.wait_for_function("() => /WEEK \\d+/.test((document.getElementById('vchip-week') || {}).textContent || '')",
                                       timeout=30000)
                got = page.evaluate(PROBE)
                if got["engineWeek"] != OLDER:
                    errors.append(f"scenario did not put the engine on Week {OLDER}: {got}")
                if got["referenceWeek"] == got["engineWeek"]:
                    errors.append(f"scenario does not separate the two rules (reference week = engine week): {got}")
                if got["metaWeek"] != got["engineWeek"]:
                    errors.append(f"meta().week {got['metaWeek']} is not the engine's week {got['engineWeek']}")
                if f"WEEK {got['engineWeek']}" not in got["chip"]:
                    errors.append(f"the header chip {got['chip']!r} does not name Week {got['engineWeek']}")
                page.close()
        finally:
            browser.close()
    return errors


class HeaderWeekRenderTest(unittest.TestCase):
    def test_values_header_names_the_engine_week(self):
        self.assertEqual(header_week_checks(), [])


if __name__ == "__main__":
    unittest.main()
