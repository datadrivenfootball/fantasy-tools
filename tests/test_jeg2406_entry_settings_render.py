"""JEG-2406, JEG-2416: a league's own settings survive leaving Add your league, and the reader's changes survive going Back (built dist/, Chromium).

A Sleeper or ESPN league waits for Next with its settings on its own record (ddf:pasted.settingsWait, JEG-1728), also a first
one with nothing saved yet. A first paste's settings are saved when it is read, and the scoring picked on Next.
  * LeaveBeforeNext (JEG-2406): a reload or another page before Next keeps the settings a Sleeper or ESPN league came with.
  * ChangesSurviveBack (JEG-2416): Next, a change on League settings, Back, Next keeps the change. Back is tested both ways:
    the browser loads the page again, or it shows the page as it kept it (phones do).

Fixtures: Sleeper (8 teams, Half PPR, SUPERFLEX) and ESPN (12 teams, Half PPR) from tests/fixtures, and the 10-team ESPN rosters paste.
tests/test_jeg1728_public_render.py runs all of this again on the public build (dist-public, the public engine).
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests import test_jeg1728_paste_settings_on_next_render as jeg1728  # noqa: E402

LOADED = ("sleeper", "espn")
WAYS = LOADED + ("paste",)
STORED = "() => JSON.parse(localStorage.getItem('ddf.v2.league-settings') || 'null')"
# A page the browser keeps (bfcache) hears nothing until it is shown again: no storage events from League settings.
KEPT = "addEventListener('storage', e => { if (window.__kept) e.stopImmediatePropagation(); }, true);"
LEAVE = """() => { const a = document.getElementById('connect-next'); window.__kept = true;
    a.addEventListener('click', e => e.preventDefault(), {once: true}); a.click(); return a.getAttribute('href'); }"""
RETURN = "() => { window.__kept = false; window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true})); }"


class Entry(jeg1728.Browser):
    read_by = jeg1728.EveryWayToRead.read_by
    box = jeg1728.EveryWayToRead.box

    def first_league(self, way, scoring="standard"):
        """A browser with nothing saved reads a league and picks its first team (and, for a paste, its scoring)."""
        page = self.page()
        page.add_init_script(KEPT)
        self.go(page, "connect.html")
        self.assertEqual(page.evaluate("() => [localStorage.getItem('ddf.v2.workspaces'), localStorage.getItem('ddf.v2.league-settings')]"), [None, None])
        self.standard = self.settings(page)
        self.read_card(page, way, scoring)
        return page

    def read_card(self, page, way, scoring="standard"):
        rec = self.read_by(page, way)
        if way == "paste":
            page.click(f"#scoring-pick [data-scoring={scoring}]")
        page.locator("#team-pick-list .team-pick-option").first.click()
        page.wait_for_function("() => /settings\\.html$/.test(document.getElementById('connect-next').getAttribute('href') || '')", timeout=10000)
        self.own = self.own_settings(rec, scoring)
        self.assertNotEqual(self.own, self.standard, "the league's settings differ from the standard ones")

    def own_settings(self, rec, scoring):
        """What the league itself shows, on top of the standard league."""
        got = rec.get("importSettings") or rec["pasteSettings"]
        roster = dict(self.standard["roster"], **{k: v for k, v in got["roster"].items() if v is not None})
        if "superflex" in got:
            roster["SUPERFLEX"] = 1 if got["superflex"] else 0
        return {"scoring": got.get("scoring") or scoring, "teams": got["teams"], "roster": roster}

    def saved(self, page):
        s = page.evaluate(STORED)
        return s and {k: s[k] for k in ("scoring", "teams", "roster")}

    def change(self, where, **fields):
        """Change League settings as a reader does, then Looks right. `where`: the page, or the frame it is open in."""
        where.wait_for_function(jeg1728.ENGINE_LOADED, timeout=60000)
        where.wait_for_function("() => !document.getElementById('editor').inert", timeout=60000)
        where.evaluate("""fields => {
            const edit = document.getElementById('settings-edit');
            if (edit && edit.offsetParent && document.getElementById('editor').hidden) edit.click();
            for (const [id, value] of Object.entries(fields)) {
                const el = document.getElementById(id); el.value = value;
                for (const t of ['input', 'change']) el.dispatchEvent(new Event(t, {bubbles: true}));
            }
        }""", fields)
        where.locator(".ddf-actionbar__next").click()
        where.wait_for_url("**/team.html", timeout=30000)

    def change_while_kept(self, page, **fields):
        """League settings in the same tab while Add your league is kept by the browser: a frame shares the tab's storage."""
        page.evaluate("""() => { const f = document.createElement('iframe'); f.id = 'later'; f.name = 'later'; f.src = 'settings.html';
            f.style.cssText = 'position:fixed;inset:0;width:375px;height:812px;z-index:99999;background:#fff'; document.body.appendChild(f); }""")
        page.wait_for_selector("#later")
        frame = page.query_selector("#later").content_frame()
        frame.wait_for_url("**/settings.html", timeout=30000)
        self.change(frame, **fields)
        page.evaluate("() => document.getElementById('later').remove()")


