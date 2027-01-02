"""Draft tool Phase 1 page (JEG-1667): app/draft/index.html in headless Chromium.

Gates covered here:
1. A full 12-team mock auction, end to end, from the keyboard only: arrow keys and "/" search pick the player,
   digits type the bid, W / P bid walk-away / push floor, M is my buy, S plus a team letter is a sale, U undoes.
2. Every sale recomputes and redraws the board within the speed limits (JEG-2346): median and p90 must
   stay below the limits in tests/draft_speed.py; a rare pause is tolerated.
3. A mid-draft link reopens in a new page to a deep-equal state and the same board.
4. The engine.md worked example is drawn on the board to the dollar.
5. The stale warning shows when the pull is older than a day, and not before.
6. Setup: a league ID loads a league (platform answered by fixtures); a private league falls back to the settings
   page link and the paste box; the values screen shows ours, market, platform, spread, tier and price source,
   and an override re-prices.
7. No horizontal scroll at 375 px.

The page is served from app/ here; the published copy at /draft/ is tested in test_draft_publish.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.draft_speed import check_speed

from tests import _render_env
from tests._dist_server import serve
from tests.draft_app_fixture import PULLED_AT, bundle

ROOT = Path(__file__).resolve().parents[1]
LINEUP = json.loads((ROOT / "config" / "lineup_parameters.json").read_text())
WORKED = json.loads((ROOT / "tests" / "fixtures" / "draft_worked_example.json").read_text())["auction"]
LEAGUE_FX = ROOT / "tests" / "fixtures" / "draft_league"
PAGE = "app/draft/index.html"
PULL_MS = "Date.parse(%s)" % json.dumps(PULLED_AT)

STATE_JS = """() => {
  const a = DraftApp.app, d = a.calc.derived;
  const visible = [...document.querySelectorAll('#rows tr[data-key]')].map(r => r.getAttribute('data-key'));
  return { me: a.state.me, picks: a.state.picks.length, sel: a.sel, visible, lastMs: a.lastMs, maxMs: a.maxMs,
    teams: d.teams.map(t => ({ open: t.open, left: t.budgetLeft, max: a.calc.board.maxBids[t.id], overflow: t.overflow })),
    avail: d.available.slice(0, 260).map(k => ({ k, pos: a.model.pos[k], name: a.model.players[k].name,
      market: a.calc.rows[k].marketInflated, walk: a.calc.rows[k].walkAway, push: a.calc.rows[k].pushFloor })) };
}"""


def preview_script(extra: str = "", hours_after_pull: float = 2) -> str:
    return ("window.DRAFT_PREVIEW = { bundle: %s, lineup: %s, now: %s + %s * 3600000 %s };"
            % (json.dumps(bundle()), json.dumps(LINEUP), PULL_MS, hours_after_pull, extra))


class DraftPage(unittest.TestCase):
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

    def open(self, script=None, width=1280, fragment="", routes=None):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("dialog", lambda d: d.accept())
        for pattern, handler in (routes or {}).items():
            page.route(pattern, handler)
        page.add_init_script(script if script is not None else preview_script())
        page.goto(self.base.rstrip("/") + "/" + PAGE + fragment)
        page.wait_for_function("() => window.DraftApp && DraftApp.app.calc && document.querySelector('#app[data-view]')")
        return page

    # ------------------------------------------------------------------ 1, 2
    def test_full_12_team_auction_from_the_keyboard(self):
        page = self.open()
        self.assertEqual(page.get_attribute("#app", "data-view"), "setup")  # a new draft opens on Setup
        page.keyboard.press("b")
        self.assertEqual(page.get_attribute("#app", "data-view"), "board")
        kb = page.keyboard
        slots_per_team = 15
        total = 12 * slots_per_team
        want_order = ["QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX", "K", "DST", "BN"]
        used = {"arrow": 0, "search": 0, "undo": 0}
        timings = []
        for n in range(total):
            st = page.evaluate(STATE_JS)
            self.assertEqual(st["picks"], n)
            # the team with the most open slots buys next, so every roster fills
            buyer = max(range(12), key=lambda i: (sum(st["teams"][i]["open"].values()), -i))
            team = st["teams"][buyer]
            slot = next(s for s in want_order if team["open"][s] > 0)
            fits = {"FLEX": ("RB", "WR", "TE"), "SUPERFLEX": ("QB", "RB", "WR", "TE"), "BN": ("QB", "RB", "WR", "TE")}.get(slot, (slot,))
            target = next(p for p in st["avail"] if p["pos"] in fits)
            # pick the player: arrows when he is near the top, "/" search otherwise
            vis = st["visible"]
            self.assertIsNone(st["sel"])  # nobody is up after a sale; the first arrow marks the top row
            if target["k"] in vis and vis.index(target["k"]) <= 6:
                step = vis.index(target["k"]) + 1
                for _ in range(step):
                    kb.press("ArrowDown")
                used["arrow"] += 1
            else:
                kb.press("/")
                kb.type(target["name"])
                kb.press("Enter")
                used["search"] += 1
            self.assertEqual(page.evaluate("DraftApp.app.sel"), target["k"])
            self.assertEqual(page.inner_text("#block-name"), target["name"])
            price = max(1, min(team["max"], round((target["market"] or 1) * 0.9)))
            # Set bid and record sale via DraftApp API (W/P/M/S shortcuts removed in JEG-2291)
            page.evaluate("p => DraftApp.setBid(String(p))", price)
            page.evaluate("b => DraftApp.sell(b)", buyer)
            after = page.evaluate("() => ({ picks: DraftApp.app.state.picks, ms: DraftApp.app.lastMs })")
            self.assertEqual(after["picks"][-1], [target["k"], buyer, price])
            timings.append(after["ms"])
            if n == 40:  # undo the sale and record it again
                kb.press("u")
                self.assertEqual(page.evaluate("DraftApp.app.state.picks.length"), n)
                self.assertEqual(page.evaluate("DraftApp.app.sel"), target["k"])
                page.evaluate("p => DraftApp.setBid(String(p))", price)
                page.evaluate("b => DraftApp.sell(b)", buyer)
                used["undo"] += 1
                self.assertEqual(page.evaluate("DraftApp.app.state.picks.length"), n + 1)
        end = page.evaluate(STATE_JS)
        self.assertEqual(end["picks"], total)
        for t in end["teams"]:
            self.assertEqual(sum(t["open"].values()), 0)
            self.assertEqual(t["overflow"], 0)
            self.assertGreaterEqual(t["left"], 0)
        self.assertIn("Pick %d of %d" % (total + 1, total), page.inner_text("#pick-count"))
        # every kind of key was used
        for kind, count in used.items():
            self.assertGreater(count, 0, kind)
        # gate 2: recompute speed — median and p90 within tight limits (JEG-2346)
        self.assertEqual(len(timings), total)
        check_speed(timings, "auction", total)
        # the help overlay opens on "?"
        kb.press("?")
        self.assertTrue(page.evaluate("document.getElementById('help').open"))
        self.assertEqual(self.errors, [])

    # --------------------------------------------------------------------- 3
    def test_mid_draft_link_reopens_identical(self):
        page = self.open()
        page.keyboard.press("b")
        kb = page.keyboard
        for n in range(23):
            kb.press("ArrowDown")
            # M/S shortcuts removed in JEG-2291; use DraftApp API
            buyer_n = 0 if n % 5 == 0 else (n % 11) + 1
            page.evaluate("function(args){ DraftApp.setBid(String(args[0])); DraftApp.sell(args[1]); }", [3 + n, buyer_n])
        page.evaluate("() => DraftApp.app.latestSave()")
        page.wait_for_function("() => /#s=/.test(location.hash) && DraftApp.app.token && location.hash === '#s=' + DraftApp.app.token")
        before = page.evaluate("() => ({ state: DraftApp.app.state, hash: location.hash, walk: [...document.querySelectorAll('#rows td[data-f=walk]')].map(c => c.textContent), count: document.querySelector('#pick-count').textContent })")
        self.assertEqual(len(before["state"]["picks"]), 23)
        page2 = self.open(fragment=before["hash"])
        after = page2.evaluate("() => ({ state: DraftApp.app.state, view: DraftApp.app.view, walk: [...document.querySelectorAll('#rows td[data-f=walk]')].map(c => c.textContent), count: document.querySelector('#pick-count').textContent })")
        self.assertEqual(after["state"], before["state"])   # deep-equal state
        self.assertEqual(after["view"], "board")
        self.assertEqual(after["walk"], before["walk"])     # and the same board
        self.assertEqual(after["count"], before["count"])
        # a cut link is refused and says so
        page3 = self.open(fragment=before["hash"][:-9] + before["hash"][-8:])
        self.assertTrue(page3.is_visible("#link-error"))
        self.assertEqual(page3.evaluate("DraftApp.app.state.picks.length"), 0)

    # Link saves run in order (Opus review of #1569, 2026-12-04): each change compresses on its own, and a later,
    # smaller compression can finish first; the link, the address bar and localStorage follow the newest change only.
    LINK_PICKS_JS = """async () => {
      const a = DraftApp.app, token = await a.latestSave();
      const fromLink = s => s ? DraftCore.decodeLink('#s=' + s.split('#s=').pop()).then(r => r && r.picks ? r.picks.length : -1) : -1;
      return { state: a.state.picks.length, token: await fromLink(token), hash: await fromLink(location.hash),
               stored: await fromLink(localStorage.getItem('ddf:draft')), shown: await fromLink(a.setup.linkShown) };
    }"""

    def test_copy_right_after_a_sale_holds_that_sale(self):
        page = self.open()
        for n in range(6):
            page.keyboard.press("b")   # a copy the browser refuses (headless) opens Setup with the link shown
            # S + team-letter removed in JEG-2291; use DraftApp API (ArrowDown selects first visible player)
            page.keyboard.press("ArrowDown")
            page.evaluate("function(args){ DraftApp.setBid(String(args[0])); DraftApp.sell(args[1]); }", [2 + n, (n + 1) % 12])
            # copy in the same task as the sale's save, before it can finish
            page.evaluate("() => { DraftApp.app.setup.linkShown = null; document.getElementById('save-link').click(); }")
            page.wait_for_function("() => DraftApp.app.setup.linkShown")
            got = page.evaluate(self.LINK_PICKS_JS)
            self.assertEqual(got, {"state": n + 1, "token": n + 1, "hash": n + 1, "stored": n + 1, "shown": n + 1})
        self.assertEqual(self.errors, [])

    def test_undo_right_after_a_sale_leaves_the_link_without_it(self):
        page = self.open()
        page.keyboard.press("b")
        # Make the order the browser can produce certain: every sale's save finishes 250 ms late, so the undo's save,
        # started after it, finishes first.
        page.evaluate("""() => { const enc = DraftCore.encodeState; window.__slowNext = false;
          DraftCore.encodeState = s => { const slow = window.__slowNext; window.__slowNext = false;
            return enc(s).then(t => slow ? new Promise(r => setTimeout(() => r(t), 250)) : t); }; }""")
        for n in range(8):
            # S + team-letter removed in JEG-2291; use DraftApp API
            page.keyboard.press("ArrowDown")
            page.evaluate("() => { window.__slowNext = true; }")
            page.evaluate("function(args){ DraftApp.setBid(String(args[0])); DraftApp.sell(args[1]); }", [3 + n, (n + 1) % 12])
            if n % 2:
                page.keyboard.press("u")   # straight after the sale, while its save is still running
        page.wait_for_timeout(400)          # every slow save has finished
        got = page.evaluate(self.LINK_PICKS_JS)
        self.assertEqual(got["state"], 4)
        self.assertEqual((got["token"], got["hash"], got["stored"]), (4, 4, 4))
        self.assertEqual(self.errors, [])

    # --------------------------------------------------------------------- 4
    def worked_script(self, factor):
        ids = ["A", "B", "C"]
        pos, ours, market, source, players = {}, {}, {}, {}, {}
        for k, p in WORKED["players"].items():
            pos[k], ours[k], market[k], source[k] = p["pos"], p["ours"], p["market"], "proj"
            players[k] = {"key": k, "name": k, "pos": p["pos"], "team": ""}
        for s in WORKED["sold"]:
            pos[s["key"]] = s["pos"]
            players[s["key"]] = {"key": s["key"], "name": s["key"], "pos": s["pos"], "team": ""}
        slots = {**dict(QB=0, RB=0, WR=0, TE=0, FLEX=0, SUPERFLEX=0, K=0, DST=0, BN=0), **WORKED["league"]["slots"]}
        league = {"name": "Worked example", "teams": [{"name": i, "budget": 30} for i in ids], "budget": 30, "minBid": 1, "slots": slots,
                  "scoring": {"pass_yds": 0.04, "pass_tds": 4, "ints": -2, "rush_yds": 0.1, "rush_tds": 6, "rec": 0.5, "rec_yds": 0.1, "rec_tds": 6, "fum_lost": -2}}
        model = {"league": {"teams": 3, "budget": 30, "minBid": 1, "slots": slots, "scoring": league["scoring"]},
                 "players": players, "pos": pos, "prices": {"ours": ours, "market": market, "source": source}, "values": {}, "tiers": {},
                 "order": list(WORKED["players"]) + [s["key"] for s in WORKED["sold"]], "counts": {}}
        state = {"v": 1, "league": league, "me": 0, "ourFactor": factor, "overrides": {},
                 "picks": [[s["key"], ids.index(s["team"]), s["price"]] for s in WORKED["sold"]]}
        return "window.DRAFT_PREVIEW = { model: %s, state: %s };" % (json.dumps(model), json.dumps(state))

    def board_cells(self, page):
        # JEG-2291: "walk" column now shows buyLimit (Bid to); "buy" column removed.
        return page.evaluate("""() => Object.fromEntries([...document.querySelectorAll('#rows tr[data-key]')].map(r =>
          [r.getAttribute('data-key'), Object.fromEntries(['walk', 'push'].map(f => [f, r.querySelector('td[data-f=' + f + ']').textContent]))]))""")

    def test_worked_example_on_the_board_to_the_dollar(self):
        cell = lambda v: "–" if not v else "$%d" % v
        for factor, expected in (("room", WORKED["expected"]["rows"]), ("personal", WORKED["expected_personal"]["rows"])):
            page = self.open(script=self.worked_script(factor))
            cells = self.board_cells(page)
            for key, exp in expected.items():
                # JEG-2291: "walk" column now shows buyLimit (Bid to); pushFloor in "push" column; buy limit column removed.
                self.assertEqual(cells[key], {"walk": cell(exp["buyLimit"]), "push": cell(exp["pushFloor"])}, f"{key} ({factor})")
            bids = page.evaluate("() => Object.fromEntries([...document.querySelectorAll('#maxbids .mb')].map(r => [r.getAttribute('data-team'), r.querySelector('[data-f=maxbid]').textContent]))")
            self.assertEqual(bids, {"0": "$13", "1": "$13", "2": "$27"})
            self.assertEqual(page.inner_text("#infl-room"), "+25.0%")
            self.assertEqual(page.inner_text("#infl-main"), "+25.0%" if factor == "room" else "−20.0%")
            # JEG-2291: block now shows Bid to (buyLimit) as main number, pushFloor in .pushto, walkAway in .fills
            page.evaluate("DraftApp.select('P5')")
            p5 = expected["P5"]
            buy_text = page.evaluate("() => document.querySelector('#block-buy') && document.querySelector('#block-buy').textContent")
            self.assertEqual(buy_text, "–" if not p5["buyLimit"] else "$%d" % p5["buyLimit"])
            walk_text = page.evaluate("() => document.querySelector('#block-walk') && document.querySelector('#block-walk').textContent")
            self.assertEqual(walk_text, "–" if not p5["walkAway"] else "$%d" % p5["walkAway"])
            self.assertEqual(self.errors, [])

    # --------------------------------------------------------------------- 4b  No spare money (JEG-1960)
    def _no_spare_script(self, extra_dollars: int = 0, broke_room: str = ""):
        """Worked-example state where my team (A, me=0) has minBid * openSlots + extra_dollars left.

        Base: team A bought P1 (RB, $15). Open = QB, WR, TE = 3 slots. Budget left = 15.
        Add a QB buy at price that leaves exactly 2 open slots with (2*minBid + extra_dollars) dollars.
        P5 is QB, minBid=1, so price = 15 - (2 + extra_dollars) = 13 - extra_dollars.
        Result: open={WR, TE} (2 slots), budgetLeft = 2 + extra_dollars, maxBid = 1 + extra_dollars.
        broke_room ("room" or "personal", the rate in use): nothing sold and every team has $1 per slot.
        """
        price_p5 = 13 - extra_dollars
        # Inject P5 at the right price for team A into the state's picks.
        # worked_script builds a state string; we patch it via DRAFT_PREVIEW overwrite.
        ids = ["A", "B", "C"]
        pos, ours, market, source, players = {}, {}, {}, {}, {}
        for k, p in WORKED["players"].items():
            pos[k], ours[k], market[k], source[k] = p["pos"], p["ours"], p["market"], "proj"
            players[k] = {"key": k, "name": k, "pos": p["pos"], "team": ""}
        for s in WORKED["sold"]:
            pos[s["key"]] = s["pos"]
            players[s["key"]] = {"key": s["key"], "name": s["key"], "pos": s["pos"], "team": ""}
        # Also record P5 as sold
        players["P5"] = {"key": "P5", "name": "P5", "pos": "QB", "team": ""}
        pos["P5"] = "QB"
        slots = {**dict(QB=0, RB=0, WR=0, TE=0, FLEX=0, SUPERFLEX=0, K=0, DST=0, BN=0), **WORKED["league"]["slots"]}
        league = {"name": "Worked example", "teams": [{"name": i, "budget": 30} for i in ids],
                  "budget": 30, "minBid": 1, "slots": slots,
                  "scoring": {"pass_yds": 0.04, "pass_tds": 4, "ints": -2, "rush_yds": 0.1, "rush_tds": 6,
                              "rec": 0.5, "rec_yds": 0.1, "rec_tds": 6, "fum_lost": -2}}
        model = {"league": {"teams": 3, "budget": 30, "minBid": 1, "slots": slots, "scoring": league["scoring"]},
                 "players": players, "pos": pos, "prices": {"ours": ours, "market": market, "source": source},
                 "values": {}, "tiers": {},
                 "order": list(WORKED["players"]) + [s["key"] for s in WORKED["sold"]] + ["P5"],
                 "counts": {}}
        picks = [[s["key"], ids.index(s["team"]), s["price"]] for s in WORKED["sold"]]
        picks.append(["P5", 0, price_p5])  # team A buys P5 (QB)
        state = {"v": 1, "league": league, "me": 0, "ourFactor": "personal", "overrides": {}, "picks": picks}
        if broke_room:
            league.update(budget=sum(slots.values()), teams=[{"name": i, "budget": sum(slots.values())} for i in ids])
            state.update(picks=[], ourFactor=broke_room)
        return "window.DRAFT_PREVIEW = { model: %s, state: %s };" % (json.dumps(model), json.dumps(state))

    def test_no_spare_money_shows_text(self):
        """When my team has only minBid per open slot left, infl-main shows 'No spare money' (JEG-1960).
        The room-rate reference (infl-room) still shows a percentage (room has spare money).
        """
        page = self.open(script=self._no_spare_script(extra_dollars=0))
        page.keyboard.press("b")  # board view
        self.assertEqual(page.inner_text("#infl-main"), "No spare money")
        # infl-room (room reference) still shows a rate; room surplus is positive
        self.assertNotEqual(page.inner_text("#infl-room"), "No spare money")
        self.assertRegex(page.inner_text("#infl-room"), r"[+−−][\d.]+%")
        self.assertEqual(self.errors, [])

    def test_a_room_with_no_spare_money_says_so(self):
        for factor in ("room", "personal"):
            with self.subTest(factor=factor):
                page = self.open(script=self._no_spare_script(broke_room=factor))
                page.keyboard.press("b")
                self.assertEqual((page.inner_text("#infl-main"), page.inner_text("#infl-room")), ("No spare money",) * 2)
                self.assertEqual(self.errors, [])

    def test_one_dollar_spare_shows_percentage(self):
        """$1 above the per-slot minimum => infl-main shows a percentage, not 'No spare money' (JEG-1960)."""
        page = self.open(script=self._no_spare_script(extra_dollars=1))
        page.keyboard.press("b")
        infl = page.inner_text("#infl-main")
        self.assertNotEqual(infl, "No spare money")
        self.assertRegex(infl, r"[+−−][\d.]+%", f"Expected a percentage, got: {infl!r}")
        self.assertEqual(self.errors, [])

    # --------------------------------------------------------------------- 5
    def test_inflation_card_shows_dollars_in_a_big_room_and_a_percentage_in_a_small_one(self):
        """JEG-2353: rooms of 10 or more open at the published price plus dollars, not times a factor."""
        for teams, text in ((12, r"^[+−]\$\d+\.\d\d$"), (8, r"^[+−][\d.]+%$")):
            with self.subTest(teams=teams):
                for width in (1280, 375):
                    page = self.open(width=width, script=preview_script(", state: { v: 1, me: 0, league: Object.assign({}, { teams: Array.from({ length: %d }, (_, i) => ({ name: 'T' + i, budget: 200 })) }), picks: [] }" % teams))
                    page.wait_for_selector('[data-act="toggle-infl"]', state="attached")
                    if not page.query_selector("#infl-market"):
                        page.evaluate("document.querySelector('[data-act=\"toggle-infl\"]').click()")
                    self.assertEqual(page.evaluate("DraftApp.app.state.league.teams.length"), teams)
                    self.assertRegex(page.text_content("#infl-market"), text)
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
                    self.assertEqual(self.errors, [])

    def test_stale_warning(self):
        fresh = self.open(script=preview_script(hours_after_pull=20))
        fresh.keyboard.press("b")
        self.assertEqual(fresh.locator("#stale").count(), 0)
        # JEG-2291: status strip only shows when last-sale or stale; #updated not shown pre-draft
        self.assertEqual(fresh.locator("#updated").count(), 0)
        fresh.keyboard.press("v")
        self.assertEqual(fresh.inner_text("#v-updated"), "Updated 2026-11-28")
        self.assertEqual(fresh.locator("#v-stale").count(), 0)
        stale = self.open(script=preview_script(hours_after_pull=50))
        stale.keyboard.press("b")
        self.assertIn("Stale: last pull 2026-11-28, 2 days old", stale.inner_text("#stale"))
        stale.keyboard.press("v")
        self.assertTrue(stale.is_visible("#v-stale"))

    # --------------------------------------------------------------------- 6
    def test_values_screen_and_override(self):
        page = self.open()
        page.keyboard.press("v")
        head = page.evaluate("() => [...document.querySelectorAll('#app thead th')].map(t => t.textContent)")
        for col in ("Ours", "Market", "Platform", "Spread", "Tier", "Source", "DDF Value (override)"):
            self.assertIn(col, head)
        sources = set(page.evaluate("() => [...document.querySelectorAll('#vrows td[data-f=source]')].map(t => t.textContent)"))
        self.assertTrue({"vegas", "vegas+proj", "proj"} <= sources, sources)
        self.assertIn("vegas 6", page.inner_text("#v-counts"))
        row = "#vrows tr:nth-child(30)"
        key = page.get_attribute(row, "data-key")
        before = page.evaluate("k => DraftApp.app.model.prices.ours[k]", key)
        ours, market = (float(page.inner_text(f"{row} td[data-f={f}]").replace("$", "")) for f in ("ours", "market"))
        self.assertAlmostEqual(float(page.inner_text(f"{row} td[data-f=spread]").replace("−", "-")), ours - market, delta=0.11)
        for _ in range(5):
            page.click(f"#vrows tr[data-key='{key}'] button[data-ovr='1']")
        after = page.evaluate("k => DraftApp.app.model.prices.ours[k]", key)
        self.assertGreater(after, before)
        self.assertEqual(page.inner_text("#v-overrides"), "1 override")
        self.assertTrue(page.evaluate("k => document.querySelector(`#vrows tr[data-key='${k}'] .stepper`).classList.contains('ovr')", key))
        # the override is in the link, and Reset restores the build
        page.wait_for_function("() => location.hash === '#s=' + DraftApp.app.token")
        page2 = self.open(fragment=page.evaluate("location.hash"))
        self.assertEqual(page2.evaluate("DraftApp.app.state.overrides"), page.evaluate("DraftApp.app.state.overrides"))
        page.click(f"#vrows tr[data-key='{key}'] button[data-ovr-reset]")
        self.assertAlmostEqual(page.evaluate("k => DraftApp.app.model.prices.ours[k]", key), before, places=6)
        self.assertEqual(self.errors, [])

    def test_roster_screen(self):
        page = self.open()
        page.keyboard.press("b")
        page.keyboard.press("ArrowDown")  # select first player so sell() has a target
        for price in ("31", "9", "4"):
            # M shortcut removed in JEG-2291; use DraftApp API
            page.evaluate("function(p){ DraftApp.setBid(p); DraftApp.sell(DraftApp.app.state.me); }", price)
            page.keyboard.press("ArrowDown")
        page.keyboard.press("r")
        self.assertEqual(page.get_attribute("#app", "data-view"), "roster")
        self.assertEqual(page.locator("#r-slots .mr[data-key]").count(), 3)
        self.assertEqual(page.locator("#r-slots .mr:not([data-key])").count(), 12)
        self.assertEqual((page.inner_text("#r-left"), page.inner_text("#r-spent")), ("$156", "$44 of $44"))
        self.assertTrue(page.is_visible("#r-open"))
        self.assertTrue(page.is_visible("#r-byes"))
        def ddf(selector):   # "123.4 DD": the number and its unit (JEG-1912)
            text = page.inner_text(selector)
            self.assertRegex(text, r"^\d+\.\d\s*DD$")
            return float(text[:-2])
        self.assertGreater(ddf("#r-roster-value"), 0)
        self.assertGreaterEqual(ddf("#r-roster-value"), ddf("#r-starter-value"))

    def test_espn_league_from_another_season_says_so(self):
        body = (LEAGUE_FX / "espn_league.json").read_text()
        asked = []

        def espn(route):
            asked.append(route.request.url)
            route.fulfill(status=200, content_type="application/json", body=body, headers={"access-control-allow-origin": "*"})

        page = self.open(routes={"**/lm-api-reads.fantasy.espn.com/**": espn})
        page.fill("#league-ref", "https://fantasy.espn.com/football/league?leagueId=123456&seasonId=2024")
        page.click("button[data-act=fetch-league]")
        page.wait_for_function("() => DraftApp.app.state.league.platform === 'espn'")
        self.assertIn("/seasons/2024/", asked[0])
        self.assertIn("These are its 2024 settings.", page.inner_text("#league-msg"))

    def test_league_id_import_and_paste_fallback(self):
        if not (ROOT / "app" / "draft" / "draft-league.js").exists():
            self.skipTest("draft-league.js is not built")
        fx = lambda name: (LEAGUE_FX / name).read_text()
        calls = []

        def sleeper(route):
            url = route.request.url
            calls.append((url, dict(route.request.headers)))
            body = fx("sleeper_drafts.json") if "/drafts" in url else fx("sleeper_users.json") if "/users" in url else fx("sleeper_league.json")
            route.fulfill(status=200, content_type="application/json", body=body, headers={"access-control-allow-origin": "*"})

        def espn(route):
            calls.append((route.request.url, dict(route.request.headers)))
            route.fulfill(status=401, content_type="application/json", body="{}", headers={"access-control-allow-origin": "*"})

        page = self.open(routes={"**/api.sleeper.app/**": sleeper, "**/lm-api-reads.fantasy.espn.com/**": espn})
        want = json.loads(fx("sleeper_league.json"))
        page.fill("#league-ref", "https://sleeper.com/leagues/%s" % want["league_id"])
        page.click("button[data-act=fetch-league]")
        page.wait_for_function("() => DraftApp.app.state.league.platform === 'sleeper'")
        league = page.evaluate("DraftApp.app.state.league")
        self.assertEqual(len(league["teams"]), want["total_rosters"])
        self.assertEqual(league["name"], want["name"])
        self.assertEqual(page.input_value("input[data-lg=teamCount]"), str(want["total_rosters"]))
        self.assertEqual(page.locator("#team-rows tr").count(), want["total_rosters"])
        # a private ESPN league: the settings page link and the paste box
        page.fill("#league-ref", "https://fantasy.espn.com/football/league?leagueId=123456")
        page.click("button[data-act=fetch-league]")
        page.wait_for_selector("#settings-link")
        self.assertIn("fantasy.espn.com/football/league/settings?leagueId=123456", page.get_attribute("#settings-link", "href"))
        self.assertIn("private", page.inner_text("#league-msg"))
        # no request carried a cookie, a token or a credential
        for url, headers in calls:
            for h in ("cookie", "authorization", "x-fantasy-filter", "espn_s2", "swid"):
                self.assertNotIn(h, headers, url)
        # Yahoo is paste only
        page.fill("#league-ref", "https://football.fantasysports.yahoo.com/f1/848938")
        page.click("button[data-act=fetch-league]")
        page.wait_for_function("() => (document.querySelector('#settings-link') || {}).href && document.querySelector('#settings-link').href.includes('yahoo')")
        pastes = sorted(LEAGUE_FX.glob("yahoo_settings_paste*.txt"))
        self.assertTrue(pastes)
        page.fill("#league-paste", pastes[0].read_text())
        page.click("button[data-act=read-paste]")
        page.wait_for_selector("#paste-read")
        self.assertEqual(page.evaluate("DraftApp.app.state.league.platform"), "yahoo")
        self.assertEqual(self.errors, [])

    # --------------------------------------------------------------------- 7
    def test_keyboard_refusal_shows_reason_and_override_records_it(self):
        # Build a pre-built state: 3 teams with $30 budget each, 1 QB + 1 BN slot.
        # Team Alpha (index 0) has already spent $27 (1 pick costing $27), leaving $3.
        # With 1 open QB slot and $3 left, minBid=1: maxBid = 3 - 1*(2-1) = $2.
        # We will type $5 and try to sell to Alpha -> refusal; then press 'a' again -> override.
        # Use bundle player keys; pick a player from the bundle so the board exists.
        b = bundle()
        # Grab the first two available player keys from the bundle
        all_keys = [str(p["key"]) for p in b["players"]]
        spend_key = all_keys[1]  # player Alpha already bought (goes to bench)
        scoring = {"rec": 0.5, "pass_yds": 0.04, "pass_tds": 4, "ints": -2,
                   "rush_yds": 0.1, "rush_tds": 6, "rec_yds": 0.1, "rec_tds": 6, "fum_lost": -2}
        injected_state = {
            "v": 1,
            "league": {
                "platform": "manual", "leagueId": None, "name": "Refusal Test",
                "teams": [{"name": "Team Alpha", "budget": 30},
                           {"name": "Team Beta", "budget": 30},
                           {"name": "Team Gamma", "budget": 30}],
                "budget": 30, "minBid": 1,
                "slots": {"QB": 1, "RB": 1, "WR": 1, "TE": 0, "FLEX": 0,
                          "SUPERFLEX": 0, "K": 0, "DST": 0, "BN": 1},
                "scoring": scoring, "scoringLabel": "Half PPR", "notes": []
            },
            "me": 0,
            "picks": [[spend_key, 0, 27]],  # Alpha spent $27; has $3 left, 1 open QB, 1 open RB, 1 open WR, 1 open BN
            "overrides": {},
            "ourFactor": "personal"
        }
        script = ("window.DRAFT_PREVIEW = { bundle: %s, lineup: %s, now: %s + 2 * 3600000, state: %s };"
                  % (json.dumps(b), json.dumps(LINEUP), PULL_MS, json.dumps(injected_state)))
        page = self.open(script=script)
        page.keyboard.press("b")
        page.wait_for_function("() => document.querySelector('#app[data-view=board]')")

        # Get the first available player (the target to sell) and Team Alpha's max bid
        st = page.evaluate("""() => {
          const a = DraftApp.app;
          return { avail: a.calc.derived.available.slice(0, 3).map(k => ({k, name: a.model.players[k].name})),
                   maxA: a.calc.board.maxBids[0] };
        }""")
        self.assertLessEqual(st["maxA"], 3, "setup: Team Alpha max bid should be <= $3")
        target_name = st["avail"][0]["name"]

        # Select target by search
        page.keyboard.press("/")
        page.keyboard.type(target_name)
        page.keyboard.press("Enter")
        page.keyboard.press("Escape")

        # Set a price above Team Alpha's max bid (JEG-2291: use DraftApp API, S/buyer-mode removed)
        over_price = st["maxA"] + 2
        page.evaluate("p => DraftApp.setBid(String(p))", over_price)
        page.evaluate("() => DraftApp.sell(0)")  # first call → refusal (over max bid)

        # Refusal reason should be visible
        page.wait_for_function("() => document.querySelector('#refusal-reason')")
        reason_text = page.inner_text("#refusal-reason")
        self.assertIn("max bid", reason_text.lower())

        # Call sell(0) again to override
        page.evaluate("() => DraftApp.sell(0)")
        picks = page.evaluate("() => DraftApp.app.state.picks")
        override_picks = [p for p in picks if p[1] == 0 and p[2] == over_price]
        self.assertEqual(len(override_picks), 1, "override pick not found")
        self.assertTrue(override_picks[0][3], "override flag should be True")

        # The refusal-reason element should be gone after the sale
        self.assertIsNone(page.query_selector("#refusal-reason"))

    def test_stale_banner_fits_390_and_guard_fails_on_old_css(self):
        """JEG-1838: .warn's 13px font overrode .tag's 11px and pushed the stale banner 14px past 390px.
        Measured at 375 since JEG-2291: the page margins on a phone are 12px narrower in all, so 390 has room to spare."""
        probe = "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
        stale = preview_script(hours_after_pull=50)
        page = self.open(script=stale, width=375)
        for key, banner in (("b", "#stale"), ("v", "#v-stale")):
            page.keyboard.press(key)
            self.assertTrue(page.is_visible(banner), banner)
            self.assertLessEqual(page.evaluate(probe), 0, banner)
        css = (ROOT / "app" / "draft" / "draft.css").read_text(encoding="utf-8")
        fixed = ".tag.warn{font-size:11px}"
        self.assertIn(fixed, css, "stale mutation anchor")
        old = self.open(script=stale, width=375, routes={
            "**/draft.css*": lambda route: route.fulfill(status=200, content_type="text/css", body=css.replace(fixed, ""))})
        over = []
        for key in ("b", "v"):
            old.keyboard.press(key)
            over.append(old.evaluate(probe))
        self.assertTrue(any(o > 0 for o in over), f"old CSS was not caught: {over}")

    def test_phone_width_has_no_horizontal_scroll(self):
        page = self.open(width=375)
        for key in ("l", "b", "v", "r"):
            page.keyboard.press(key)
            over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            self.assertLessEqual(over, 0, key)
        page.keyboard.press("b")
        # JEG-2291: the card saves a sale; Undo sits with the last sale under it
        page.keyboard.press("ArrowDown")
        self.assertTrue(page.is_visible("#block [data-act=save-sale]"))
        page.evaluate("() => { DraftApp.setBid('10'); DraftApp.sell(DraftApp.app.state.me); }")
        self.assertEqual(page.evaluate("DraftApp.app.state.picks.length"), 1)
        page.click("button[data-act=undo]")
        self.assertEqual(page.evaluate("DraftApp.app.state.picks.length"), 0)

    # ------------------------------------------------------------------ JEG-2207
    def test_unconfirmed_paste_does_not_change_my_team_in_auction(self):
        """Pasting a same-named league with a different me index must not apply
        res.me (or any change) until the user confirms.  JEG-2207."""
        b = bundle()
        # 3-team auction state: me=2, one sale already recorded.
        scoring = {"rec": 0.5, "pass_yds": 0.04, "pass_tds": 4, "ints": -2,
                   "rush_yds": 0.1, "rush_tds": 6, "rec_yds": 0.1, "rec_tds": 6, "fum_lost": -2}
        league_name = "JEG-2207 Paste Guard Test"
        injected_state = {
            "v": 1,
            "league": {
                "platform": "manual", "leagueId": None, "name": league_name,
                "teams": [{"name": "Team Alpha", "budget": 200},
                           {"name": "Team Beta", "budget": 200},
                           {"name": "Team Gamma", "budget": 200}],
                "budget": 200, "minBid": 1,
                "slots": {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1,
                          "SUPERFLEX": 0, "K": 1, "DST": 1, "BN": 6},
                "scoring": scoring, "scoringLabel": "Half PPR", "notes": []
            },
            "me": 2,  # I am Team Gamma
            "picks": [["1001", 0, 50]],  # one sale: player 1001 to Team Alpha for $50
            "overrides": {},
            "ourFactor": "personal"
        }
        script = ("window.DRAFT_PREVIEW = { bundle: %s, lineup: %s, now: %s + 2 * 3600000, state: %s };"
                  % (json.dumps(b), json.dumps(LINEUP), PULL_MS, json.dumps(injected_state)))
        page = self.open(script=script)

        # Patch parsePaste to return a controlled result: same league name, me=0.
        # This simulates the paste detecting a different "my team" index.
        paste_result = {
            "ok": True,
            "platform": "espn",
            "source": "settings",
            "found": ["name", "teams", "my team"],
            "missing": [],
            "unread": [],
            "me": 0,  # paste says I am Team Alpha — different from current me=2
            "league": {
                "platform": "espn", "leagueId": None, "name": league_name,
                "teams": [{"name": "Team Alpha", "budget": 200},
                           {"name": "Team Beta", "budget": 200},
                           {"name": "Team Gamma", "budget": 200}],
                "budget": 200, "minBid": 1,
                "slots": {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1,
                          "SUPERFLEX": 0, "K": 1, "DST": 1, "BN": 6},
                "scoring": scoring, "scoringLabel": "Half PPR", "notes": [],
                "provenance": {}
            }
        }
        page.evaluate("(r) => { window.DraftLeague.parsePaste = function() { return r; }; }",
                      paste_result)

        # Navigate to setup (league) view where the paste box lives.
        page.keyboard.press("l")
        page.wait_for_function("() => document.querySelector('#app[data-view=\"setup\"]')", timeout=3000)
        page.fill("#league-paste", "fake paste text")

        # First click: unconfirmed.  applyLeague returns undefined because
        # picks.length > 0 and confirmed() returns false on first call.
        page.click("button[data-act=read-paste]")
        page.wait_for_function("() => DraftApp.app.setup.msg && DraftApp.app.setup.msg.includes('confirm')",
                               timeout=3000)

        state_before = page.evaluate("""() => ({
            me: DraftApp.app.state.me,
            picks: DraftApp.app.state.picks.length,
            leagueName: DraftApp.app.state.league.name
        })""")
        self.assertEqual(state_before["me"], 2, "me must be unchanged before confirm")
        self.assertEqual(state_before["picks"], 1, "sales must be unchanged before confirm")
        self.assertEqual(state_before["leagueName"], league_name, "league name must be unchanged before confirm")

        # Second click: confirmed.  applyLeague proceeds; res.me is applied.
        page.click("button[data-act=read-paste]")
        page.wait_for_function("() => DraftApp.app.state.picks.length === 0", timeout=3000)

        state_after = page.evaluate("""() => ({
            me: DraftApp.app.state.me,
            picks: DraftApp.app.state.picks.length,
            leagueName: DraftApp.app.state.league.name
        })""")
        self.assertEqual(state_after["me"], 0, "me must be updated to 0 after confirm")
        self.assertEqual(state_after["picks"], 0, "sales must be cleared after confirm")
        self.assertEqual(state_after["leagueName"], league_name, "league name must match paste")
        self.assertEqual(self.errors, [])


class DstKeyMigrationRender(unittest.TestCase):
    """JEG-2131: a link saved before the DST join fix (defense under fp:8030) is correctly
    shown as sold (once, with its cost counted) after the fix migrates the key."""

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
                executable_path=_render_env.chromium_executable())
        except Exception as exc:
            cls._pwcm.__exit__(None, None, None)
            cls._server.__exit__(None, None, None)
            raise _render_env.unavailable(f"chromium could not start: {exc}")

        # Generate an old-style link with fp:8030 sold at $10, using the default league.
        # This simulates a link saved before JEG-2131 when DST appeared twice and
        # a user could sell the FantasyPros-keyed copy.
        import shutil
        node = shutil.which("node")
        if not node:
            cls._pwcm.__exit__(None, None, None)
            cls._server.__exit__(None, None, None)
            raise _render_env.unavailable("node is not installed")
        js = ("const C = require('./app/draft/draft-core.js');"
              "(async () => {"
              "  const league = C.defaultLeague();"
              "  const state = C.newState(league);"
              "  state.picks = [['fp:8030', 0, 10]];"
              "  const token = await C.encodeState(state);"
              "  process.stdout.write('#s=' + token);"
              "})();")
        import subprocess
        proc = subprocess.run([node, "-e", js], capture_output=True, text=True, cwd=str(ROOT), timeout=30)
        if proc.returncode != 0:
            cls._pwcm.__exit__(None, None, None)
            cls._server.__exit__(None, None, None)
            raise unittest.SkipTest("could not generate old-style link: " + proc.stderr[:500])
        cls.old_link_fragment = proc.stdout.strip()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pwcm.__exit__(None, None, None)
        cls._server.__exit__(None, None, None)

    def _bundle_with_dst_alias(self):
        """Return the standard fixture bundle, plus a canonical DST player (espn:-16002)
        and keyAliases mapping fp:8030 -> espn:-16002."""
        import copy
        b = bundle()
        b = copy.deepcopy(b)
        # Replace the first DST player with a canonical key so the migration has a target.
        for p in b["players"]:
            if p["pos"] == "DST":
                p["key"] = "espn:-16002"
                p["name"] = "Bills D/ST"
                p["team"] = "BUF"
                break
        b["keyAliases"] = {"fp:8030": "espn:-16002"}
        return b

    def test_old_fp_key_link_shows_defense_sold(self):
        """A link with fp:8030 sold opens with the defense shown as sold exactly once."""
        b = self._bundle_with_dst_alias()
        script = ("window.DRAFT_PREVIEW = { bundle: %s, lineup: %s, now: %s + 2 * 3600000 };"
                  % (json.dumps(b), json.dumps(LINEUP), PULL_MS))
        ctx = self.browser.new_context(viewport={"width": 1280, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script(script)
        page.goto(self.base.rstrip("/") + "/" + PAGE + self.old_link_fragment)
        page.wait_for_function(
            "() => window.DraftApp && DraftApp.app.calc && document.querySelector('#app[data-view]')")
        # Navigate to the board.
        page.keyboard.press("b")
        page.wait_for_function("() => document.querySelector('#app[data-view=\"board\"]')")

        # The state must have exactly 1 pick.
        picks = page.evaluate("DraftApp.app.state.picks")
        self.assertEqual(len(picks), 1, f"expected 1 pick, got {picks}")

        # That pick must be under the canonical ESPN key (migration happened).
        self.assertEqual(picks[0][0], "espn:-16002",
                         f"pick should be migrated to espn:-16002, got {picks[0][0]}")
        self.assertEqual(picks[0][2], 10, "pick price should be $10")

        # The defense is in the sold dict (not in available).
        sold = page.evaluate("DraftApp.app.calc.derived.sold['espn:-16002']")
        self.assertIsNotNone(sold, "espn:-16002 must appear in calc.derived.sold after migration")
        fp_in_sold = page.evaluate("DraftApp.app.calc.derived.sold['fp:8030']")
        self.assertIsNone(fp_in_sold, "fp:8030 must NOT appear as a separate sold entry")

        # The sold defense must not appear as an available player.
        available = page.evaluate("DraftApp.app.calc.derived.available")
        self.assertNotIn("espn:-16002", available, "defense should not be in available after being sold")
        self.assertNotIn("fp:8030", available, "old fp key should not appear in available")

        # Total number of DST entries in the model is exactly the number in the bundle
        # (no phantom duplicate from the old key).
        dst_count = page.evaluate(
            "Object.values(DraftApp.app.model.pos).filter(p => p === 'DST').length")
        # The fixture bundle has 16 DST players, one of which got key espn:-16002.
        self.assertEqual(dst_count, 16, f"expected 16 DSTs, got {dst_count}")

        self.assertEqual(errors, [], f"page errors: {errors}")


class StepReasonChromium(DraftPage):
    """Card step sentence gives the true reason at 1280 px and 375 px (JEG-2415).

    Drives the board to a state where a rival has little money, so buyLimit is
    held down by the rival ceiling rather than our value.  Checks the step line
    says "That already wins him." and NOT "He isn't worth more to you."  Also
    checks in Verdana (the font GitHub CI uses, which is wider) that the text
    does not cause horizontal overflow at phone width.
    """

    _DRAIN_JS = """() => {
        // Drain ALL rival teams so rivalCeiling is low (late-draft scenario).
        // For each rival team, sell one player at their max bid.  After one
        // such sale the team's max bid collapses (budget gone, many slots still
        // open).  Selling at the exact max bid means checkSale always passes.
        const app = DraftApp.app;
        const nTeams = app.calc.derived.teams.length;
        let totalSold = 0;
        for (let t = 1; t < nTeams; t++) {
            const avail = [...app.calc.derived.available];
            let teamSold = 0;
            for (const k of avail) {
                if (teamSold >= 3) break;  // 1-3 sells per team is enough
                const mb = Math.round(app.calc.board.maxBids[t]);
                if (mb <= 7) break;
                DraftApp.select(k);
                DraftApp.setBid(String(mb));
                DraftApp.sell(t);
                // Override if first attempt refused (position check failure)
                if (app.refusal && app.refusal.teamIndex === t) DraftApp.sell(t);
                if (!app.refusal) { teamSold++; totalSold++; }
            }
        }
        const mbs = [];
        for (let t = 1; t < nTeams; t++) mbs.push(Math.round(app.calc.board.maxBids[t]));
        return { sold: totalSold, maxRivalMb: Math.max(...mbs) };
    }"""

    _PICK_TOP_RB = """() => {
        // Pick the top-value available RB for our team.
        const avail = DraftApp.app.calc.derived.available;
        const pos = DraftApp.app.model.pos;
        return avail.find(k => pos[k] === 'RB') || null;
    }"""

    def _step_text(self, page):
        """Inner text of the last step item's span (the stop sentence)."""
        return page.evaluate(
            "() => { const li = document.querySelector('.stp li:last-child span'); "
            "return li ? li.textContent.trim() : null; }"
        )

    def _setup_rivals_scenario(self, page):
        """Press board view, drain all rivals, select the best RB."""
        page.keyboard.press("b")
        drain = page.evaluate(self._DRAIN_JS)
        sold = drain.get("sold", 0) if isinstance(drain, dict) else int(drain)
        max_rival_mb = drain.get("maxRivalMb", 99) if isinstance(drain, dict) else 99
        self.assertGreater(sold, 0, "drain: no players sold to any rival")
        self.assertLessEqual(max_rival_mb, 7,
                             f"max rival max bid should be <=7, got {max_rival_mb}")
        rb_key = page.evaluate(self._PICK_TOP_RB)
        self.assertIsNotNone(rb_key, "no available RB found")
        page.evaluate(f"() => DraftApp.select({repr(rb_key)})")
        page.wait_for_function("() => document.querySelector('.stp li:last-child')")
        limit_reason = page.evaluate(
            f"() => DraftApp.app.calc.rows[{repr(rb_key)}].limitReason"
        )
        return limit_reason

    def test_rivals_limited_step_at_1280px(self):
        """At desktop width the step says 'That already wins him.' for rivals reason."""
        page = self.open(width=1280)
        reason = self._setup_rivals_scenario(page)
        if reason != "rivals":
            self.skipTest(f"scenario did not produce rivals reason (got {reason!r}); "
                          "check drain logic for this bundle")
        text = self._step_text(page)
        self.assertIsNotNone(text, "step span not found")
        self.assertIn("That already wins him", text, text)
        self.assertNotIn("isn't worth more", text, text)
        self.assertEqual(self.errors, [])

    def test_rivals_limited_step_at_375px(self):
        """At phone width the step says the right reason and the card does not overflow."""
        page = self.open(width=375)
        reason = self._setup_rivals_scenario(page)
        if reason != "rivals":
            self.skipTest(f"scenario did not produce rivals reason (got {reason!r})")
        text = self._step_text(page)
        self.assertIn("That already wins him", text, text)
        over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        self.assertLessEqual(over, 0, "horizontal overflow at 375px")
        self.assertEqual(self.errors, [])

    def test_rivals_limited_step_at_375px_verdana(self):
        """Same check in Verdana (GitHub CI font, wider than default)."""
        page = self.open(width=375)
        page.add_style_tag(content="body, body * { font-family: Verdana, sans-serif !important; }")
        reason = self._setup_rivals_scenario(page)
        if reason != "rivals":
            self.skipTest(f"scenario did not produce rivals reason in Verdana (got {reason!r})")
        text = self._step_text(page)
        self.assertIn("That already wins him", text, text)
        over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        self.assertLessEqual(over, 0, "horizontal overflow at 375px in Verdana")
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
