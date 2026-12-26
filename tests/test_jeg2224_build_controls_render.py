"""JEG-2224: the controls of Build a Trade while the player values are missing (the built private page; the public one is in
test_public_site_render.py, with the same steps). No control throws; what a reader chose or typed during the wait is there
when the values come; the parts that ask for a league follow the league when another tab adds or clears it.
"""
from __future__ import annotations

import contextlib
import json
import unittest
from urllib.parse import urlencode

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


# ---- What a reader chose, with a link that says something else ----

GIVE, GET = "Josh Allen", "Jordan Love"
CHAT = {**PICKUP, "trade": {"give": [GIVE], "get": [GET], "partner": 1}, "filters": {"yourValuation": "market", "theirValuation": "ddf"}}
# What Find keeps for the page when a reader opens a trade there.
FIND = {"give": [GIVE], "receive": [GET], "partner": "Team 2", "constraints": "", "yourValuation": "Market", "theirValuation": "DDF"}
REMEMBER = "f => sessionStorage.setItem('ddf-recommendation', JSON.stringify(f))"
VALUATIONS = "['your-valuation', 'their-valuation'].map(i => document.getElementById(i).value)"
PICK = """([id, links]) => { const e = document.getElementById(id);   // the last one that is not the link's
  e.value = [...e.options].map(o => o.value).filter(v => v !== links).pop(); e.dispatchEvent(new Event('change', {bubbles: true})); return e.value; }"""
# Everything a reader can set on the page.
SEEN = r"""() => { const all = s => [...document.querySelectorAll('main ' + s)], out = {};
  for (const a of ['data-mode', 'data-pick-kind', 'data-min', 'data-wv-provider']) out[a] = all(`[${a}][aria-pressed=true]`).map(e => e.getAttribute(a)).join();
  for (const e of all('input, textarea, select')) if (e.id && !['partner', 'ref-chart', 'message', 'claim'].includes(e.id)) out[e.id] = e.value;
  for (const e of all('details[id]')) out['open ' + e.id] = e.open;
  for (const e of all('[aria-expanded][aria-controls]')) out['open ' + e.getAttribute('aria-controls')] = !document.getElementById(e.getAttribute('aria-controls')).hidden;
  return out; }"""


def links(chat):
    """Each kind of link to the page: (name, what follows build.html, what Find kept). The links say Market and DDF."""
    trade = urlencode({"give": GIVE, "get": GET, "yv": "Market", "tv": "DDF"})
    return (("address", f"?{trade}&mode=league", None), ("address, any players", f"?{trade}&mode=any", None),
            ("pickup", "?" + urlencode({"waivers": 1, "drop": GIVE, "add": GET}), None), ("find", "", FIND), ("chat", chat, None))


def choose_all(page, mode, kind):
    """Every control that a reader can use during the wait."""
    for button in (f"[data-mode={mode}]", f"[data-pick-kind={'trade' if kind == 'waivers' else 'waivers'}]", f"[data-pick-kind={kind}]", "[data-min='5']",
                   "[aria-controls=give-outside]", "[aria-controls=get-outside]", "#wv-open-entry", "[data-wv-provider=yahoo]"):
        page.evaluate(CLICK, button)
    page.evaluate(PICK, ["your-valuation", "Market"])
    page.evaluate(PICK, ["their-valuation", "DDF"])
    for side in ("give", "get"):
        for box in (f"any-{side}-search", f"{side}-search", f"{side}-outside-search"):
            page.evaluate(TYPE, [box, "jo"])
    page.evaluate("() => { for (const i of ['wv-paste', 'wv-roster-paste']) document.getElementById(i).value = 'a name'; for (const i of ['advanced', 'wv-roster-entry']) document.getElementById(i).open = true; }")


def check_links(test, chat, opened, start):
    """Every kind of link: the reader's choices are kept, and the link fills in what they did not choose. `opened(link, kept,
    league)` is a context manager for the page during the wait, start(page) lets the values in."""
    for link, address, kept in links(chat):
        for league_kind in (None, "saved"):
            for mode, kind in (("any", "trade"), ("league", "waivers"), ("any", "waivers")):
                with test.subTest(link=link, league=league_kind, mode=mode, kind=kind), opened(address, kept, league_kind) as page:
                    choose_all(page, mode, kind)
                    chosen = page.evaluate(SEEN)
                    test.assertEqual([chosen["data-mode"], chosen["data-pick-kind"], chosen["data-min"]], [mode, kind, "5"])
                    start(page)
                    if page.evaluate("DDFBuild.league().full"):
                        chosen["data-mode"] = "league"   # with every roster in, the page has no "Any players" view
                    seen = page.evaluate(SEEN)   # the start draws controls that were not there before
                    test.assertEqual({k: seen.get(k) for k in chosen}, chosen)
        if link == "pickup":
            continue
        for touched in ([], [0], [1]):
            with test.subTest(link=link, touched=touched), opened(address, kept, None) as page:
                expected = ["Market", "DDF"]
                for i in touched:
                    expected[i] = page.evaluate(PICK, [("your-valuation", "their-valuation")[i], expected[i]])
                start(page)
                test.assertEqual(page.evaluate(VALUATIONS), expected)
                test.assertEqual(page.evaluate("DDFBuild.state().any.give.length"), 1, "the link's trade")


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

    def test_what_the_reader_chose_wins_over_every_kind_of_link(self):
        with self.pages({}, names=("ai.html",)) as pages:
            page = pages["ai.html"]
            self.until(page, "!!DDF.link && !!DDF.link.table(1)", "the link code never came")
            chat = page.evaluate(TOKEN, CHAT)

        @contextlib.contextmanager
        def opened(address, kept, kind):
            with self.pages(WAITING, kind, names=("ai.html",)) as pages:
                page = pages["ai.html"]
                page.wait_for_load_state("load")
                if kept:
                    page.evaluate(REMEMBER, kept)
                page.goto(page.url.replace("ai.html", PAGE + address), wait_until="load")
                self.until(page, SCRIPT, "the page's script never ran")
                yield page

        def start(page):
            page.evaluate("window.__go = true")
            self.until(page, LIVE, "the page never started")

        check_links(self, chat, opened, start)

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
