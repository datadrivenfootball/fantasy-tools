"""JEG-1622: Settings warns when the lineup needs more QB starters than the NFL has teams (QB slots x teams > 32).

3 QB at 12 teams needs 36 and at 14 teams 42: the note shows with the count. 1 QB at 14, 2 QB at 14 (28) and
3 QB at 10 (30) show nothing. SUPERFLEX is not counted. The note never blocks Continue and never changes a value.

Values page (part 2): the same note, from the same helper, on /values.html as it is published, under the league settings
chips, on the normal and the public site. It follows the league those values use: saved, edited, linked or imported.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import _render_env
from tests._dist_server import DIST, serve
from tests import test_entry_settings_line_render as entry
from tests.test_public_build import CELL, bps, built_site_ready

SET = """([qb, teams]) => {
  const q = document.getElementById('lineup-qb'), t = document.getElementById('teams');
  t.value = String(teams); t.dispatchEvent(new Event('change', {bubbles: true}));
  q.value = String(qb); q.dispatchEvent(new Event('input', {bubbles: true}));
  const n = document.getElementById('qb-pool-note');
  return {hidden: !n.textContent, text: n.textContent, gate: document.getElementById('gate-reason').textContent, qb: q.value, teams: t.value};
}"""


def setUpModule():
    _render_env.ensure_built()


class QbPoolWarningTest(unittest.TestCase):
    def test_note_follows_qb_slots_times_teams(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        with serve(DIST) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable(pw))
            for width in (1280, 390):
                page = browser.new_page(viewport={"width": width, "height": 900})
                page.goto(f"{base}/settings.html", wait_until="load", timeout=60000)
                page.wait_for_selector("#qb-pool-note", state="attached")
                for qb, teams, shown in [(1, 12, False), (1, 14, False), (2, 14, False), (3, 10, False), (3, 12, True), (3, 14, True), (1, 12, False)]:
                    s = page.evaluate(SET, [qb, teams])
                    label = f"{qb} QB at {teams} teams @{width}"
                    self.assertEqual((s["qb"], s["teams"]), (str(qb), str(teams)), label)
                    self.assertEqual(not s["hidden"], shown, label)
                    if shown:
                        self.assertIn(str(qb * teams), s["text"], label)
                        self.assertIn("32", s["text"], label)
                        self.assertIn("does not change any values", s["text"], label)
                        self.assertEqual(s["gate"], "", f"{label}: the note must not block Continue")
                        self.assertTrue(page.is_visible("#qb-pool-note"), label)
                        self.assertLessEqual(page.evaluate("Math.max(document.body.scrollWidth, document.documentElement.scrollWidth)"), width + 1, label)
                self.assertFalse(page.is_visible("#qb-pool-sum"), "one note at a time")
                page.close()
            browser.close()


class QbPoolImportTest(entry.SettingsLineTest):
    """Review of #2694: a fully imported league shows a one-line summary and hides the form the note was in."""

    def test_imported_league_sees_the_note(self):
        rest = ["RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"] + ["BN"] * 5
        for qbs, shown in ((3, True), (2, False)):
            for width in (entry.PHONE, entry.DESKTOP):
                with self.subTest(qbs=qbs, width=width):
                    page = self.sleeper_to_settings(width, positions=["QB"] * qbs + rest)
                    self.assertTrue(page.is_visible("#settings-summary"))
                    self.assertTrue(page.is_hidden("#editor"))
                    text = page.text_content("#qb-pool-sum")
                    self.assertEqual("36 QB starters are needed" in text, shown, text)
                    self.assertEqual(page.is_visible("#qb-pool-sum") and bool(text), shown)
                    page.click("#settings-edit")
                    self.assertFalse(page.is_visible("#qb-pool-sum"), "one note at a time")
                    self.assertEqual(page.text_content("#qb-pool-note"), text)
                    self.assert_page_ok(page)


