"""JEG-2216: a rostered player no source prices joins his team on connect.html, from a Sleeper league, ESPN's data and a paste.

Before, his line was left out and the page did not say so: the team was a player short. Now the read card lists him as
Matched, the team counts him, and Team assessment has him under "Not priced" like one added by name (JEG-1505). A player
nobody knows is listed with the card's own "Not found". The player is chosen by rule from the build under test, never by
name. The reader's rules for each line are in tests/test_unpriced_roster_lines.js.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import serve

SLEEPER_FX = Path(__file__).resolve().parent / "fixtures" / "sleeper"
LEAGUE = "100000000000000001"
READY = "() => window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls() && DDF.engine.unpriced().length && DDF.leaguePaste && DDF.sleeper"
# {him: the unpriced player, teams: two teams of six priced players}. No name here is one two players share.
CHOOSE = r"""() => {
  const line = p => ({name: p.n, pos: p.pos, team: /^[A-Z]{2,3}$/.test(p.team) ? p.team : ''}), plain = p => /^[A-Z][a-z]+ [A-Z][a-z]{3,}$/.test(p.n);
  const last = n => n.split(' ').pop(), priced = DDF.engine.players(), surnames = priced.map(p => last(p.n));
  const him = DDF.engine.unpriced().find(p => plain(p) && p.pos !== 'QB' && !surnames.includes(last(p.n)));
  const rest = priced.filter(p => plain(p) && /^[A-Z]{2,3}$/.test(p.team) && surnames.filter(s => s === last(p.n)).length === 1).slice(0, 12).map(line);
  return {him: Object.assign(line(him), {key: him.key}), teams: [rest.slice(0, 6), rest.slice(6)]};
}"""
NOBODY = {"name": "Bartholomew Nobodyson", "pos": "WR", "team": "DAL"}
CARD = r"""() => [...document.querySelectorAll('#recognition-teams tbody tr')].map(r => [...r.cells].map(c => c.textContent))"""
PASTED = "() => JSON.parse(sessionStorage.getItem('ddf:pasted'))"


def setUpModule():
    _render_env.ensure_built()


class UnpricedRosterTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright, Error as PlaywrightError
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        cls._serve = serve()
        cls.base = cls._serve.__enter__()
        cls.addClassCleanup(cls._serve.__exit__, None, None, None)
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        exe = _render_env.chromium_executable(cls.pw)
        try:
            cls.browser = cls.pw.chromium.launch(args=_render_env.HERMETIC_ARGS, **({"executable_path": exe} if exe else {}))
        except PlaywrightError as exc:
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc
        cls.addClassCleanup(cls.browser.close)

    def connect(self, width=1280):
        """connect.html with the chosen players; Sleeper answers for a league of them, and nothing else is reached."""
        ctx = self.browser.new_context(viewport={"width": width, "height": 900}, reduced_motion="reduce")
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        self.errors, answers = [], {}
        page.on("pageerror", lambda e: self.errors.append(str(e)))

        def reply(route):
            body = next((v for k, v in answers.items() if route.request.url.endswith(k)), None)
            if body is None:
                return route.continue_() if route.request.url.startswith(self.base) else route.abort()
            route.fulfill(status=200, body=json.dumps(body), content_type="application/json", headers={"Access-Control-Allow-Origin": "*"})

        page.route("**/*", reply)
        page.goto(f"{self.base}/connect.html", wait_until="domcontentloaded")
        page.wait_for_function(READY, timeout=90000)
        got = page.evaluate(CHOOSE)
        self.him, (mine, theirs) = got["him"], got["teams"]
        self.rosters = [mine + [self.him, NOBODY], theirs]
        ids = {f"{t}{i}": p for t, team in enumerate(self.rosters) for i, p in enumerate(team)}
        read = lambda name: json.loads((SLEEPER_FX / name).read_text())
        answers.update({
            f"league/{LEAGUE}": read("league.json"), f"league/{LEAGUE}/users": read("users.json"), "state/nfl": read("state.json"),
            f"league/{LEAGUE}/rosters": [{"roster_id": t + 1, "owner_id": f"u{t + 1}", "players": [k for k in ids if k[0] == str(t)]} for t in (0, 1)],
            "sleeper-players.json": {"v": 1, "p": {k: [p["name"], p["pos"], p["team"]] for k, p in ids.items()}}})
        return page

    def check_card(self, page):
        """The card lists him as matched and the unknown player as not found; the kept league has him by key."""
        rows = {r[0]: r[1:] for r in page.evaluate(CARD)}
        him = next((v for k, v in rows.items() if self.him["name"] in k), None)
        self.assertEqual(him, ["Matched", " · ".join(x for x in (self.him["name"], self.him["pos"], self.him["team"]) if x)], rows)
        self.assertEqual(next((v for k, v in rows.items() if NOBODY["name"] in k), None), ["Not found", "No player found. Edit or leave this line out."], rows)
        self.assertIn("13 players", page.text_content("#recognition-summary"))
        self.assertIn("1 not found", page.text_content("#recognition-summary"))
        team = page.evaluate(PASTED)["teams"][0]
        self.assertEqual(team["players"][-1]["key"], self.him["key"])
        self.assertEqual(len(team["players"]), 7)
        self.assertEqual(self.errors, [])

    def test_sleeper_league_to_team_assessment(self):
        for width in (375, 1280):
            with self.subTest(width=width):
                page = self.connect(width)
                page.click("[data-provider=sleeper]")
                page.fill("#league-ref", LEAGUE)
                page.click("#get-link")
                page.wait_for_selector("#recognized:not([hidden])", timeout=30000)
                self.check_card(page)
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0, "sideways scroll")
                page.locator("#team-pick-list input").first.check()
                page.goto(f"{self.base}/team.html", wait_until="domcontentloaded")
                page.wait_for_function("() => window.DDF && DDF.league && DDF.league.current && DDF.league.current() && DDF.league.myTeam()", timeout=90000)
                me = page.evaluate("() => { const t = DDF.league.myTeam(); return {n: t.players.length, notPriced: DDF.league.lineup(t).unpriced.map(p => p.name)}; }")
                self.assertEqual(me, {"n": 7, "notPriced": [self.him["name"]]})

    def test_a_pasted_rosters_page(self):
        page = self.connect()
        row = lambda p: f"BN\n{p['name']}\n{p['team'] or 'FA'} {p['pos']}\n"
        page.fill("#rosters", "".join(f"{name} (1-0)\nSLOT\tPLAYER\n" + "".join(map(row, team)) for name, team in zip(("Team A", "Team B"), self.rosters)))
        page.evaluate("() => document.querySelector('#rosters').dispatchEvent(new Event('input', {bubbles: true}))")
        page.click("#recognize-button")
        page.wait_for_selector("#recognized:not([hidden])", timeout=30000)
        self.check_card(page)

    def test_espn_data(self):
        page = self.connect()
        pos = {"QB": 1, "RB": 2, "WR": 3, "TE": 4}
        teams = [{"id": t + 1, "name": f"Team {'AB'[t]}", "roster": {"entries": [
            {"lineupSlotId": 20, "playerPoolEntry": {"player": {"fullName": p["name"], "defaultPositionId": pos[p["pos"]], "proTeamId": 0}}} for p in team]}}
            for t, team in enumerate(self.rosters)]
        page.fill("#rosters", json.dumps({"id": 1, "seasonId": 2026, "settings": {"name": "Test", "size": 2}, "teams": teams}))
        page.click("#recognize-button")
        page.wait_for_selector("#recognized:not([hidden])", timeout=30000)
        self.check_card(page)


if __name__ == "__main__":
    unittest.main()
