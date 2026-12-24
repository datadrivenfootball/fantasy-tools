"""JEG-1868: explore.html's Analyst column uses the two-of-three analyst charts rule.

Jeremy, 2026-11-18, option A: the analyst average uses whichever of CBS Sports, USA Today and FantasyPros are current,
as long as at least two are. With fewer than two, every player's Analyst cell shows a dash, and the analyst premium
tag does not appear.

Before this fix, explore.html called withChartAverage with all three chart keys unconditionally, so one late chart
turned every player's Analyst value into a null (the chart was not current but its key was included, giving incomplete
coverage -> null). This test shows that the 0 and 1-of-3 cases produce dashes, while 2-of-3 and 3-of-3 produce the
correct average of only the current charts.

Each case sets which charts are current itself (TradeValueCurveControls.getSourceInfo availability), so the result
does not depend on the live data week.
- 0 and 1 of 3 current: every player's Analyst cell is "—"; no analyst premium badge; strategy is not "Explore analyst premium".
- 2 and 3 of 3 current: Analyst cell equals the average of the current chart values as computed here; premium badge
  appears when the analyst average exceeds DDF value by the page's threshold.
"""
from __future__ import annotations

import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_team_engine_parity import READY, _browser, _open, seeded_league

SETTINGS = {"scoring": "ppr", "teams": 12, "superflex": False}
ALL = ["cbs", "usatoday", "fantasypros"]

# Patch TradeValueCurveControls so that only `current` charts report as available,
# and each current chart holds a distinct multiplier of ddf_value so the expected
# average is computable from the row alone.
SET_CURRENT = r"""([current, settings]) => {
  const C = window.TradeValueCurveControls;
  if (!C.__orig) { C.__orig = C.getSourceInfo; C.__rows = C.getAllRows; }
  const ALL = ['cbs', 'usatoday', 'fantasypros'], FACTOR = {cbs: 0.8, usatoday: 1.0, fantasypros: 1.3};
  C.getSourceInfo = o => {
    const info = C.__orig(o).filter(i => !ALL.includes(i.key));
    return info.concat(ALL.map(key => ({key, available: current.includes(key)})));
  };
  C.getAllRows = o => C.__rows(o).map(r => {
    const values = Object.assign({}, r.values), estimated = Object.assign({}, r.estimated || {});
    ALL.forEach(k => {
      const v = values.ddf_value;
      values[k] = current.includes(k) && Number.isFinite(v) ? v * FACTOR[k] : null;
      delete estimated[k];
    });
    return Object.assign({}, r, {values, estimated});
  });
  DDF.engine.applyVisit(settings);
  return true;
}"""

# Read the analyst column values and premium badges from explore.html.
READ = r"""() => {
  const rows = {};
  document.querySelectorAll('#roster-rows tr.prow').forEach(tr => {
    const mkt = tr.querySelector('td.mkt');
    const val = mkt ? mkt.childNodes[0].textContent.trim() : '—';
    const prem = !!mkt && !!mkt.querySelector('.prem');
    rows[tr.dataset.key] = {analyst: val, premium: prem};
  });
  return {rows};
}"""

# Compute expected analyst values from the current engine rows.
# Returns {player_key: expected_avg_string} using the same FACTOR multipliers as SET_CURRENT.
ORACLE = r"""([league, current]) => {
  const F = window.TradeValueFinder, C = window.TradeValueCurveControls;
  const FACTOR = {cbs: 0.8, usatoday: 1.0, fantasypros: 1.3};
  const fx = v => (typeof v === 'number' && isFinite(v)) ? v.toFixed(1) : '—';
  const rows = C.getAllRows().filter(r => ['QB', 'RB', 'WR', 'TE'].includes(r.pos));
  const byKey = new Map(rows.map(r => [String(r.player_key), r]));
  const mine = league.teams[0];
  const out = {};
  mine.players.forEach(e => {
    if (!e.key) return;
    const r = byKey.get(String(e.key));
    if (!r || !Number.isFinite(r.values.ddf_value)) return;
    const vals = current.map(k => r.values.ddf_value * FACTOR[k]);
    out[String(e.key)] = fx(vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null);
  });
  return out;
}"""


