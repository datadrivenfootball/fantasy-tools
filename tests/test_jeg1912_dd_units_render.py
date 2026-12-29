"""JEG-1912: DDF values show a small "DD" suffix and a header caption on every next-app and v2 page.

Decisions (Jeremy):
- 2026-11-29: numbers get a small "DD" suffix and no $ sign.
- 2026-12-14, caption A, once in each page header: "DDF value, worth $1 per DD of a $200 draft budget",
  with hover on DD: "1 DD = $1 of a $200 draft budget".

Checks:
1. The caption is once in each page header (static).
2. In a browser with a seeded league: every DDF number on Pick players, Team, Trading partners, Waivers, Trade & Waiver
   Recommendations and Build a Trade has the unit, and no analyst chart number and no dash has it.
3. The rules in Node: the lineup blocks and the Waivers sentences have the unit on DDF Value only.
4. The word "DDF" stays where it was; the unit is added to it.
5. The v2 pages mark numbers only: an empty cell gets no unit.
6. Values: the table, player card, chart readout, risers, search, Buy / Sell and Overrides have it on DDF numbers only.
7. "DDF (Projection based)" is a DDF value too: it has the unit on Recommendations, Build a Trade and v2 Waivers.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import DIST, serve
from tests._served_weeks import route_pinned_weeks
from tests.test_team_engine_parity import APPLY, READY, seed_script, seeded_league
from tests.test_waivers_views import PAYLOAD, WAIVERS_JS, node

REPO = Path(__file__).resolve().parents[1]
NEXT = REPO / "app" / "next"
V2 = REPO / "app" / "v2"
DRAFT = REPO / "app" / "draft"

CAPTION_INNER = 'DDF value, worth $1 per <abbr title="1 DD = $1 of a $200 draft budget">DD</abbr> of a $200 draft budget'

# Pages that must carry the next-app caption
NEXT_PAGES = [
    "build.html", "explore.html", "find.html", "partners.html",
    "team.html", "teams.html", "values.html", "waivers.html",
]


class DdCaptionHtml(unittest.TestCase):
    """Every next-app page carries exactly one header caption."""

    def _page(self, name):
        return (NEXT / name).read_text(encoding="utf-8")

    def test_caption_present_in_all_next_pages(self):
        for name in NEXT_PAGES:
            with self.subTest(page=name):
                html = self._page(name)
                count = html.count('class="ddf-dd-caption"')
                self.assertEqual(count, 1, f"{name}: expected 1 .ddf-dd-caption, got {count}")

    def test_caption_text_correct(self):
        for name in NEXT_PAGES:
            with self.subTest(page=name):
                html = self._page(name)
                self.assertIn(CAPTION_INNER, html, f"{name}: caption text mismatch")

    def test_caption_inside_header(self):
        """The caption must come before </header>."""
        for name in NEXT_PAGES:
            with self.subTest(page=name):
                html = self._page(name)
                cap_pos = html.find('class="ddf-dd-caption"')
                hdr_close = html.find("</header>", cap_pos)
                self.assertGreater(hdr_close, cap_pos, f"{name}: caption is not inside <header>")


class DdCaptionCss(unittest.TestCase):
    """styles.css and draft.css define .ddf-dd-caption."""

    def test_next_styles_has_ddf_dd_caption_abbr(self):
        css = (NEXT / "styles.css").read_text(encoding="utf-8")
        self.assertIn('.ddf-dd-caption abbr', css)

    def test_draft_css_has_ddf_dd_caption(self):
        css = (DRAFT / "draft.css").read_text(encoding="utf-8")
        self.assertIn('.ddf-dd-caption', css)

    def test_v2_css_has_v2_dd_caption(self):
        css = (V2 / "v2.css").read_text(encoding="utf-8")
        self.assertIn('.v2-dd-caption', css)


class DdCaptionDraft(unittest.TestCase):
    """Draft page has the caption and draft-app.js has the KPI suffix."""

    def test_draft_index_has_caption(self):
        html = (DRAFT / "index.html").read_text(encoding="utf-8")
        self.assertIn('class="ddf-dd-caption"', html)
        self.assertIn(CAPTION_INNER, html)

    def test_draft_app_kpi_suffix(self):
        js = (DRAFT / "draft-app.js").read_text(encoding="utf-8")
        # Both KPI nodes should have the narrow-space DD small
        self.assertIn(r'\u202FDD', js)


class DdV2Caption(unittest.TestCase):
    """v2/shell.html has the v2-dd-caption."""

    def test_shell_has_v2_dd_caption(self):
        html = (V2 / "shell.html").read_text(encoding="utf-8")
        self.assertIn('class="v2-dd-caption"', html)
        self.assertIn(CAPTION_INNER.replace('class="ddf-dd-caption"', 'class="v2-dd-caption"')
                      if 'ddf-dd-caption' in CAPTION_INNER else CAPTION_INNER, html)


LINEUP = r"""
global.window = {}; require(process.argv[1]);
const p = (name, value, tag) => ({name, pos: 'RB', value, tag});
const lineup = key => ({key, before: 10, after: 14, delta: 4, flags: [], extra: [], moves: {in: [], out: []},
  rows: [{slot: 'RB', changed: true, before: p('Out', 6), after: p('In', 10, 'arrives')}, {slot: 'WR', changed: false, before: p('Same', 4), after: p('Same', 4)},
    {slot: 'TE', changed: true, before: p('None', null), after: p('Nil', null)}],
  bench: {left: [], joined: [], valueBefore: 1, valueAfter: 2, after: [p('Ben', 2)]}});
