"""JEG-2224: the controls of Build a Trade while the player values are missing (the built private page; the public one is in
test_public_site_render.py, with the same steps). No control throws; what a reader chose or typed during the wait is there
when the values come; the parts that ask for a league follow the league when another tab adds or clears it.
"""
from __future__ import annotations

import json
import unittest

from tests.test_jeg2211_team_values_fail_render import FAILED, WHEN_TOLD, LeaguePages, league
from tests.test_jeg2222_build_trade_load_render import CARDS, ENGINE_FAILED, LIVE, PAGE, STATUS

# The values are on their way until the test says so; with WHEN_TOLD the page gives up after a second.
WAITING = {**WHEN_TOLD, "ddf-engine.js": []}

# Uses every control of the page that is not in a hidden part, as a reader would; returns how many. An error in a handler
# reaches the page's own error event.
USE_ALL = r"""() => { const all = [...document.querySelectorAll('main button, main input, main select, main textarea')];
  let used = 0;
  for (const e of all) {
    if (e.closest('[hidden]')) continue;
    if (e.localName === 'button') e.click();
    else {
      if (e.localName === 'select') { if (e.options.length < 2) continue; e.selectedIndex = 1; } else e.value = 'jahmyr';
      for (const type of ['input', 'change']) e.dispatchEvent(new Event(type, {bubbles: true}));
    }
    used++;
  }
  return used; }"""
TYPE = """([id, text]) => { const e = document.getElementById(id); e.value = text; e.dispatchEvent(new Event('input', {bubbles: true})); }"""
CLICK = "q => document.querySelector(q).click()"
PRESSED = "q => document.querySelector(q).getAttribute('aria-pressed')"
# Those of the parts that ask for a league that are not hidden.
ASKING = "[...document.querySelectorAll('.lock-card')].filter(e => !e.hidden).map(e => e.dataset.only).concat(document.getElementById('wv-roster-entry').hidden ? [] : 'roster')"
ALL_ASK = CARDS + ["roster"]
SCRIPT = "!!window.DDFBuild"


def choose(page):
    """What a reader does during the wait."""
    page.evaluate(CLICK, "[data-min='5']")
    page.evaluate(TYPE, ["any-give-search", "a"])
    page.evaluate(TYPE, ["give-search", "qqq"])
    page.evaluate("() => { const e = document.getElementById('your-valuation'); e.selectedIndex = 1; e.dispatchEvent(new Event('change', {bubbles: true})); }")


def check_chosen(test, page):
    test.assertEqual(page.evaluate(PRESSED, "[data-min='5']"), "true", "the minimum gain")
    test.assertEqual(page.evaluate("DDFBuild.state().wv.min"), 5)
    test.assertEqual(page.evaluate("document.getElementById('any-give-search').value"), "a", "the text in the search box")
    test.assertEqual(page.evaluate("document.getElementById('give-search').value"), "qqq")
    if page.evaluate("DDFBuild.state().mode") == "any":
        test.assertGreater(page.evaluate("document.querySelectorAll('#any-give-results [data-add]').length"), 0, "the search ran")
    else:   # my league: nobody is called that, and the roster is back without the search
        rows = "document.querySelectorAll('#give-picker tr:not([hidden]) button[data-index]').length"
        test.assertEqual(page.evaluate(rows), 0, "the search ran")
        page.evaluate(TYPE, ["give-search", ""])
        test.assertGreater(page.evaluate(rows), 0)
    test.assertEqual(page.evaluate("document.getElementById('your-valuation').selectedIndex"), 1, "the valuation")


# A chat link that opens Add from waivers, for a league with two of its ten rosters.
PICKUP = {"v": 1, "view": "waivers", "settings": {"scoring": "ppr", "teams": 10, "superflex": False, "slots": [1, 2, 2, 1, 1, 6]},
          "teams": [{"name": "A", "players": ["Josh Allen"]}, {"name": "B", "players": ["Jordan Love"]}], "me": 0}
TOKEN = "async s => { const t = await DDF.link.encodeToken(s); return t.startsWith('#') ? t : '#s=' + t; }"
OTHER_TAB = """([key, value]) => value === null ? localStorage.removeItem(key) : localStorage.setItem(key, JSON.stringify(value))"""


class BuildControlsRenderTest(LeaguePages):
    def open(self, limits, kind=None, name=PAGE):
        return self.pages(limits, kind, names=(name,))

    def test_no_control_throws_without_values(self):
        for kind in ("saved", None):
            for state, limits in (("waiting", WAITING), ("failed", WHEN_TOLD)):
                with self.subTest(league=kind, state=state), self.open(limits, kind) as pages:   # self.pages checks for errors
                    page = pages[PAGE]
                    self.until(page, SCRIPT if state == "waiting" else f"{STATUS} !== ''", state)
                    self.assertGreater(page.evaluate(USE_ALL), 15)
                    self.assertFalse(page.evaluate(LIVE))

    def test_what_the_reader_did_during_the_wait_is_kept(self):
        for kind in ("saved", None):
            with self.subTest(league=kind), self.open(WAITING, kind) as pages:
                page = pages[PAGE]
                self.until(page, SCRIPT, "the page's script never ran")
                choose(page)
                self.assertEqual(page.evaluate(PRESSED, "[data-min='5']"), "true", "during the wait")
                page.evaluate("window.__go = true")
                self.until(page, LIVE, "the page never started")
                check_chosen(self, page)

    def test_a_choice_wins_over_the_view_of_a_chat_link(self):
        with self.pages({}, names=("ai.html",)) as pages:
            page = pages["ai.html"]
            self.until(page, "!!DDF.link && !!DDF.link.table(1)", "the link code never came")
            name = PAGE + page.evaluate(TOKEN, PICKUP)
        for click, kind in ((None, "waivers"), ("trade", "trade")):
            with self.subTest(click=click), self.open(WAITING, name=name) as pages:
                page = pages[name]
                self.until(page, SCRIPT + " && !!DDF.leagueMeta.info()", "the link was never read")
                if click:
                    page.click(f"[data-pick-kind={click}]")
                    self.assertEqual(page.get_attribute(f"[data-pick-kind={click}]", "aria-pressed"), "true")
                page.evaluate("window.__go = true")
                self.until(page, LIVE, "the page never started")
                self.assertEqual(page.get_attribute(f"[data-pick-kind={kind}]", "aria-pressed"), "true")

    def test_the_cards_follow_a_league_from_another_tab(self):
        _, key, value = league("saved")
        for state, limits in (("waiting", WAITING), ("failed", WHEN_TOLD)):
            with self.subTest(state=state), self.open(limits) as pages:
                page = pages[PAGE]
                self.until(page, f"{ASKING}.length > 0" + (f" && {STATUS} !== ''" if state == "failed" else ""), state)
                self.assertEqual(page.evaluate(ASKING), ALL_ASK)
                tab = page.context.new_page()
                tab.goto(page.url.replace(PAGE, "ai.html"), wait_until="load")
                for stored, asking, says in ((value, [], FAILED), (None, ALL_ASK, ENGINE_FAILED)):
                    tab.evaluate(OTHER_TAB, [key, stored])
                    self.until(page, f"JSON.stringify({ASKING}) === '{json.dumps(asking, separators=(',', ':'))}'", "the cards stay as they were")
                    self.assertEqual(page.evaluate(STATUS), says if state == "failed" else "")


if __name__ == "__main__":
    unittest.main()
