"""Headless render tests for the injury flag display (JEG-1675 Part 2).

Gates covered here:
1. Flag off (?beta=none): no request to draft_injury_status, no flags.
1b. On by default (no ?beta=, JEG-2342): one request, and the flag shows.
2. Flag on + changed status: flag appears next to player name in board row and card.
3. Recovery (Out -> null): "No longer Out since <date>" appears.
4. Unknown and unchanged: no flag shown.
5. Failed load (HTTP 500): board still works, no uncaught error.
6. Hostile status text: HTML-escaped in the DOM.
7. Prices identical: ours prices are the same with flag on and off.
8. Sale box survives late load: sold-price focus and value preserved after re-render.
"""
from __future__ import annotations

import json
import threading
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import serve

ROOT = Path(__file__).resolve().parents[1]
LINEUP = json.loads((ROOT / "config" / "lineup_parameters.json").read_text())
PAGE = "app/draft/index.html"

# Pricing date "2026-11-01" is inside the history window (started 2026-10-09).
# Players with no proj/vegas use the market source, which uses asOf.pullDate.
_PULL_DATE = "2026-11-01"
_PULL_AT = "2026-11-01T12:00:00+00:00"
_CHANGED_DATE = "2026-11-05"   # injury changed 4 days after the pull
_CHANGED_FMT = "Nov 5"         # formatted display (America/Chicago)
_RECOVERY_FMT = "Nov 5"


def _inj_bundle(extra_players=None):
    """Small bundle with two players: key 9001 (RB, proj source) and 9002 (WR, proj source).
    Both players have projections so the engine prices them and assigns source="proj".
    asOf.projections = 2026-11-01 is inside the injury history (started 2026-10-09), so
    checkInjuryChange has a valid pricing date for both players.
    Player 9002 has no injury rows in the test fixtures -> result "unknown" -> no flag."""
    base = {
        "v": 1, "season": 2026,
        "asOf": {
            "pullDate": _PULL_DATE, "pulledAt": _PULL_AT,
            "sources": {
                "fantasypros_ecr": {"pullDate": _PULL_DATE, "pulledAt": _PULL_AT},
                "espn": {"pullDate": _PULL_DATE, "pulledAt": _PULL_AT},
            },
            # projections snapshot inside history -> proj-source pricing date = 2026-11-01
            "projections": _PULL_DATE,
            "vegas": None, "vegasSource": None,
        },
        "credits": [],
        "players": [
            # 9001: has proj -> proj source -> pricing date = asOf.projections = 2026-11-01
            {"key": "9001", "name": "Market RB", "pos": "RB", "team": "DAL", "bye": 7,
             "proj": {"pass_yds": 0, "pass_tds": 0, "ints": 0,
                      "rush_yds": 1200.0, "rush_tds": 10.0,
                      "rec": 50.0, "rec_yds": 400.0, "rec_tds": 2.0, "fum_lost": 0},
             "vegas": None,
             "ecr": {"STD": {"rank": 20, "tier": 2, "sd": 2.0},
                     "HALF": {"rank": 20, "tier": 2, "sd": 2.0},
                     "PPR": {"rank": 20, "tier": 2, "sd": 2.0}},
             "espn": {"STD": 30, "PPR": 32, "aav": 31}},
            # 9002: has proj -> proj source -> pricing date = asOf.projections = 2026-11-01
            # No injury rows provided -> checkInjuryChange returns "unknown" -> no flag
            {"key": "9002", "name": "Proj WR", "pos": "WR", "team": "KC", "bye": 6,
             "proj": {"pass_yds": 0, "pass_tds": 0, "ints": 0, "rush_yds": 0, "rush_tds": 0,
                      "rec": 95.0, "rec_yds": 1300.0, "rec_tds": 10.0, "fum_lost": 0},
             "vegas": None,
             "ecr": {"STD": {"rank": 15, "tier": 2, "sd": 2.0},
                     "HALF": {"rank": 15, "tier": 2, "sd": 2.0},
                     "PPR": {"rank": 15, "tier": 2, "sd": 2.0}},
             "espn": {"STD": 40, "PPR": 42, "aav": 41}},
        ] + (extra_players or []),
        "dropped": {"unnamedProjections": 0, "vegasUnmatched": 0, "vegasRejected": 0},
    }
    return base


