"""JEG-2320: one name for each number on the auction board.

Gates covered here:
1. No reader-visible "walk-away" or "walk away" in text, title or aria-label
   on the auction board with nominations and opponents on.
2. In the Nominate next panel, the reason sentence appears before the play
   label and the open/stop numbers.
3. The ranking sentence shows "even" (not "+$0") when our gain rounds to zero.
4. The [data-inj] placeholder span takes no room before injury data loads
   (CSS display:none; JEG-2320 leftover from PR 2919).
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import serve
from tests.draft_app_fixture import PULLED_AT, bundle
from tests.test_draft_app_render import PAGE, preview_script

ROOT = Path(__file__).resolve().parents[1]

# 40-sale mid-draft state; puts nominations and opponents in play.
_KEYS = [str(k) for k in list(range(1033, 1053)) + list(range(1105, 1125))]
_MID_STATE = ", state: " + json.dumps({
    "v": 1, "me": 3,
    "picks": [[k, i % 12, 3 + (i * 7) % 40] for i, k in enumerate(_KEYS)],
})

# Every rival has spent $185 on 5 players and we have spent nothing, so nobody
# can chase a good player: an uncontested buy.
_RIVALS = [i for i in range(12) if i != 3]
_BROKE_STATE = ", state: " + json.dumps({
    "v": 1, "me": 3,
    "picks": [[k, _RIVALS[i % 11], 37] for i, k in enumerate(
        [str(k) for k in list(range(1036, 1064)) + list(range(1108, 1135))])],
})

# A simulated draft where one Drain suggestion has no push price: he is worth
# too little to us to have a Bid to.
_NO_PUSH_STATE = ", state: " + json.dumps({"v": 1, "me": 3, "picks": [
    ["1210", 3, 5], ["1073", 3, 12], ["1173", 3, 12], ["1170", 3, 12], ["1123", 3, 5],
    ["1179", 3, 5], ["1118", 3, 5], ["1160", 3, 12], ["1065", 3, 5], ["1126", 3, 12],
    ["1207", 0, 15], ["1067", 1, 15], ["1143", 2, 5], ["1013", 4, 15], ["1074", 5, 15],
    ["1016", 6, 15], ["1009", 7, 5], ["1214", 8, 5], ["1024", 9, 5], ["1042", 10, 15],
    ["1187", 11, 15], ["1050", 0, 15], ["1220", 1, 5], ["1084", 2, 15], ["1137", 4, 5],
    ["1039", 5, 15], ["1202", 6, 15], ["1028", 7, 15], ["1209", 8, 5], ["1201", 9, 5],
    ["1164", 10, 5], ["1148", 11, 15], ["1037", 0, 5], ["1145", 1, 5], ["1127", 2, 5],
    ["1109", 4, 5], ["1133", 5, 15], ["1101", 6, 5], ["1035", 7, 5], ["1025", 8, 5],
    ["1182", 9, 5], ["1058", 10, 5], ["1026", 11, 15], ["1049", 0, 5], ["1163", 1, 15],
    ["1018", 2, 5], ["1082", 4, 5], ["1144", 5, 15], ["1169", 6, 15], ["1156", 7, 15],
    ["1032", 8, 15], ["1057", 9, 5], ["1189", 10, 5], ["1158", 11, 5],
]})

WAIT_READY = (
    "() => window.DraftApp && DraftApp.app.calc && "
    "document.querySelector('#app[data-view]') && DraftApp.app.token"
)


class BidWordsPage(unittest.TestCase):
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

    def open(self, query="", width=1280, state=_MID_STATE, routes=None):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        self.addCleanup(lambda: self.assertEqual(errors, []))
        page.on("dialog", lambda d: d.accept())
        for pattern, handler in (routes or {}).items():
            page.route(pattern, handler)
        page.add_init_script(preview_script(state))
        page.goto(self.base.rstrip("/") + "/" + PAGE + query)
        page.wait_for_function(WAIT_READY)
        return page

    # ------------------------------------------------------------------ 1
    def test_no_walk_away_text_on_auction_board(self):
        """No element on the board has visible text, title or aria-label
        containing 'walk-away' or 'walk away', even with nominations and
        opponents turned on."""
        page = self.open(query="?beta=nominations,opponents")
        # Wait for nominations panel to appear.
        page.wait_for_selector("#nominations")
        # Collect all visible text, title attributes, and aria-labels.
        bad = page.evaluate("""() => {
            const board = document.getElementById('app');
            if (!board) return ['#app missing'];
            const bad = [];
            const re = /walk.?away/i;
            const walk = s => s && re.test(s);
            board.querySelectorAll('*').forEach(el => {
                if (walk(el.getAttribute('title'))) bad.push('title: ' + el.getAttribute('title'));
                if (walk(el.getAttribute('aria-label'))) bad.push('aria-label: ' + el.getAttribute('aria-label'));
            });
            // Check text nodes (innerText catches visibility; textContent is for all text)
            const tw = document.createTreeWalker(board, NodeFilter.SHOW_TEXT);
            let node;
            while ((node = tw.nextNode())) {
                if (walk(node.textContent)) bad.push('text: ' + node.textContent.trim());
            }
            return bad;
        }""")
        self.assertEqual(bad, [], f"'walk-away' still visible: {bad}")

    # ------------------------------------------------------------------ 2
    def test_nominate_next_reason_before_numbers(self):
        """In each Nominate next list item the reason sentence appears before
        the .terms div (which contains the play label and open/stop numbers)."""
        page = self.open(query="?beta=nominations")
        page.wait_for_selector("#nominations li")
        items = page.evaluate("""() => [...document.querySelectorAll('#nominations li')].map(li => {
            const els = [...li.querySelector('div').children];
            const reasonIdx = els.findIndex(e => e.classList.contains('small'));
            const termsIdx  = els.findIndex(e => e.classList.contains('terms'));
            return { reasonIdx, termsIdx, reason: els[reasonIdx] ? els[reasonIdx].textContent : null };
        })""")
        self.assertGreater(len(items), 0, "no nomination items rendered")
        for it in items:
            self.assertGreaterEqual(it["reasonIdx"], 0, "reason element missing")
            self.assertGreaterEqual(it["termsIdx"], 0, "terms element missing")
            self.assertLess(it["reasonIdx"], it["termsIdx"],
                            f"reason (index {it['reasonIdx']}) is not before terms (index {it['termsIdx']}); "
                            f"reason: {it['reason']!r}")

    # ----------------------------------------------------------------- 2b
    def test_every_named_price_is_that_price(self):
        """In Nominate next, "Bid to $X" is the player's Bid to and "Push to $X"
        his Push to, in the reason and beside the play. Our other limit (walkAway)
        is a different number and must not carry either name."""
        plays, no_push = set(), 0
        for state in (_MID_STATE, _BROKE_STATE, _NO_PUSH_STATE):
            page = self.open(query="?beta=nominations", state=state)
            page.keyboard.press("b")
            page.wait_for_selector("#nominations li, #nom-none", timeout=5000)
            items = page.evaluate("""() => [...document.querySelectorAll('#nominations li')].map(li => {
                const r = DraftApp.app.calc.rows[li.querySelector('[data-nom]').dataset.nom];
                return { play: li.dataset.play, text: li.innerText, bid: r.buyLimit, push: r.pushFloor };
            })""")
            for it in items:
                plays.add(it["play"])
                if it["push"] is None and it["play"] not in ("uncontested", "endgame"):
                    no_push += 1
                    self.assertNotIn("Push to", it["text"])
                    self.assertIn("Don\u2019t bid past the $1 opening.", it["text"])
                self.assertNotRegex(it["text"], r"(?i)\bstop\b")
                for n in re.findall(r"Bid to (?:of )?\$(\d+)", it["text"]):
                    self.assertEqual(int(n), it["bid"], it)
                for n in re.findall(r"Push to \$(\d+)", it["text"]):
                    self.assertEqual(int(n), it["push"], it)
        self.assertLessEqual({"drain", "uncontested"}, plays)
        self.assertGreater(no_push, 0, "no suggestion without a push price was checked")

    # ------------------------------------------------------------------ 3
    def test_rank_sentence_shows_even_at_zero_gain(self):
        """When our gain rounds to zero the sentence says 'even', not '+$0'."""
        # Open the board with no sales so we can read the ours prices cleanly,
        # then craft a pick where price == round(ours) so gain == 0.
        page = self.open(state="")  # fresh draft, no picks
        # Get the first available player key and their ours price.
        result = page.evaluate("""() => {
            const avail = DraftApp.app.calc.derived.available;
            if (!avail.length) return null;
            const k = avail[0];
            const ours = DraftApp.app.model.prices.ours[k];
            return { key: k, ours: ours };
        }""")
        self.assertIsNotNone(result, "no available players")
        key, ours = result["key"], result["ours"]
        if ours is None or ours < 1:
            self.skipTest("first player has no ours value >= 1")
        price = round(ours)
        # Set a state where our team (me=0) bought that player at round(ours).
        import json as _json
        b = bundle()
        new_state = _json.dumps({
            "v": 1, "me": 0,
            "picks": [[key, 0, price]],
            "league": {"name": "L", "budget": 200, "minBid": 1,
                       "slots": {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1,
                                 "SUPERFLEX": 0, "K": 1, "DST": 1, "BN": 6},
                       "teams": [{"name": "Us", "budget": 200}] + [{"name": f"T{i}", "budget": 200} for i in range(1, 12)]},
        })
        page2 = self.open(state=", state: " + new_state)
        page2.keyboard.press("t")
        page2.wait_for_selector("#rosters")
        say = page2.inner_text("#rosters .say")
        self.assertNotIn("+$0", say, "sentence shows '+$0' instead of 'even'")
        self.assertIn("even", say.lower(), f"sentence does not say 'even': {say!r}")

    # ------------------------------------------------------------------ 4
    def test_inj_placeholder_takes_no_room(self):
        """The [data-inj] placeholder span is display:none before injury data
        loads, so it takes no layout space in the name cell."""
        held = []
        page = self.open(
            query="?beta=news",
            routes={"**/draft_injury_status**": lambda route: held.append(route)},
        )
        # At this point injury data has not arrived; [data-inj] spans are present.
        has_placeholder = page.evaluate(
            "() => document.querySelectorAll('[data-inj]').length > 0"
        )
        self.assertTrue(has_placeholder, "[data-inj] placeholders expected before data loads")
        # Each placeholder must take no layout space.
        takes_room = page.evaluate(
            """() => [...document.querySelectorAll('[data-inj]')].some(
                e => e.getBoundingClientRect().width > 0 || e.getBoundingClientRect().height > 0)"""
        )
        self.assertFalse(takes_room, "[data-inj] placeholder is visible (not display:none)")
        # Let any pending routes resolve so the page can close cleanly.
        for r in held:
            r.abort()
