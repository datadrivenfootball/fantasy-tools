"""JEG-1760: every player on your team who is plotted on the Values chart gets a star, on every checked series, at every
player count and after zoom and reset; the "More sources" toggle lines up with the other items in the Sources row.

Before the fix the only star was a "★ " prefix on a DDF-series name label, tried only for your players at DDF >= 30 when
more than 12 are shown and dropped when it collided with a line or another label, so the legend said "★ Your players"
while no point had a star.
"""
from __future__ import annotations

import contextlib
import json
import unittest

from tests import _render_env
from tests._dist_server import serve

LIVE = "() => document.body.classList.contains('values-live') && !!window.DDFValues && DDFValues.D.length > 100"
# Ranks (0-based, by DDF Value at the default settings) of the players put on "your" team: four in the top 25, one in
# the top 50, one in the top 100. Picked by rank, not name, so a data refresh cannot move them out of the window.
MY_RANKS = (2, 9, 17, 23, 40, 70)

STARS = """() => {
  const shown = [...document.querySelectorAll('#vchart .values-hit')].map(c => c.getAttribute('aria-label').split(',')[0]);
  const series = [...document.querySelectorAll('#vchart path.vline, #vchart path.vline-d')].length;
  const stars = [...document.querySelectorAll('#vchart path.vstar')].map(s => [s.dataset.k, +s.dataset.i]);
  const mine = DDFValues.D.filter(p => p.star).map(p => p.n);
  const seriesKeys = [...new Set([...document.querySelectorAll('#vchart circle.vdot')].map(c => c.getAttribute('fill')))].length;
  const hx = [...document.querySelectorAll('#vchart .values-hit')].map(c => c.getAttribute('cx'));
  const dots = hx.map(x => [...document.querySelectorAll('#vchart circle.vdot')].filter(c => c.getAttribute('cx') === x).length);
  return {shown, mine, stars, seriesKeys, dots, legend: !document.getElementById('star-legend').hidden,
          count: document.getElementById('count').textContent};
}"""


def setUpModule():
    _render_env.ensure_built()


