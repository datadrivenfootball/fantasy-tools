"""Nomination suggestions on the draft page (JEG-1676): app/draft/index.html in headless Chromium.

Gates covered here:
1. Flag off (no ?beta, or another flag): the whole board (#app) and the saved link are byte-identical to the page with
   draft-flags.js and draft-nominations.js not loaded at all, on load and after a keyboard sale; no suggestion is
   computed. With the flag on, the board minus the panel's card is the flag-off board byte for byte. (Checked once
   by hand against the draft-app.js and index.html from before this change too: identical; see the PR.)
2. ?beta=nominations: the side panel shows at most three suggestions, each with its play's label and a one-line
   reason; clicking one selects that player in the block; the copied link keeps the flag.
3. With the flag on, 40 keyboard sales each recompute and redraw in under 200 ms (the page's own timer).
4. No horizontal scroll at 375 px with the panel drawn.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from tests import _render_env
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
        page.keyboard.type(str(price))
        page.keyboard.press("s")
        page.keyboard.press(team)
        page.wait_for_function("(n) => DraftApp.app.state.picks.length === n + 1 && DraftApp.app.token", arg=n)

    # -------------------------------------------------------------------- 1
    def test_flag_off_is_byte_identical(self):
        def snap(page):
            first = page.evaluate(GRAB)
            self.assertNotIn("Recomputed in _ ms", first["app"])
            self.sell_selected(page)
            return first, page.evaluate(GRAB)
        before = snap(self.open(without_modules=True))
        for query in ("", "?beta=opponents", "?beta=nonsense"):
            page = self.open(query)
            self.assertFalse(page.evaluate("DraftApp.app.flags.isOn('nominations')"))
            got = snap(page)
            for a, b in zip(before, got):
                self.assertEqual(board(a), board(b), query)
                self.assertEqual(a["token"], b["token"], query)
                self.assertIsNone(b["noms"])
            self.assertNotIn('id="nominations"', got[1]["app"])

    def test_flag_on_only_adds_the_panel(self):
        # The same board with the flag on, minus the panel's card, is the flag-off board byte for byte: the flag
        # adds one card and changes nothing else (a flag-off change in draft-app.js shows up here, which the
        # modules-not-loaded comparison above cannot see).
        strip = """async () => { await DraftApp.app.saving; const c = document.querySelector('#app').cloneNode(true);
          const n = c.querySelector('#nominations'); if (n) n.remove(); return c.innerHTML; }"""
        off, on = self.open(), self.open("?beta=nominations")
        self.assertTrue(on.is_visible("#nominations"))
        for _ in range(2):
            a, b = off.evaluate(strip), on.evaluate(strip)
            self.assertEqual(TIMER.sub("_", a), TIMER.sub("_", b))
            self.sell_selected(off)
            self.sell_selected(on)

    # -------------------------------------------------------------------- 2
    def test_panel_shows_three_labeled_suggestions(self):
        page = self.open("?beta=nominations")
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
        # the link keeps the flag
        self.assertIn("?beta=nominations#s=", page.evaluate("DraftApp.linkUrl()"))

    def test_panel_follows_the_draft(self):
        page = self.open("?beta=nominations", state="")
        share0 = page.evaluate("DraftApp.app.noms.spentShare")
        self.assertEqual(share0, 0)
        self.assertTrue(page.evaluate("DraftApp.app.noms.early"))
        page.keyboard.press("b")
        self.sell_selected(page, price=60)
        self.assertAlmostEqual(page.evaluate("DraftApp.app.noms.spentShare"), 60 / 2400)

    # -------------------------------------------------------------------- 3
    def test_recompute_under_200_ms_with_the_panel(self):
        page = self.open("?beta=nominations")
        for i in range(40):
            self.sell_selected(page, price=1 + i % 5, team="abcefghijkl"[i % 11])  # every team but ours (D)
        self.assertEqual(page.evaluate("DraftApp.app.state.picks.length"), 80)
        self.assertTrue(page.is_visible("#nominations"))
        self.assertLess(page.evaluate("DraftApp.app.maxMs"), 200)

    # -------------------------------------------------------------------- 4
    def test_no_horizontal_scroll_at_375(self):
        page = self.open("?beta=nominations", width=375)
        self.assertTrue(page.is_visible("#nominations"))
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 375)


if __name__ == "__main__":
    unittest.main()
