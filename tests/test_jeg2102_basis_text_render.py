"""JEG-2102, rendered: the pages on both bases, and Learn's arithmetic.

The basis is forced through the served weeks (the engine's own rule: a chart on an older week is not current), so the
test does not depend on which sources posted this week:
  projections  three charts are three weeks behind, the three projections and FantasyCalc are current
  charts       every source is current; a lagging chart's last saved week stands in for the week before
  nohistory    as built, but the history index does not load, so there is no week view (the notice used to hide)

1. Every page shows its line on the projections and nothing new on the charts basis.
2. Learn: for every player with a DDF Value, the values it lists average to that DDF Value, 0 for a projection that does
   not project him, a held one out of the divisor; no NaN, no "0 trade charts", no empty brackets, on any tab.
3. A saved basis whose only source has stopped: the engine shows our method, so the notice shows.

Needs `make sync` and Chromium. About 2 min. The sentences themselves: tests/test_jeg2102_basis_text.py.
"""
from __future__ import annotations

import json
import re
import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests._served_weeks import DETAIL, INDEX, newest_served_week
from tests.test_team_engine_parity import seed_script, seeded_league

CHARTS = ("cbs", "usatoday", "fantasypros", "fantasycalc")
PROJECTIONS = ("espn", "cbsros", "razzball")
LINE = "DDF Value is based on projections right now."
PAGES = ("values.html", "explore.html", "partners.html", "team.html", "find.html", "waivers.html", "build.html", "learn.html")
READY = "() => window.DDF && DDF.engine && DDF.engine.meta && DDF.engine.meta().week"
NOTICES = """() => [...document.querySelectorAll('[data-ddf-basis-notice]')].filter(e => !e.hidden).map(e => e.textContent)"""
BAD = re.compile(r"NaN|undefined|\b0 (?:trade )?charts|\(\s*\)|÷ 0\b")


def documents(basis: str, charts: tuple[str, ...] | None = None) -> dict[str, str]:
    """`charts`: the charts that are current, instead of the ones the basis names (test_jeg2110_value_logic_render.py)."""
    index = json.loads((DIST / INDEX).read_text(encoding="utf-8"))
    detail = json.loads((DIST / DETAIL).read_text(encoding="utf-8"))
    week = newest_served_week(index)
    before = json.loads((DIST / f"assets/history/week-{week - 1}.json").read_text(encoding="utf-8"))
    current = PROJECTIONS + (charts if charts is not None else CHARTS if basis == "charts" else ("fantasycalc",))
    for key in CHARTS + PROJECTIONS:
        last = index["served"][key]["week"]
        at = week if key in current else week - 3
        index["served"][key].update(week=at, label_week=at)
        section = detail["sources"].get(key)
        if isinstance(section, dict):
            section["week_designated"] = section["content_vintage"] = f"Week {at}"
            for field in ("validationHold", "promotionHold"):
                section.pop(field, None)
        if key in current and last < week - 1:   # it stopped: its last saved week stands in for the week before
            saved = json.loads((DIST / f"assets/history/week-{last}.json").read_text(encoding="utf-8"))["sources"][key]
            before["sources"][key] = {**saved, "week": week - 1}
            index["weeks"][str(week - 1)]["sources"][key] = index["weeks"][str(last)]["sources"][key]
    return {INDEX: json.dumps(index), DETAIL: json.dumps(detail), f"assets/history/week-{week - 1}.json": json.dumps(before)}


