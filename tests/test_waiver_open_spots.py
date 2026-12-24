"""JEG-1759: waiver pickups on a full roster name a drop, and a filter that lists nothing is loosened.

Jeremy, 2026-11-30: "in the leagues I'm entering, the rosters are full. Why does this show up?" (every pickup card read
"Nobody (open roster spot)"), and "When this is going to show 0, then loosen the criteria."

Cause: open spots were the settings' roster size (the 16-spot standard roster when a paste shows no lineup labels) less the
evaluated rows, which leave out the kicker and defense lines a paste keeps in team.unmatched. A 15-player Yahoo roster read
as 13 rows against 16 spots showed 3 open spots.

What we guard:
- DDF.find.openSpots: every line a team holds counts (unmatched K/DEF too), and the largest roster a quarter of the
  teams hold caps the settings' size. Full 15-player rosters against 16 spots have 0 open; a team one short has 1; one team
  alone uses the settings; rivals a player short, or only part entered, do not close a real open spot.
- find.html with a pasted league of full 15-player rosters (13 players + K and DEF lines kept apart): every pickup card names
  a drop, none reads "Nobody (open roster spot)".
- DDF.find.pickupsLoosened: the asked basis and minimum when they list something; else the same basis at any gain, then Both
  at the minimum, then Both at any gain; loosened is reported. find.html shows the loosened choice in its selects and says so.
- Drift: the checks fail when find-engine.js is served without the league cap.
"""
from __future__ import annotations

import json
import unittest

from tests import _render_env
from tests._dist_server import DIST, ROOT, serve
from tests.test_ddf_why import _launch
from tests.test_team_engine_parity import seed_script

LEAGUE_READY = "() => window.DDF && DDF.league && DDF.league.current && DDF.league.current() !== null"


def full_paste_league() -> dict:
    """12 teams of 15: 13 skill players snake-drafted from the frozen table, plus a K and a DEF line the paste keeps apart."""
    rows = [r.split("|") for r in json.loads((ROOT / "app/next/players-table-1.json").read_text())]
    rows = [r for r in rows if len(r) > 3 and r[1] in ("QB", "RB", "WR", "TE") and r[3]][:156]
    teams = [{"name": "My Squad" if i == 0 else f"Team {i + 1:02d}", "players": [], "unmatched": []} for i in range(12)]
    for n, r in enumerate(rows):
        rnd, pos = divmod(n, 12)
        i = pos if rnd % 2 == 0 else 11 - pos
        teams[i]["players"].append({"name": r[0], "key": r[3], "pos": r[1], "team": r[2]})
    for i, t in enumerate(teams):
        t["unmatched"] += [{"line": f"K Kicker {i}", "name": f"Kicker {i}", "pos": "K", "reason": "kdef"},
                           {"line": f"DEF Defense {i}", "name": f"Defense {i}", "pos": "DEF", "reason": "kdef"}]
    # Team 02 also has a player on IR (no roster spot), and Team 03's kicker line was read as a player too (one row):
    # both still hold 15, so neither may raise the league's roster size and reopen a spot on mine.
    extra = [r for r in (x.split("|") for x in json.loads((ROOT / "app/next/players-table-1.json").read_text()))
             if len(r) > 3 and r[1] == "RB" and r[3]][-1]   # the last keyed RB: far past the 156 drafted
    teams[1]["players"].append({"name": extra[0], "key": extra[3], "pos": "RB", "team": extra[2], "slot": "IR", "line": "IR " + extra[0]})
    teams[2]["players"].append({"name": "Kicker 2", "key": None, "pos": "K", "line": "K Kicker 2"})
    return {"v": 1, "source": "paste", "site": "yahoo", "me": 0, "teams": teams}