class LeaveBeforeNext(Entry):
    def assert_own(self, page, what):
        self.assertEqual(self.settings(page), self.own, what)

    def to_the_end(self, page):
        """Next, Next, Looks right, and a tab opened later: the league's own settings each time."""
        self.next_to(page, "setup.html")
        page.locator(".setup-option").first.click()
        self.next_to(page, "settings.html")
        self.assert_own(page, "League settings")
        self.next_to(page, "team.html")
        self.assertEqual((self.settings(page), self.saved(page)), (self.own, self.own), "saved")
        later = page.context.new_page()
        self.go(later, "team.html")
        self.assertEqual(self.settings(later), self.own, "a new tab")
        self.assertEqual(page.errors, [])

    def test_a_reload_before_next(self):
        for way in LOADED:
            with self.subTest(way=way):
                page = self.first_league(way)
                rosters = json.loads(self.record(page))["teams"]
                self.reload(page)
                self.assertEqual(json.loads(self.record(page))["teams"], rosters)
                self.assert_own(page, "after the reload")
                self.to_the_end(page)

    def test_another_page_before_next_then_back_to_add_your_league(self):
        for way in LOADED:
            with self.subTest(way=way):
                page = self.first_league(way)
                self.leave_by_the_wordmark(page)
                self.go(page, "team.html")
                self.assert_own(page, "your team runs on the league's settings")
                self.assertIsNone(self.saved(page), "nothing is saved before Next")
                self.go(page, "connect.html")
                self.assert_own(page, "back on Add your league")
                self.to_the_end(page)

    def test_a_change_on_league_settings_reached_by_the_menu_stays(self):
        """Never Next on Add your league: Looks right saves the league, and a later Next does not undo the change."""
        for way in LOADED:
            with self.subTest(way=way):
                page = self.first_league(way)
                self.go(page, "settings.html")
                self.change(page, scoring="PPR", teams="14")
                want = dict(self.own, scoring="ppr", teams=14)
                self.assertEqual(self.saved(page), want)
                self.go(page, "connect.html")
                page.click(".ddf-actionbar__next")
                page.wait_for_url("**/setup.html", timeout=30000)
                self.assertEqual(self.saved(page), want)
                self.assertEqual(page.errors, [])


class ChangesSurviveBack(Entry):
    CHANGE = {"scoring": "PPR", "teams": "14", "lineup-bench": "3"}

    def changed(self):
        return dict(self.own, scoring="ppr", teams=14, roster=dict(self.own["roster"], BENCH=3))

    def assert_kept(self, page, want):
        """Next again, then League settings."""
        self.next_to(page, page.get_attribute("#connect-next", "href"))
        self.assertEqual(self.saved(page), want, "Next keeps the change")
        self.go(page, "settings.html")
        self.assertEqual(self.settings(page), want, "League settings")
        self.assertEqual(page.errors, [])

    def test_a_first_league_back_to_the_page_as_the_browser_kept_it(self):
        for way in WAYS:
            with self.subTest(way=way):
                page = self.first_league(way)
                self.assertEqual(page.evaluate(LEAVE), "settings.html")
                self.assertEqual(self.saved(page), self.own, "Next saves the league's settings")
                self.change_while_kept(page, **self.CHANGE)
                self.assertEqual(self.saved(page), self.changed())
                page.evaluate(RETURN)
                self.assertTrue(page.is_visible("#recognized"), "the read card is still there, with its Next")
                self.assertEqual(self.settings(page), self.changed(), "this page runs on the settings in use")
                self.assert_kept(page, self.changed())

    def test_a_first_league_back_to_the_page_loaded_again(self):
        """The browser may fill the boxes again, which reads a paste again."""
        for way in WAYS:
            with self.subTest(way=way):
                page = self.first_league(way)
                self.next_to(page, "settings.html")
                self.change(page, **self.CHANGE)
                page.go_back(wait_until="networkidle")
                page.go_back(wait_until="networkidle")
                self.assertRegex(page.url, r"/connect\.html$")
                self.loaded(page)
                page.wait_for_timeout(1000)   # a box filled again reads on its own
                self.assert_kept(page, self.changed())

    def test_while_editing_a_changed_scoring_stays(self):
        page = self.first_league("sleeper")
        self.next_to(page, "settings.html")
        self.next_to(page, "team.html")
        self.edit(page)
        self.read_by(page, "paste")
        page.click("#scoring-pick [data-scoring=standard]")
        page.locator("#team-pick-list .team-pick-option").first.click()
        page.evaluate(LEAVE)
        used = self.saved(page)
        self.assertEqual((used["scoring"], used["teams"]), ("standard", 10))
        self.change_while_kept(page, scoring="PPR", teams="14")
        page.evaluate(RETURN)
        self.assert_kept(page, dict(used, scoring="ppr", teams=14))

    def test_scoring_picked_again_on_the_card_applies_and_nothing_else_changes(self):
        for again in ("half_ppr", "ppr", "standard"):   # a third one, the one League settings has, and the card's first one
            with self.subTest(again=again):
                page = self.first_league("paste")
                page.evaluate(LEAVE)
                self.change_while_kept(page, **self.CHANGE)
                page.evaluate(RETURN)
                self.assertEqual(page.get_attribute("#scoring-pick [data-scoring=ppr]", "aria-pressed"), "true", "the card shows the scoring in use")
                page.click(f"#scoring-pick [data-scoring={again}]")
                self.assert_kept(page, dict(self.changed(), scoring=again))


if __name__ == "__main__":
    unittest.main()
