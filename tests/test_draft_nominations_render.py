"""Nomination suggestions on the draft page (JEG-1676): app/draft/index.html in headless Chromium.

Gates covered here:
1. Flag off (?beta=none): the whole board (#app) and the saved link are byte-identical to the page with
   draft-flags.js and draft-nominations.js not loaded at all, on load and after a keyboard sale; no suggestion is
   computed. With the flag on (default), the board minus the panel's card is the flag-off board byte for byte. (Checked
   once by hand against the draft-app.js and index.html from before this change too: identical; see the PR.)
2. The side panel shows at most three suggestions on the default page, each with its play's label and a one-line
   reason; clicking one selects that player in the block.
3. With the flag on, 40 sales each recompute within tight speed limits (JEG-2346): median and p90 must
   stay below the limits in tests/draft_speed.py; one slow outlier (up to ~480 ms) is tolerated.
4. No horizontal scroll at 375 px with the panel drawn.
5. The saved link carries the flags (JEG-1958, JEG-1960): ?beta=none survives a save so the kill-switch persists;
   a link opened under Setup brings its own flags; an unreadable link changes nothing; a changed fragment keeps the
   page flags.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from tests import _render_env
from tests.draft_speed import check_speed, CALIB_SETUP_JS, CALIB_RUN_JS
from tests._dist_server import serve
from tests.test_draft_app_render import PAGE, preview_script

ROOT = Path(__file__).resolve().parents[1]

LABELS = {"Uncontested buy", "Drain", "Tier cliff", "Price discovery", "Endgame"}
# A mid-draft start: 40 RB and WR sales spread over the room (synthetic players, tests/draft_app_fixture.py).
KEYS = [str(k) for k in list(range(1033, 1053)) + list(range(1105, 1125))]
STATE = ", state: " + json.dumps({"v": 1, "me": 3, "picks": [[k, i % 12, 3 + (i * 7) % 40] for i, k in enumerate(KEYS)]})
# The token is read once the newest save has finished (a sale starts a new one).
GRAB = """async () => { await DraftApp.app.saving;
  return { app: document.querySelector('#app').innerHTML, token: DraftApp.app.token, noms: DraftApp.app.noms }; }"""
TIMER = re.compile(r"Recomputed in \d+ ms")  # the page's own timer differs run to run


def board(snap: dict) -> str:
    return TIMER.sub("Recomputed in _ ms", snap["app"])


class NominationsPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise _render_env.unavailable("playwright is not installed")
        cls._server = serve(ROOT)
        cls.base = cls._server.__enter__()
        cls._pwcm = sync_playwright()
        cls.pw = cls._pwcm.__enter__()
        try:
            cls.browser = cls.pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
        except Exception as exc:  # no browser on this machine
            cls._pwcm.__exit__(None, None, None)
            cls._server.__exit__(None, None, None)
            raise _render_env.unavailable(f"chromium could not start: {exc}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pwcm.__exit__(None, None, None)
        cls._server.__exit__(None, None, None)

    def open(self, query="", without_modules=False, width=1280, state=STATE):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        self.addCleanup(lambda: self.assertEqual(errors, []))
        if without_modules:
            for name in ("draft-flags.js", "draft-nominations.js"):
                page.route("**/" + name, lambda route: route.fulfill(status=200, content_type="text/javascript", body=""))
        page.add_init_script(preview_script(state))
        page.goto(self.base.rstrip("/") + "/" + PAGE + query)
        page.wait_for_function("() => window.DraftApp && DraftApp.app.calc && document.querySelector('#app[data-view]') && DraftApp.app.token")
        return page

    def sell_selected(self, page, price=7, team="b"):
        n = page.evaluate("DraftApp.app.state.picks.length")
        # S + team-letter removed in JEG-2291; use DraftApp API
        team_idx = ord(team) - ord("a")
        page.evaluate("function(args){ if (!DraftApp.app.sel) DraftApp.select(DraftApp.app.calc.derived.available[0]); DraftApp.setBid(String(args[0])); DraftApp.sell(args[1]); }", [price, team_idx])
        page.wait_for_function("(n) => DraftApp.app.state.picks.length === n + 1 && DraftApp.app.token", arg=n)

    # -------------------------------------------------------------------- 1
    def test_flag_off_is_byte_identical(self):
        """?beta=none (flag off) is byte-identical to modules-not-loaded baseline."""
        def snap(page):
            first = page.evaluate(GRAB)
            self.assertNotIn("Recomputed in _ ms", first["app"])
            self.sell_selected(page)
            return first, page.evaluate(GRAB)
        before = snap(self.open(without_modules=True))
        for query in ("?beta=none",):
            page = self.open(query)
            self.assertFalse(page.evaluate("DraftApp.app.flags.isOn('nominations')"))
            got = snap(page)
            for a, b in zip(before, got):
                self.assertEqual(board(a), board(b), query)
                self.assertEqual(a["token"], b["token"], query)
                self.assertIsNone(b["noms"])
            self.assertNotIn('id="nominations"', got[1]["app"])

    def test_flag_on_only_adds_the_panel(self):
        # With nominations off (every other default on) vs nominations on (all DEFAULT_ON):
        # stripping the nominations panel makes the two pages byte-identical.
        # ?beta=none,opponents,snake,news keeps the others on in both pages; only nominations differs.
        strip = """async () => { await DraftApp.app.saving; const c = document.querySelector('#app').cloneNode(true);
          const n = c.querySelector('#nominations'); if (n) n.remove(); return c.innerHTML; }"""
        off, on = self.open("?beta=none,opponents,snake,news"), self.open()
        self.assertFalse(off.is_visible("#nominations"))
        self.assertTrue(on.is_visible("#nominations"))
        for _ in range(2):
            a, b = off.evaluate(strip), on.evaluate(strip)
            self.assertEqual(TIMER.sub("_", a), TIMER.sub("_", b))
            self.sell_selected(off)
            self.sell_selected(on)

    # -------------------------------------------------------------------- 2
    def test_panel_shows_three_labeled_suggestions(self):
        # nominations is on by default; no explicit ?beta needed
        page = self.open()
        self.assertTrue(page.is_visible("#nominations"))
        items = page.evaluate("""() => [...document.querySelectorAll('#nominations li')].map(li => ({
          play: li.querySelector('.play').textContent, key: li.querySelector('[data-nom]').getAttribute('data-nom'),
          reason: li.querySelector('.small').textContent }))""")
        self.assertTrue(1 <= len(items) <= 3, items)
        for it in items:
            self.assertIn(it["play"], LABELS)
            self.assertTrue(it["reason"] and "\n" not in it["reason"])
        engine = page.evaluate("DraftApp.app.noms.suggestions.map(s => s.key)")
        self.assertEqual([it["key"] for it in items], engine)
        # clicking a suggestion selects him in the block
        key = items[-1]["key"]
        page.click(f'#nominations [data-nom="{key}"]')
        self.assertEqual(page.evaluate("DraftApp.app.sel"), key)
        self.assertEqual(page.inner_text("#block-name"), page.evaluate("(k) => DraftApp.app.model.players[k].name", key))
        # nominations is DEFAULT_ON: save link has no beta param (clean link)
        link = page.evaluate("DraftApp.linkUrl()")
        self.assertIn("#s=", link)
        self.assertNotIn("beta=nominations", link)
        self.assertTrue(page.evaluate("DraftApp.app.flags.isOn('nominations')"))

    def test_panel_follows_the_draft(self):
        page = self.open("?beta=nominations", state="")
        share0 = page.evaluate("DraftApp.app.noms.spentShare")
        self.assertEqual(share0, 0)
        self.assertTrue(page.evaluate("DraftApp.app.noms.early"))
        page.keyboard.press("b")
        self.sell_selected(page, price=60)
        self.assertAlmostEqual(page.evaluate("DraftApp.app.noms.spentShare"), 60 / 2400)

    # -------------------------------------------------------------------- 3
    def test_recompute_speed_with_nominations_panel(self):
        page = self.open("?beta=nominations")
        # Install real-now reference before any performance.now override could apply.
        page.evaluate(CALIB_SETUP_JS)
        timings = []
        calib_timings = []
        for i in range(40):
            self.sell_selected(page, price=1 + i % 5, team="abcefghijkl"[i % 11])  # every team but ours (D)
            timings.append(page.evaluate("DraftApp.app.lastMs"))
            calib_timings.append(page.evaluate(CALIB_RUN_JS))
        self.assertEqual(page.evaluate("DraftApp.app.state.picks.length"), 80)
        self.assertTrue(page.is_visible("#nominations"))
        check_speed(timings, "nominations", self, calib_samples=calib_timings)

    # -------------------------------------------------------------------- 4
    def test_no_horizontal_scroll_at_375(self):
        page = self.open("?beta=nominations", width=375)
        self.assertTrue(page.is_visible("#nominations"))
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 375)

    # -------------------------------------------------------------------- 5
    PREVIEW = STATE + ", preview: true"

    def link(self, page):
        return page.evaluate("async () => { await DraftApp.app.latestSave(); return DraftApp.linkUrl(); }")

    def on(self, page):
        return page.evaluate("DraftApp.app.flags.isOn('nominations')")

    def open_under_setup(self, page, text):
        page.evaluate("async (t) => { await DraftApp.openLink(t); await DraftApp.app.latestSave(); }", text)

    def query(self, url):
        return url.split("#")[0].partition("?")[2]

    def test_none_link_carries_flags_off(self):
        # ?beta=none opened under Setup must carry forward in the save link (JEG-1960).
        page = self.open("?x=a%20b")
        # nominations is on by default; save link has no beta
        self.assertTrue(self.on(page))
        link = self.link(page)
        self.assertEqual(self.query(link), "x=a%20b")
        self.assertNotIn("beta", link + page.url)
        # open a none link under Setup — turns everything off
        self.open_under_setup(page, link.replace("#s=", "&beta=none#s="))
        self.assertFalse(self.on(page))
        self.assertEqual(page.locator("#nominations").count(), 0)
        copied = self.link(page)
        self.assertEqual(self.query(copied), "x=a%20b&beta=none")
        self.assertIn("beta=none", page.url)
        # reopening that link keeps flags off
        again = self.open("?" + copied.split("?", 1)[1])
        self.assertFalse(self.on(again))
        self.assertEqual(again.locator("#nominations").count(), 0)

    def test_none_preview_link_carries_flags_off(self):
        # ?beta=none must survive a preview link round-trip (JEG-1960).
        page = self.open("?beta=none", state=self.PREVIEW)
        self.assertFalse(self.on(page))
        copied = self.link(page)
        self.assertRegex(copied, r"^#s=[^&]+&beta=none$")
        # normal preview page has no beta (nominations is DEFAULT_ON)
        plain = self.open(state=self.PREVIEW)
        self.assertRegex(self.link(plain), r"^#s=[^&]+$")
        self.assertTrue(self.on(plain))   # on by default
        # opening the none link under setup turns off nominations
        self.open_under_setup(plain, copied)
        self.assertFalse(self.on(plain))
        self.assertIsNone(plain.evaluate("DraftApp.app.noms"))
        self.assertFalse(self.on(self.open(copied, state=self.PREVIEW)))

    def test_none_link_turns_flags_off_under_setup(self):
        """Opening a ?beta=none link under Setup turns off nominations (JEG-1960)."""
        page = self.open()   # nominations on by default
        self.assertTrue(self.on(page))
        base_link = self.link(page)
        self.open_under_setup(page, base_link.replace("#s=", "&beta=none#s="))
        self.assertFalse(self.on(page))
        self.assertEqual(page.locator("#nominations").count(), 0)
        self.assertIn("beta=none", page.url)   # a reload keeps flags off

    def test_unreadable_link_changes_no_flags(self):
        page = self.open()   # nominations on by default (DEFAULT_ON)
        self.open_under_setup(page, "#s=broken&beta=nominations")
        # unreadable link leaves flags unchanged — still on by default
        self.assertTrue(self.on(page))
        self.assertNotIn("beta", self.link(page))  # save link stays clean

    def test_changed_fragment_keeps_the_page_flags(self):
        # nominations is on by default; a changed fragment keeps the flag on.
        page = self.open()
        other = self.link(self.open(state="")).split("#")[1]
        page.evaluate("(h) => { location.hash = h; }", other)
        page.wait_for_function("DraftApp.app.state.picks.length === 0")
        link = self.link(page)
        self.assertIn("#s=", link)
        self.assertNotIn("beta=nominations", link)   # nominations is DEFAULT_ON; not in link
        self.assertTrue(self.on(page))
        self.assertIsNotNone(page.evaluate("DraftApp.app.noms"))
        self.assertNotIn("beta=nominations", page.url)  # URL stays clean

    def test_unknown_flags_are_not_carried(self):
        # XSS/unknown flags with beta=none: none is preserved, unknowns are not.
        page = self.open("?beta=none,%3Cimg%20src=x%3E,nonsense")
        self.assertFalse(self.on(page))
        self.assertEqual(self.query(self.link(page)), "beta=none")
        self.assertEqual(page.url, self.link(page))


if __name__ == "__main__":
    unittest.main()
