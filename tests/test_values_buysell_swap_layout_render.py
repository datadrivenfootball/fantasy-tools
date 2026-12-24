"""JEG-1761: the Buy / Sell "After selecting" swap panel lays out on desktop with the heading across the panel and the
Value comparison and Roster fit cards sharing one row; the phone layout stays one column in page order.

Before the fix the panel was a three-column grid and values-buysell.js inserts the injury-flag box (#bs-inj, empty when
no flag) before Roster fit, so the flag took the third cell and Roster fit wrapped into the narrow first column (~230px)
with the right half of the panel empty.
"""
from __future__ import annotations

import contextlib
import re
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import serve

LIVE = "() => document.body.classList.contains('values-live') && !!window.DDFValues && DDFValues.D.length > 100"

GEOM = """() => { const d = document.getElementById('bs-detail'), cs = getComputedStyle(d);
  const r = e => { const b = e.getBoundingClientRect(); return {l: b.left, t: b.top, w: b.width, h: b.height, r: b.right, b: b.bottom} };
  const inner = r(d); inner.l += parseFloat(cs.paddingLeft); inner.r -= parseFloat(cs.paddingRight); inner.w = inner.r - inner.l;
  const inj = document.getElementById('bs-inj');
  return {hidden: d.hidden, inner, head: r(d.querySelector('.bs-dhead')), vals: r(d.querySelector('.bs-box')),
    fit: r(document.getElementById('bs-fit')), act: r(d.querySelector('.bs-act')),
    inj: inj && inj.innerHTML ? r(inj) : null, injCell: inj ? getComputedStyle(inj).display !== 'none' : false,
    checks: document.querySelectorAll('#bs-fit .bs-checks li').length,
    order: [...d.children].filter(c => getComputedStyle(c).display !== 'none').sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top || a.getBoundingClientRect().left - b.getBoundingClientRect().left).map(c => c.id || c.className),
    overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth} }"""


# Roster fit is a checklist when enough charts are in, and one note when they are not (the data decides, JEG-1761
# re-land 2026-12-23). The layout has to hold for both, so each test measures the live state and then a full checklist.
CHECKLIST = """() => { document.getElementById('bs-fit').innerHTML = '<div class="bs-fithead"><h4>Roster fit</h4></div><ul class="bs-checks">'
  + '<li><span class="ok">✓</span> Your starters improve, and the other team keeps a full lineup after the swap</li>'.repeat(5) + '</ul>' }"""
# the public build's own columns for this panel (values.html, the <public> style block)
PUBLIC_CSS = Path(__file__).resolve().parents[1] / "app" / "next" / "values.html"


def setUpModule():
    _render_env.ensure_built()


