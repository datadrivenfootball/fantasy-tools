"""JEG-1577 (Jeremy, 2026-11-08): Explore (Pick players) applies "no price is an implied 0" to its ANALYST average.

A chart's fill-in estimate (row.estimated[k]) is not that chart's own number, so on explore.html it counts as 0 in the
analyst average, as on Team and Trading Partners (DDF.league.chartRows). A real null stays a dash. Also, the Learn glossary
"Value above waivers" must not say top starters always have a higher DDF Value (false for most TE starters).
"""
from __future__ import annotations

import re
import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_team_engine_parity import READY, _browser, seed_script, seeded_league

# The pinned data may have no weekly analyst charts (off-week), so every row gets synthetic CBS / USA Today / FantasyPros
# values, and every third row has its CBS value marked as a fill-in estimate. Installed before the engine publishes rows.
SYNTHETIC = r"""(() => {
  let C; const AN = ['cbs', 'usatoday', 'fantasypros'];
  const wrap = c => { const g = c.getAllRows; c.getAllRows = function () { return g.apply(this, arguments).map((r, i) => {
    const v = {...r.values, cbs: 10 + (i % 7), usatoday: 12 + (i % 5), fantasypros: 14 + (i % 3)};
    const est = i % 3 === 0 ? {...(r.estimated || {}), cbs: 'Estimated: no chart lists him'} : (r.estimated || {});
    return {...r, values: v, estimated: est}; }); }; return c; };
  Object.defineProperty(window, 'TradeValueCurveControls', {configurable: true, get() { return C; }, set(c) { C = c && c.getAllRows ? wrap(c) : c; }});
})();"""

READ = r"""() => {
  const C = window.TradeValueCurveControls, F = window.TradeValueFinder, AN = ['cbs', 'usatoday', 'fantasypros'];
  const byKey = new Map(C.getAllRows().map(r => [String(r.player_key), r]));
  const fx = v => typeof v === 'number' && isFinite(v) ? v.toFixed(1) : '—';
  const out = [];
  document.querySelectorAll('#roster-rows .prow').forEach(tr => {
    const r = byKey.get(tr.dataset.key); if (!r) return;
    const est = AN.some(k => (r.estimated || {})[k]);
    const v = {...r.values}; AN.forEach(k => { if ((r.estimated || {})[k]) v[k] = 0; });
    out.push({name: r.name, est, shown: tr.querySelector('.mkt').textContent.replace('▲', '').trim(),
      zero: fx(F.withChartAverage([{...r, values: v}], AN)[0].values[F.MARKET_KEY]),
      raw: fx(F.withChartAverage([r], AN)[0].values[F.MARKET_KEY])});
  });
  return out;
}"""


class ExploreAnalystZeroTest(unittest.TestCase):
    def test_estimate_counts_as_zero(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        if not (DIST / "explore.html").exists():
            raise _render_env.unavailable("dist explore page is not built")
        with serve(DIST) as base, sync_playwright() as pw:
            browser = _browser(pw)
            try:
                rows = []
                league = seeded_league()
                for me in (0, 5):  # two rosters, each with estimated players (every third engine row)
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    page.route(lambda u: not u.startswith(base), lambda route: route.abort())
                    page.add_init_script(SYNTHETIC)
                    page.add_init_script(seed_script({**league, "me": me}))
                    page.goto(f"{base}/explore.html", wait_until="networkidle", timeout=60000)
                    page.wait_for_function(READY, timeout=30000)
                    page.wait_for_selector("#roster-rows .prow", timeout=30000)
                    rows += page.evaluate(READ)
                    page.close()
            finally:
                browser.close()
        est = [r for r in rows if r["est"]]
        self.assertTrue(est, "fixture has no estimated player on my roster: the implied-0 case is not exercised")
        bad = [f"{r['name']}: shown {r['shown']} want {r['zero']} (raw {r['raw']})" for r in rows if r["shown"] != r["zero"]]
        self.assertEqual(bad, [], "\n".join(bad[:10]))
        self.assertTrue(any(r["zero"] != r["raw"] for r in est), "estimates do not move any average")

    def test_glossary_vaw_clause_true_everywhere(self):
        html = (DIST / "learn.html").read_text(encoding="utf-8")
        m = re.search(r'id="g-value-above-waivers".*?</dd>', html, re.S)
        self.assertIsNotNone(m)
        self.assertNotIn("top starters have a higher DDF Value than value above waivers", m.group(0))


if __name__ == "__main__":
    unittest.main()