class YourStarsTest(unittest.TestCase):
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
                yield page, errors
                self.assertEqual([], errors)
            finally:
                browser.close()

    def _seed_league(self, page):
        top = page.evaluate("DDFValues.D.slice(0, 100).map(p => [p.key, p.n])")
        mine = [top[i] for i in MY_RANKS]
        ws = {"v": 1, "activeId": "L1", "workspaces": [{"id": "L1", "name": "JEG-1760", "myTeamId": "t1", "teams": [
            {"id": "t1", "name": "Mine", "entries": [{"key": k, "name": n} for k, n in mine]},
            {"id": "t2", "name": "Rival", "entries": [{"key": top[0][0], "name": top[0][1]}]}]}]}
        page.evaluate("ws => localStorage.setItem('ddf.v2.workspaces', JSON.stringify(ws))", ws)
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function(LIVE, timeout=60000)
        page.wait_for_timeout(400)
        return [n for _, n in mine]

    def _check(self, page, what):
        s = page.evaluate(STARS)
        self.assertTrue(s["legend"], f"{what}: legend shows")
        mine_shown = [i for i, n in enumerate(s["shown"]) if n in s["mine"]]
        nseries = s["seriesKeys"]
        self.assertGreaterEqual(nseries, 3, f"{what}: three series checked")
        for i in mine_shown:
            on = sorted(k for k, j in s["stars"] if j == i)
            self.assertGreaterEqual(s["dots"][i], 1, f"{what}: {s['shown'][i]} is plotted")
            self.assertEqual(s["dots"][i], len(on), f"{what}: {s['shown'][i]} has a star on every series he is plotted on ({on})")
        self.assertEqual(sum(s["dots"][i] for i in mine_shown), len(s["stars"]), f"{what}: no stars on other players")
        self.assertTrue(any(s["dots"][i] == nseries for i in mine_shown) or not mine_shown, f"{what}: a top player has all series")
        return mine_shown, s

    def test_stars_on_every_series_count_and_zoom(self):
        with self._page(1280, 900) as (page, _):
            names = self._seed_league(page)
            page.check("#src-avg")
            page.wait_for_timeout(200)
            expect = {"25": 4, "50": 5, "100": 6, "All": 6}
            for count, n in expect.items():
                page.click(f'button[data-count="{count}"]')
                page.wait_for_timeout(250)
                shown, s = self._check(page, f"count {count}")
                self.assertEqual(n, len(shown), f"count {count}: {json.dumps(s['count'])} plots {n} of {names}")
            page.click('button[data-count="25"]')
            # zoom to ranks 11-24 (two of yours: 18 and 24), then reset
            page.fill("#low-number", "11")
            page.dispatch_event("#low-number", "input")
            page.fill("#high-number", "24")
            page.dispatch_event("#high-number", "input")
            page.wait_for_timeout(250)
            shown, _ = self._check(page, "zoomed 11-24")
            self.assertEqual(2, len(shown), "zoomed: ranks 18 and 24 are yours")
            page.click("#reset")
            page.wait_for_timeout(250)
            shown, _ = self._check(page, "after reset")
            self.assertEqual(4, len(shown))

    def test_stars_on_phone(self):
        with self._page(375, 812, mobile=True) as (page, _):
            self._seed_league(page)
            page.check("#src-avg")
            page.wait_for_timeout(200)
            shown, _ = self._check(page, "phone count 25")
            self.assertEqual(4, len(shown))

    OVR = """() => { const box = e => e.getBBox();
      const g = document.querySelector('#vchart g.vovr'); if (!g) return null;
      const dia = box(g.querySelectorAll('path')[1]);
      const i = [...document.querySelectorAll('#vchart .values-hit')].findIndex(c => c.getAttribute('aria-label').includes('override'));
      const st = document.querySelector(`#vchart path.vstar[data-k="ddf"][data-i="${i}"]`);
      if (!st) return {i, dia, star: null};
      const b = box(st), ix = Math.max(0, Math.min(b.x + b.width, dia.x + dia.width) - Math.max(b.x, dia.x)),
            iy = Math.max(0, Math.min(b.y + b.height, dia.y + dia.height) - Math.max(b.y, dia.y));
      const cx = dia.x + dia.width / 2, cy = dia.y + dia.height / 2, sx = b.x + b.width / 2, sy = b.y + b.height / 2;
      const base = box(g.querySelector('circle')), by = base.y + base.height / 2;
      return {i, overlap: ix * iy / (dia.width * dia.height), dist: Math.hypot(sx - cx, sy - cy), r: b.width / 2,
              dx: Math.abs(sx - cx), baseGap: Math.abs(sy - by) - b.height / 2 - base.height / 2,
              top: b.y, bottom: b.y + b.height, H: document.querySelector('#vchart').viewBox.baseVal.height}; }"""

    def test_star_and_override_diamond_both_read(self):
        """Review findings on #1622: the star was drawn over the Override diamond, then slid left onto another rank."""
        for w, h, mobile in ((1280, 900, False), (375, 812, True)):
            with self._page(w, h, mobile) as (page, _):
                self._seed_league(page)
                key = page.evaluate("DDFValues.D.filter(p => p.star)[1].key")
                model = page.evaluate("k => DDF.engine.player(k).ddf", key)
                for count in ("25", "50", "All"):
                    page.click(f'button[data-count="{count}"]')
                    # Up, down a little, and close to the bottom edge, where the star has no room below the diamond.
                    for value in (model + 6, model - 3, 0.5):
                        if value == 0.5 and count != "All":
                            continue  # ranked outside the first 50
                        at = f"{w}px, {count} players, override {value:.1f}"
                        page.evaluate("([k, v]) => DDF.engine.overrides.set(k, v)", [key, value])
                        page.wait_for_function("([k, v]) => DDFValues.D.some(p => p.key === k && p.star && p.ov "
                                               "&& Math.abs(p.ddf - v) < 0.06)", arg=[key, value], timeout=10000)
                        page.wait_for_timeout(300)
                        o = page.evaluate(self.OVR)
                        self.assertIsNotNone(o, f"{at}: the override diamond is drawn")
                        self.assertGreaterEqual(o["i"], 0)
                        self.assertIn("overlap", o, f"{at}: the overridden player of yours still has a DDF star ({o})")
                        self.assertLessEqual(o["dx"], 0.5, f"{at}: the star stays on its own rank ({o})")
                        self.assertLessEqual(o["overlap"], 0.1, f"{at}: the star leaves the diamond visible ({o})")
                        self.assertGreaterEqual(o["baseGap"], 0, f"{at}: the star is clear of the base circle ({o})")
                        self.assertGreaterEqual(o["top"], -3, f"{at}: not cut off at the top ({o})")
                        self.assertLessEqual(o["bottom"], o["H"] - 57, f"{at}: not cut off at the bottom ({o})")
                    self._check(page, f"{w}px with override, {count} players")

    ALIGN = """() => { const mid = el => { const r = document.createRange(); r.selectNodeContents(el);
        const b = [...r.getClientRects()].filter(x => x.width > 0).pop(); return (b.top + b.bottom) / 2; };
      const s = document.querySelector('.values-section .vmore-src > summary');
      const row = [...document.querySelectorAll('.values-section .series > label, .values-section .series > span:not([hidden])')];
      const st = s.getBoundingClientRect();
      const same = row.filter(e => { const b = e.getBoundingClientRect(); return b.bottom > st.top && b.top < st.bottom; });
      return {summary: mid(s), row: same.map(mid), h: st.height}; }"""

    def test_more_sources_lines_up(self):
        for w, h, mobile in ((1280, 900, False), (375, 812, True)):
            with self._page(w, h, mobile) as (page, _):
                self._seed_league(page)
                a = page.evaluate(self.ALIGN)
                self.assertTrue(a["row"], f"{w}px: an item shares the row with More sources")
                for m in a["row"]:
                    self.assertLessEqual(abs(a["summary"] - m), 2, f"{w}px: More sources text centred with the row ({a})")
                self.assertGreaterEqual(a["h"], 38 if not mobile else 44, f"{w}px: tap target kept")


if __name__ == "__main__":
    unittest.main()