# Injury rows for different scenarios
_ROWS_CHANGED = [
    # Same-day as pullDate: treated as "before" (pricing snapshot)
    {"player_key": 9001, "snapshot_date": _PULL_DATE, "injury_status": None},
    # After pricing date: status changed
    {"player_key": 9001, "snapshot_date": _CHANGED_DATE, "injury_status": "Out"},
]
_ROWS_RECOVERY = [
    {"player_key": 9001, "snapshot_date": _PULL_DATE, "injury_status": "Out"},
    {"player_key": 9001, "snapshot_date": _CHANGED_DATE, "injury_status": None},
]
_ROWS_UNCHANGED = [
    {"player_key": 9001, "snapshot_date": _PULL_DATE, "injury_status": None},
    {"player_key": 9001, "snapshot_date": _CHANGED_DATE, "injury_status": None},
]
_ROWS_HOSTILE = [
    {"player_key": 9001, "snapshot_date": _PULL_DATE, "injury_status": None},
    {"player_key": 9001, "snapshot_date": _CHANGED_DATE,
     "injury_status": '<script>alert("xss")</script>'},
]

BOARD_READY = (
    "() => window.DraftApp && DraftApp.app.calc && "
    "document.querySelector('#app[data-view]')"
)
INJ_LOADED = "() => DraftApp.app.injuryStatus !== null"


def _preview(beta="", bundle=None, hours_after_pull=2):
    b = bundle if bundle is not None else _inj_bundle()
    pull_ms = "Date.parse(%s)" % json.dumps(_PULL_AT)
    return (
        "window.DRAFT_PREVIEW = { bundle: %s, lineup: %s, now: %s + %s * 3600000 };"
        % (json.dumps(b), json.dumps(LINEUP), pull_ms, hours_after_pull)
    )


def _inj_route_ok(rows):
    """Route handler: fulfills immediately with given rows."""
    body = json.dumps(rows)

    def handler(route):
        route.fulfill(
            status=200,
            headers={"Content-Type": "application/json",
                     "access-control-allow-origin": "*"},
            body=body,
        )
    return handler


def _inj_route_error():
    """Route handler: returns HTTP 500."""
    def handler(route):
        route.fulfill(status=500, headers={"access-control-allow-origin": "*"}, body="")
    return handler