class Rendered(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _render_env.ensure_built()
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as error:
            raise _render_env.unavailable(f"playwright not installed: {error}")
        cls._server = serve(DIST)
        cls.base = cls._server.__enter__().rstrip("/") + "/"
        cls.addClassCleanup(cls._server.__exit__, None, None, None)
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser = cls.pw.chromium.launch(executable_path=_render_env.chromium_executable(cls.pw))
        cls.addClassCleanup(cls.browser.close)
        cls.docs = {b: documents(b) for b in ("projections", "charts")}
        league = seeded_league()
        league["me"] = 0
        cls.seed = seed_script(league)

    def open(self, path: str, variant: str, script: str = ""):
        context = self.browser.new_context(viewport={"width": 1280, "height": 900})
        self.addCleanup(context.close)
        page = context.new_page()
        self.errors: list[str] = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.route(lambda url: not url.startswith(self.base), lambda route: route.abort())
        if variant == "nohistory":
            page.route(f"**/{INDEX}*", lambda route: route.fulfill(status=404, body=""))
        else:
            for name, body in self.docs[variant].items():
                page.route(f"**/{name}*", lambda route, _r=None, b=body: route.fulfill(
                    status=200, content_type="application/json", body=b))
        page.add_init_script(self.seed + script)
        page.goto(self.base + path, wait_until="domcontentloaded", timeout=90000)
        page.wait_for_function(READY, timeout=90000)
        page.wait_for_timeout(1200)
        return page

    def test_every_page_on_both_bases(self):
        for name in PAGES:
            with self.subTest(name, basis="projections"):
                page = self.open(name, "projections")
                self.assertEqual(page.evaluate("DDF.engine.meta().ddfBasis"), "projections")
                self.assertTrue(any(LINE in t for t in page.evaluate(NOTICES)), page.evaluate(NOTICES))
                self.assertIsNone(BAD.search(page.inner_text("body")))
                self.assertEqual(self.errors, [])
            with self.subTest(name, basis="charts"):
                page = self.open(name, "charts")
                self.assertEqual(page.evaluate("DDF.engine.meta().ddfBasis"), "charts")
                self.assertEqual(page.evaluate(NOTICES), [])
                text = page.evaluate("document.body.innerText")
                self.assertNotIn("based on projections right now", text)

    def test_learn_links_that_show_no_numbers(self):
        """Opened directly, the glossary and Full value logic start the engine too (JEG-1762 loads it on demand)."""
        for view in ("glossary/ddf-value", "logic"):
            with self.subTest(view):
                page = self.open(f"learn.html#numbers/{view}", "projections")
                self.assertTrue(page.is_visible('[data-ddf-basis-notice="learn"]'))
                if view != "logic":
                    self.assertTrue(page.is_visible("#g-ddf-value [data-ddf-basis-notice]"))
                self.assertEqual(self.errors, [])

    def test_no_week_view_still_says_it(self):
        page = self.open("values.html", "nohistory")
        basis = page.evaluate("DDF.engine.meta().ddfBasis")
        self.assertIn(basis, ("projections", "charts"))
        self.assertEqual(any(LINE in t for t in page.evaluate(NOTICES)), basis == "projections")

    def test_saved_basis_on_a_stopped_source(self):
        page = self.open("values.html", "projections")
        page.evaluate("TradeValueCurveControls.setBasis({mode: 'single', source: 'usatoday'})")
        page.wait_for_timeout(800)
        basis = page.evaluate("TradeValueCurveControls.getBasis()")
        self.assertTrue(basis["fellBackToDefault"], basis)
        self.assertTrue(any(LINE in t for t in page.evaluate(NOTICES)))
        page.evaluate("TradeValueCurveControls.setBasis({mode: 'single', source: 'fantasycalc'})")
        page.wait_for_timeout(800)
        self.assertIsNone(page.evaluate("DDF.engine.meta().ddfNotice"))   # his own basis: not our projections

    ARITHMETIC = r"""() => {
      const s = DDFNumbers.snapshot(), out = {family: s.family, inputs: s.inputs, n: 0, bad: [], zero: null, held: null, value: null};
      for (const p of s.players) {
        const vals = s.family === 'projection' ? p.parts.filter(x => x.state === 'value' || x.state === 'zero').map(x => x.value)
          : s.charts.map(c => p.sources[c] ? p.sources[c].adjusted : null).filter(v => v !== null);
        if (p.ddf === null || !vals.length) continue;
        out.n++;
        if (Math.abs(vals.reduce((a, v) => a + v, 0) / vals.length - p.ddf) > 1e-6) out.bad.push([p.name, vals, p.ddf]);
        if (s.family === 'projection' && p.ddf > 1) for (const st of ['zero', 'held', 'value'])
          if (!out[st] && (st === 'value' ? p.parts.every(x => x.state === st) : p.parts.some(x => x.state === st))) out[st] = p.player_key;
      }
      out.bad = out.bad.slice(0, 5);
      return out;
    }"""

    def _shown_formula(self, page, view: str, key) -> tuple[list[float], int, float, str]:
        page.evaluate(f"location.hash = '#numbers/{view}/{key}'")
        page.wait_for_timeout(500)
        text = page.inner_text(f"#nx-view-{view} .nx-card")
        self.assertIsNone(BAD.search(text), text[:600])
        m = re.search(r"\(([\d. +]+)\) ÷ (\d+) = ([\d.]+)(?: → ([\d.]+))?", text)
        self.assertIsNotNone(m, text[:600])
        return [float(v) for v in m[1].split(" + ")], int(m[2]), float(m[4] or m[3]), text

    def test_learn_arithmetic_ties(self):
        page = self.open("learn.html#numbers/pie", "projections")
        page.wait_for_function("() => window.DDFNumbers && DDFNumbers.snapshot()", timeout=90000)
        got = page.evaluate(self.ARITHMETIC)
        self.assertEqual((got["family"], got["inputs"], got["bad"]), ("projection", list(PROJECTIONS), []))
        self.assertGreater(got["n"], 200)
        for state in ("value", "zero", "held"):
            if got[state] is None:
                continue   # nobody is held (or unlisted) in this week's data; the "value" case always exists
            for view in ("pie", "trace"):
                with self.subTest(state, view=view):
                    values, divisor, total, text = self._shown_formula(page, view, got[state])
                    self.assertEqual(len(values), divisor)
                    self.assertAlmostEqual(sum(values) / divisor, total, delta=0.101)
                    if state == "value":
                        self.assertEqual(divisor, 3)
                    if state == "zero":
                        self.assertIn(0.0, values)
                        self.assertIn("as 0", text)
                    if state == "held":
                        self.assertLess(divisor, 3)
                        self.assertIn("held", text)
        self.assertIsNotNone(got["value"])
        for source in ("espn", "fantasycalc"):
            page.evaluate(f"location.hash = '#numbers/build-up/{source}'")
            page.wait_for_timeout(700)
            text = page.inner_text("#nx-view-build-up")
            self.assertIsNone(BAD.search(text), source)
            self.assertIn("three projections", text)
        self.assertEqual(self.errors, [])

    def test_learn_on_the_charts_basis(self):
        page = self.open("learn.html#numbers/pie", "charts")
        page.wait_for_function("() => window.DDFNumbers && DDFNumbers.snapshot()", timeout=90000)
        got = page.evaluate(self.ARITHMETIC)
        self.assertEqual((got["family"], got["bad"]), ("chart", []))
        self.assertIn("the four trade charts", " ".join(page.inner_text("#nx-method").split()).replace("average of the four", "the four"))
        self.assertIn("A chart that is held this week is left out of the average", page.text_content("#nx-sources"))


if __name__ == "__main__":
    unittest.main()