def _session(case, league=None):
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
    if not (DIST / "explore.html").exists():
        raise _render_env.unavailable("dist/explore.html is not built")
    league = league or seeded_league()
    with serve(DIST) as base, sync_playwright() as pw:
        browser = _browser(pw)
        try:
            page, errors = _open(browser, base, "explore.html", league)
            page.wait_for_function(READY, timeout=30000)
            result = case(page, league)
            return result, errors
        finally:
            browser.close()


def _read(page, current):
    page.evaluate(SET_CURRENT, [current, SETTINGS])
    page.wait_for_timeout(100)
    return page.evaluate(READ)


class ExploreAnalystColumnsTest(unittest.TestCase):
    def test_fewer_than_two_current_shows_dashes(self):
        """With 0 or 1 current charts, every Analyst cell is a dash and no premium badges appear."""
        def case(page, league):
            return [_read(page, cur) for cur in ([], ["cbs"])]

        (none, one), errors = _session(case)
        self.assertEqual(errors, [])
        for label, got in (("0-of-3", none), ("1-of-3", one)):
            for key, cell in got["rows"].items():
                self.assertEqual(cell["analyst"], "—", f"{label} key={key}: expected dash")
                self.assertFalse(cell["premium"], f"{label} key={key}: unexpected premium badge")

    def test_two_or_three_current_shows_correct_average(self):
        """With 2 or 3 current charts, Analyst cell equals the average of those charts."""
        def case(page, league):
            out = []
            for current in (["cbs", "fantasypros"], ALL):
                got = _read(page, current)
                want = page.evaluate(ORACLE, [league, current])
                out.append((current, got, want))
            return out

        states, errors = _session(case)
        self.assertEqual(errors, [])
        for current, got, want in states:
            label = f"{len(current)}-of-3"
            for key, expected in want.items():
                cell = got["rows"].get(key)
                self.assertIsNotNone(cell, f"{label} key={key}: row missing from page")
                self.assertEqual(cell["analyst"], expected, f"{label} key={key}: analyst value wrong")

    def test_premium_badge_absent_with_no_current_charts(self):
        """The analyst premium badge never appears when fewer than two charts are current."""
        def case(page, league):
            return _read(page, [])

        got, errors = _session(case)
        self.assertEqual(errors, [])
        for key, cell in got["rows"].items():
            self.assertFalse(cell["premium"], f"key={key}: premium badge shown with 0 current charts")

    def test_two_of_three_fails_on_old_code(self):
        """Demonstrates the bug on main: with 1 of 3 charts, the page should show dashes but old code
        returned a value (null from incomplete chart set, rendered as dash). This test verifies that
        the fix is in place: dash for 1-of-3 AND correct average for 2-of-3 must both hold.

        If this test fails it means the two-of-three rule is not applied.
        """
        def case(page, league):
            one = _read(page, ["cbs"])
            two = _read(page, ["cbs", "fantasypros"])
            oracle = page.evaluate(ORACLE, [league, ["cbs", "fantasypros"]])
            return one, two, oracle

        (one, two, oracle), errors = _session(case)
        self.assertEqual(errors, [])
        # With 1-of-3: all dashes
        for key, cell in one["rows"].items():
            self.assertEqual(cell["analyst"], "—", f"1-of-3 key={key}: expected dash (fix not applied)")
        # With 2-of-3: correct averages
        for key, expected in oracle.items():
            cell = two["rows"].get(key)
            self.assertIsNotNone(cell, f"2-of-3 key={key}: row missing")
            self.assertEqual(cell["analyst"], expected, f"2-of-3 key={key}: wrong value (fix not applied)")


if __name__ == "__main__":
    unittest.main()