class QbPoolSettingsPreloadTest(unittest.TestCase):
    """JEG-1622: when settings.html opens with a saved 3-QB league, the note shows without any user action.

    The note is filled by qbPool(), which runs when DDF.league.ready resolves and fill() fires form events.
    By that point all deferred scripts have executed in document order, so DDFQbPoolNote is defined regardless
    of whether qb-pool-note.js was loaded with defer or synchronously; both pass.
    """

    def test_note_shows_with_saved_3qb_no_interaction(self):
        """Note shows on fresh load when 3 QB at 12 teams is saved to localStorage; hidden for 2 QB."""
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        with serve(DIST) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable(pw))
            for roster_qbs, expected_shown in [(3, True), (2, False)]:
                page = browser.new_page(viewport={"width": 1280, "height": 900})
                # Navigate first to set localStorage for this origin
                page.goto(f"{base}/settings.html", wait_until="domcontentloaded", timeout=30000)
                roster = {"QB": roster_qbs, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "BENCH": 7, "SUPERFLEX": 0, "K": 1, "DST": 1}
                page.evaluate(f"() => {{ localStorage.setItem('ddf.v2.league-settings', {json.dumps(json.dumps({'v': 1, 'scoring': 'ppr', 'teams': 12, 'roster': roster}))}); }}")
                # Reload fresh — no user interaction at all
                page.goto(f"{base}/settings.html", wait_until="load", timeout=60000)
                page.wait_for_selector("#qb-pool-note", state="attached")
                # Wait for DDF.league.ready → fill() → form events → qbPool() to update the note
                page.wait_for_function(f"() => document.getElementById('lineup-qb').value === '{roster_qbs}'", timeout=15000)
                note_text = page.text_content("#qb-pool-note")
                label = f"{roster_qbs} QB/12 teams (saved)"
                self.assertEqual("36 QB starters are needed" in note_text, expected_shown, f"{label}: note_text={note_text!r}")
                page.close()
            browser.close()


# ---- Values page (values.html), as published ----
WIDTHS = (1280, 768, 375)
NOTE = "#qb-pool-note"
LEAGUE_IN = """([qb, teams]) => { const s = window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls() && DDF.engine.settings();
  return !!(s && document.body.classList.contains('values-live') && s.roster.QB === qb && s.teams === teams); }"""
# Every text the note has shown, from before the page's own scripts run: what a screen reader is told.
WATCH = """() => { window.__noteSaid = []; let last = '';
  new MutationObserver(() => { const n = document.getElementById('qb-pool-note'), t = n ? n.textContent : ''; if (t !== last) { last = t; window.__noteSaid.push(t); } })
    .observe(document, {subtree: true, childList: true, characterData: true}); }"""
# Really readable: on the first screen without scrolling, painted, and nothing on top of any line of it.
SEEN = """() => {
  const n = document.getElementById('qb-pool-note');
  if (!n) return 'the page has no note element';
  if (!n.textContent) return 'the note is empty';
  const cs = getComputedStyle(n), box = n.getBoundingClientRect();
  if (cs.visibility !== 'visible' || Number(cs.opacity) < 1 || parseFloat(cs.fontSize) < 11) return 'not painted: ' + [cs.visibility, cs.opacity, cs.fontSize];
  const range = document.createRange(); range.selectNodeContents(n);
  const lines = [...range.getClientRects()];
  if (!lines.length) return 'no line of text is drawn';
  for (const r of lines) {
    if (r.width < 2 || r.height < 8) return 'a line has no size';
    if (r.left < 0 || r.right > document.documentElement.clientWidth || r.top < 0 || r.bottom > innerHeight) return 'outside the first screen: ' + JSON.stringify(r);
    if (r.top < box.top - 1 || r.bottom > box.bottom + 1 || r.right > box.right + 1) return 'clipped by its own box';
    for (const f of [0.02, 0.5, 0.98]) {
      const hit = document.elementFromPoint(r.left + r.width * f, r.top + r.height / 2);
      if (hit !== n) return 'covered by ' + (hit && (hit.id || hit.className || hit.tagName));
    }
  }
  return 'seen';
}"""
# Boxes of every other element, in page order: with the note, with it empty, and with it taken out of the page.
LAYOUT = """() => {
  const n = document.getElementById('qb-pool-note'), text = n.textContent;
  const els = [...document.querySelectorAll('body *')].filter(e => e !== n);
  const boxes = () => els.map(e => { const b = e.getBoundingClientRect(); return [b.left, b.top + scrollY, b.width, b.height]; });
  const name = e => e.tagName.toLowerCase() + (e.id ? '#' + e.id : e.className && e.className.baseVal === undefined ? '.' + e.className : '');
  const top = n.getBoundingClientRect().top + scrollY, shown = boxes();
  n.textContent = ''; const empty = boxes(), height = n.getBoundingClientRect().height;
  const next = n.nextSibling, parent = n.parentNode; n.remove(); const without = boxes();
  parent.insertBefore(n, next); n.textContent = text;
  const off = (a, b) => Math.abs(a - b) > 0.6, bad = [], moved = new Set();
  els.forEach((e, i) => {
    const s = shown[i], z = empty[i], w = without[i];
    if (z.some((v, k) => off(v, w[k]))) bad.push('empty note takes space: ' + name(e));
    if (off(s[0], z[0]) || off(s[2], z[2])) bad.push('width or left changed: ' + name(e));
    const holds = e.contains(n), down = s[1] - z[1];
    if (!holds && off(s[3], z[3])) bad.push('height changed: ' + name(e));
    if (down < -0.6) bad.push('moved up: ' + name(e));
    if (down > 0.6) { moved.add(Math.round(down)); if (z[3] > 0 && s[1] < top) bad.push('moved though it is above the note: ' + name(e)); }
  });
  return {bad: bad.slice(0, 8), checked: els.length, height, moved: [...moved], order: name(n.previousElementSibling) + ' | ' + name(n.nextElementSibling)};
}"""


