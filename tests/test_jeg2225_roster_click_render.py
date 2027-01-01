"""JEG-2225: "Add to my roster" on Build a Trade, clicked while the player values are missing (the built private page; the
public one is in test_public_site_render.py, with the same steps). Jeremy, 2026-12-29: "A: Remember the click". The players
are added once when the values come; after a failed load the page's own message shows there.
"""
from __future__ import annotations

import os
import unittest

from tests.test_jeg2211_team_values_fail_render import WHEN_TOLD, LeaguePages, league
from tests.test_jeg2222_build_trade_load_render import ENGINE_FAILED, LIVE, PAGE, STATUS
from tests.test_jeg2224_build_controls_render import CLICK, OTHER_TAB, SCRIPT, TYPE, WAITING

ONE, TWO, NOBODY = "Josh Allen", "Jahmyr Gibbs", "Zebulon Notaplayer"
ADD, BOX = "#wv-roster-add", "wv-roster-paste"
SHOWN = "!document.getElementById('wv-roster-entry').hidden"
ADDED_ONE = "1 player added to your roster, 1 name not found in this week's values."
NOT_FOUND = "No new players found, 1 name not found in this week's values. Check the text and try again."
# What the click did: the roster's names on the page and in the tab's storage, what the panel says, the text in its box, and where the page is.
STATE = r"""() => { const names = keys => keys.map(k => DDFBuild.rec(k).n), kept = DDF.state.get('anyroster', null);
  return {roster: names([...document.querySelectorAll('#wv-roster input')].map(i => i.value)).sort(), kept: kept ? names(kept.keys).sort() : [],
    says: document.getElementById('wv-roster-status').textContent, box: document.getElementById('wv-roster-paste').value,
    at: ['pick-kind', 'mode'].map(a => document.querySelector(`[data-${a}][aria-pressed=true]`).getAttribute('data-' + a))}; }"""
SAYS = "document.getElementById('wv-roster-status').textContent"
TEXT = "document.getElementById('wv-roster-paste').value"


def paste(page, text, click=True):
    page.evaluate(TYPE, [BOX, text])
    if click:
        page.evaluate(CLICK, ADD)


def result(names=(), says="", box="", at=("waivers", "any")):
    return {"roster": sorted(names), "kept": sorted(names), "says": says, "box": box, "at": list(at)}


# (name, what the reader does during the wait, what the page is then). Shared with the public build.
def twice(page):
    paste(page, ONE)
    page.evaluate(CLICK, ADD)


def newest(page):
    paste(page, f"{ONE}\n{NOBODY}")
    paste(page, TWO, click=False)


def newest_clicked(page):
    paste(page, ONE)
    paste(page, f"{TWO}\n{ONE}\n{ONE}")


def emptied(page):
    paste(page, ONE)
    paste(page, "", click=False)


def emptied_clicked(page):
    """The last click was on an empty box: what is typed after it was not asked for."""
    paste(page, ONE)
    paste(page, "")
    paste(page, TWO, click=False)


def leaves(page):
    paste(page, ONE)
    page.evaluate(CLICK, "[data-pick-kind=trade]")


def leaves_for_league(page):
    paste(page, ONE)
    page.evaluate(CLICK, "[data-mode=league]")


def comes_back(page):
    leaves(page)
    page.evaluate(CLICK, "[data-pick-kind=waivers]")


DURING = (
    ("a player and an unknown name", lambda page: paste(page, f"{ONE}\n{NOBODY}"), result([ONE], ADDED_ONE)),
    ("only an unknown name", lambda page: paste(page, NOBODY), result(says=NOT_FOUND, box=NOBODY)),
    ("two clicks", twice, result([ONE], "1 player added to your roster.")),
    ("a new text after the click", newest, result([TWO], "1 player added to your roster.")),
    ("a new text and a new click", newest_clicked, result([ONE, TWO], "2 players added to your roster.")),
    ("the box emptied", emptied, result()),
    ("a click on the emptied box", emptied_clicked, result(says="Paste or type at least one player.", box=TWO)),
    ("no click", lambda page: paste(page, ONE, click=False), result(box=ONE, at=("trade", "any"))),
    ("left for Trade with a team", leaves, result(box=ONE, at=("trade", "any"))),
    ("left for My league", leaves_for_league, result(box=ONE, at=("waivers", "league"))),
    ("left and came back", comes_back, result([ONE], "1 player added to your roster.")),
)