const L = window.DDFLineup, out = {};
['ddf_value', 'ddf_value_projections', 'chart_avg', 'fantasycalc', 'espn'].forEach(key => { const t = lineup(key), o = {who: 'you', title: 'T', basis: 'DDF'};
  out[key] = [L.html(t, {...o, size: 'line'}), L.html(t, {...o, size: 'full'}), L.html(t, {...o, size: 'changes'}), L.summary(t, o)].map(h => h.replace(/<[^>]+>/g, '')); });
console.log(JSON.stringify(out));
"""

WAIVERS = """
const out = {};
['ddf', 'basis', 'projections', 'market', 'src:fantasycalc', 'src:espn'].forEach(id => {
  const r = W.evaluateAll(ctxFor(id), mine, cands);
  out[id] = r.results.filter(x => x.totalDelta !== null).map(x => x.reason).concat(r.headline.text, r.combos.map(c => c.text));
});
return out;
"""


class DdRules(unittest.TestCase):
    """The unit is for DDF Value only, whatever the label beside the number says."""

    def test_lineup_blocks(self):
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        got = json.loads(subprocess.run(["node", "-e", LINEUP, str(NEXT / "ddf-lineup.js")], check=True, capture_output=True, text=True).stdout)
        for size in got.pop("ddf_value") + got.pop("ddf_value_projections"):
            self.assertIn("4.0 DD", size)
            self.assertNotIn("— DD", size)
        for key, sizes in got.items():
            for size in sizes:
                self.assertNotIn("DD", size.replace("DDF", ""), key)

    def test_waivers_sentences(self):
        got = node(WAIVERS_JS, WAIVERS, PAYLOAD)
        for line in got.pop("ddf") + got.pop("projections"):
            self.assertIn(" DD", line.replace("DDF", ""))
        for view, lines in got.items():
            self.assertTrue(lines, view)
            for line in lines:
                self.assertNotIn(" DD", line.replace("DDF", ""), view)

    def test_the_ddf_label_stays(self):
        build = (NEXT / "build-trade.js").read_text(encoding="utf-8")
        self.assertEqual(build.count("'DDF ' + p.ddf.toFixed(2) + ' DD'"), 2)
        # The one line without the unit: "starters 134.1 DDF, 100.2 charts" reads badly with it.
        self.assertIn("starters ${money(t.fund.starterValue)} DDF${mkt}", (V2 / "team-summary.js").read_text(encoding="utf-8"))

    def test_values_risers(self):
        """In Node: a day's data can hold no change since last week, so the page can have no row to read."""
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        lines = (NEXT / "values-chart.js").read_text(encoding="utf-8").splitlines()
        source = "\n".join(line for line in lines if line.startswith(("const num=", "const ddUnit=", "function li(")))
        rows = json.loads(subprocess.run(["node", "-e", source + "\nconsole.log(JSON.stringify([[20, 22], [22, 20]].map(([was, now]) => li({n: 'A', pos: 'RB', was, now, chg: now - was}))))"],
                                         check=True, capture_output=True, text=True).stdout)
        unit = '<span class="dd-unit">\u202fDD</span>'
        for row, change in zip(rows, ("20.0 → 22.0", "22.0 → 20.0")):
            self.assertIn(change + unit + "</span>", row)
            self.assertIn('data-decimals="1">2.0</span>' + unit, row, "the unit is outside the count-up span")

    def test_values_table_cell_in_both_builds(self):
        """The private and the public row are two code paths; only the private one is rendered below."""
        js = (NEXT / "values-chart.js").read_text(encoding="utf-8")
        self.assertEqual(js.count("${fx(p[k])}${k==='ddf'?ddUnit(p[k]):''}"), 2)
        self.assertEqual(js.count("<dt>DDF value${basisTag()}</dt><dd>${p.ddf.toFixed(1)}${ddUnit(p.ddf)}</dd>"), 2)


