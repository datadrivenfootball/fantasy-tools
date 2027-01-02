"""JEG-2200: the throw-in that evens out a 2-for-1 is never a player on IR or taxi, for either team.

A player on IR holds no roster spot, so sending one makes no room for the extra player who arrives.

1. finder.js findTrades with opts.offSpot: the next cheapest bench player is added instead; a player on IR worth 0.0 everywhere
   (a throw-in by the finder's own rule) is no package's extra player either; one with a value is still offered; with nobody
   else on the bench the trade stays, marked unbalanced. Without offSpot, or an empty one, nothing changes (the connector and
   the league view pass none). The checks fail on builds with each rule broken.
2. find.html (1280 and 375 px) and team.html pass the league's IR and taxi players to every search.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_ddf_why import _launch
from tests.test_v2_finder_import import FINDER_JS, call
from tests.test_waiver_open_spots import IMPORTED, LEAGUE_READY, sized_league

CHARTS = ["usatoday", "fantasycalc", "fantasypros", "cbs"]


def row(key: str, ddf: float, chart: float) -> dict:
    return {"player_key": key, "name": key, "pos": "WR", "values": dict({"ddf_value": ddf}, **{c: chart for c in CHARTS})}


# one for two: I add; two for one: they add. *IR is the cheapest bench player, *Z is worth 0.0 everywhere.
MINE = [row("M1", 10, 20), row("M2", 6, 9), row("MIR", 0.2, 0.2), row("MZ", 0, 0), row("M4", 0.4, 0.4)]
THEIRS = [row("T1", 9, 8), row("T2", 8, 4), row("TIR", 0.2, 0.2), row("TZ", 0, 0), row("T4", 0.3, 0.3)]
OFF = ["MIR", "MZ", "TIR", "TZ"]
ID = lambda t: (tuple(r["player_key"] for r in t["give"]), tuple(r["player_key"] for r in t["receive"]))  # noqa: E731


def search(finder_js: Path, mine=MINE, theirs=THEIRS, **opts) -> list[dict]:
    shape = {"QB": 0, "RB": 0, "WR": 2, "TE": 0, "FLEX": 0, "SUPERFLEX": 0}
    sanity = {"shape": shape, "mine": mine, "theirs": theirs, "keepMine": False, "keepTheirs": False}
    return call(finder_js, "findTrades", mine, theirs, dict({"chartKeys": CHARTS, "maxSize": 2, "limit": 500, "sanity": sanity}, **opts))["trades"]


def added(trades: list[dict]) -> set[tuple[str, str]]:
    return {(a["side"], a["row"]["player_key"]) for t in trades for a in t.get("addedThrowIns") or []}


def check(finder_js: Path) -> list[str]:
    errors = []
    plain, off = search(finder_js), search(finder_js, offSpot=OFF)
    if not {("give", "MZ"), ("receive", "TZ")} <= added(plain):
        errors.append(f"without offSpot the cheapest bench players are added, on IR or not: {added(plain)}")
    if added(off) != {("give", "M4"), ("receive", "T4")}:
        errors.append(f"with offSpot each team adds its cheapest active bench player: {added(off)}")
    used = {k for t in off for side in ID(t) for k in side} | {r["player_key"] for t in off for side in ("give", "receive") for r in (t.get("throwIns") or {}).get(side, [])}
    if used & {"MZ", "TZ"}:
        errors.append(f"a 0.0 player on IR is still an extra player: {used & {'MZ', 'TZ'}}")
    if not {"MIR", "TIR"} <= used:
        errors.append("a player on IR who has a value can still be traded")
    if search(finder_js, offSpot=[]) != plain or search(finder_js, offSpot=["somebody else"]) != plain:
        errors.append("with nobody of these teams on IR the results must be the same")
    # nobody but IR players on my bench: the trade stays, nothing is added
    mine = [r for r in MINE if r["player_key"] != "M4"]
    left = [t for t in search(finder_js, mine=mine, offSpot=OFF) if len(t["give"]) < len(t["receive"])]
    if not left or not all(t.get("unbalanced") for t in left) or any(t.get("addedThrowIns") for t in left):
        errors.append("with only IR players on the bench the trade stays, marked unbalanced, with nobody added")
    return errors


MUTANTS = {
    "an IR player may be added": (" && !(offSpot && offSpot.has(String(r.player_key))));", ");"),
    "the search does not pass who is on IR": ("balanceShape, ourKey, keys, offSpot);", "balanceShape, ourKey, keys);"),
    "a 0.0 IR player is a package's extra player": ("=> !offSpot.size || !c.some(", "=> true || !c.some("),
    "every IR player is left out": (" && isZeroValue(rows[i], keys));", ");"),
}

# every search a page runs from here on: who it was told is on IR or taxi, and the throw-ins it lists
WATCH = r"""() => { const real = DDF.find.searchPartner, keys = ['ddf_value'].concat(DDF.find.context().gate); window.__seen = [];
  const zero = r => keys.every(k => Number.isFinite(r.values[k]) && Math.abs(r.values[k]) < 0.05);
  const pick = (res, off) => { const on = new Set(off); return res.trades.flatMap(t => (t.addedThrowIns || []).map(a => a.row).concat(t.give.concat(t.receive).filter(zero)))
    .filter(r => on.has(String(r.player_key))).length; };
  DDF.find.searchPartner = function (ctx, mine, theirs, opts) { const res = real.apply(this, arguments), off = DDF.find.offSpotKeys(DDF.league.current().teams);
    window.__seen.push({told: opts.offSpot || null, ir: pick(res, off), without: pick(real(ctx, mine, theirs, Object.assign({}, opts, {offSpot: null})), off)}); return res; }; }"""


class FindThrowInIrTest(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(check(FINDER_JS), [])

    def test_checks_fail_on_broken_builds(self):
        source = FINDER_JS.read_text(encoding="utf-8")
        for name, (old, new) in MUTANTS.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(source.count(old), 1, f"mutant {name!r} no longer applies")
                path = Path(tmp) / "finder.js"
                path.write_text(source.replace(old, new), encoding="utf-8")
                self.assertTrue(check(path), f"checks passed on a build with: {name}")


class FindThrowInIrPagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        cls.sync_playwright = staticmethod(sync_playwright)
        _render_env.ensure_built()

    def _page(self, browser, base, url, league, width=1280):
        from tests.test_team_engine_parity import seed_script
        page, errors = browser.new_page(viewport={"width": width, "height": 900}), []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(seed_script(league))
        page.goto(f"{base}/{url}", wait_until="domcontentloaded")
        page.wait_for_function(LEAGUE_READY, timeout=120000)
        page.wait_for_function("() => DDF.find && DDF.find.context()", timeout=120000)
        return page, errors

    def _search(self, page, partners):
        """The page's own search again, on another valuation, watched."""
        page.wait_for_function("() => document.querySelectorAll('[data-offer]').length > 0", timeout=120000)
        page.evaluate(WATCH)
        page.evaluate("s => { DDF.engine.apply(s); }", IMPORTED["importSettings"])
        page.select_option("#their-valuation", "DDF")
        page.wait_for_function("n => window.__seen.length >= n && !/^Searching/.test(document.getElementById('search-status').textContent) && document.querySelectorAll('[data-offer]').length > 0", arg=partners, timeout=120000)
        return page.evaluate("() => window.__seen")

    def test_pages_pass_who_is_on_ir(self):
        league = sized_league(13, {i: ["TAXI" if i % 3 == 1 else "IR"] for i in range(12)}, **IMPORTED)
        off = sorted(p["key"] for t in league["teams"] for p in t["players"] if p["slot"])
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for width in (1280, 375):
                    with self.subTest(page="find.html", width=width):
                        page, errors = self._page(browser, base, "find.html", league, width)
                        seen = self._search(page, 11)
                        self.assertGreater(sum(s["without"] for s in seen), 0, "this league would get a throw-in on IR")
                        self.assertEqual([s["told"] for s in seen], [off] * len(seen))
                        self.assertEqual(sum(s["ir"] for s in seen), 0)
                        self.assertFalse(page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 1"))
                        self.assertEqual(errors, [])
                        page.close()
                with self.subTest(page="team.html"):
                    page, errors = self._page(browser, base, "team.html", league)
                    page.evaluate(WATCH)
                    page.evaluate("async () => { const m = DDF.league.myTeam(); m.players = m.players.slice().reverse(); await DDFOpportunity.computeTeam(DDF.league.current(), m); }")
                    seen = page.evaluate("() => window.__seen")
                    self.assertGreaterEqual(len(seen), 11)
                    self.assertEqual([s["told"] for s in seen], [off] * len(seen))
                    self.assertEqual(sum(s["ir"] for s in seen), 0)
                    self.assertEqual(errors, [])
                    page.close()
            finally:
                browser.close()

    def test_card_when_only_ir_players_are_left_on_the_bench(self):
        """My whole bench is on IR: a trade that brings me more players names nobody to add and says so in the page's own words."""
        league = sized_league(13, **IMPORTED)
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, _ = self._page(browser, base, "find.html", league)
                page.evaluate("s => { DDF.engine.apply(s); DDF.league.refresh(); }", league["importSettings"])
                bench = page.evaluate("() => TradeValueFinder.lineupValue(DDF.find.rowsOf(DDF.league.myTeam()), DDF.find.context().shape, 'ddf_value').bench.map(r => String(r.player_key))")
                page.close()
                self.assertTrue(bench)
                league = json.loads(json.dumps(league))
                for p in league["teams"][0]["players"]:
                    p["slot"] = "IR" if p["key"] in bench else ""
                for width in (1280, 375):
                    with self.subTest(width=width):
                        page, errors = self._page(browser, base, "find.html", league, width)
                        self._search(page, 11)
                        page.evaluate("() => document.querySelector('[data-page-size=\"200\"]').click()")
                        cards = page.evaluate("""() => [...document.querySelectorAll('[data-offer]')].map(c => [c.dataset.give.split(','), c.dataset.receive.split(','),
                          /Uneven player counts: the team getting more players has not enough bench players left to add\\./.test(c.textContent), /\\(you add\\)/.test(c.textContent)])""")
                        more = [c for c in cards if len(c[1]) > len(c[0])]
                        self.assertTrue(more, "no card brings me more players than I send")
                        self.assertTrue(all(c[2] for c in more))
                        self.assertFalse(any(c[3] for c in cards))
                        self.assertEqual(errors, [])
                        page.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
