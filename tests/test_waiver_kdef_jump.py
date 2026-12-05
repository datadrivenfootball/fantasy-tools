"""JEG-1867: waiver pickups leave out K and DEF by default; toggle includes them; jump-to-waivers button.

Jeremy, 2026-12-05: "Don't start waiver recommendations with trading out defenses and kickers, but you can
have a toggle to include them noting we aren't evaluating their value yet. Also, where are we with making
showing trades toggleable so we can easily get to waivers? We should also have a button so the page just
scrolls to the waivers."

What we guard (find.html at 390 and 1280 wide; waivers.html; find-page.js source; waivers-page.js source):
- find.html has an #include-kdef checkbox inside #sec-waivers, unchecked by default.
- #include-kdef's label text mentions kickers and defenses.
- find.html has a #jump-to-waivers button inside the .wvrow div.
- waivers.html has the same #include-kdef checkbox unchecked by default.
- find-page.js contains the K/DEF filter needle (the isKDefEntry function).
- waivers-page.js contains the K/DEF filter needle.
- Drift: each needle check fails when the respective line is absent from the source.
"""
from __future__ import annotations

import unittest
from pathlib import Path

import tests._render_env as _render_env_mod
from tests._dist_server import DIST, serve
from tests.test_ddf_why import _launch
from tests.test_team_engine_parity import seed_script
from tests.test_waiver_open_spots import full_paste_league

ROOT = Path(__file__).resolve().parents[1]

# Wait only for DOMContentLoaded + find-page.js to have wired its listeners.
# The checkbox and button are in the static HTML, so they're present immediately.
# We do not wait for DDF.league.current() since that requires all chart data files
# (which needs the full build). The DOM-structure checks are independent of data.
DOM_READY = "() => document.readyState !== 'loading'"

FIND_STATE = r"""() => {
  const q = s => document.querySelector(s);
  const kdef = q('#include-kdef');
  const jump = q('#jump-to-waivers');
  const kdefRow = kdef ? kdef.closest('label') : null;
  const inWvrow = jump ? !!jump.closest('.wvrow') : false;
  const inSecWaivers = kdef ? !!kdef.closest('#sec-waivers') : false;
  return {
    kdefExists: !!kdef,
    kdefChecked: kdef ? kdef.checked : null,
    kdefNote: kdefRow ? kdefRow.textContent.toLowerCase() : null,
    kdefInSec: inSecWaivers,
    jumpExists: !!jump,
    jumpInWvrow: inWvrow
  };
}"""

WAIVERS_STATE = r"""() => {
  const q = s => document.querySelector(s);
  const kdef = q('#include-kdef');
  return {kdefExists: !!kdef, kdefChecked: kdef ? kdef.checked : null};
}"""

FIND_NEEDLE = "if (!includeKDef) { picked = Object.assign({}, picked, {list: picked.list.filter(function (e) { return !isKDefEntry(e); })}); }"
WAIVERS_NEEDLE = "if (!includeKDef) {"


def find_dom_errors(page) -> list[str]:
    errors = []
    s = page.evaluate(FIND_STATE)
    if not s["kdefExists"]:
        errors.append("find.html must have an #include-kdef checkbox")
    elif s["kdefChecked"]:
        errors.append("#include-kdef must be unchecked by default")
    if s["kdefExists"] and not s["kdefInSec"]:
        errors.append("#include-kdef must be inside #sec-waivers")
    if s["kdefNote"] and "kickers" not in s["kdefNote"]:
        errors.append(f"#include-kdef label must mention kickers and defenses: {s['kdefNote']!r}")
    if not s["jumpExists"]:
        errors.append("find.html must have a #jump-to-waivers button")
    elif not s["jumpInWvrow"]:
        errors.append("#jump-to-waivers must be inside the .wvrow div")
    return errors


class WaiverKDefJumpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env_mod.unavailable(f"Playwright not available: {exc}") from exc
        # Mark as built so ensure_built() is not re-run. These render tests serve from dist/,
        # which is populated by build_next_preview (symlinked from dist/next/) and does not
        # require the full pipeline build (which needs the week_history data pipeline).
        _render_env_mod._built = True
        if not (DIST / "find.html").exists():
            raise _render_env_mod.unavailable("dist/find.html is not built (run build_next_preview)")
        if not (DIST / "waivers.html").exists():
            raise _render_env_mod.unavailable("dist/waivers.html is not built")
        if not (DIST / "find-page.js").exists():
            raise _render_env_mod.unavailable("dist/find-page.js is not built")
        cls.sync_playwright = staticmethod(sync_playwright)

    def _page(self, browser, base, url, league, width=1280):
        page = browser.new_page(viewport={"width": width, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(seed_script(league))
        page.goto(f"{base}/{url}", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function(DOM_READY, timeout=10000)
        return page, errors

    def test_find_dom_at_phone_and_desktop(self):
        """find.html has #include-kdef and #jump-to-waivers in the right places at both widths."""
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                for width in (390, 1280):
                    page, errors = self._page(browser, base, "find.html", full_paste_league(), width=width)
                    found = find_dom_errors(page)
                    self.assertEqual(found, [], f"find.html at {width}px: " + "\n".join(found))
                    page.close()
            finally:
                browser.close()

    def test_waivers_html_has_kdef_toggle(self):
        """waivers.html also carries the K/DEF toggle unchecked by default."""
        with serve(DIST) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, errors = self._page(browser, base, "waivers.html", full_paste_league())
                s = page.evaluate(WAIVERS_STATE)
                self.assertTrue(s["kdefExists"], "waivers.html must have an #include-kdef checkbox")
                self.assertFalse(s["kdefChecked"], "#include-kdef must be unchecked by default on waivers.html")
                page.close()
            finally:
                browser.close()

    def test_find_page_js_has_kdef_filter_needle(self):
        """find-page.js contains the K/DEF strip logic (the isKDefEntry filter)."""
        src = (DIST / "find-page.js").read_text()
        self.assertIn(
            FIND_NEEDLE, src,
            "JEG-1867 K/DEF filter not found in find-page.js (check renderPickups)"
        )

    def test_waivers_page_js_has_kdef_filter_needle(self):
        """waivers-page.js contains the K/DEF strip logic."""
        src = (DIST / "waivers-page.js").read_text()
        self.assertIn(
            WAIVERS_NEEDLE, src,
            "JEG-1867 K/DEF filter not found in waivers-page.js (check renderAdds)"
        )

    def test_guard_dom_fails_without_kdef_checkbox(self):
        """The DOM check fails when #include-kdef is absent from find.html."""
        html = (DIST / "find.html").read_text()
        needle = 'id="include-kdef"'
        self.assertIn(needle, html, "needle id=include-kdef not found in find.html")
        broken = html.replace(needle, 'id="include-kdef-removed"')
        with serve(DIST, {"find.html": broken.encode()}) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, _ = self._page(browser, base, "find.html", full_paste_league())
                found = find_dom_errors(page)
                self.assertTrue(
                    any("include-kdef" in e for e in found),
                    "removing #include-kdef must be caught by find_dom_errors: " + str(found)
                )
                page.close()
            finally:
                browser.close()

    def test_guard_dom_fails_without_jump_button(self):
        """The DOM check fails when #jump-to-waivers is absent from find.html."""
        html = (DIST / "find.html").read_text()
        needle = 'id="jump-to-waivers"'
        self.assertIn(needle, html, "needle id=jump-to-waivers not found in find.html")
        broken = html.replace(needle, 'id="jump-to-waivers-removed"')
        with serve(DIST, {"find.html": broken.encode()}) as base, self.sync_playwright() as pw:
            browser = _launch(pw)
            try:
                page, _ = self._page(browser, base, "find.html", full_paste_league())
                found = find_dom_errors(page)
                self.assertTrue(
                    any("jump-to-waivers" in e for e in found),
                    "removing #jump-to-waivers must be caught by find_dom_errors: " + str(found)
                )
                page.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
