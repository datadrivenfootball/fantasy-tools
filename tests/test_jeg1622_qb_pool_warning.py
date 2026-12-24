"""JEG-1622: Settings warns when the lineup needs more QB starters than the NFL has teams (QB slots x teams > 32).

3 QB at 12 teams needs 36 and at 14 teams 42: the note shows with the count. 1 QB at 14, 2 QB at 14 (28) and
3 QB at 10 (30) show nothing. SUPERFLEX is not counted. The note never blocks Continue and never changes a value.

Values page (JEG-1622 part 2, PR #2694 Option A): the same rule and wording appears in a full-width bar just
below the context header, outside .v2-context-inner, so it never affects header element layout. It shows/hides
without a reload when settings change.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, V2_URL, serve
from tests import test_entry_settings_line_render as entry

SET = """([qb, teams]) => {
  const q = document.getElementById('lineup-qb'), t = document.getElementById('teams');
  t.value = String(teams); t.dispatchEvent(new Event('change', {bubbles: true}));
  q.value = String(qb); q.dispatchEvent(new Event('input', {bubbles: true}));
  const n = document.getElementById('qb-pool-note');
  return {hidden: !n.textContent, text: n.textContent, gate: document.getElementById('gate-reason').textContent, qb: q.value, teams: t.value};
}"""

# Apply league settings on the Values page and return the state of the QB pool note bar.
# Uses applyLinkLeague so the same leagueChange path as a user clicking Apply runs.
SET_VALUES = """([qb, teams]) => {
  const params = new URLSearchParams();
  params.set('teams', String(teams));
  params.set('roster', 'QB' + qb + '.RB2.WR2.TE1.FLEX1.BN7');
  window.TradeValueV2.applyLinkLeague(params);
  const bar = document.getElementById('v2QbPoolBar');
  const el = document.getElementById('v2QbPoolNote');
  return {barHidden: bar ? bar.hidden : true, text: el ? el.textContent : ''};
}"""

# Record bounding boxes of all named elements inside the context bar.
RECORD_CTX_BOXES = """() => {
  const ctx = document.getElementById('v2Context');
  const result = {};
  ctx.querySelectorAll('[id]').forEach(el => {
    const r = el.getBoundingClientRect();
    if (r.width > 0 || r.height > 0)  // skip truly invisible elements
      result[el.id] = {top: Math.round(r.top), left: Math.round(r.left), w: Math.round(r.width), h: Math.round(r.height)};
  });
  return result;
}"""

# Full visibility check for the note bar: non-zero box, inside viewport, not covered.
CHECK_NOTE_VISIBLE = """() => {
  const bar = document.getElementById('v2QbPoolBar');
  const el = document.getElementById('v2QbPoolNote');
  if (!bar || !el) return {error: 'missing elements'};
  if (bar.hidden) return {error: 'bar is hidden'};
  const noteRect = el.getBoundingClientRect();
  if (noteRect.width === 0 || noteRect.height === 0)
    return {error: 'note has zero size', w: noteRect.width, h: noteRect.height};
  if (noteRect.right > window.innerWidth + 1)
    return {error: 'note overflows viewport', right: noteRect.right, vw: window.innerWidth};
  // elementFromPoint at the centre of the note must return the note (or a descendant)
  const cx = Math.round((noteRect.left + noteRect.right) / 2);
  const cy = Math.round((noteRect.top + noteRect.bottom) / 2);
  const hit = document.elementFromPoint(cx, cy);
  if (!el.contains(hit) && hit !== el)
    return {error: 'note is covered', hitId: hit && hit.id, hitClass: hit && hit.className};
  // Note bar must sit below the context bar
  const ctxRect = document.getElementById('v2Context').getBoundingClientRect();
  if (bar.getBoundingClientRect().top < ctxRect.bottom - 1)
    return {error: 'note bar overlaps context bar', barTop: bar.getBoundingClientRect().top, ctxBottom: ctxRect.bottom};
  return {ok: true, w: Math.round(noteRect.width), h: Math.round(noteRect.height)};
}"""


def _boxes_same(before, after, label):
    """Return list of elements whose boxes changed, for assertion messages."""
    changed = []
    for eid, brect in before.items():
        arect = after.get(eid)
        if arect is None:
            changed.append(f"{eid}: disappeared")
        elif arect != brect:
            changed.append(f"{eid}: before={brect} after={arect}")
    return changed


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


class QbPoolSettingsPreloadTest(unittest.TestCase):
    """JEG-1622: when settings.html opens with a saved 3-QB league, the note shows without any user action.

    The note is filled by qbPool(), which runs when DDF.league.ready resolves and fill() fires form events.
    By that point all deferred scripts have executed in document order, so DDFQbPoolNote is defined regardless
    of whether qb-pool-note.js was loaded with defer or synchronously; both pass.
    """

    def test_note_shows_with_saved_3qb_no_interaction(self):
        """Note shows on fresh load when 3 QB at 12 teams is saved to localStorage; hidden for 2 QB."""
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        with serve(DIST) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable(pw))
            for roster_qbs, expected_shown in [(3, True), (2, False)]:
                page = browser.new_page(viewport={"width": 1280, "height": 900})
                # Navigate first to set localStorage for this origin
                page.goto(f"{base}/settings.html", wait_until="domcontentloaded", timeout=30000)
                roster = {"QB": roster_qbs, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "BENCH": 7, "SUPERFLEX": 0, "K": 1, "DST": 1}
                import json
                page.evaluate(f"() => {{ localStorage.setItem('ddf.v2.league-settings', {json.dumps(json.dumps({'v': 1, 'scoring': 'ppr', 'teams': 12, 'roster': roster}))}); }}")
                # Reload fresh — no user interaction at all
                page.goto(f"{base}/settings.html", wait_until="load", timeout=60000)
                page.wait_for_selector("#qb-pool-note", state="attached")
                # Wait for DDF.league.ready → fill() → form events → qbPool() to update the note
                page.wait_for_function(f"() => document.getElementById('lineup-qb').value === '{roster_qbs}'", timeout=15000)
                note_text = page.text_content("#qb-pool-note")
                label = f"{roster_qbs} QB/12 teams (saved)"
                self.assertEqual("36 QB starters are needed" in note_text, expected_shown, f"{label}: note_text={note_text!r}")
                page.close()
            browser.close()


class QbPoolValuesHeaderTest(unittest.TestCase):
    """JEG-1622 Values page: the QB pool note bar appears below the context header, not inside the flex row."""

    def _load_values_page(self, page, base):
        page.goto(f"{base}/{V2_URL}#player-values", wait_until="networkidle", timeout=60000)
        page.wait_for_function(
            "() => window.TradeValueV2 && window.TradeValueV2.view && window.TradeValueV2.view()",
            timeout=20000)
        page.wait_for_selector("#v2QbPoolBar", state="attached", timeout=10000)

    def test_values_header_note(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        with serve(DIST) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable(pw))
            errors = []
            for width in (1280, 768, 375):
                page = browser.new_page(viewport={"width": width, "height": 900})
                page.on("pageerror", lambda e: errors.append(str(e)))
                self._load_values_page(page, base)

                # --- Hidden cases ---
                for qb, teams in [(1, 12), (2, 12)]:
                    s = page.evaluate(SET_VALUES, [qb, teams])
                    label = f"{qb} QB/{teams} teams @{width}"
                    self.assertTrue(s["barHidden"], f"{label}: bar should be hidden")
                    self.assertEqual(s["text"], "", f"{label}: text should be empty")

                # --- Measure header boxes with note hidden (baseline) ---
                boxes_before = page.evaluate(RECORD_CTX_BOXES)

                # --- Shown: 3 QB at 12 teams ---
                s = page.evaluate(SET_VALUES, [3, 12])
                label = f"3 QB/12 teams @{width}"
                self.assertFalse(s["barHidden"], f"{label}: bar should be visible")
                self.assertIn("36", s["text"], label)
                self.assertIn("32", s["text"], label)
                self.assertIn("does not change any values", s["text"], label)

                # Visibility: non-zero box, inside viewport, not covered, below context bar
                result = page.evaluate(CHECK_NOTE_VISIBLE)
                self.assertNotIn("error", result, f"{label}: {result}")

                # Header bar element boxes must be unchanged (note bar must not affect them)
                boxes_after = page.evaluate(RECORD_CTX_BOXES)
                changed = _boxes_same(boxes_before, boxes_after, label)
                self.assertEqual(changed, [], f"{label}: context bar elements changed when note appeared: {changed}")

                # No sideways scroll
                scroll_w = page.evaluate("Math.max(document.body.scrollWidth, document.documentElement.scrollWidth)")
                self.assertLessEqual(scroll_w, width + 1, f"{label}: sideways scroll ({scroll_w} > {width})")

                # --- Shown: 3 QB at 14 teams ---
                s = page.evaluate(SET_VALUES, [3, 14])
                label2 = f"3 QB/14 teams @{width}"
                self.assertFalse(s["barHidden"], f"{label2}: bar should be visible")
                self.assertIn("42", s["text"], label2)

                # --- Updates without reload: switch back to 2 QB ---
                s = page.evaluate(SET_VALUES, [2, 12])
                self.assertTrue(s["barHidden"], f"@{width}: bar should hide when switching to 2 QB/12 teams (no reload)")

                page.close()

            self.assertEqual(errors, [], f"Page errors: {errors}")
            browser.close()


def load_tests(loader, tests, pattern):
    # QbPoolImportTest borrows the Sleeper import steps; the inherited tests already run in their own module.
    return unittest.TestSuite([QbPoolWarningTest("test_note_follows_qb_slots_times_teams"),
                               QbPoolImportTest("test_imported_league_sees_the_note"),
                               QbPoolSettingsPreloadTest("test_note_shows_with_saved_3qb_no_interaction"),
                               QbPoolValuesHeaderTest("test_values_header_note")])


if __name__ == "__main__":
    unittest.main()