# A number with its unit ("12.3 DD"), or a dash. TEXT reads what a selector's elements show.
WITH_UNIT = r"^[+\u2212\u00b1]?\d+\.\d+[\s\u202f]DD$"
TEXT = "s => [...document.querySelectorAll(s)].map(e => e.textContent.trim())"
SET = "([id, v]) => { const e = document.getElementById(id); e.value = v; e.dispatchEvent(new Event('change', {bubbles: true})); }"


class DdRender(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        cls.league = seeded_league()
        del cls.league["teams"][0]["players"][1:3]   # two good players are available, so there are pickups
        cls._serve = serve(DIST)
        cls.base = cls._serve.__enter__()
        cls.addClassCleanup(cls._serve.__exit__, None, None, None)
        cls._pw = sync_playwright().start()
        cls.addClassCleanup(cls._pw.stop)
        cls.browser = cls._pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
        cls.addClassCleanup(cls.browser.close)

    def open(self, name, league=True):
        page = self.browser.new_page(viewport={"width": 390, "height": 844})
        self.addCleanup(page.close)
        page.route(lambda u: not u.startswith(self.base), lambda r: r.abort())
        route_pinned_weeks(page, DIST)
        page.add_init_script(seed_script(self.league if league else None))
        page.goto(f"{self.base}/{name}", wait_until="load", timeout=60000)
        if league:
            page.wait_for_function(READY, timeout=60000)
            page.evaluate(APPLY, ["ppr", 12, False])
        return page

    def check(self, page, selector, unit=True):
        got = [t for t in page.evaluate(TEXT, selector) if t != "—"]
        self.assertTrue(got, f"{selector}: no number to check")
        for text in got:
            (self.assertRegex if unit else self.assertNotRegex)(text, WITH_UNIT if unit else "DD(?!F)", selector)
        return got

    def fits(self, page):
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)

    def test_pick_players(self):
        page = self.open("explore.html")
        self.check(page, "#roster-rows td.ddf")
        self.assertFalse([t for t in page.evaluate(TEXT, "#roster-rows td.mkt") if "DD" in t])
        self.fits(page)

    def test_team(self):
        page = self.open("team.html")
        self.check(page, "#val-starter, #val-roster, #pos-grid tr[data-pos] td.num, #league-rows td:nth-child(2) .cell > span")
        lines = page.evaluate("() => [...document.querySelectorAll('#val-starter, #val-roster')].map(e => e.getClientRects()[0].height / parseFloat(getComputedStyle(e).fontSize))")
        self.assertTrue(all(n < 2 for n in lines), f"a total and its unit are on two lines: {lines}")
        self.fits(page)

    def test_partners(self):
        page = self.open("partners.html")
        self.check(page, "[data-v=ddf]")
        self.assertFalse([t for t in page.evaluate(TEXT, "[data-v=analyst], [data-v=live]") if "DD" in t])
        self.fits(page)

    def test_waivers(self):
        page = self.open("waivers.html")
        page.wait_for_selector("#adds [data-pickup]", timeout=60000)
        self.check(page, "#adds .wa-gain b")
        self.fits(page)

    def test_recommendations_follow_your_valuation(self):
        page = self.open("find.html")
        page.wait_for_selector("#pickup-cards [data-pickup]", state="attached", timeout=60000)
        self.check(page, "#pickup-cards .gain")
        page.evaluate(SET, ["your-valuation", "FantasyCalc"])
        page.wait_for_function("() => { const e = document.querySelector('#pickup-cards .pk-gain small'); return e && e.textContent.includes('FantasyCalc'); }", timeout=60000)
        self.check(page, "#pickup-cards .gain", unit=False)
        page.evaluate(SET, ["your-valuation", "DDF (Projection based)"])
        page.wait_for_function("() => { const e = document.querySelector('#pickup-cards .pk-gain small'); return e && e.textContent.includes('Projection based'); }", timeout=60000)
        self.check(page, "#pickup-cards .gain")

    def test_build_a_trade(self):
        give, get = (self.league["teams"][i]["players"][0]["name"].replace(" ", "%20") for i in (0, 1))
        page = self.open(f"build.html?mode=league&partner=Team%2002&give={give}&get={get}")
        page.wait_for_selector("[data-lineup-sum=you] .lu-d", timeout=60000)
        self.check(page, "#give-picker tr[data-key] td.number:nth-child(3)")
        self.assertFalse([t for t in page.evaluate(TEXT, "#give-picker tr[data-key] td.number:nth-child(4)") if "DD" in t])
        self.check(page, "[data-lineup-sum=you] .lu-d")
        # Trade charts: the DDF rows and a DDF verdict have the unit, every chart's row has none.
        rows = page.evaluate("""() => [...document.querySelectorAll('#charts .tc-row')].map(r => [r.querySelector('.tc-src strong').textContent,
          ...['.tc-c-give', '.tc-c-recv', '.tc-net b'].map(s => r.querySelector(s).textContent.endsWith('DD'))])""")
        self.assertTrue(any(r[0].startswith("DDF") for r in rows) and any(not r[0].startswith("DDF") for r in rows), rows)
        for name, *units in rows:
            self.assertEqual(units, [name.startswith("DDF")] * 3, name)
        headline = "() => [document.querySelector('#charts .tc-eyebrow').textContent, !!document.querySelector('#charts .tc-headline .dd-unit')]"
        self.assertEqual(page.evaluate(headline)[1], "by DDF" in page.evaluate(headline)[0])
        page.evaluate(SET, ["your-valuation", "FantasyCalc"])
        page.wait_for_function("() => document.querySelector('[data-lineup-sum=you]').textContent.includes('FantasyCalc')", timeout=60000)
        self.check(page, "[data-lineup-sum=you], [data-lineup-side=you]", unit=False)
        page.wait_for_function("() => document.querySelector('#charts .tc-eyebrow').textContent.includes('FantasyCalc')", timeout=60000)
        self.assertFalse(page.evaluate(headline)[1])
        page.evaluate(SET, ["your-valuation", "DDF (Projection based)"])
        page.wait_for_function("() => document.querySelector('[data-lineup-sum=you]').textContent.includes('DDF Value (projections)')", timeout=60000)
        self.check(page, "[data-lineup-sum=you] .lu-d")
        self.fits(page)

    def values(self, hash_=""):
        page = self.open("values.html" + hash_)
        page.wait_for_function("() => document.body.classList.contains('values-live') && DDFValues.D.length > 100 && !!DDFValues.find", timeout=60000)
        return page

    def test_values_table_and_card(self):
        page = self.values()
        page.evaluate("() => { const b = document.getElementById('fantasycalc'); if (!b.checked) b.click(); document.getElementById('vaw-on').click(); }")
        self.check(page, "#rows td.num:nth-child(2)")
        others = page.evaluate(TEXT, "#rows td.num:not(:nth-child(2))")
        self.assertTrue(others)
        self.assertFalse([t for t in others if "DD" in t], "a chart, above waivers or gap column has the unit")
        card = page.evaluate("""() => { document.querySelector('#rows tr[data-i]').click();
          return [...document.querySelectorAll('#values-card dt')].map(d => [d.textContent, d.nextElementSibling.textContent]); }""")
        for label, text in card:
            ddf = label.startswith(("DDF value", "Since last week"))
            (self.assertRegex if ddf else self.assertNotRegex)(text, WITH_UNIT if ddf else "DD", label)
        self.assertFalse([t for t in page.evaluate(TEXT, "#vchart text") if "DD" in t.replace("DDF", "")], "a chart label has the unit")
        self.fits(page)

    def test_values_readout(self):
        page = self.values()
        got = page.evaluate("""() => { DDFValues.fs.open(); const b = document.getElementById('vchart').getBoundingClientRect();
          document.getElementById('vchart').dispatchEvent(new PointerEvent('pointerdown', {pointerId: 1, clientX: b.x + b.width / 2, clientY: b.y + b.height / 2, bubbles: true}));
          return [...document.querySelectorAll('#vfs-readout .ro-chip')].map(e => [e.textContent.trim().split(' ')[0], e.querySelector('b').textContent]); }""")
        self.assertIn("DDF", dict(got))
        for name, text in got:
            (self.assertRegex if name == "DDF" else self.assertNotRegex)(text, WITH_UNIT if name == "DDF" else "DD", name)

    def test_values_search_buy_sell_and_overrides(self):
        page = self.values()
        name = page.evaluate("DDFValues.D[20].n")
        page.fill("#vfind-q", name)
        page.wait_for_selector("#vfind-list button[data-key]", timeout=20000)
        self.check(page, "#vfind-list .vfind-num")
        page.press("#vfind-q", "Enter")
        page.wait_for_selector("#vfind-card .vfind-stats", timeout=20000)
        self.check(page, "#vfind-card .vfind-num, #vfind-card .vfind-stats > div:first-child dd")
        self.check(page, "#vfind-card .vfind-gap, #vfind-card .vfind-stats > div:last-child dd", unit=False)
        self.fits(page)

        page.evaluate("() => DDFValues.go('buy-sell')")
        page.wait_for_selector("#bs-buy .bs-row", timeout=20000)
        self.check(page, ".bs-row .bs-ddf")
        self.check(page, ".bs-row .bs-mkt, .bs-row .bs-gap", unit=False)
        self.fits(page)

        page.evaluate("n => DDFValues.go('overrides', {player: n})", name)
        page.wait_for_function("n => document.getElementById('ov-name').textContent === n", arg=name, timeout=20000)
        self.check(page, "#ov-ddf")
        self.check(page, "#ov-mkt", unit=False)
        page.fill("#ov-num", "33")
        self.check(page, "#ov-comparables .ov-comp-val")
        page.click("#ov-apply")
        page.wait_for_function("() => document.querySelector('#rows .ovcell')", timeout=20000)
        self.assertEqual(page.evaluate(TEXT, "#ov-cur"), ["33.0 DD"])
        self.assertRegex(page.evaluate(TEXT, "#rows .ov-was")[0], r"^DDF \d+\.\d\u202fDD →$")
        self.assertEqual(page.evaluate(TEXT, "#rows .ov-now"), ["Yours 33.0\u202fDD"])
        self.fits(page)

    def test_v2_marks_numbers_only(self):
        page = self.open("v2-app.html", league=False)
        page.wait_for_selector("td.num[data-source=ddf_value]", state="attached", timeout=60000)
        bad = page.evaluate(r"""() => [...document.querySelectorAll('td.num[data-source^=ddf_value]')].filter(td => {
          const mark = td.querySelector('.v2-dd-suf'), number = /^\d/.test(td.textContent);
          return Boolean(mark) !== number || (mark && !getComputedStyle(mark, '::after').content.includes('DD')); }).length""")
        self.assertEqual(bad, 0)
        # A dash or a blank in a DDF cell, on every kind of element the unit was once drawn on.
        drawn = page.evaluate("""() => { const box = document.createElement('div'); document.body.append(box);
          box.innerHTML = '<table><tr data-source="ddf_value"><td class="num" data-source="ddf_value">—</td><td class="num" data-source="ddf_value"></td>'
            + '<td data-col="give">—</td><td data-col="receive">—</td><td data-col="net">—</td></tr></table><p class="v2-dhero-value" data-source="ddf_value">—</p>';
          return [...box.querySelectorAll('td, p')].map(e => getComputedStyle(e, '::after').content); }""")
        self.assertEqual(set(drawn), {"none"})


if __name__ == "__main__":
    unittest.main()