class SwapPanelLayoutTest(unittest.TestCase):
    @contextlib.contextmanager
    def _page(self, width, height, mobile=False):
        try:
            from playwright.sync_api import Error as PlaywrightError, sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        with serve() as base, sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
            except PlaywrightError as exc:
                raise _render_env.unavailable(f"Chromium not available: {exc}") from exc
            try:
                ctx = browser.new_context(viewport={"width": width, "height": height}, has_touch=mobile, is_mobile=mobile)
                ctx.route(lambda u: not u.startswith("http://127.0.0.1"), lambda r: r.abort())
                page = ctx.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(f"{base}/values.html", wait_until="domcontentloaded", timeout=90000)
                page.wait_for_function(LIVE, timeout=60000)
                # a three-team league of top WRs, yours marked, so the default selection is a one-for-one swap
                wrs = page.evaluate("DDFValues.D.filter(p => p.pos === 'WR').slice(0, 36).map(p => [p.key, p.n])")
                teams = [{"id": f"t{i}", "name": f"Team {i}", "entries": [{"key": k, "name": n} for k, n in wrs[i::3]]} for i in range(3)]
                ws = {"v": 1, "activeId": "L1", "workspaces": [{"id": "L1", "name": "JEG-1761", "myTeamId": "t0", "teams": teams}]}
                page.evaluate("ws => localStorage.setItem('ddf.v2.workspaces', JSON.stringify(ws))", ws)
                page.goto(f"{base}/values.html#buy-sell", wait_until="domcontentloaded", timeout=90000)
                page.reload(wait_until="domcontentloaded")
                page.wait_for_function(LIVE + " && DDFValues.bs && DDFValues.bs.isLeague()", timeout=60000)
                page.wait_for_function("() => !document.getElementById('bs-detail').hidden && !!document.querySelector('#bs-fit h4')", timeout=30000)
                page.wait_for_timeout(300)
                yield page
                self.assertEqual([], errors)
            finally:
                browser.close()

    def _desktop(self, g, what):
        inner = g["inner"]
        self.assertGreaterEqual(g["head"]["w"], inner["w"] - 2, f"{what}: heading spans the panel")
        self.assertLess(abs(g["vals"]["t"] - g["fit"]["t"]), 2, f"{what}: Value comparison and Roster fit share a row")
        self.assertLess(g["vals"]["r"], g["fit"]["l"], f"{what}: Value comparison sits left of Roster fit")
        self.assertGreaterEqual(g["vals"]["w"], 300, f"{what}: Value comparison at least 300px")
        self.assertGreaterEqual(g["fit"]["w"], 450, f"{what}: Roster fit at least 450px")
        self.assertGreaterEqual(g["fit"]["r"], inner["r"] - 2, f"{what}: the cards fill the width (no empty right side)")
        self.assertLessEqual(g["vals"]["l"], inner["l"] + 2)
        self.assertGreaterEqual(g["act"]["t"], max(g["vals"]["b"], g["fit"]["b"]) - 1, f"{what}: the button sits under the cards")
        if g["inj"]:
            self.assertGreaterEqual(g["inj"]["w"], inner["w"] - 2, f"{what}: injury flag spans the panel")
            self.assertLessEqual(g["inj"]["b"], g["vals"]["t"], f"{what}: injury flag sits above the cards")
        self.assertEqual(0, g["overflow"], f"{what}: no horizontal page scroll")

    def test_desktop_1280_and_1440(self):
        for w in (1280, 1440):
            with self._page(w, 900) as page:
                self._desktop(page.evaluate(GEOM), f"{w}px")
                # without an injury flag the empty box takes no cell
                page.evaluate("document.getElementById('bs-inj').innerHTML = ''")
                g = page.evaluate(GEOM)
                self.assertFalse(g["injCell"], f"{w}px: an empty injury box is not laid out")
                self._desktop(g, f"{w}px, no flag")
                page.evaluate(CHECKLIST)
                g = page.evaluate(GEOM)
                self.assertEqual(5, g["checks"])
                self._desktop(g, f"{w}px, checklist")

    def test_public_build_keeps_heading_beside_roster_fit(self):
        """The public page has no Value comparison card: heading left, Roster fit in the wide right column."""
        html = PUBLIC_CSS.read_text(encoding="utf-8")
        css = next(b for b in re.findall(r"/\*<public>\n(.*?)</public>\*/", html, re.S) if ".bs-detail{" in b)
        with self._page(1280, 900) as page:
            page.evaluate("""css => { document.querySelector('#bs-detail > .bs-box:not(#bs-fit)').remove();
              document.getElementById('bs-inj').innerHTML = '';
              const s = document.createElement('style'); s.textContent = css; document.head.append(s) }""", css)
            g = page.evaluate("""() => { const r = e => e.getBoundingClientRect(), h = r(document.querySelector('#bs-detail .bs-dhead')),
              f = r(document.getElementById('bs-fit')); return {hr: h.right, ht: h.top, fl: f.left, ft: f.top, fw: f.width} }""")
        self.assertLess(g["hr"], g["fl"], "heading sits left of Roster fit")
        self.assertLess(abs(g["ht"] - g["ft"]), 2, "heading and Roster fit share a row")
        self.assertGreaterEqual(g["fw"], 600, "Roster fit takes the wide column")

    def test_phone_one_column_in_page_order(self):
        with self._page(375, 812, mobile=True) as page:
            page.evaluate(CHECKLIST)
            g = page.evaluate(GEOM)
            for k in ("head", "vals", "fit", "act"):
                self.assertGreaterEqual(g[k]["w"], g["inner"]["w"] - 2, f"phone: {k} is full width")
            expect = ["bs-dhead", "bs-box"] + (["bs-inj"] if g["inj"] else []) + ["bs-fit", "bs-act"]
            self.assertEqual(expect, g["order"], "phone: page order kept")
            self.assertEqual(0, g["overflow"], "phone: no horizontal page scroll")


if __name__ == "__main__":
    unittest.main()
