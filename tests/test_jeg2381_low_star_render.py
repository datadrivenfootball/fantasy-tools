"""JEG-2381 in the browser: the Source freshness page says that one star's Razzball number is very low and that Razzball
still counts, and the page's engine gives every player the same values with that label as without it.

The status file the page reads is the chain's own: the pulse's stage, its hold and the chain's hold step
(test_jeg2381_low_star) on a status with every source on the week expected.
"""
from __future__ import annotations

import json
import unittest

from tests import _render_env, test_jeg2381_low_star as low, test_source_freshness_render as fresh
from tests._dist_server import DIST, serve

SENTENCE = "Razzball's number for Josh Allen is far below the other projections. Razzball still counts in DDF Value."
ITEM = '.fresh-item[data-source="razzball"]'
VALUES = """() => JSON.stringify(Object.entries(window.TradeValueCurveControls.getInspection().rows)
  .map(([k, r]) => [k, r.ddfByVersion.blended.value, r.ddfByVersion.charts.value, r.ddfByVersion.projections.value]))"""


def setUpModule():
    _render_env.ensure_built()


def labelled(body: dict, **hold) -> dict:
    """`body` with the hold of one low star on Razzball, as the chain writes it."""
    _, chain = low.chain({**low.decide(low.stage({low.ALLEN: 9.0})), **hold})
    return {**body, "held": [*body["held"], *chain["held"]], "held_detail": {**body["held_detail"], **chain["held_detail"]}}


def final(body: dict) -> dict:
    body["source_weeks"]["razzball"].update({"state": "final", "final_week": 11, "stale_after": None})
    return body


class LowStarPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import Error, sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        pw = cls.enterClassContext(sync_playwright())
        try:
            cls.browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
        except Error as exc:
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc
        cls.addClassCleanup(cls.browser.close)
        cls.base = cls.enterClassContext(serve())

    def open(self, path: str, routes: dict, base=None):
        context = self.browser.new_context(viewport={"width": 390, "height": 844})
        self.addCleanup(context.close)
        page = context.new_page()
        page.route(lambda u: not u.startswith("http://127.0.0.1"), lambda r: r.abort())
        for glob, body in routes.items():
            page.route(glob, lambda r, _req, body=body: r.fulfill(content_type="application/json", body=json.dumps(body)))
        page.goto(f"{base or self.base}/{path}", wait_until="networkidle", timeout=60000)
        return page

    def freshness(self, body: dict, basis="charts") -> dict:
        page = self.open("freshness.html", {fresh.STATUS_GLOB: body, "**/answers/data/grid.json*": {"ddf_basis": basis}})
        if basis == "projections":
            page.wait_for_selector("#fresh-basis:not([hidden])")
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
        return {"notes": page.locator(f"{ITEM} .fresh-reason").all_inner_texts(), "chip": page.inner_text(f"{ITEM} .fresh-chip"),
                "summary": page.inner_text("#fresh-sum"), "dot": page.get_attribute("#fresh-sum-dot", "data-state"),
                "header": page.get_attribute("header .ddf-fresh-hdr a", "aria-label"), "text": page.inner_text("main"),
                "others": page.locator(f".fresh-item:not({ITEM}) .fresh-reason").all_inner_texts()}

    def test_a_fresh_source_says_it_and_stays_fresh(self):
        plain, label = (self.freshness(body, "projections") for body in (fresh.status({}), labelled(fresh.status({}))))
        self.assertEqual(([], [SENTENCE]), (plain["notes"], label["notes"]))
        self.assertEqual("Fresh", label["chip"])
        for same in ("chip", "summary", "dot", "header", "others"):
            self.assertEqual(plain[same], label[same], same)
        for word in ("sentinel", "amber", "hold", "held"):
            self.assertNotIn(word, label["text"].lower())

    def test_a_final_source_keeps_its_own_sentence_too(self):
        plain, label = (self.freshness(body, "projections") for body in (final(fresh.status({})), labelled(final(fresh.status({})))))
        self.assertEqual(1, len(plain["notes"]))
        self.assertEqual([*plain["notes"], SENTENCE], label["notes"])
        for same in ("chip", "summary", "dot", "header"):
            self.assertEqual(plain[same], label[same], same)

    def test_it_is_not_said_to_count_when_it_does_not(self):
        first = SENTENCE.split(" Razzball still")[0]
        body = labelled(fresh.status({}))
        for basis in ("charts", None):  # DDF Value averages the trade charts, or the page cannot tell
            self.assertEqual([first], self.freshness(body, basis)["notes"], basis)
        body["held_detail"]["razzball"]["excluded"] = True  # a divergence review left it out
        self.assertEqual([first], self.freshness(body, "projections")["notes"])

    def test_a_source_left_out_for_its_week_is_not_said_to_count(self):
        first = SENTENCE.split(" Razzball still")[0]
        got = self.freshness(labelled(fresh.status({"razzball": 10})), "projections")
        self.assertEqual(["Not yet published for Week 11.", first, "Not in DDF Value right now."], got["notes"])
        # Most sources still on the old week: the page shows that week, and Razzball counts in it.
        older = self.freshness(labelled(fresh.status(dict.fromkeys(fresh.SOURCES, 10))), "projections")
        self.assertEqual(["Not yet published for Week 11.", SENTENCE], older["notes"])

    def test_with_no_other_projection_it_does_not_name_them(self):
        star = {"name": "Josh Allen", "band_source": "fallback"}
        self.assertEqual(["Razzball's number for Josh Allen is far below what we expect for him. Razzball still counts in DDF Value."],
                         self.freshness(labelled(fresh.status({}), low_star=star), "projections")["notes"])

    def test_other_holds_say_nothing_new(self):
        for hold in ({"low_star": None}, {"hold_level": "red"}):
            self.assertEqual([], self.freshness(labelled(fresh.status({}), **hold))["notes"], hold)

    def test_the_label_changes_no_value_in_the_pages_engine(self):
        doc = json.loads((DIST / "assets" / "comparison-sources-data.json").read_text(encoding="utf-8"))

        def values(hold):
            doc["sources"]["razzball"].pop("validationHold", None)
            if hold:
                doc["sources"]["razzball"]["validationHold"] = hold
            with serve(overrides={"assets/comparison-sources-data.json": json.dumps(doc).encode()}) as base:
                page = self.open("classic/", {}, base)
                page.wait_for_function("() => window.TradeValueCurveDiagnostics", timeout=60000)
                return (json.loads(page.evaluate(VALUES)), page.text_content("#curve-status"),
                        page.evaluate("window.TradeValueCurveControls.getWeekState().ddf_basis"))
        (plain, before, basis), (amber, after, _), (red, _, _) = values(None), values(low.AMBER), values(low.RED)
        self.assertGreater(len(plain), 300)
        self.assertEqual(plain, amber)
        self.assertNotEqual(plain, red)
        counts = " (included in DDF Value)" if basis == "projections" else ""
        self.assertEqual(before + f" Razzball's number for Josh Allen is unusually low{counts}.", after)


if __name__ == "__main__":
    unittest.main()