class RosterClickRenderTest(LeaguePages):
    def open(self, limits, width=1280, name=PAGE):
        return self.pages(limits, None, width, names=(name,))

    def arrive(self, page):
        page.evaluate("window.__go = true")
        self.until(page, LIVE, "the page never started")

    def test_the_players_are_added_when_the_values_come(self):
        for name, during, want in DURING:
            with self.subTest(name), self.open(WAITING) as pages:
                page = pages[PAGE]
                self.until(page, f"{SCRIPT} && {SHOWN}", "the page's script never ran")
                during(page)
                if want["says"] != "Paste or type at least one player.":
                    self.assertEqual(page.evaluate(SAYS), "", "nothing is known yet")
                self.assertFalse(page.evaluate(LIVE))
                self.arrive(page)
                self.assertEqual(page.evaluate(STATE), want)

    def test_it_is_the_click_of_a_loaded_page(self):
        """With the mouse and the keyboard; the same players, message and focus as a click after the values are in."""
        seen = []
        for limits in (WAITING, {}):
            with self.open(limits, name=PAGE + "?waivers=1") as pages:
                page = pages[PAGE + "?waivers=1"]
                self.until(page, f"{SCRIPT} && {SHOWN}" if limits else LIVE, "the page's script never ran")
                if not page.evaluate("document.getElementById('wv-roster-entry').open"):
                    page.click("#wv-roster-summary")
                page.fill("#" + BOX, f"{ONE}\n{TWO} · RB\n{NOBODY}\n??")
                page.click(ADD)
                if limits:
                    self.arrive(page)
                seen.append({**page.evaluate(STATE), "focus": page.evaluate("document.activeElement.id"), "open": page.evaluate("document.getElementById('wv-roster-entry').open")})
        self.assertEqual(seen[0], seen[1])
        self.assertEqual(seen[1]["roster"], sorted([ONE, TWO]))
        self.assertEqual(seen[1]["focus"], "wv-drop-title")

    def test_the_focus_stays_where_the_reader_went(self):
        with self.open(WAITING) as pages:
            page = pages[PAGE]
            self.until(page, f"{SCRIPT} && {SHOWN}", "the page's script never ran")
            paste(page, ONE)
            page.focus("[data-mode=any]")
            self.arrive(page)
            self.assertEqual(page.evaluate(STATE)["roster"], [ONE])
            self.assertEqual(page.evaluate("document.activeElement.dataset.mode"), "any")

    def test_an_address_that_opens_my_league(self):
        name = PAGE + "?mode=league"
        with self.open(WAITING, name=name) as pages:
            page = pages[name]
            self.until(page, f"{SCRIPT} && {SHOWN}", "the page's script never ran")
            paste(page, ONE)
            self.arrive(page)
            self.assertEqual(page.evaluate(STATE), result([ONE], "1 player added to your roster."))

    def test_the_players_join_the_roster_that_is_there(self):
        with self.open(WAITING) as pages:
            page = pages[PAGE]
            self.until(page, f"{SCRIPT} && {SHOWN}", "the page's script never ran")
            paste(page, ONE)
            self.arrive(page)
            page.reload(wait_until="commit")
            self.until(page, f"{SCRIPT} && {SHOWN}", "the page's script never ran")
            paste(page, f"{ONE}\n{TWO}")
            self.arrive(page)
            self.assertEqual(page.evaluate(STATE), result([ONE, TWO], "1 player added to your roster."))

    def test_after_a_failed_load_the_message_shows_there(self):
        for first in ("click", "failure"):
            with self.subTest(first=first), self.open(WHEN_TOLD, 375) as pages:
                page = pages[PAGE]
                self.until(page, f"{SCRIPT} && {SHOWN}", "the page's script never ran")
                page.click("#wv-roster-summary")
                page.fill("#" + BOX, ONE)
                if first == "failure":
                    self.until(page, f"{STATUS} !== ''", "it does not say that the values did not load")
                    self.assertEqual(page.evaluate(SAYS), "", "nothing was asked for")
                page.click(ADD)
                self.until(page, f"{STATUS} !== ''", "it does not say that the values did not load")
                self.assertEqual(page.evaluate(SAYS), ENGINE_FAILED)
                self.assertTrue(page.is_visible("#wv-roster-status"))
                self.assertEqual(page.evaluate(TEXT), ONE, "the text stays")
                self.assertFalse(page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"))
                if first == "click" and os.environ.get("ROSTER_CLICK_SHOT"):
                    page.locator("#wv-roster-entry").scroll_into_view_if_needed()
                    page.screenshot(path=os.environ["ROSTER_CLICK_SHOT"])
                self.arrive(page)   # the values come after all
                self.assertEqual(page.evaluate(STATE), result([ONE], "1 player added to your roster."))

    def test_a_reload_after_a_failed_load_adds_the_players_once(self):
        with self.open(WHEN_TOLD) as pages:
            page = pages[PAGE]
            self.until(page, f"{STATUS} !== ''", "it does not say that the values did not load")
            paste(page, f"{ONE}\n{NOBODY}")
            page.reload(wait_until="commit")   # fails again
            self.until(page, f"{STATUS} !== ''", "it does not say that the values did not load")
            self.assertEqual([page.evaluate(SAYS), page.evaluate(TEXT)], [ENGINE_FAILED, f"{ONE}\n{NOBODY}"])
            self.assertTrue(page.is_visible("#wv-roster-status"))
            page.reload(wait_until="commit")
            self.until(page, f"{SCRIPT} && {SHOWN}", "the page's script never ran")
            self.arrive(page)
            self.assertEqual(page.evaluate(STATE), result([ONE], ADDED_ONE))
            page.evaluate(CLICK, "#wv-roster-clear")
            page.reload(wait_until="commit")
            self.until(page, SCRIPT, "the page's script never ran")
            self.arrive(page)
            self.assertEqual(page.evaluate(STATE), result(), "once")

    def test_start_fresh_keeps_nothing(self):
        kept = "sessionStorage.getItem('ddf:heldroster')"
        with self.open(WHEN_TOLD) as pages:
            page = pages[PAGE]
            self.until(page, f"{STATUS} !== ''", "it does not say that the values did not load")
            paste(page, ONE)
            page.reload(wait_until="commit")   # the click is kept over a reload, so there is something to clear
            self.until(page, f"{STATUS} !== ''", "it does not say that the values did not load")
            self.assertEqual(page.evaluate(TEXT), ONE)
            page.evaluate("DDF.startFresh.open()")
            page.click(".ddf-sf-go")
            page.wait_for_url("**/connect*", wait_until="load")
            self.assertIsNone(page.evaluate(kept))

    def test_a_visit_that_is_not_a_reload_adds_nothing(self):
        with self.open(WHEN_TOLD) as pages:
            page = pages[PAGE]
            self.until(page, f"{STATUS} !== ''", "it does not say that the values did not load")
            paste(page, ONE)
            there = page.url
            page.goto(there.split(PAGE)[0] + "ai.html", wait_until="load")
            page.goto(there, wait_until="commit")
            self.until(page, SCRIPT, "the page's script never ran")
            self.arrive(page)
            self.assertEqual(page.evaluate(STATE), result())

    def test_a_league_that_came_first(self):
        """Another tab adds a league during the wait: its roster is the one on the page, and nothing is added to it."""
        _, key, value = league("saved")
        for limits in (WAITING, WHEN_TOLD):
            with self.subTest(fails=limits is WHEN_TOLD), self.open(limits) as pages:
                page = pages[PAGE]
                self.until(page, f"{SCRIPT} && {SHOWN}" + (f" && {STATUS} !== ''" if limits is WHEN_TOLD else ""), "the page's script never ran")
                paste(page, ONE)
                tab = page.context.new_page()
                tab.goto(page.url.split(PAGE)[0] + "ai.html", wait_until="load")
                tab.evaluate(OTHER_TAB, [key, value])
                self.until(page, f"!({SHOWN})", "the panel stays")
                self.arrive(page)
                state = page.evaluate(STATE)
                self.assertEqual([state["kept"], state["says"], state["box"]], [[], "", ONE])
                self.assertEqual(page.evaluate("DDFBuild.league().hasRoster"), True)
                mine = {p["name"] if isinstance(p, dict) else p for p in value["workspaces"][0]["teams"][0]["entries"]}
                self.assertLessEqual(set(state["roster"]), mine)


if __name__ == "__main__":
    unittest.main()
