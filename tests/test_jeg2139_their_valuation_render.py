"""JEG-2139: "Their valuation" starts on DDF Value while fewer than two analyst charts are current.

Jeremy, 2026-12-24, option B: "Start on DDF Value, so both sides are judged on the same numbers." Before, both pages started
on the Analyst charts whatever the week, so with the charts late Build a Trade showed no checks and no Why, and Trade &
Waiver Recommendations could not judge an offer. On build.html (My league) and find.html, with 0 to 3 current charts:

- 0 or 1: it starts on DDF Value, one line says so, and the default settings give checks and a Why;
- 2 or 3: it starts on the Analyst charts with no line, and a page already open goes back by itself;
- the reader's own choice (picked on the page, tv= in a link, a saved trade) is kept in both states and across a reload,
  and an automatic start is never saved or put in a link as if the reader had chosen it;
- a single chart with no values this week never passes or fails an offer, on either side: the page says "not available".

The charts are set on the engine controls the pages read (SET_CURRENT), so the result does not depend on the served week.
"""
from __future__ import annotations

import json
import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_build_offer_render import KEYS_JS, LIVE, SEED_JS
from tests.test_find_engine_parity import READY, SET
from tests.test_team_engine_parity import seed_script, seeded_league

NOTE = "Their valuation starts on DDF Value right now, because fewer than two analyst charts are current."
CHARTS = {"cbs": "CBS Sports", "usatoday": "USA Today", "fantasypros": "FantasyPros"}
SETTINGS = {"scoring": "ppr", "teams": 12, "superflex": False}
STATES = [([], "DDF"), (["cbs", "usatoday"], "Market"), (["cbs"], "DDF"), (["cbs", "usatoday", "fantasypros"], "Market")]

# Only the `current` analyst charts are available and have values (each its own multiple of DDF Value); a late one has none.
SET_CURRENT = r"""async ([current, settings]) => {
  const C = window.TradeValueCurveControls, ALL = ['cbs', 'usatoday', 'fantasypros'], FACTOR = {cbs: 0.8, usatoday: 1.0, fantasypros: 1.3};
  await DDF.engine.ready; await DDF.league.ready;
  if (!C.__o2139) C.__o2139 = {info: C.getSourceInfo, rows: C.getAllRows};
  C.getSourceInfo = o => C.__o2139.info(o).filter(i => !ALL.includes(i.key)).concat(ALL.map(key => ({key, available: current.includes(key)})));
  C.getAllRows = o => C.__o2139.rows(o).map(r => {
    const values = {...r.values}, estimated = {...(r.estimated || {})};
    ALL.forEach(k => { delete estimated[k]; values[k] = current.includes(k) && Number.isFinite(values.ddf_value) ? values.ddf_value * FACTOR[k] : null; });
    return {...r, values, estimated};
  });
  DDF.engine.applyVisit(settings);
  if (DDF.findPage) await DDF.findPage.run(true);
}"""

READ_BUILD = r"""() => {
  const note = document.getElementById('their-start-note'), select = document.getElementById('their-valuation');
  return {theirs: select.value, note: note && note.offsetParent ? note.textContent.trim() : '',
    rows: [...document.querySelectorAll('#checks [data-check]')].map(p => p.textContent), text: document.getElementById('checks').textContent.trim(),
    pass: document.getElementById('check-pass').textContent.startsWith('✓'), judged: Boolean(DDFBuild.state().fit),
    why: Boolean(document.querySelector('#build-why details.why')), wide: document.documentElement.scrollWidth - innerWidth};
}"""

# Why each analyst chart is out (the engine's excludedReason), with only `current` available. Then search again.
SET_REASONS = r"""async ([current, reasons]) => {
  const C = window.TradeValueCurveControls;
  if (!C.__r2139) C.__r2139 = C.getSourceInfo;
  C.getSourceInfo = o => C.__r2139(o).map(i => i.key in reasons
    ? {...i, available: current.includes(i.key), excludedReason: current.includes(i.key) ? null : reasons[i.key]} : i);
  await DDF.engine.ready; await DDF.league.ready;
  await DDF.findPage.run(true);
}"""
LATE = "not yet published for Week 14 (serves Week 13)"
HELD = "held: fidelity: publisher_vs_stored"
# The source status file: CBS Sports' new week was held by our review; USA Today and FantasyPros published nothing newer.
STATUS = {"nfl_week": 14, "held": ["cbs", "usatoday", "fantasypros"],
          "source_weeks": {k: {"served_week": 13, "expected_week": 14, "state": "lagging"} for k in CHARTS},
          "held_detail": {"cbs": {"stage": "review", "detail": "verdict is 'hold', not 'ready'"},
                          "usatoday": {"stage": "promote", "detail": "promotion refused (MISSED_WINDOW: content vintage Week 13)"},
                          "fantasypros": {"stage": "promote", "detail": "promotion refused (STALE_VINTAGE: content vintage Week 13)"}}}

