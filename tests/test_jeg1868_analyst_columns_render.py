"""JEG-1868: explore.html's Analyst column uses the two-of-three analyst charts rule.

Jeremy, 2026-11-18, option A: the analyst average uses whichever of CBS Sports, USA Today and FantasyPros are current,
as long as at least two are. With fewer than two, every player's Analyst cell shows a dash, and the analyst premium
badge and "Explore analyst premium" strategy text do not appear.

Each case sets which charts are current itself (TradeValueCurveControls.getSourceInfo availability), so the result
does not depend on the live data week.
- 0 and 1 of 3 current: every Analyst cell is a dash, no premium badge, no "Explore analyst premium" strategy text.
- 2 and 3 of 3 current: Analyst cell equals the average of the current chart values as computed here; at least one
  player gets a premium badge (the FACTOR[fantasypros]=1.3 multiplier ensures this for the highest-DDF players).

Three boundary fixtures:
- pin_low: a player whose ddf_value is pinned to 30.0 so the analyst gap (1.05 * 30 - 30 = 1.5) is below
  NOISE_FLOOR=2.0; must NOT receive a premium badge.
- pin_missing: a player whose first current chart value is set to null; complete=false → analyst must show "—".
- Together these close three gaps that the former test left open:
  (a) the badge set must match exactly (not just be non-empty); a page that badges every player would fail because
      pin_low is in actual but not in expected.
  (b) NOISE_FLOOR=0 would badge pin_low; exact expected set excludes it.
  (c) averaging over non-null current charts would give a value for pin_missing; exact expected is "—".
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
# average is computable from the row alone. FACTOR[fantasypros]=1.3 means high-DDF
# players will show an analyst premium badge when both cbs and fantasypros are current.
#
# pins.low  - player key to pin with ddf_value=30.0 so gap=1.5 falls below NOISE_FLOOR=2.0.
# pins.missing - player key whose first current chart value is forced to null (complete=false → "—").
SET_CURRENT = r"""([current, settings, pins]) => {
  const C = window.TradeValueCurveControls;
  if (!C.__orig) { C.__orig = C.getSourceInfo; C.__rows = C.getAllRows; }
  const ALL = ['cbs', 'usatoday', 'fantasypros'], FACTOR = {cbs: 0.8, usatoday: 1.0, fantasypros: 1.3};
  const LOW_DDF = 30.0;    // pin_low: gap = (0.8+1.3)/2 * 30 - 30 = 1.5 < NOISE_FLOOR=2.0
  const MISS_DDF = 60.0;   // pin_missing: forced non-null ddf so the missing-chart effect is visible
  C.getSourceInfo = o => {
    const info = C.__orig(o).filter(i => !ALL.includes(i.key));
    return info.concat(ALL.map(key => ({key, available: current.includes(key)})));
  };
  C.getAllRows = o => C.__rows(o).map(r => {
    const values = Object.assign({}, r.values), estimated = Object.assign({}, r.estimated || {});
    const pkey = String(r.player_key);
    let ddf = values.ddf_value;
    if (pins && pins.low && pkey === String(pins.low)) { ddf = LOW_DDF; values.ddf_value = LOW_DDF; }
    if (pins && pins.missing && pkey === String(pins.missing)) { ddf = MISS_DDF; values.ddf_value = MISS_DDF; }
    const missingKey = pins && pins.missing && pkey === String(pins.missing) ? current[0] : null;
    ALL.forEach(k => {
      const isMissing = k === missingKey;
      values[k] = current.includes(k) && !isMissing && Number.isFinite(ddf) ? ddf * FACTOR[k] : null;
      delete estimated[k];
    });
    return Object.assign({}, r, {values, estimated});
  });
  DDF.engine.applyVisit(settings);
  return true;
}"""

# Read analyst column, premium badge, and strategy text from explore.html.
READ = r"""() => {
  const rows = {};
  document.querySelectorAll('#roster-rows tr.prow').forEach(tr => {
    const mkt = tr.querySelector('td.mkt');
    const strat = tr.querySelector('td.strat');
    rows[tr.dataset.key] = {
      analyst: mkt ? mkt.childNodes[0].textContent.trim() : '—',
      premium: !!mkt && !!mkt.querySelector('.prem'),
      strategy: strat ? strat.textContent.trim() : ''
    };
  });
  return {rows, count: Object.keys(rows).length};
}"""

# Compute expected analyst values and badge set from the patched engine rows.
# Returns {avgs: {key: str}, badges: [key]} using the same FACTOR / pin logic as SET_CURRENT.
# NOISE_FLOOR is read from the page so this oracle is independent of the hard-coded value.
ORACLE = r"""([league, current, pins]) => {
  const F = window.TradeValueFinder, C = window.TradeValueCurveControls;
  const FACTOR = {cbs: 0.8, usatoday: 1.0, fantasypros: 1.3};
  const NOISE_FLOOR = window.TS ? TS.NOISE_FLOOR : 2.0;
  const LOW_DDF = 30.0;   // must match SET_CURRENT
  const MISS_DDF = 60.0;  // must match SET_CURRENT
  const fx = v => (typeof v === 'number' && isFinite(v)) ? v.toFixed(1) : '—';
  const rows = C.getAllRows().filter(r => ['QB', 'RB', 'WR', 'TE'].includes(r.pos));
  const byKey = new Map(rows.map(r => [String(r.player_key), r]));
  const mine = league.teams[0];
  const avgs = {}, badges = [];
  mine.players.forEach(e => {
    if (!e.key) return;
    const pkey = String(e.key);
    const r = byKey.get(pkey);
    if (!r) return;
    // ddf_value: use pinned constants for pin_low and pin_missing
    let ddf = r.values.ddf_value;
    if (pins && pins.low && pkey === String(pins.low)) ddf = LOW_DDF;
    if (pins && pins.missing && pkey === String(pins.missing)) ddf = MISS_DDF;
    if (!Number.isFinite(ddf)) return;
    // first current chart is null for pin_missing player (complete=false)
    const missingKey = pins && pins.missing && pkey === String(pins.missing) ? current[0] : null;
    const vals = current.map(k => (k === missingKey ? null : ddf * FACTOR[k]));
    const complete = vals.every(v => v !== null);
    if (!complete) { avgs[pkey] = '—'; return; }
    const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
    avgs[pkey] = fx(avg);
    if (avg - ddf >= NOISE_FLOOR) badges.push(pkey);
  });
  return {avgs, badges};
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


def _read(page, current, pins=None):
    page.evaluate(SET_CURRENT, [current, SETTINGS, pins or {}])
    page.wait_for_timeout(100)
    return page.evaluate(READ)


class ExploreAnalystColumnsTest(unittest.TestCase):
    def test_fewer_than_two_current_shows_dashes(self):
        """With 0 or 1 current charts, every Analyst cell is a dash, no badge, no premium strategy."""
        def case(page, league):
            return [_read(page, cur) for cur in ([], ["cbs"])]

        (none, one), errors = _session(case)
        self.assertEqual(errors, [])
        for label, got in (("0-of-3", none), ("1-of-3", one)):
            self.assertGreater(got["count"], 0, f"{label}: no rows in page (empty page passes vacuously)")
            for key, cell in got["rows"].items():
                self.assertEqual(cell["analyst"], "—", f"{label} key={key}: expected dash")
                self.assertFalse(cell["premium"], f"{label} key={key}: unexpected premium badge")
                self.assertNotEqual(cell["strategy"], "Explore analyst premium",
                                    f"{label} key={key}: 'Explore analyst premium' strategy shown without charts")

    def test_two_or_three_current_shows_correct_average(self):
        """With 2 or 3 current charts, Analyst cell equals the average of those charts.

        Boundaries verified:
        - pin_low (ddf=30): gap=1.5 < NOISE_FLOOR=2.0 → never in badge set.
        - pin_missing: first current chart null → complete=false → analyst "—", never badged.
        - badge set matches exactly: a page that badges every player fails because pin_low is not expected.
        """
        league = seeded_league()
        players = [p for p in league["teams"][0]["players"]
                   if p.get("key") and p["pos"] in ("QB", "RB", "WR", "TE")]
        # pin_missing: first (highest-value) player so they are definitely priced in the engine;
        # first current chart forced null → complete=false → "—".
        pin_missing_key = str(players[0]["key"])
        # pin_low: second-to-last player; real ddf_value replaced by 30.0 → gap=1.5 always sub-floor.
        pin_low_key = str(players[-2]["key"])
        pins = {"low": pin_low_key, "missing": pin_missing_key}

        def case(page, league):
            out = []
            for current in (["cbs", "fantasypros"], ALL):
                got = _read(page, current, pins)
                oracle = page.evaluate(ORACLE, [league, current, pins])
                out.append((current, got, oracle))
            return out

        states, errors = _session(case, league)
        self.assertEqual(errors, [])
        for current, got, oracle in states:
            label = f"{len(current)}-of-3"
            self.assertGreater(got["count"], 0, f"{label}: no rows in page")
            # Exact badge set: a broken page that badges all players would include pin_low here
            actual_badges = {k for k, c in got["rows"].items() if c["premium"]}
            self.assertEqual(actual_badges, set(oracle["badges"]),
                             f"{label}: badge set mismatch; oracle={sorted(oracle['badges'])}, "
                             f"actual={sorted(actual_badges)}")
            # pin_low must never be in the expected badge set (gap=1.5 < NOISE_FLOOR=2.0)
            self.assertNotIn(pin_low_key, oracle["badges"],
                             f"{label}: pin_low player (ddf=30, gap=1.5) should not reach noise floor")
            # pin_missing must show dash (null in first current chart → complete=false)
            cell_missing = got["rows"].get(pin_missing_key)
            self.assertIsNotNone(cell_missing, f"{label}: pin_missing player row missing from page")
            self.assertEqual(cell_missing["analyst"], "—",
                             f"{label}: pin_missing player should show '—' not a partial avg")
            self.assertFalse(cell_missing["premium"],
                             f"{label}: pin_missing player should not be badged")
            # All analyst values match oracle
            for key, expected in oracle["avgs"].items():
                cell = got["rows"].get(key)
                self.assertIsNotNone(cell, f"{label} key={key}: row missing from page")
                self.assertEqual(cell["analyst"], expected, f"{label} key={key}: analyst value wrong")


if __name__ == "__main__":
    unittest.main()
