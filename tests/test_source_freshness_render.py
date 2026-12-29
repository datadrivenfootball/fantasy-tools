"""Source freshness: the menu dot (green all / orange some / red none / absent when the status file is unreadable)
and the details page, driven by overriding modules/comparison-chain-status.json in the browser."""
from __future__ import annotations

import json
import unittest

from tests import _render_env
from tests._dist_server import serve

SOURCES = ("cbs", "usatoday", "fantasypros", "fantasycalc", "espn", "cbsros", "razzball")
STATUS_GLOB = "**/modules/comparison-chain-status.json"


LEAGUE_SEED = ("(() => { sessionStorage.setItem('ddf:pasted', JSON.stringify({v: 1, source: 'paste', site: 'yahoo', me: 1, name: 'USO Season XVIII',"
               " teams: [{name: 'Fourth Down Club', players: [{name: 'Josh Allen', key: '869', pos: 'QB', team: 'BUF', id: null}], unmatched: []},"
               " {name: 'Hail Marys', players: [{name: 'Jahmyr Gibbs', key: '2227', pos: 'RB', team: 'DET', id: 0}], unmatched: []}]})); })()")


def setUpModule():
    _render_env.ensure_built()


# Fixed far from any real date so the page's live clock never moves a fixture across the Thursday-noon line.
NOT_YET_STALE = "2099-01-01T12:00:00-06:00"
ALREADY_STALE = "2000-01-01T12:00:00-06:00"


def status(served, held=(), stale_after=NOT_YET_STALE, expected=11):
    weeks = {}
    for key in SOURCES:
        week = served.get(key, expected)
        weeks[key] = {"served_week": week, "expected_week": expected, "published_at": "2026-11-17",
                      "stale_after": None if week >= expected else stale_after}
    return {"run_at": "2026-11-18T00:43:23+00:00", "nfl_week": expected, "source_weeks": weeks,
            "held": list(held), "held_detail": {k: {"week": expected, "stage": "review"} for k in held}}


class SourceFreshnessTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright, Error
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        cls._serve = serve()
        cls.base = cls._serve.__enter__()
        cls._pwcm = sync_playwright()
        cls.pw = cls._pwcm.__enter__()
        try:
            cls.browser = cls.pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
        except Error as exc:
            cls._pwcm.__exit__(None, None, None)
            cls._serve.__exit__(None, None, None)
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pwcm.__exit__(None, None, None)
        cls._serve.__exit__(None, None, None)

    def open(self, name, body, width=375, code=200, seed=None):
        context = self.browser.new_context(viewport={"width": width, "height": 812})
        self.addCleanup(context.close)
        page = context.new_page()
        if seed:
            page.add_init_script(seed)
        page.route(lambda u: not u.startswith("http://127.0.0.1"), lambda r: r.abort())
        page.route(STATUS_GLOB, lambda r: r.fulfill(status=code, content_type="application/json", body=json.dumps(body)))
        page.goto(f"{self.base}/{name}.html", wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(300)
        return page

    def dot(self, page):
        page.click(".morewrap > button")
        loc = page.locator('.morewrap .menu a[href="freshness.html"] .ddf-fresh-dot')
        if not loc.count():
            return None
        return loc.get_attribute("data-state"), loc.get_attribute("aria-label")

    def test_dot_states_on_every_kind_of_page(self):
        cases = {
            "all": (status({}), "All sources fresh"),
            "some": (status({"usatoday": 10}, held=["usatoday"]), "Some sources fresh (6 of 7)"),
            "none": (status({k: 10 for k in SOURCES}), "No sources fresh"),
        }
        for state, (body, label) in cases.items():
            for name in ("values", "freshness"):
                with self.subTest(state=state, page=name):
                    self.assertEqual(self.dot(self.open(name, body)), (state, label))

    def test_header_dot_is_the_entry_beside_the_menu_button(self):
        cases = {"all": status({}), "some": status({"usatoday": 10}), "none": status({k: 10 for k in SOURCES})}
        words = {"all": "All sources fresh", "some": "Some sources fresh", "none": "No sources fresh"}
        for width in (375, 1280):
            for state, body in cases.items():
                for name in ("index", "values"):
                    with self.subTest(width=width, state=state, page=name):
                        page = self.open(name, body, width=width)
                        link = page.locator("header .ddf-fresh-hdr a")
                        self.assertEqual(link.count(), 1)
                        self.assertEqual(link.get_attribute("href"), "freshness.html")
                        self.assertIn(words[state], link.get_attribute("aria-label"))
                        self.assertEqual(link.locator(".ddf-fresh-dot").get_attribute("data-state"), state)
                        box = link.bounding_box()
                        self.assertGreaterEqual(box["height"], 44)
                        self.assertGreaterEqual(box["width"], 44)
                        self.assertLessEqual(box["x"] + box["width"], width)
                        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
        page = self.open("values", cases["some"])
        page.click("header .ddf-fresh-hdr a")
        page.wait_for_url("**/freshness.html")
        self.assertIn("Source freshness", page.inner_text("h1"))
        page = self.open("values", cases["some"])
        page.click(".morewrap > button")
        self.assertTrue(page.locator(".morewrap.open .menu").count())

    def test_header_fits_with_league_chip_and_bookmark(self):
        """Values with a seeded league (chip) and the Bookmark button showing, plus the dot and Menu, at phone widths."""
        body = status({"usatoday": 10})
        for width in (320, 360, 375, 390):
            with self.subTest(width=width):
                page = self.open("values", body, width=width, seed=LEAGUE_SEED)
                page.wait_for_selector("header .ddf-fresh-hdr a")
                # the Bookmark button appears once the league is read (slower on CI), then the chip refits
                page.wait_for_function("() => { const e = document.querySelector('header .ddf-bm-wrap'); return !!(e && e.getClientRects().length); }", timeout=30000)
                shown = page.evaluate("""() => ['header .ddf-bm-wrap', 'header .ddf-chip, header [class*=chip]']
                    .map(q => { const e = document.querySelector(q); return !!(e && e.getClientRects().length); })""")
                page.wait_for_timeout(600)
                self.assertTrue(shown[0], "Bookmark button must be showing for this case")
                self.assertTrue(shown[1], "league chip must be showing for this case")
                box = page.locator("header .ddf-fresh-hdr a").bounding_box()
                self.assertGreaterEqual(box["height"], 44)
                self.assertGreaterEqual(box["width"], 44)
                self.assertIn("Source freshness", page.locator("header .ddf-fresh-hdr a").get_attribute("aria-label"))
                over = page.evaluate("""(w) => [...document.querySelectorAll('header *')].filter(e => e.getClientRects().length
                    && e.getBoundingClientRect().right > w + 0.5).map(e => e.tagName + '.' + e.className)""", width)
                self.assertEqual(over, [])
                if width >= 360:  # at 320 the Values rank controls (not the header) are wider than the screen on main too
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)

    def test_no_header_dot_when_status_unreadable(self):
        page = self.open("values", {}, code=404)
        self.assertEqual(page.locator("header .ddf-fresh-hdr").count(), 0)

    def test_no_dot_when_status_unreadable(self):
        for name in ("values", "freshness"):
            with self.subTest(page=name):
                self.assertIsNone(self.dot(self.open(name, {}, code=404)))
        page = self.open("freshness", {}, code=404)
        self.assertIn("not available", page.inner_text("#fresh-sum-t"))
        self.assertEqual(page.locator(".fresh-item").count(), 0)

    def test_menu_link_and_footer_sitemap(self):
        page = self.open("values", status({}))
        page.click(".morewrap > button")
        self.assertEqual(page.locator('.morewrap .menu a[href="freshness.html"]').inner_text().strip(), "Source freshness")
        self.assertEqual(page.locator('footer.sitemap a[href="freshness.html"]').count(), 1)

    def test_page_lists_every_source_with_reason(self):
        page = self.open("freshness", status({"usatoday": 10}, held=["usatoday"]))
        self.assertEqual(page.locator(".fresh-item").count(), 7)
        self.assertEqual(page.locator(".fresh-item h2").all_inner_texts(),
                         ["CBS Sports", "USA Today", "FantasyPros", "FantasyCalc", "ESPN", "CBS rest-of-season", "Razzball"])
        usa = page.locator('.fresh-item[data-source="usatoday"]')
        text = usa.inner_text()
        for part in ("Behind", "Week 10", "Week 11", "held back", "Still on Week 10"):
            self.assertIn(part, text)
        self.assertIn("Fresh", page.locator('.fresh-item[data-source="cbs"] .fresh-chip').inner_text())
        self.assertIn("newest expected week", page.inner_text(".fresh-rule"))
        self.assertIn("6 of 7", page.inner_text("#fresh-sum"))
        page.set_viewport_size({"width": 375, "height": 812})
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 375)

    def test_behind_wording_before_and_after_thursday_noon(self):
        before = self.open("freshness", status({"razzball": 10}))
        self.assertIn("Not yet published for Week 11.", before.locator('.fresh-item[data-source="razzball"]').inner_text())
        after = self.open("freshness", status({"razzball": 10}, stale_after=ALREADY_STALE))
        item = after.locator('.fresh-item[data-source="razzball"]')
        self.assertIn("Stale", item.inner_text())
        self.assertIn("Still on Week 10 after Thursday 12:00 CT.", item.inner_text())

    def test_only_a_new_week_that_a_check_stopped_is_called_held_back(self):
        """JEG-2277: a hold on the week already shown says nothing about the next one (2026-12-29: three projections had
        such holds, and the page said Week 17 "arrived")."""
        behind = {"espn": 10, "cbsros": 10, "razzball": 10, "fantasycalc": 10}
        details = {"espn": {"week": 11, "reason": "fidelity: publisher_vs_stored", "hold_severity": "amber"},
                   "cbsros": {"week": 11, "reason": "fidelity: scrape_validity", "hold_severity": "red"},
                   "razzball": {"stage": "promote", "detail": "STALE_VINTAGE: content vintage Week 10 != current Week 11"},
                   "fantasycalc": {"stage": "validate", "detail": "fantasycalc-full-12-section: too few rows"}}
        for stale_after, waiting in ((NOT_YET_STALE, "Not yet published for Week 11."),
                                     (ALREADY_STALE, "Still on Week 10 after Thursday 12:00 CT.")):
            page = self.open("freshness", {**status(behind, held=behind, stale_after=stale_after), "held_detail": details})
            for key in ("espn", "cbsros", "razzball"):
                text = page.locator(f'.fresh-item[data-source="{key}"]').inner_text()
                self.assertIn(waiting, text, key)
                self.assertNotIn("arrived", text, key)
            self.assertIn("Week 11 arrived but is held back until it passes our checks.",
                          page.locator('.fresh-item[data-source="fantasycalc"]').inner_text())

    def test_a_source_final_for_the_season_is_neither_stale_nor_held(self):
        """JEG-1930 (Jeremy 2026-12-11, A: "Mark both final at Week 12 on the site"): a publisher that stopped
        for the season shows "Final: Week N", never Stale or "arrived but is held back", and the dot counts only
        the sources still publishing."""
        body = status({"usatoday": 12, "fantasypros": 12, "cbs": 13}, held=["usatoday", "fantasypros", "cbs"],
                      stale_after=ALREADY_STALE, expected=15)
        for key, week in (("usatoday", 12), ("fantasypros", 12), ("cbs", 13)):
            body["source_weeks"][key].update({"state": "final", "final_week": week, "stale": False, "stale_after": None})
        page = self.open("freshness", body)
        for key, week in (("usatoday", 12), ("fantasypros", 12), ("cbs", 13)):
            with self.subTest(source=key):
                item = page.locator(f'.fresh-item[data-source="{key}"]')
                chip = item.locator(".fresh-chip")
                self.assertEqual(chip.inner_text().strip(), f"Final: Week {week}")
                self.assertEqual(chip.get_attribute("data-fresh"), "final")
                text = item.inner_text()
                self.assertIn(f"Final: Week {week}.", text)
                self.assertIn("stopped publishing its chart for the season", text)
                self.assertIn("None, season over", text)
                for word in ("Stale", "held back", "after Thursday"):
                    self.assertNotIn(word, text)
        summary = page.inner_text("#fresh-sum")
        self.assertIn("All sources fresh (3 final for the season)", summary)
        self.assertIn("4 of 4 are on Week 15", summary)
        self.assertIn("3 have stopped publishing for the season (final)", summary)
        self.assertEqual(self.dot(self.open("values", body)), ("all", "All sources fresh (3 final for the season)"))
        # Discrimination: the same file without the final marks is the old "held back" stale wording.
        plain = status({"usatoday": 12, "fantasypros": 12, "cbs": 13}, held=["usatoday", "fantasypros", "cbs"],
                       stale_after=ALREADY_STALE, expected=15)
        old = self.open("freshness", plain).locator('.fresh-item[data-source="usatoday"]').inner_text()
        self.assertIn("held back", old)
        # A final mark on a source that is not marked final in state (e.g. a stray final_week) changes nothing.
        stray = status({"usatoday": 12}, stale_after=ALREADY_STALE, expected=15)
        stray["source_weeks"]["usatoday"]["final_week"] = 12
        self.assertIn("Stale", self.open("freshness", stray).locator('.fresh-item[data-source="usatoday"] .fresh-chip').inner_text())


    def test_new_week_held_requires_content_week_proof(self):
        """JEG-2278 case 1: a chain stage hold only says 'Week N arrived' when source_vintages[k].content_week > served.
        Uses a real past fixture shape: stage='promote' but content_week == served (no proof a newer week arrived)."""
        body = {**status({"fantasycalc": 10}, held=["fantasycalc"], expected=11),
                "held_detail": {"fantasycalc": {"stage": "validate", "detail": "fantasycalc-full-12-section: too few rows",
                                                "hold_severity": "red"}},
                "source_vintages": {"fantasycalc": {"content_week": 10, "health_status": "ok", "lagging_one_week": False}}}
        page = self.open("freshness", body)
        item = page.locator('.fresh-item[data-source="fantasycalc"]')
        self.assertNotIn("arrived", item.inner_text())
        self.assertIn("Not yet published for Week 11.", item.inner_text())
        # With content_week > served, the stage holds and "arrived" should appear.
        body2 = dict(body)
        body2["source_vintages"] = {"fantasycalc": {"content_week": 11, "health_status": "ok", "lagging_one_week": False}}
        page2 = self.open("freshness", body2)
        self.assertIn("arrived", page2.locator('.fresh-item[data-source="fantasycalc"]').inner_text())

    def test_proj_behind_on_projections_basis_says_not_in_ddf_value(self):
        """JEG-2278 case 3: razzball on wk 16, all others on 17 (6 of 7 eligible → shows wk 17) → razzball gets sentence.
        Engine counts ALL eligible sources, not just projections."""
        body = status({"razzball": 16}, expected=17)
        page = self.open("freshness", body)
        page.route("**/answers/data/grid.json",
                   lambda r: r.fulfill(content_type="application/json", body='{"ddf_basis":"projections"}'))
        page.reload(wait_until="networkidle"); page.wait_for_timeout(300)
        rz = page.locator('.fresh-item[data-source="razzball"]')
        self.assertIn("Not in DDF Value right now.", rz.inner_text())
        self.assertNotIn("Not in DDF Value right now.",
                         page.locator('.fresh-item[data-source="espn"]').inner_text())

    def test_proj_behind_when_two_of_seven_on_new_week_no_sentence(self):
        """JEG-2278 case 3 (2-of-4 engine rule): espn+razzball on 17, rest on 16 (2/7 ≤ half) → site stays on 16, no sentence."""
        body = status({"espn": 17, "razzball": 17, "cbs": 16, "usatoday": 16,
                       "fantasypros": 16, "fantasycalc": 16, "cbsros": 16}, expected=17)
        page = self.open("freshness", body)
        page.route("**/answers/data/grid.json",
                   lambda r: r.fulfill(content_type="application/json", body='{"ddf_basis":"projections"}'))
        page.reload(wait_until="networkidle"); page.wait_for_timeout(300)
        for src in ("espn", "razzball"):
            self.assertNotIn("Not in DDF Value right now.",
                             page.locator(f'.fresh-item[data-source="{src}"]').inner_text())

    def test_exactly_half_stays_on_older_week_no_sentence(self):
        """JEG-2278 case 3: exactly 3 of 6 on newer week (=half, not >half) → site stays on old week, no sentence.
        Mark fantasypros final (state='final') to drop to 6 eligible; 3 on 17, 3 on 16."""
        body = status({"espn": 17, "cbsros": 17, "cbs": 17,
                       "razzball": 16, "usatoday": 16, "fantasycalc": 16, "fantasypros": 16}, expected=17)
        body["source_weeks"]["fantasypros"]["state"] = "final"
        body["source_weeks"]["fantasypros"]["final_week"] = 16
        page = self.open("freshness", body)
        page.route("**/answers/data/grid.json",
                   lambda r: r.fulfill(content_type="application/json", body='{"ddf_basis":"projections"}'))
        page.reload(wait_until="networkidle"); page.wait_for_timeout(300)
        self.assertNotIn("Not in DDF Value right now.",
                         page.locator('.fresh-item[data-source="razzball"]').inner_text())

    def test_red_held_source_excluded_changes_result(self):
        """JEG-2278 case 3: a red-held source is excluded from the eligible count.
        Without exclusion: 2 of 4 (=half) → stay on 16 → no sentence.
        With exclusion (red-held fantasycalc dropped): 2 of 3 → show 17 → razzball gets sentence."""
        # mark cbs/usatoday/fantasypros final → 4 non-final: espn, cbsros, razzball, fantasycalc
        # fantasycalc is red-held (hold_severity=red) → excluded → eligible=3
        # espn+cbsros on 17: 2/3 > half → show 17 → razzball gets sentence
        body = status({"espn": 17, "cbsros": 17, "razzball": 16, "fantasycalc": 16,
                       "cbs": 16, "usatoday": 16, "fantasypros": 16},
                      held=("fantasycalc",), expected=17)
        for src in ("cbs", "usatoday", "fantasypros"):
            body["source_weeks"][src]["state"] = "final"
            body["source_weeks"][src]["final_week"] = 16
        body["held_detail"]["fantasycalc"] = {"week": 17, "hold_severity": "red", "reason": "red hold"}
        page = self.open("freshness", body)
        page.route("**/answers/data/grid.json",
                   lambda r: r.fulfill(content_type="application/json", body='{"ddf_basis":"projections"}'))
        page.reload(wait_until="networkidle"); page.wait_for_timeout(300)
        self.assertIn("Not in DDF Value right now.",
                      page.locator('.fresh-item[data-source="razzball"]').inner_text())

    def test_red_held_source_on_the_current_week_is_not_counted(self):
        """JEG-2278 case 3: CBS on the new week but held red (2026-12-29) feeds no value, so it is not counted either.
        Counted: 3 of 5 on Week 17. Not counted: 2 of 4, so the site stays on Week 16, which Razzball feeds."""
        body = status({"razzball": 16, "cbs": 16}, held=("cbsros",), expected=17)
        for src in ("usatoday", "fantasypros"):
            body["source_weeks"][src].update(state="final", final_week=17)
        grid = lambda r: r.fulfill(content_type="application/json", body='{"ddf_basis":"projections"}')
        for severity, says_so in (("red", False), ("amber", True)):
            body["held_detail"]["cbsros"] = {"week": 17, "hold_severity": severity, "reason": "fidelity: scrape_validity"}
            page = self.open("freshness", body)
            page.route("**/answers/data/grid.json", grid)
            page.reload(wait_until="networkidle"); page.wait_for_timeout(300)
            text = page.locator('.fresh-item[data-source="razzball"]').inner_text()
            self.assertEqual("Not in DDF Value right now." in text, says_so, severity)


if __name__ == "__main__":
    unittest.main()