READ_FIND = r"""() => {
  const note = document.getElementById('their-start-note'), groups = DDF.findPage.state.groups, card = document.querySelector('[data-offer] a[data-build]');
  const empty = document.querySelector('#natural-table .empty'), href = card ? card.getAttribute('href') : '';
  // What Build a Trade is handed: the link, and the saved offer (the click itself is stopped).
  let saved = null;
  if (card) {
    sessionStorage.removeItem('ddf-recommendation');
    document.addEventListener('click', e => e.preventDefault(), {once: true, capture: true});
    card.click();
    saved = JSON.parse(sessionStorage.getItem('ddf-recommendation'));
  }
  return {theirs: document.getElementById('their-valuation').value, note: note && note.offsetParent ? note.textContent.trim() : '',
    analystNote: document.getElementById('analyst-note').textContent.trim(), status: document.getElementById('search-status').textContent.trim(),
    groups: groups.length, unjudged: groups.filter(g => g.cls === 'unjudged').length, fits: groups.flatMap(g => g.trades).filter(t => t.fit).length,
    whys: document.querySelectorAll('[data-offer] details[data-why]').length, empty: empty ? empty.textContent.trim() : '', href, saved,
    pickups: document.getElementById('pickup-note').textContent.trim(),
    changed: document.getElementById('filters-n').textContent, wide: document.documentElement.scrollWidth - innerWidth};
}"""


def setUpModule():
    _render_env.ensure_built()


class TheirValuationRenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        if not (DIST / "build.html").exists() or not (DIST / "find.html").exists():
            raise _render_env.unavailable("dist/ is not built")
        cls._serve = serve(DIST)
        cls.base = cls._serve.__enter__()
        cls.addClassCleanup(cls._serve.__exit__, None, None, None)
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable(pw))
        cls.addClassCleanup(cls.browser.close)
        page = cls.browser.new_page()
        page.add_init_script(f"({SEED_JS})(null)")
        page.goto(f"{cls.base}/build.html", wait_until="load", timeout=60000)
        # Any players the engine prices: which charts list them does not matter here (SET_CURRENT decides).
        cls.keys = page.evaluate(KEYS_JS.replace(" && p.cbs !== null && p.usat !== null && p.fp !== null", "").replace("(p.cbs + p.usat + p.fp) / 3", "null"))
        cls.keys = [p["key"] for p in cls.keys][:32]
        page.close()

    def page(self, script, width=1280):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(ctx.close)
        ctx.route(lambda u: not u.startswith("http://127.0.0.1"), lambda r: r.abort())
        # Seeded once, so a reload keeps what the page itself stored.
        ctx.add_init_script(f"if (!sessionStorage.getItem('t2139')) {{ {script}; sessionStorage.setItem('t2139', '1'); }}")
        page = ctx.new_page()
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        return page

    # ---------- Build a Trade ----------
    def build(self, query="", current=(), width=1280, saved=None):
        script = f"({SEED_JS})({json.dumps(self.keys)})"
        trade = f"&give={self.keys[0]}&get={self.keys[1]}"
        if saved is not None:
            offer = {"give": [self.keys[0]], "receive": [self.keys[1]], "partner": "Team Bravo", **saved}
            script += f"; sessionStorage.setItem('ddf-recommendation', {json.dumps(json.dumps(offer))})"
            trade = ""
        page = self.page(script, width)
        page.goto(f"{self.base}/build.html?mode=league{trade}{query}", wait_until="load", timeout=60000)
        page.wait_for_function(LIVE, timeout=60000)
        return page, self.set_build(page, current)

    def set_build(self, page, current):
        page.evaluate(SET_CURRENT, [list(current), SETTINGS])
        return page.evaluate(READ_BUILD)

    def assert_judged(self, s, label):
        self.assertTrue(s["judged"], (label, s))
        self.assertGreaterEqual(len(s["rows"]), 9, (label, s))
        self.assertTrue(s["why"], (label, s))
        self.assertNotIn("not available", s["text"], label)

    def assert_not_judged(self, s, name, label):
        self.assertEqual(s["text"], f"{name} not available for this league this week.", label)
        self.assertEqual((s["rows"], s["pass"], s["judged"], s["why"]), ([], False, False, False), label)

    def test_build_starts_where_the_charts_say(self):
        for width in (1280, 375):
            page, _ = self.build(width=width)
            for current, start in STATES + STATES[:1]:
                s = self.set_build(page, current)
                label = f"{width}px, {len(current)} current"
                self.assertEqual((s["theirs"], s["note"]), (start, NOTE if start == "DDF" else ""), label)
                self.assert_judged(s, label)
                total = next(r for r in s["rows"] if "Their total rises" in r)
                self.assertIn(" on DDF Value" if start == "DDF" else " on Analyst charts", total, label)
                self.assertLessEqual(s["wide"], 0, label)
            self.assertEqual(self.errors, [])

    def test_build_keeps_the_readers_choice(self):
        page, s = self.build()
        self.assertEqual(s["theirs"], "DDF")
        for choice in ("FantasyCalc", "DDF (Projection based)"):
            page.select_option("#their-valuation", choice)
            for current, _ in STATES:
                s = self.set_build(page, current)
                self.assertEqual((s["theirs"], s["note"]), (choice, ""), (choice, current))
                self.assert_judged(s, (choice, current))
        page.reload(wait_until="load")
        page.wait_for_function(LIVE, timeout=60000)
        for current, _ in STATES:
            s = self.set_build(page, current)
            self.assertEqual((s["theirs"], s["note"]), ("DDF (Projection based)", ""), ("after a reload", current))
        # Analyst charts picked on purpose while they are late: kept, and still not judged.
        page.select_option("#their-valuation", "Market")
        s = self.set_build(page, [])
        self.assertEqual((s["theirs"], s["note"]), ("Market", ""))
        self.assert_not_judged(s, "Analyst charts are", "Analyst charts picked, none current")

    def test_build_keeps_a_link_and_a_saved_trade(self):
        for label, kwargs in (("link", {"query": "&tv=FantasyCalc"}), ("saved trade", {"saved": {"theirValuation": "FantasyCalc"}})):
            page, _ = self.build(**kwargs)
            for current, _ in STATES:
                s = self.set_build(page, current)
                self.assertEqual((s["theirs"], s["note"]), ("FantasyCalc", ""), (label, current))
                self.assert_judged(s, (label, current))
        page, _ = self.build(query="&tv=DDF")   # DDF chosen in a link is a choice too, never read as the automatic start
        self.assertEqual([self.set_build(page, c)["theirs"] for c, _ in STATES], ["DDF"] * 4)
        page, _ = self.build(saved={"theirValuation": None})   # what the recommendations page saves for an automatic start
        self.assertEqual([self.set_build(page, c)["theirs"] for c, _ in STATES], [start for _, start in STATES])

    def test_build_a_chart_without_values_judges_nothing(self):
        page, _ = self.build()
        for side in ("their-valuation", "your-valuation"):
            for key, name in CHARTS.items():
                page.select_option(f"#{side}", name)
                late = self.set_build(page, [k for k in CHARTS if k != key][:1])
                self.assert_not_judged(late, f"{name} is", (side, name))
                self.assert_judged(self.set_build(page, [key]), (side, name, "current"))
            page.select_option(f"#{side}", "DDF")
        self.assertEqual(self.errors, [])

    # ---------- Trade & Waiver Recommendations ----------
    def find(self, width=1280, status=None):
        league = seeded_league()
        league["teams"] = league["teams"][:4]   # three partners: enough offers, a quick search
        page = self.page(seed_script(league), width)
        if status is not None:
            page.route("**/modules/comparison-chain-status.json", lambda r: r.fulfill(json=status))
        page.goto(f"{self.base}/find.html", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function(READY, timeout=120000)
        return page

    def set_find(self, page, current):
        page.evaluate(SET_CURRENT, [list(current), SETTINGS])
        return self.read_find(page)

    def read_find(self, page):
        page.wait_for_timeout(300)   # the league's own re-run is on a 50 ms timer
        page.wait_for_function(READY, timeout=120000)
        return page.evaluate(READ_FIND)

    def test_find_starts_where_the_charts_say(self):
        for width in (1280, 375):
            page = self.find(width)
            for current, start in STATES + STATES[:1]:
                s = self.set_find(page, current)
                label = f"{width}px, {len(current)} current"
                self.assertEqual((s["theirs"], s["note"]), (start, NOTE if start == "DDF" else ""), label)
                self.assertGreater(s["groups"], 0, label)
                self.assertEqual(s["unjudged"], 0, label)
                self.assertGreater(s["fits"], 0, label)
                self.assertGreater(s["whys"], 0, label)
                self.assertNotIn("judged", s["empty"], label)
                self.assertEqual(s["changed"], "0", (label, "an automatic start is not a filter the reader changed"))
                # Neither the link nor the saved offer passes the start on as the reader's choice.
                self.assertNotIn("tv=", s["href"], label)
                self.assertIsNone(s["saved"]["theirValuation"], label)
                self.assertLessEqual(s["wide"], 0, label)
            self.assertEqual(self.errors, [])

    def test_find_keeps_the_readers_choice(self):
        page = self.find()
        self.set_find(page, [])
        page.evaluate(SET, ["their-valuation", "FantasyCalc"])
        for current, _ in STATES:
            s = self.set_find(page, current)
            self.assertEqual((s["theirs"], s["note"], s["unjudged"]), ("FantasyCalc", "", 0), current)
            self.assertIn("&tv=FantasyCalc", s["href"], current)
            self.assertEqual(s["saved"]["theirValuation"], "FantasyCalc", current)
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function(READY, timeout=120000)
        self.assertEqual(self.set_find(page, STATES[3][0])["theirs"], "FantasyCalc", "after a reload")
        page.evaluate("() => document.getElementById('reset').click()")   # Reset filters: back to the automatic start
        self.assertEqual(self.read_find(page)["theirs"], "Market")
        s = self.set_find(page, [])
        self.assertEqual((s["theirs"], s["note"]), ("DDF", NOTE))

    def test_find_a_chart_without_values_judges_nothing(self):
        page = self.find()
        for key, name in CHARTS.items():
            page.evaluate(SET, ["their-valuation", name])
            late = self.set_find(page, [k for k in CHARTS if k != key][:1])
            self.assertGreater(late["groups"], 0, name)
            self.assertEqual((late["unjudged"], late["fits"], late["whys"]), (late["groups"], 0, 0), name)
            self.assertIn(f"{name} is not available", late["empty"], name)
            current = self.set_find(page, [key])
            self.assertEqual((current["unjudged"], current["fits"] > 0), (0, True), name)
        # The same chart on your own side: nothing to search on, and the page says so instead of "no offers" or "no pickups".
        page.evaluate(SET, ["their-valuation", "DDF"])
        page.evaluate(SET, ["your-valuation", "CBS Sports"])
        late = self.set_find(page, [])
        self.assertEqual((late["fits"], late["whys"]), (0, 0))
        self.assertEqual(late["empty"], "Fit can’t be judged this week: CBS Sports is not available.")
        self.assertEqual(late["pickups"], "CBS Sports is not available this week, so pickups can’t be judged.")
        self.assertEqual(self.errors, [])

    def test_find_says_why_the_analyst_charts_are_out(self):
        """Option A (2026-12-24): a missing current week "has no values for this week"; "on hold" only for a real hold."""
        late = {k: LATE for k in CHARTS}
        unjudged = [  # (reasons, the sentence, with no hold recorded / with CBS Sports' new week held by our review)
            (late, "CBS Sports, USA Today and FantasyPros have no values for this week",
             "USA Today and FantasyPros have no values for this week and CBS Sports is on hold"),
            ({k: HELD for k in CHARTS}, "CBS Sports, USA Today and FantasyPros are on hold", "CBS Sports, USA Today and FantasyPros are on hold"),
            ({**late, "usatoday": HELD}, "CBS Sports and FantasyPros have no values for this week and USA Today is on hold",
             "FantasyPros has no values for this week and CBS Sports and USA Today are on hold"),
        ]
        two = [("cbs", LATE, "CBS Sports has no values for this week", "CBS Sports is on hold this week"),
               ("usatoday", LATE, "USA Today has no values for this week", "USA Today has no values for this week"),
               ("usatoday", HELD, "USA Today is on hold this week", "USA Today is on hold this week")]
        for col, status in ((1, {**STATUS, "held": [], "held_detail": {}}), (2, STATUS)):
            page = self.find(status=status)
            page.evaluate(SET, ["their-valuation", "Market"])
            for row in unjudged:
                page.evaluate(SET_REASONS, [[], row[0]])
                s = self.read_find(page)
                self.assertEqual(s["empty"], f"Fit can’t be judged this week: {row[col]}. Offers are listed under Partner neutral as “Fit not judged”.")
                self.assertIn(f"Fit can’t be judged this week: {row[col]}.", s["status"])
                self.assertEqual(s["analystNote"], "")
            for key, reason, *text in two:
                kept = [k for k in CHARTS if k != key]
                page.evaluate(SET_REASONS, [kept, {**late, key: reason}])
                self.assertEqual(self.read_find(page)["analystNote"], f"{text[col - 1]}, so fit on the analyst charts uses "
                                 + " and ".join(CHARTS[k] for k in kept) + ".")
            self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
