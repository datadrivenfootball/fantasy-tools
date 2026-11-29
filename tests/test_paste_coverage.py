"""JEG-1743: a league read that leaves 10 or more of the top 100 players by DDF Value on no team gets a warning.

Jeremy, 2026-11-28: "When pasting in a league, if 10 of the top ddf 100 players aren't on rosters, that should be a warning
flag that the paste didn't work properly".

The ranking is the DDF Value at the engine's settings (before the reader's overrides), redrawn when the engine changes, so
the paste's own settings (applied right after the read) count. Pastes only: Sleeper and ESPN imports are not checked. The
pasted league is built in the page from the engine's own player list (10 teams of 13, dealt in that order), so the test
does not depend on a fixture's player names staying current. Each read is pasted twice: the first applies the paste's
settings, the second is built on the ranking those settings give, and the count is checked again after the read.
1. The whole league: no warning.
2. One team cut from the paste (10 of the top 100 missing): the warning, with the count and the best missing names.
3. Nine top-100 players missing: no warning; ten: the warning (the flag starts at 10).
4. The warning goes with its read (an emptied box, manual rosters) and recounts when the settings change.
5. The pure rule (DDF.leaguePaste.coverage): keys from players and K/DEF lines count; fewer than 100 priced players never flag.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import serve

ENGINE_READY = "() => window.DDF && DDF.engine && DDF.engine.controls && DDF.engine.controls() && DDF.leaguePaste && DDF.leaguePaste.coverage"
# 10 teams x 13 from the best 130 priced players with a unique name (round-robin by the published DDF Value, the ranking
# the warning uses) as "Team N" + "POS Name" lines. cutTeam drops a whole team; target drops placed top-100 players, best
# first, until that many of the top 100 are on no team. Returns the exact expected count and the best missing name.
BUILD = """({cutTeam, target}) => {
  const val = r => typeof r.base === 'number' && isFinite(r.base) ? r.base : (typeof r.ddf === 'number' && isFinite(r.ddf) ? r.ddf : null);
  const all = DDF.engine.players().filter(r => val(r) !== null).sort((a, b) => val(b) - val(a) || String(a.key).localeCompare(String(b.key)));
  const count = {}; DDF.engine.controls().getAllRows().forEach(r => { count[r.name] = (count[r.name] || 0) + 1; });
  const teams = Array.from({length: 10}, (_, i) => ({name: 'Squad ' + String.fromCharCode(65 + i), players: []}));
  all.filter(r => count[r.n] === 1).slice(0, 130).forEach((r, i) => teams[i % 10].players.push(r));
  const kept = teams.filter((t, i) => i !== cutTeam);
  const placed = new Set(kept.flatMap(t => t.players.map(r => r.key)));
  const top = all.slice(0, 100);
  if (target !== null && target !== undefined) {
    let missing = top.filter(r => !placed.has(r.key)).length;
    for (const r of top) { if (missing >= target) break; if (placed.has(r.key)) { placed.delete(r.key); missing += 1; } }
  }
  const expected = top.filter(r => !placed.has(r.key));
  const text = kept.map(t => t.name + '\\n' + t.players.filter(r => placed.has(r.key)).map(r => r.pos + ' ' + r.n).join('\\n')).join('\\n\\n');
  return {text: text, expected: expected.length, firstMissing: expected.length ? expected[0].n : null, placed: [...placed]};
}"""
# the count at the engine's ranking now, for the players a read placed
NOW = """(placed) => {
  const val = r => typeof r.base === 'number' && isFinite(r.base) ? r.base : (typeof r.ddf === 'number' && isFinite(r.ddf) ? r.ddf : null);
  const on = new Set(placed);
  const top = DDF.engine.players().filter(r => val(r) !== null).sort((a, b) => val(b) - val(a) || String(a.key).localeCompare(String(b.key))).slice(0, 100);
  return top.filter(r => !on.has(r.key)).length;
}"""


def setUpModule():
    _render_env.ensure_built()


class PasteCoverageTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright, Error as PlaywrightError
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        cls._serve = serve()
        cls.base = cls._serve.__enter__()
        cls._pwcm = sync_playwright()
        cls.pw = cls._pwcm.__enter__()
        try:
            cls.browser = cls.pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
        except PlaywrightError as exc:
            cls._pwcm.__exit__(None, None, None)
            cls._serve.__exit__(None, None, None)
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pwcm.__exit__(None, None, None)
        cls._serve.__exit__(None, None, None)

    def page(self, width=1440):
        context = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(context.close)
        page = context.new_page()
        page.route(lambda u: not (u.startswith("http://127.0.0.1") or u.startswith("http://localhost")), lambda r: r.abort())
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.errors = errors
        page.goto(f"{self.base}/connect.html", wait_until="networkidle", timeout=60000)
        page.wait_for_function(ENGINE_READY, timeout=60000)
        return page

    def paste(self, page, text):
        page.fill("#rosters", text)
        page.click("#recognize-button")
        page.wait_for_selector("#recognized:not([hidden])", timeout=20000)
        page.wait_for_timeout(300)

    def read(self, page, cut_team=None, target=None):
        # the first paste applies its settings (team count, lineup); the second is dealt on the ranking they give
        self.paste(page, page.evaluate(BUILD, {"cutTeam": cut_team, "target": None})["text"])
        built = page.evaluate(BUILD, {"cutTeam": cut_team, "target": target})
        self.paste(page, built["text"])
        self.assertEqual(page.evaluate(NOW, built["placed"]), built["expected"], "the ranking held through the read")
        return built

    def test_whole_league_has_no_warning(self):
        page = self.page()
        built = self.read(page)
        self.assertEqual(len(page.evaluate("JSON.parse(sessionStorage.getItem('ddf:pasted')).teams")), 10)
        self.assertLess(built["expected"], 10, "the built league holds nearly all of the top 100")
        self.assertTrue(page.locator("#recognition-coverage").is_hidden())
        self.assertEqual(page.errors, [])

    def test_a_missing_team_is_flagged(self):
        page = self.page(width=390)
        built = self.read(page, cut_team=0)
        self.assertFalse(page.locator("#recognition-coverage").is_hidden())
        text = page.text_content("#recognition-coverage")
        self.assertIn("Check your rosters.", text)
        self.assertGreaterEqual(built["expected"], 10)
        self.assertIn(f"{built['expected']} of the top 100 players by DDF Value are not on any team we read from your paste", text)
        self.assertIn(built["firstMissing"], text, "the best missing player is named")
        self.assertIn("Copy the whole rosters page again", text)
        self.assertIn("Edit teams", text)
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"), 0)
        # a fixed paste clears it
        self.read(page)
        self.assertTrue(page.locator("#recognition-coverage").is_hidden())
        self.assertEqual(page.errors, [])

    def test_nine_missing_is_not_flagged(self):
        page = self.page()
        built = self.read(page, target=9)
        self.assertEqual(built["expected"], 9)
        self.assertTrue(page.locator("#recognition-coverage").is_hidden())
        built = self.read(page, target=10)
        self.assertEqual(built["expected"], 10)
        self.assertFalse(page.locator("#recognition-coverage").is_hidden(), "the flag starts at exactly 10")

    def test_warning_clears_with_its_read(self):
        """Codex review of f5cbef2: the warning goes when its read goes (box emptied, manual rosters entered)."""
        page = self.page()
        self.read(page, cut_team=0)
        self.assertFalse(page.locator("#recognition-coverage").is_hidden())
        page.fill("#rosters", "")
        page.dispatch_event("#rosters", "input")
        self.assertTrue(page.locator("#recognition-coverage").is_hidden())
        self.read(page, cut_team=0)
        page.click("#manual-toggle")
        page.fill("#manual-names", "One\nTwo")
        page.dispatch_event("#manual-names", "input")
        self.assertTrue(page.locator("#recognition-coverage").is_hidden())
        self.assertEqual(page.errors, [])

    def test_warning_recounts_when_settings_change(self):
        """Codex review of 65f7f0e: the top 100 follows the engine's settings, so a change there redraws the count."""
        page = self.page()
        built = self.read(page, cut_team=0)
        # superflex lifts quarterbacks the 1QB deal left off the cut team's rivals into the top 100
        page.evaluate("() => DDF.engine.apply({superflexSlots: 1})")
        page.wait_for_timeout(300)
        now = page.evaluate(NOW, built["placed"])
        self.assertNotEqual(now, built["expected"], "superflex moves the top 100")
        if now >= 10:
            self.assertIn(f"{now} of the top 100 players", page.text_content("#recognition-coverage"))
        else:
            self.assertTrue(page.locator("#recognition-coverage").is_hidden())
        self.assertEqual(page.errors, [])

    def test_rule(self):
        page = self.page()
        out = page.evaluate("""() => {
            const C = DDF.leaguePaste.coverage, ranked = Array.from({length: 120}, (_, i) => ({key: 'p' + i, name: 'P' + i, ddf: 120 - i}));
            const on = n => [{players: Array.from({length: n}, (_, i) => ({key: 'p' + i})), unmatched: []}];
            const kdef = [{players: Array.from({length: 90}, (_, i) => ({key: 'p' + i})), unmatched: Array.from({length: 10}, (_, i) => ({key: 'p' + (90 + i), reason: 'kdef'}))}];
            return {all: C(on(100), ranked).flag, nine: C(on(91), ranked).flag, ten: C(on(90), ranked), kdef: C(kdef, ranked).flag,
                    few: C(on(0), ranked.slice(0, 99)).flag, numberKey: C([{players: [{key: 7}]}], [{key: '7'}]).missing.length};
        }""")
        self.assertFalse(out["all"])
        self.assertFalse(out["nine"])
        self.assertTrue(out["ten"]["flag"])
        self.assertEqual([m["key"] for m in out["ten"]["missing"]][:2], ["p90", "p91"])
        self.assertFalse(out["kdef"], "keys on K/DEF lines count as rostered")
        self.assertFalse(out["few"], "fewer than 100 priced players never flag")
        self.assertEqual(out["numberKey"], 0)


if __name__ == "__main__":
    unittest.main()