OPEN = r"""() => {
  const T = (n, extra, notHeld) => ({players: Array.from({length: n}, (_, i) => ({key: 'k' + i})), unmatched: Array.from({length: extra || 0}, () => ({reason: 'kdef'})), notHeld: notHeld || 0});
  const shape16 = {QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: 0, BENCH: 7, K: 1, DST: 1};
  const full = Array.from({length: 12}, () => T(13, 2));
  const short = [T(12, 2)].concat(Array.from({length: 11}, () => T(13, 2)));
  const O = DDF.find.openSpots;
  return {full: O({teams: full}, full[0], shape16), short: O({teams: short}, short[0], shape16),
    alone: O({teams: [T(13, 2)]}, T(13, 2), shape16), noShape: O({teams: full}, full[0], null), noTeam: O({teams: full}, null, shape16),
    over: O({teams: [T(17), T(15)]}, T(17), shape16),
    rivalOver: (() => { const ts = Array.from({length: 11}, () => T(13, 2)).concat([T(14, 2)]); return O({teams: ts}, ts[0], shape16); })(),
    myIr: (() => { const me = T(13, 2, 1), ts = [me].concat(Array.from({length: 11}, () => T(13, 2))); return O({teams: ts}, me, shape16); })(),
    mixed: (() => { const S = [15, 15, 15, 15, 15, 16, 16, 16, 16, 14, 14, 14], ts = S.map(n => T(n - 2, 2)); return O({teams: ts}, ts[0], shape16); })(),
    partial: (() => { const me = T(12, 2), ts = [me].concat(Array.from({length: 11}, () => T(3))); return O({teams: ts}, me, shape16); })(),
    held: (() => { const lg = DDF.league.current(); return lg ? lg.teams.slice(0, 3).map(t => [t.players.length + t.unmatched.length, t.notHeld]) : null; })()};
}"""

LOOSEN = r"""() => {
  const R = (name, s, b) => ({name, starterDelta: s, benchDelta: b, totalDelta: (s || 0) + (b || 0)});
  const L = (res, basis, min) => { const p = DDF.find.pickupsLoosened(res, basis, min); return [p.basis, p.min, p.loosened, p.list.map(e => e.r.name)]; };
  const small = [R('Small Start', 0.6, 0)], bench = [R('Bench Only', 0, 0.4)], big = [R('Big Start', 3.2, 0), R('Small Start', 0.6, 0)];
  return {asked: L(big, 'starter', 2), anyGain: L(small, 'starter', 2), toBoth: L(bench, 'starter', 0), bothAny: L(bench, 'starter', 2),
    nothing: L([R('Nope', -1, -1)], 'starter', 2), words: [DDF.find.filterWords('starter', 2), DDF.find.filterWords('both', 0)]};
}"""


def open_errors(page) -> list[str]:
    r = page.evaluate(OPEN)
    errors = []
    if r["full"] != 0:
        errors.append(f"full 15-player rosters against 16 settings spots must have 0 open spots: {r['full']}")
    if r["short"] != 1:
        errors.append(f"a team one short of the league's full roster has 1 open spot: {r['short']}")
    if r["alone"] != 1:
        errors.append(f"one team alone is judged on the settings' 16 spots: {r['alone']}")
    if r["noShape"] is not None or r["noTeam"] is not None:
        errors.append(f"no size or no team means unknown (null): {r['noShape']} {r['noTeam']}")
    if r["over"] != 0:
        errors.append(f"a roster over the size (IR) has no open spot: {r['over']}")
    if r["rivalOver"] != 0:
        errors.append(f"one rival holding 16 (an unflagged IR) must not reopen a spot on a full 15: {r['rivalOver']}")
    if r["myIr"] != 1:
        errors.append(f"14 active plus 1 on IR in a 15-spot league has 1 open spot: {r['myIr']}")
    if r["mixed"] != 1:
        errors.append(f"four teams hold 16, so my 15 has 1 open spot though 15 is the most common roster: {r['mixed']}")
    if r["partial"] != 2:
        errors.append(f"rivals only part entered say nothing of the size: my 14 of 16 has 2 open spots: {r['partial']}")
    if r["held"] != [[15, 0], [16, 1], [16, 1]]:
        errors.append(f"the pasted IR player and the repeated kicker line hold no spot (lines, notHeld): {r['held']}")
    return errors


class WaiverOpenSpotsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        if not (DIST / "find.html").exists():
            raise _render_env.unavailable("dist/find.html is not built")
        cls.sync_playwright = staticmethod(sync_playwright)

    def _page(self, browser, base, url, league, width=1280):
        page = browser.new_page(viewport={"width": width, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(seed_script(league))
        page.goto(f"{base}/{url}", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function(LEAGUE_READY, timeout=120000)
        page.wait_for_function("() => window.DDF && DDF.find && DDF.find.openSpots && window.TradeValueWaivers", timeout=120000)
        return page, errors

    def test_open_spots_and_loosening_rules(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "find.html", full_paste_league())
                found = open_errors(page)
                self.assertEqual(found, [], "\n".join(found))
                r = page.evaluate(LOOSEN)
                self.assertEqual(r["asked"], ["starter", 2, False, ["Big Start"]])
                self.assertEqual(r["anyGain"], ["starter", 0, True, ["Small Start"]])
                self.assertEqual(r["toBoth"], ["both", 0, True, ["Bench Only"]])
                self.assertEqual(r["bothAny"], ["both", 0, True, ["Bench Only"]])
                self.assertEqual(r["nothing"], ["starter", 2, False, []])
                self.assertEqual(r["words"], ["Starter gain at 2 or more", "Both at any gain"])
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_full_pasted_rosters_name_a_drop_on_find(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "find.html", full_paste_league())
                page.select_option("#pickup-basis", "both")
                page.select_option("#minimum-gain", "0")
                page.wait_for_selector("#pickup-cards [data-pickup]", timeout=120000)   # no cards is a failure, not a pass
                cards = page.evaluate("() => [...document.querySelectorAll('#pickup-cards [data-pickup]')].map(c => [c.dataset.drop, c.querySelector('.pk-side b').textContent])")
                self.assertTrue(cards)
                for drop, text in cards:
                    self.assertTrue(drop, f"a full roster's pickup names no drop: {text}")
                    self.assertNotIn("open roster spot", text)
                # a bar no pickup clears (added here: the values are live, so any listed minimum can be met): loosened when it lists nothing, and the selects and note say what is shown
                # both selects at once, one change event (one at a time, the first would be loosened before the second is set)
                page.evaluate("() => { const b = document.querySelector('#pickup-basis'), m = document.querySelector('#minimum-gain');"
                              " b.value = 'starter'; m.add(new Option('999 or more', '999')); m.value = '999'; m.dispatchEvent(new Event('change', {bubbles: true})); }")
                shown = page.evaluate("() => [document.querySelector('#pickup-basis').value, document.querySelector('#minimum-gain').value,"
                                      " document.querySelectorAll('#pickup-cards [data-pickup]').length, document.querySelector('#pickup-note').dataset.loosened,"
                                      " document.querySelector('#pickup-note').textContent]")
                basis, minimum, count, loosened, note = shown
                self.assertEqual(loosened, "1", f"Starter gain at 999 or more lists nothing, so it must be loosened: {note}")
                self.assertGreater(count, 0)
                self.assertEqual([basis, minimum], ["starter", "999"], "loosening must not overwrite the reader's choice")
                self.assertIn("Nothing met Starter gain at 999 or more, so this list shows", note)
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_waivers_page_loosens_without_overwriting(self):
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "waivers.html", full_paste_league(), width=390)
                page.wait_for_function("() => DDF.waiversPage && DDF.waiversPage.last()", timeout=120000)
                page.evaluate("() => { const b = document.querySelector('#adds-basis'), m = document.querySelector('#adds-min');"
                              " b.value = 'starter'; m.add(new Option('999 or more', '999')); m.value = '999'; m.dispatchEvent(new Event('change', {bubbles: true})); }")
                r = page.evaluate("() => [document.querySelector('#adds-basis').value, document.querySelector('#adds-min').value,"
                                  " document.querySelectorAll('#adds [data-pickup]').length, document.querySelector('#adds-note').dataset.loosened,"
                                  " document.querySelector('#adds-note').textContent,"
                                  " [...document.querySelectorAll('#adds [data-pickup]')].every(c => c.dataset.drop)]")
                self.assertEqual(r[:2], ["starter", "999"], "loosening must not overwrite the reader's choice")
                self.assertEqual(r[3], "1", r[4])
                self.assertGreater(r[2], 0)
                self.assertIn("Nothing met Starter gain at 999 or more, so this list shows", r[4])
                self.assertTrue(r[5], "a full roster's pickup on waivers.html names no drop")
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_guard_fails_on_drift(self):
        src = (DIST / "find-engine.js").read_text()
        needle = "if (seen !== null && seen >= mineHeld) size = Math.min(size, seen);"
        self.assertIn(needle, src)
        with serve(DIST, {"find-engine.js": src.replace(needle, "").encode()}) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, _ = self._page(browser, base, "find.html", full_paste_league())
                self.assertTrue(any("0 open spots" in e for e in open_errors(page)), "dropping the league cap was not caught")
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
