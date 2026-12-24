"""JEG-1622: Settings warns when the lineup needs more QB starters than the NFL has teams (QB slots x teams > 32).

3 QB at 12 teams needs 36 and at 14 teams 42: the note shows with the count. 1 QB at 14, 2 QB at 14 (28) and
3 QB at 10 (30) show nothing. SUPERFLEX is not counted. The note never blocks Continue and never changes a value.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests import test_entry_settings_line_render as entry

SET = """([qb, teams]) => {
  const q = document.getElementById('lineup-qb'), t = document.getElementById('teams');
  t.value = String(teams); t.dispatchEvent(new Event('change', {bubbles: true}));
  q.value = String(qb); q.dispatchEvent(new Event('input', {bubbles: true}));
  const n = document.getElementById('qb-pool-note');
  return {hidden: !n.textContent, text: n.textContent, gate: document.getElementById('gate-reason').textContent, qb: q.value, teams: t.value};
}"""


def setUpModule():
    _render_env.ensure_built()


class QbPoolWarningTest(unittest.TestCase):
    def test_note_follows_qb_slots_times_teams(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        with serve(DIST) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable(pw))
            for width in (1280, 390):
                page = browser.new_page(viewport={"width": width, "height": 900})
                page.goto(f"{base}/settings.html", wait_until="load", timeout=60000)
                page.wait_for_selector("#qb-pool-note", state="attached")
                for qb, teams, shown in [(1, 12, False), (1, 14, False), (2, 14, False), (3, 10, False), (3, 12, True), (3, 14, True), (1, 12, False)]:
                    s = page.evaluate(SET, [qb, teams])
                    label = f"{qb} QB at {teams} teams @{width}"
                    self.assertEqual((s["qb"], s["teams"]), (str(qb), str(teams)), label)
                    self.assertEqual(not s["hidden"], shown, label)
                    if shown:
                        self.assertIn(str(qb * teams), s["text"], label)
                        self.assertIn("32", s["text"], label)
                        self.assertIn("does not change any values", s["text"], label)
                        self.assertEqual(s["gate"], "", f"{label}: the note must not block Continue")
                        self.assertTrue(page.is_visible("#qb-pool-note"), label)
                        self.assertLessEqual(page.evaluate("Math.max(document.body.scrollWidth, document.documentElement.scrollWidth)"), width + 1, label)
                self.assertFalse(page.is_visible("#qb-pool-sum"), "one note at a time")
                page.close()
            browser.close()


class QbPoolImportTest(entry.SettingsLineTest):
    """Review of #2694: a fully imported league shows a one-line summary and hides the form the note was in."""

    def test_imported_league_sees_the_note(self):
        rest = ["RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"] + ["BN"] * 5
        for qbs, shown in ((3, True), (2, False)):
            for width in (entry.PHONE, entry.DESKTOP):
                with self.subTest(qbs=qbs, width=width):
                    page = self.sleeper_to_settings(width, positions=["QB"] * qbs + rest)
                    self.assertTrue(page.is_visible("#settings-summary"))
                    self.assertTrue(page.is_hidden("#editor"))
                    text = page.text_content("#qb-pool-sum")
                    self.assertEqual("36 QB starters are needed" in text, shown, text)
                    self.assertEqual(page.is_visible("#qb-pool-sum") and bool(text), shown)
                    page.click("#settings-edit")
                    self.assertFalse(page.is_visible("#qb-pool-sum"), "one note at a time")
                    self.assertEqual(page.text_content("#qb-pool-note"), text)
                    self.assert_page_ok(page)


def load_tests(loader, tests, pattern):
    # QbPoolImportTest borrows the Sleeper import steps; the inherited tests already run in their own module.
    return unittest.TestSuite([QbPoolWarningTest("test_note_follows_qb_slots_times_teams"),
                               QbPoolImportTest("test_imported_league_sees_the_note")])


if __name__ == "__main__":
    unittest.main()
