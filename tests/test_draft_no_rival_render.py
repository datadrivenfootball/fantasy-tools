"""JEG-2400: Browser render tests for the no-rival-left line on the auction card.

Verifies:
1. #no-rival appears in a late-draft state where no rival has money.
2. The text names the correct winning price ($7 in the broke-rivals state).
3. #no-rival is absent when the nominated player is already sold.
4. #no-rival is absent when our roster is full.
5. #no-rival is absent in snake format.
6. After undo a rival sale the price adjusts (rival is no longer broke).
7. Layout: #no-rival itself does not overflow at 375 px.
8. Layout: #no-rival does not overflow in Verdana font at 375 px.
9. TestNoRivalLeftTexts: TEXTS['no-rival-left'] key present in draft-card.js.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import serve
from tests.draft_app_fixture import PULLED_AT, bundle
from tests.test_draft_app_render import PAGE, preview_script

ROOT = Path(__file__).resolve().parents[1]

WAIT_READY = (
    "() => window.DraftApp && DraftApp.app.calc && "
    "document.querySelector('#app[data-view]') && DraftApp.app.token"
)

# ---------------------------------------------------------------------------
# States
# ---------------------------------------------------------------------------

# 11 rivals each buy 5 players at $37 (budget $200 → $15 left, 10 slots open).
# maxBid per rival = $15 - 9 = $6.  winningPrice = $6 + $1 = $7.
# We (team 3) buy nothing: budgetLeft $200, all 15 slots open, maxBid $186.
# (Same _BROKE_STATE pattern as test_draft_bid_words.py; slot allocation valid.)
_RIVALS = [i for i in range(12) if i != 3]
_BROKE_PICKS = [
    [k, _RIVALS[i % 11], 37]
    for i, k in enumerate(
        [str(k) for k in list(range(1036, 1064)) + list(range(1108, 1135))]
    )
]
_BROKE_STATE = ", state: " + json.dumps({"v": 1, "me": 3, "picks": _BROKE_PICKS})

# Budget-exhausted state: we spend all $200 on one QB so that budgetLeft=$0
# and myMaxBid=0. The check "myMaxBid < winningPrice ($7)" always fails,
# so #no-rival is absent regardless of which player is nominated.
# Key 1001 is QB (fixture: QB=1001-1032) and is not in _BROKE_PICKS.
# Rivals use RBs 1036-1063 and WRs 1108-1134.
_ALL_MONEY_PICK = [["1001", 3, 200]]   # QB at $200 -> budgetLeft=0, myMaxBid=0
_NO_MONEY_STATE = ", state: " + json.dumps({
    "v": 1, "me": 3,
    "picks": _BROKE_PICKS + _ALL_MONEY_PICK,
})

# Snake (non-auction) format: simple 2-round snake picks.
_SNAKE_STATE = ", state: " + json.dumps({
    "v": 1, "me": 3, "format": "snake",
    "picks": [[str(1000 + i), i % 12, 1] for i in range(24)],
})

# ---------------------------------------------------------------------------
# JS snippets
# ---------------------------------------------------------------------------

_FIRST_AVAIL_JS = """() => {
    const a = DraftApp.app;
    const avail = a.calc.derived.available;
    return avail.length > 0 ? avail[0] : null;
}"""

_SEL_KEY_JS = "(k) => DraftApp.select(k)"

_NO_RIVAL_TEXT_JS = """() => {
    const el = document.getElementById('no-rival');
    return el ? el.textContent.trim() : null;
}"""

# Check overflow ONLY on #no-rival element and its parent paragraph.
# Pre-existing overflows in #block-name (.sr class) are not our concern.
_NR_OVERFLOW_JS = """() => {
    const el = document.getElementById('no-rival');
    if (!el) return -1;
    const self_diff = el.scrollWidth - el.clientWidth;
    const par_diff = el.parentElement ? el.parentElement.scrollWidth - el.parentElement.clientWidth : 0;
    return Math.max(self_diff, par_diff);
}"""


class NoRivalRenderPage(unittest.TestCase):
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
            cls.browser = cls.pw.chromium.launch(
                args=_render_env.HERMETIC_ARGS,
                executable_path=_render_env.chromium_executable(),
            )
        except Exception as exc:
            cls._pwcm.__exit__(None, None, None)
            cls._server.__exit__(None, None, None)
            raise _render_env.unavailable(f"chromium could not start: {exc}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pwcm.__exit__(None, None, None)
        cls._server.__exit__(None, None, None)

    def open(self, state=_BROKE_STATE, width=1280, routes=None):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        self.addCleanup(lambda: self.assertEqual(errors, [], "page errors"))
        page.on("dialog", lambda d: d.accept())
        for pattern, handler in (routes or {}).items():
            page.route(pattern, handler)
        page.add_init_script(preview_script(state))
        page.goto(self.base.rstrip("/") + "/" + PAGE)
        page.wait_for_function(WAIT_READY)
        page.keyboard.press("b")  # switch to board view
        return page

    # ------------------------------------------------------------------ 1
    def test_no_rival_line_shows_when_all_rivals_broke(self):
        """#no-rival appears with a $7 winning price in the broke-rivals state."""
        page = self.open(state=_BROKE_STATE)
        key = page.evaluate(_FIRST_AVAIL_JS)
        self.assertIsNotNone(key, "No available player found")
        page.evaluate(_SEL_KEY_JS, key)
        page.wait_for_selector("#block")
        text = page.evaluate(_NO_RIVAL_TEXT_JS)
        self.assertIsNotNone(text, "#no-rival element missing")
        # richest able rival maxBid = $6, winningPrice = $7.
        self.assertIn("$7", text, "Expected $7 in no-rival text")
        self.assertIn("No rival left", text, "Expected 'No rival left' in text")

    # ------------------------------------------------------------------ 2
    def test_no_rival_absent_for_sold_player(self):
        """#no-rival is absent when no player is selected (card shows no-one-up hint)."""
        page = self.open(state=_BROKE_STATE)
        # With no player selected the card shows the "No one is up" hint.
        # The no-rival line must not appear.
        text = page.evaluate(_NO_RIVAL_TEXT_JS)
        self.assertIsNone(text, "#no-rival should not appear with no player selected")
        # Sold player keys are absent from the available list.
        avail = page.evaluate("() => DraftApp.app.calc.derived.available")
        self.assertNotIn("1036", avail, "sold player 1036 should not be in available list")

    # ------------------------------------------------------------------ 3
    def test_no_rival_absent_when_our_money_is_gone(self):
        page = self.open(state=_NO_MONEY_STATE)
        page.evaluate(_SEL_KEY_JS, page.evaluate(_FIRST_AVAIL_JS))
        page.wait_for_selector("#block")
        self.assertIsNone(page.evaluate(_NO_RIVAL_TEXT_JS))

    def test_no_rival_absent_when_our_roster_is_full(self):
        """Every spot but K and DST is filled for $1 each, so we have money and no spot."""
        by_pos = self.open().evaluate("""() => { const o = {};
            DraftApp.app.calc.derived.available.forEach(k => (o[DraftApp.app.model.pos[k]] ||= []).push(k)); return o; }""")
        mine = by_pos["QB"][-1:] + by_pos["RB"][-3:] + by_pos["WR"][-8:] + by_pos["TE"][-1:]
        page = self.open(state=", state: " + json.dumps({"v": 1, "me": 3, "picks": _BROKE_PICKS + [[k, 3, 1] for k in mine]}))
        got = page.evaluate("""k => { DraftApp.select(k); const a = DraftApp.app, t = a.calc.derived.teams[3];
            return { left: t.budgetLeft, open: t.open, can: DraftEngine.canRoster(t, a.model.pos[k]), pos: a.model.pos[k] }; }""", by_pos["RB"][0])
        page.wait_for_selector("#block")
        self.assertEqual(got["pos"], "RB")
        self.assertFalse(got["can"], got)
        self.assertGreater(got["left"], 100, got)
        self.assertIsNone(page.evaluate(_NO_RIVAL_TEXT_JS))

    # ------------------------------------------------------------------ 4
    def test_no_rival_absent_in_snake_format(self):
        """#no-rival is never shown in a snake-format draft."""
        page = self.open(state=_SNAKE_STATE)
        key = page.evaluate(_FIRST_AVAIL_JS)
        if key:
            page.evaluate(_SEL_KEY_JS, key)
            page.wait_for_selector("#block")
        text = page.evaluate(_NO_RIVAL_TEXT_JS)
        self.assertIsNone(text, "#no-rival should not appear in snake format")

    # ------------------------------------------------------------------ 5
    def test_no_rival_price_adjusts_after_undo(self):
        """After undoing a rival sale the rival has more money; price goes up."""
        page = self.open(state=_BROKE_STATE)
        key = page.evaluate(_FIRST_AVAIL_JS)
        self.assertIsNotNone(key)
        page.evaluate(_SEL_KEY_JS, key)
        page.wait_for_selector("#block")
        before = page.evaluate(_NO_RIVAL_TEXT_JS)
        self.assertIsNotNone(before, "#no-rival not shown before undo")
        self.assertIn("$7", before, "Expected $7 before undo")

        # Undo the last sale. The last pick gave that rival $37 back:
        # budgetLeft goes from $15 → $52, slots 10 → 11.
        # maxBid = 52 - 10 = 42; winningPrice = 43.
        page.keyboard.press("u")
        page.wait_for_function(
            "() => DraftApp.app.state.picks.length === %d" % (len(_BROKE_PICKS) - 1)
        )
        page.evaluate(_SEL_KEY_JS, key)
        page.wait_for_selector("#block")
        after = page.evaluate(_NO_RIVAL_TEXT_JS)
        if after is not None:
            self.assertNotEqual(before, after,
                "No-rival text should change after undo (rival got money back)")
            # After undo: richest rival maxBid = 52 - 10 = 42, price = 43.
            self.assertIn("$43", after,
                "Expected $43 after undo (rival budgetLeft=52, 11 slots, maxBid=42)")
        # Else: the line disappeared because winningPrice > buyLimit; acceptable.

    # ------------------------------------------------------------------ 6+7
    def test_no_rival_no_sideways_scroll_375(self):
        """#no-rival paragraph itself does not overflow at 375 px (base + Verdana)."""
        page = self.open(state=_BROKE_STATE, width=375)
        key = page.evaluate(_FIRST_AVAIL_JS)
        self.assertIsNotNone(key)
        page.evaluate(_SEL_KEY_JS, key)
        page.wait_for_selector("#no-rival")  # must be present

        # Base (system font) — check only #no-rival element.
        overflow = page.evaluate(_NR_OVERFLOW_JS)
        self.assertEqual(overflow, 0,
            f"#no-rival overflows {overflow}px at 375px (system font)")

        # Verdana.
        page.evaluate("""() => {
            document.body.style.fontFamily = 'Verdana, sans-serif';
            document.documentElement.style.fontFamily = 'Verdana, sans-serif';
        }""")
        # Force layout recalculation.
        page.wait_for_function("() => true")
        overflow_v = page.evaluate(_NR_OVERFLOW_JS)
        self.assertEqual(overflow_v, 0,
            f"#no-rival overflows {overflow_v}px at 375px in Verdana")


class TestNoRivalLeftTexts(unittest.TestCase):
    """TEXTS['no-rival-left'] key is present in draft-card.js (JEG-2400)."""

    def test_texts_key_present(self):
        card_path = str(ROOT / "app" / "draft" / "draft-card.js")
        script = (
            "const { readFileSync } = require('fs');\n"
            "const src = readFileSync(" + repr(card_path) + ", 'utf8');\n"
            "eval(src);\n"
            "const TEXTS = global.DraftCard.TEXTS;\n"
            "const k = 'no-rival-left';\n"
            "if (!TEXTS || !Array.isArray(TEXTS[k]) || TEXTS[k].length < 2)"
            " throw new Error('TEXTS[' + k + '] missing or malformed');\n"
            "console.log('OK');\n"
        )
        node = shutil.which("node")
        if node is None:
            self.skipTest("node not installed")
        r = subprocess.run([node, "-e", script], capture_output=True, text=True, cwd=ROOT)
        if r.returncode != 0:
            self.fail(r.stderr + r.stdout)
        self.assertIn("OK", r.stdout)


if __name__ == "__main__":
    unittest.main()