class InjuryFlagRender(unittest.TestCase):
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
                executable_path=_render_env.chromium_executable()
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

    def _open(self, beta="", routes=None, width=1280):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        for pattern, handler in (routes or {}).items():
            page.route(pattern, handler)
        page.add_init_script(_preview(beta=beta))
        qs = ("?beta=" + beta) if beta else ""
        page.goto(self.base.rstrip("/") + "/" + PAGE + qs)
        page.wait_for_function(BOARD_READY)
        # Navigate to board view (page opens on "setup" for a new draft)
        page.keyboard.press("b")
        page.wait_for_function(
            "() => document.querySelector('#app[data-view=\"board\"]')"
        )
        return page

    # ------------------------------------------------------------------ 1
    def test_flag_off_no_request_and_no_flags(self):
        """With ?beta=none, no request to draft_injury_status is made and the
        board renders normally (no flags, no errors)."""
        requests = []
        def catch_inj(route):
            requests.append(route.request.url)
            route.continue_()
        page = self._open(beta="none", routes={"**/draft_injury_status**": catch_inj})
        # Give time for any stray request to arrive
        page.wait_for_timeout(300)
        self.assertEqual(requests, [], "injury status URL was fetched with flag off")
        # Board has rows
        rows = page.query_selector_all("#rows tr[data-key]")
        self.assertGreater(len(rows), 0)
        # No injury flags
        self.assertEqual(page.query_selector_all(".inj-flag"), [])
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 1b
    def test_flag_shows_on_the_plain_page(self):
        """No ?beta= at all: the history is asked for once and the flag shows."""
        requests = []

        def handler(route):
            requests.append(route.request.url)
            _inj_route_ok(_ROWS_CHANGED)(route)

        page = self._open(routes={"**/draft_injury_status**": handler})
        page.wait_for_selector("tr[data-key='9001'] .inj-flag")
        self.assertEqual(len(requests), 1)
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 2
    def test_changed_flag_shows_in_board_row_and_card(self):
        """With ?beta=news and a changed status, the flag appears in the board
        row and in the auction card."""
        page = self._open(
            beta="news",
            routes={"**/draft_injury_status**": _inj_route_ok(_ROWS_CHANGED)},
        )
        page.wait_for_function(INJ_LOADED)
        # Board row for player 9001 must contain the flag
        row = page.query_selector("tr[data-key='9001'] .inj-flag")
        self.assertIsNotNone(row, "flag not found in board row for player 9001")
        self.assertIn("Out", row.inner_text())
        self.assertIn(_CHANGED_FMT, row.inner_text())
        # Player 9002 has no injury rows in _ROWS_CHANGED -> unknown -> no flag
        self.assertIsNone(page.query_selector("tr[data-key='9002'] .inj-flag"))
        # Select 9001: flag must appear in the card
        page.evaluate("DraftApp.select('9001')")
        page.wait_for_function("() => DraftApp.app.sel === '9001'")
        card_flag = page.query_selector(".ans .inj-flag")
        self.assertIsNotNone(card_flag, "flag not in auction card")
        # No JS errors
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 3
    def test_recovery_names_the_old_status(self):
        """A recovery (Out -> null) names the old status; he was never on IR."""
        page = self._open(
            beta="news",
            routes={"**/draft_injury_status**": _inj_route_ok(_ROWS_RECOVERY)},
        )
        page.wait_for_function(INJ_LOADED)
        flag = page.query_selector("tr[data-key='9001'] .inj-flag")
        self.assertIsNotNone(flag)
        self.assertEqual(flag.inner_text(), "No longer Out since " + _RECOVERY_FMT)

    # ------------------------------------------------------------------ 4
    def test_unknown_and_unchanged_no_flag(self):
        """'unchanged' and 'unknown' players show no flag."""
        # Player 9001 with unchanged rows -> result "unchanged" -> no flag
        # Player 9002 has no injury rows in _ROWS_UNCHANGED -> result "unknown" -> no flag
        page = self._open(
            beta="news",
            routes={"**/draft_injury_status**": _inj_route_ok(_ROWS_UNCHANGED)},
        )
        page.wait_for_function(INJ_LOADED)
        self.assertIsNone(page.query_selector("tr[data-key='9001'] .inj-flag"),
                          "unchanged player should have no flag")
        self.assertIsNone(page.query_selector("tr[data-key='9002'] .inj-flag"),
                          "unknown player should have no flag")
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 5
    def test_failed_load_board_still_works(self):
        """An HTTP 500 from draft_injury_status leaves the board working,
        no flags shown, and no uncaught error thrown to the page."""
        page = self._open(
            beta="news",
            routes={"**/draft_injury_status**": _inj_route_error()},
        )
        # Give time for the failed load to settle
        page.wait_for_timeout(500)
        # injuryStatus stays null on failure
        inj = page.evaluate("DraftApp.app.injuryStatus")
        self.assertIsNone(inj)
        # Board still has rows
        rows = page.query_selector_all("#rows tr[data-key]")
        self.assertGreater(len(rows), 0)
        # No flags, no uncaught errors
        self.assertEqual(page.query_selector_all(".inj-flag"), [])
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 6
    def test_hostile_status_text_is_escaped(self):
        """HTML-hostile characters in injury_status are escaped in the DOM."""
        page = self._open(
            beta="news",
            routes={"**/draft_injury_status**": _inj_route_ok(_ROWS_HOSTILE)},
        )
        page.wait_for_function(INJ_LOADED)
        flag = page.query_selector("tr[data-key='9001'] .inj-flag")
        self.assertIsNotNone(flag)
        # Raw HTML in the flag element must NOT contain a <script> tag
        html = flag.inner_html()
        self.assertNotIn("<script>", html)
        # The displayed text should include the literal characters
        text = flag.inner_text()
        self.assertIn("<script>", text)  # displayed as text, not parsed

    # ------------------------------------------------------------------ 7
    def test_prices_identical_with_flag_on_and_off(self):
        """ours prices are the same regardless of whether the flag is on."""
        def prices_for(beta):
            p = self._open(
                beta=beta,
                routes={"**/draft_injury_status**": _inj_route_ok(_ROWS_CHANGED)},
            )
            if beta != "none":
                p.wait_for_function(INJ_LOADED)
            return p.evaluate(
                "() => { const m = DraftApp.app.model; "
                "return ['9001','9002'].map(k => m.prices.ours[k] || null); }"
            )

        prices_off = prices_for("none")
        prices_on = prices_for("")
        self.assertEqual(prices_off, prices_on,
                         "ours prices differ between flag-on and flag-off")

    # ------------------------------------------------------------------ 8
    def test_sale_box_survives_late_load(self):
        """Focus and typed bid value in sold-price are preserved when the
        injury re-render fires after the user started typing."""
        # Delay the injury route until we have typed in the box
        ready_event = threading.Event()
        respond_event = threading.Event()

        def delayed_handler(route):
            ready_event.set()          # signal that the page has asked for data
            respond_event.wait(10)     # wait until the test says to respond
            route.fulfill(
                status=200,
                headers={"Content-Type": "application/json",
                         "access-control-allow-origin": "*"},
                body=json.dumps(_ROWS_CHANGED),
            )

        page = self._open(
            beta="news",
            routes={"**/draft_injury_status**": delayed_handler},
        )
        # Select the market player so the auction card (and sold-price) appear
        page.evaluate("DraftApp.select('9001')")
        page.wait_for_function("() => DraftApp.app.sel === '9001'")
        # Click sold-price and type a bid
        page.click("#sold-price")
        page.keyboard.type("7")
        self.assertEqual(page.input_value("#sold-price"), "7")
        # Let the injury route respond now
        ready_event.wait(5)
        respond_event.set()
        # Wait for the re-render
        page.wait_for_function(INJ_LOADED)
        page.wait_for_timeout(100)  # brief settle
        # sold-price value must be preserved; focus must still be there
        self.assertEqual(page.input_value("#sold-price"), "7",
                         "sold-price value was lost after injury re-render")
        focused = page.evaluate("document.activeElement.id")
        self.assertEqual(focused, "sold-price",
                         "sold-price lost focus after injury re-render")
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 9
    def test_typing_in_another_field_survives_late_load(self):
        """A half-typed player name or league paste is not cleared when the
        injury data arrives."""
        for view, field in (("board", "nom-pl"), ("setup", "league-paste")):
            with self.subTest(field=field):
                held = []
                page = self._open(beta="news", routes={"**/draft_injury_status**": lambda route: held.append(route)})
                page.click("nav.tabs button[data-view='%s']" % view)
                page.evaluate("id => document.getElementById(id).focus()", field)
                page.keyboard.type("ab1")
                self.assertEqual(len(held), 1)
                _inj_route_ok(_ROWS_CHANGED)(held[0])
                page.wait_for_function(INJ_LOADED)
                self.assertEqual(
                    page.evaluate("[document.activeElement.id, document.activeElement.value]"),
                    [field, "ab1"])
                if view == "setup":
                    page.click("nav.tabs button[data-view='board']")
                page.wait_for_selector("tr[data-key='9001'] .inj-flag")
                self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 9b
    def test_a_restored_link_turns_the_flags_on_and_off(self):
        """Opening a saved link on Setup swaps the page's flags without a
        reload: the injury flags must follow it both ways."""
        def restore(page, link):
            page.click("nav.tabs button[data-view='setup']")
            page.fill("#open-link", link)
            page.click("[data-act=open-link]")
            page.wait_for_function("() => /Draft restored/.test(DraftApp.app.setup.linkMsg || '')")
            page.click("nav.tabs button[data-view='board']")

        calls = []

        def handler(route):
            calls.append(route.request.url)
            _inj_route_ok(_ROWS_CHANGED)(route)

        page = self._open(beta="none", routes={"**/draft_injury_status**": handler})
        page.wait_for_function("() => DraftApp.app.token")
        token = page.evaluate("DraftApp.app.token")
        self.assertEqual(calls, [])
        restore(page, "https://example.com/draft/#s=" + token)
        page.wait_for_selector("tr[data-key='9001'] .inj-flag")
        restore(page, "https://example.com/draft/?beta=none#s=" + token)
        page.wait_for_selector("tr[data-key='9001']")
        self.assertEqual(page.query_selector_all(".inj-flag"), [])
        restore(page, "https://example.com/draft/#s=" + token)
        page.wait_for_selector("tr[data-key='9001'] .inj-flag")
        self.assertEqual(len(calls), 1, "the history is asked for once per page")
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 9c
    def test_late_load_does_not_redraw_the_page(self):
        """The flags are filled in place: a focused Nominate button keeps focus
        and the rest of the page is the same elements as before."""
        held = []
        page = self._open(beta="news", routes={"**/draft_injury_status**": lambda route: held.append(route)})
        page.evaluate("DraftApp.select('9002')")
        self.assertFalse(page.evaluate(
            "[...document.querySelectorAll('.inj-line')].some(e => e.offsetHeight > 0)"), "empty line takes no room")
        page.evaluate("""() => { window.kept = document.querySelector("#rows [data-nom='9001']");
            window.main = document.querySelector('#app').firstElementChild; kept.focus(); }""")
        _inj_route_ok(_ROWS_CHANGED)(held[0])
        page.wait_for_selector("tr[data-key='9001'] .inj-flag")
        self.assertTrue(page.evaluate("document.activeElement === kept && kept.isConnected && main.isConnected"))
        self.assertEqual(page.query_selector_all("[data-inj]"), [])
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 9d
    def test_each_price_source_uses_its_own_date(self):
        """9001 was hurt Nov 5. The flag shows only when the input that priced
        him is older; a mixed price goes by its older input."""
        old, new = "2026-11-01", "2026-11-06"
        rows = _ROWS_CHANGED + [{"player_key": 9001, "snapshot_date": "2026-11-07", "injury_status": "Out"}]
        page = self._open(beta="news", routes={"**/draft_injury_status**": _inj_route_ok(rows)})
        page.wait_for_function(INJ_LOADED)
        cases = [  # source, vegas, projections, pullDate, flag?
            ("vegas", old, new, new, True), ("vegas", new, old, old, False),
            ("proj", new, old, new, True), ("proj", old, new, old, False),
            ("market", new, new, old, True), ("market", old, old, new, False),
            ("vegas+proj", new, old, new, True), ("vegas+proj", old, new, new, True),
            ("vegas+proj", new, new, old, False),
            ("vegas+proj", old, None, old, False), ("vegas+proj", None, old, old, False),
        ]
        for source, vegas, proj, pull, flag in cases:
            with self.subTest(source=source, vegas=vegas, proj=proj, pull=pull):
                page.evaluate("""([s, v, p, d]) => { const a = DraftApp.app;
                    a.model.prices.source['9001'] = s; Object.assign(a.bundle.asOf, {vegas: v, projections: p, pullDate: d}); }""",
                              [source, vegas, proj, pull])
                page.click("nav.tabs button[data-view='values']")
                self.assertEqual(page.evaluate("DraftApp.app.model.prices.source['9001']"), source)
                self.assertEqual(page.query_selector("tr[data-key='9001'] .inj-flag") is not None, flag)

    # ------------------------------------------------------------------ 9e
    def test_flag_shows_on_every_surface(self):
        """Values, nominations, and the snake row, card and suggestions."""
        page = self._open(beta="news,nominations,snake", routes={"**/draft_injury_status**": _inj_route_ok(_ROWS_CHANGED)})
        page.wait_for_function(INJ_LOADED)
        page.wait_for_selector(".noms .inj-flag")
        page.click("nav.tabs button[data-view='values']")
        page.wait_for_selector("tr[data-key='9001'] .inj-flag")
        page.click("nav.tabs button[data-view='setup']")
        page.click("#snake-type-snake")
        page.click("nav.tabs button[data-view='board']")
        page.evaluate("DraftApp.select('9001')")
        for where in ("tr[data-key='9001'] .inj-flag", "#block .inj-flag", "button.nom .inj-flag"):
            page.wait_for_selector(where)
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ 9f
    def test_longest_label_keeps_the_bid_columns_on_a_phone(self):
        """A long flag wraps; it must not push Bid to or Should sell off the
        table on any common phone width."""
        rows = [{"player_key": 9001, "snapshot_date": _PULL_DATE, "injury_status": "Questionable"},
                {"player_key": 9001, "snapshot_date": "2026-11-25", "injury_status": None}]
        for width in (360, 375, 390, 430):
            with self.subTest(width=width):
                page = self._open(beta="news", width=width, routes={"**/draft_injury_status**": _inj_route_ok(rows)})
                page.wait_for_selector("tr[data-key='9001'] .inj-flag")
                self.assertEqual(page.inner_text("tr[data-key='9001'] .inj-flag"), "No longer Questionable since Nov 25")
                over = page.evaluate("""() => { const row = document.querySelector("tr[data-key='9001']");
                    let box = row.closest('table').parentElement; const edge = Math.min(box.getBoundingClientRect().right, innerWidth);
                    return [...row.querySelectorAll('td')].filter(c => c.offsetWidth && c.getBoundingClientRect().right > edge + 1)
                      .map(c => c.dataset.f || c.className); }""")
                self.assertEqual(over, [])

    # ------------------------------------------------------------------ 10
    def test_date_is_the_stored_day_in_every_time_zone(self):
        """A reader in Auckland sees the same day as one in Chicago."""
        for tz in ("Pacific/Auckland", "Pacific/Honolulu"):
            ctx = self.browser.new_context(timezone_id=tz)
            self.addCleanup(ctx.close)
            page = ctx.new_page()
            page.route("**/draft_injury_status**", _inj_route_ok(_ROWS_CHANGED))
            page.add_init_script(_preview(beta="news"))
            page.goto(self.base.rstrip("/") + "/" + PAGE + "?beta=news")
            page.wait_for_function(INJ_LOADED)
            page.keyboard.press("b")
            flag = page.wait_for_selector("tr[data-key='9001'] .inj-flag")
            self.assertEqual(flag.inner_text(), "Out since " + _CHANGED_FMT, tz)

    # ------------------------------------------------------------------ widths
    def test_no_horizontal_overflow_at_320(self):
        """No horizontal overflow at 320 px with injury flags visible."""
        self.errors = []
        ctx = self.browser.new_context(viewport={"width": 320, "height": 700})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.route("**/draft_injury_status**", _inj_route_ok(_ROWS_CHANGED))
        page.add_init_script(_preview(beta="news"))
        page.goto(self.base.rstrip("/") + "/" + PAGE + "?beta=news")
        page.wait_for_function(BOARD_READY)
        page.keyboard.press("b")
        page.wait_for_function(INJ_LOADED)
        overflow = page.evaluate(
            "() => document.documentElement.scrollWidth > document.documentElement.clientWidth"
        )
        self.assertFalse(overflow, "horizontal overflow at 320 px with injury flag")
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