def saved_league(qb, teams, superflex=0):
    return {"v": 1, "scoring": "ppr", "teams": teams,
            "roster": {"QB": qb, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": superflex, "BENCH": 7, "K": 1, "DST": 1}}


def words(qb, teams, priced=True):
    return (f"{qb * teams} QB starters are needed ({qb} QB at {teams} teams) and the NFL has 32 teams. "
            f"{'The last starters are priced low. ' if priced else ''}This note does not change any values.")


class ValuesPageNote(entry.SettingsLineTest):
    """/values.html on one built site. The two sites below run the same checks."""

    priced = True   # the site has values for a 3-QB league
    after = "section#vfind"   # what follows the note on the page

    def words(self, qb, teams):
        return words(qb, teams, self.priced)

    def watch_missing(self, page):
        page.missing = []
        page.on("response", lambda r: page.missing.append(f"{r.status} {r.url}") if r.status >= 400 and r.url.startswith(self.base) else None)

    def values(self, width, saved=None, hash_="", page=None):
        """The Values page at this width, with the league this browser saved."""
        if page is None:
            page = self.page(width)
            self.watch_missing(page)
            page.add_init_script(f"({WATCH})()")
            if saved:   # once: a later load reads what the page itself kept
                page.add_init_script("if (!sessionStorage.getItem('seeded')) { sessionStorage.setItem('seeded', '1');"
                                     f" localStorage.setItem('ddf.v2.league-settings', {json.dumps(json.dumps(saved))}); }}")
        page.goto(f"{self.base}/values.html{hash_}", wait_until="load", timeout=60000)
        return page

    def settled(self, page, qb, teams):
        page.wait_for_function(LEAGUE_IN, arg=[qb, teams], timeout=60000)
        page.evaluate("() => DDF.league.ready")
        page.wait_for_timeout(400)

    def assert_note(self, page, width, qb, teams, label):
        """The note for 3 QB leagues, nothing for the rest; the page itself fine either way."""
        shown = qb * teams > 32
        if shown:
            self.assertEqual(page.evaluate(SEEN), "seen", label)
            self.assertEqual(page.text_content(NOTE), self.words(qb, teams), label)
            self.assertEqual(page.locator(f"{NOTE}[role=status]").count(), 1, label)
        elif page.locator(NOTE).count():
            self.assertEqual(page.text_content(NOTE), "", label)
            self.assertEqual(page.eval_on_selector(NOTE, "e => e.getBoundingClientRect().height"), 0, label)
        wide = page.evaluate("Math.max(document.body.scrollWidth, document.documentElement.scrollWidth) - document.documentElement.clientWidth")
        self.assertLessEqual(wide, 0, f"{label}: sideways scroll")
        self.assertEqual(page.errors, [], label)
        self.assertEqual(page.missing, [], label)

    def check_saved_league(self):
        for width in WIDTHS:
            for qb, teams in ((3, 12), (3, 14), (2, 12), (1, 12)):
                label = f"{qb} QB at {teams} teams @{width}"
                with self.subTest(label):
                    page = self.values(width, saved_league(qb, teams))
                    self.settled(page, qb, teams)
                    self.assert_note(page, width, qb, teams, label)
                    if qb == 3:
                        self.assertEqual(page.evaluate("window.__noteSaid"), [self.words(qb, teams)], f"{label}: said once")
                        got = page.evaluate(LAYOUT)
                        self.assertEqual(got["bad"], [], label)
                        self.assertGreater(got["checked"], 200, label)
                        self.assertEqual(got["height"], 0, f"{label}: an empty note takes no space")
                        self.assertEqual(len(got["moved"]), 1, f"{label}: everything below moves down by one amount, got {got['moved']}")
                        self.assertEqual(got["order"], f"div.vctx | {self.after}", label)
                    page.context.close()

    def check_edit_without_reload(self):
        for width in WIDTHS:
            with self.subTest(width=width):
                page = self.values(width)
                self.settled(page, 1, 12)
                self.assert_note(page, width, 1, 12, f"start @{width}")
                page.evaluate("window.__sameLoad = true")

                def edit(act, qb, teams):
                    page.click(".values-more > summary")
                    act()
                    page.wait_for_function(LEAGUE_IN, arg=[qb, teams], timeout=60000)
                    page.wait_for_timeout(400)
                    page.click(".values-more > summary")
                    page.evaluate("scrollTo(0, 0)")
                    self.assert_note(page, width, qb, teams, f"edited to {qb} QB at {teams} @{width}")

                edit(lambda: page.fill("#slot-QB", "3"), 3, 12)
                edit(lambda: page.select_option("#set-scoring", "standard"), 3, 12)   # another setting: nothing new to say
                edit(lambda: page.select_option("#set-teams", "14"), 3, 14)
                for tab in ("#tab-bs", "#tab-ov", "#tab-chart"):
                    if not self.priced:   # nothing to show in them, so they are hidden; the note stays
                        self.assertTrue(page.is_hidden(tab), tab)
                        continue
                    page.click(tab)
                    page.evaluate("scrollTo(0, 0)")
                    self.assertEqual(page.evaluate(SEEN), "seen", f"{tab} @{width}")
                edit(lambda: page.fill("#slot-QB", "2"), 2, 14)
                edit(lambda: page.check("#set-sf"), 2, 14)   # 2 QB and superflex at 14 teams: superflex is not a QB slot
                self.assertEqual(page.evaluate("DDF.engine.settings().roster.SUPERFLEX"), 1)
                self.assertTrue(page.evaluate("window.__sameLoad"), "no reload")
                self.assertEqual(page.evaluate("window.__noteSaid"), [self.words(3, 12), self.words(3, 14), ""], f"one message per change @{width}")

    def check_shared_link(self):
        """A link's league decides, not the one this browser saved, and the saved one's note is never read out first."""
        for mine, theirs in ((1, 3), (3, 1)):
            with self.subTest(saved=mine, link=theirs):
                page = self.values(375)
                self.settled(page, 1, 12)
                page.wait_for_function("() => DDF.link.table(1)", timeout=20000)
                token = page.evaluate("""qb => DDF.link.encodeToken({v: 1, view: 'values', settings: {scoring: 'ppr', teams: 12, superflex: false,
                    slots: [qb, 2, 2, 1, 1, 7]}, teams: [{name: 'A', players: ['Josh Allen']}, {name: 'B', players: ['Jordan Love']}], me: 0})""", theirs)
                page.context.close()
                page = self.values(375, saved_league(mine, 12), f"#s={token}")
                self.settled(page, theirs, 12)
                self.assert_note(page, 375, theirs, 12, f"link {theirs} QB, saved {mine} QB")
                self.assertEqual(page.evaluate("window.__noteSaid"), [self.words(3, 12)] if theirs == 3 else [])

    def check_imported_league(self):
        """A Sleeper league read by ID and confirmed on Settings."""
        rest = ["RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"] + ["BN"] * 5
        for qb in (3, 2):
            for width in (375, 1280):
                with self.subTest(qb=qb, width=width):
                    page = self.sleeper_to_settings(width, positions=["QB"] * qb + rest)
                    page.click(".ddf-actionbar__next")
                    page.wait_for_url("**/team.html", timeout=30000)
                    self.watch_missing(page)
                    self.values(width, page=page)
                    self.settled(page, qb, 12)
                    self.assert_note(page, width, qb, 12, f"imported, {qb} QB @{width}")


class QbPoolValuesPageTest(ValuesPageNote):
    """The normal site (dist/)."""

    def test_values_saved_league(self):
        self.check_saved_league()

    def test_values_edit_without_reload(self):
        self.check_edit_without_reload()

    def test_values_shared_link(self):
        self.check_shared_link()

    def test_values_imported_league(self):
        self.check_imported_league()


class QbPoolPublicValuesPageTest(QbPoolValuesPageTest):
    """The public site, built here into a temp folder from the same dist/ (one priced league, as test_public_build does)."""

    priced = False   # JEG-2161: no 3-QB values there until the endpoint's address is set, so no word on how they are priced
    after = "p"   # the public site's no-values message, [data-ddf-values-state]

    @classmethod
    def setUpClass(cls):
        required = os.environ.get("PUBLIC_BUILD_REQUIRED") == "1"
        tmp = Path(tempfile.mkdtemp(prefix="jeg1622-public-"))
        cls.addClassCleanup(shutil.rmtree, tmp, ignore_errors=True)
        try:
            reason = built_site_ready()
            if reason:
                raise RuntimeError(reason)
            site = bps.build(DIST, tmp / "dist-public", cells=[CELL], cache=None, receipt=None)
        except Exception as exc:
            # A public build that does not build fails the gate's own public step (preview.yml, JEG-1907). This module also
            # runs before a live deploy of the normal site, which must not wait for the public one, so here it is a skip.
            if required:
                raise
            raise unittest.SkipTest(f"public site not built: {exc}") from exc
        with mock.patch.object(entry, "serve", lambda: serve(site)):
            super().setUpClass()

    def test_values_imported_league(self):
        """A pasted league confirmed on Settings: a Sleeper league cannot load on the public site (JEG-2157)."""
        pasted = {"v": 1, "me": 0, "teams": [{"name": "A", "players": [{"name": "Josh Allen", "pos": "QB"}]},
                                             {"name": "B", "players": [{"name": "Jordan Love", "pos": "QB"}]}]}
        for qb in (3, 2):
            for width in (375, 1280):
                with self.subTest(qb=qb, width=width):
                    page = self.page(width)
                    page.add_init_script(f"if (!sessionStorage.getItem('ddf:pasted')) sessionStorage.setItem('ddf:pasted', {json.dumps(json.dumps(pasted))});")
                    page.goto(f"{self.base}/settings.html", wait_until="load", timeout=60000)
                    page.wait_for_function("() => window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls()", timeout=60000)
                    page.wait_for_timeout(500)
                    self.assertEqual(page.evaluate(SET, [qb, 12])["gate"], "")
                    page.click(".ddf-actionbar__next")
                    page.wait_for_url("**/team.html", timeout=30000)
                    self.watch_missing(page)
                    self.values(width, page=page)
                    self.settled(page, qb, 12)
                    self.assertEqual(page.evaluate("DDF.league.current().source"), "pasted")
                    self.assert_note(page, width, qb, 12, f"pasted, {qb} QB @{width}")


def load_tests(loader, tests, pattern):
    # The league-entry steps come from SettingsLineTest, whose own tests already run in their own module.
    suite = unittest.TestSuite()
    for case in (QbPoolWarningTest, QbPoolImportTest, QbPoolSettingsPreloadTest, QbPoolValuesPageTest, QbPoolPublicValuesPageTest):
        suite.addTests(case(name) for name in loader.getTestCaseNames(case) if not hasattr(entry.SettingsLineTest, name))
    return suite


if __name__ == "__main__":
    unittest.main()
