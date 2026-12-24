"""JEG-2132: build.html roster picker's Analyst column uses the two-of-three analyst charts rule.

Jeremy, 2026-11-18, option A: the analyst average uses whichever of CBS Sports, USA Today and FantasyPros are current,
as long as at least two are. With fewer than two, every player's Analyst cell shows a dash.

Before this fix, rec() averaged all three values unconditionally, so a late chart produced a dash even when two were
current.  After the fix, rec() calls DDF.league.analystCharts() (the shared helper, same as find-engine.js and
explore.html) and averages only the returned charts.

Cases tested:
- 0 and 1 of 3 current: every Analyst cell is "—".
- 2 and 3 of 3 current: Analyst cell equals the average of the current chart values as computed by the oracle (at
  least one real number must appear).
- Same player: give-picker and get-picker show the same analyst value (both use rec(), the shared source).
- If a current chart has no value for a player (null), that player's cell is "—" (the same rule as Pick players).
"""
from __future__ import annotations

import unittest

import json

from tests import _render_env
from tests._dist_server import DIST, serve
from tests._served_weeks import pinned_documents
from tests.test_team_engine_parity import _browser, seeded_league

# JS snippet: seed the league via ddf.v2.workspaces (localStorage workspace format, same approach as
# test_build_offer_render.py). Takes a list of player key strings, splits them alternately across two teams.
# When keys is null, clears storage only (no league).
_SEED_JS = r"""(keys) => {
  try { localStorage.clear(); sessionStorage.clear(); } catch (_) {}
  if (!keys || !keys.length) return;
  const team = (id, name, list) => ({id, name, entries: list.map(k => ({key: k}))});
  const a = keys.filter((_, i) => i % 2 === 0), b = keys.filter((_, i) => i % 2 === 1);
  localStorage.setItem('ddf.v2.workspaces', JSON.stringify({
    v: 1, activeId: 'w',
    workspaces: [{id: 'w', name: 'Test League', myTeamId: 'a',
      teams: [team('a', 'My Team', a), team('b', 'Other Team', b)]}]
  }));
}"""

SETTINGS = {"scoring": "ppr", "teams": 12, "superflex": False}
ALL = ["cbs", "usatoday", "fantasypros"]

# Patch TradeValueCurveControls so that only `current` charts report as available,
# and each current chart holds a distinct multiplier of ddf_value so the oracle
# can reconstruct the expected average from the row alone.
# FACTOR[fantasypros]=1.3: at two charts (cbs + fantasypros) the avg is 1.05 * ddf, > ddf.
#
# pins.missing - player whose first current chart value is forced to null → complete=false → "—".
# pins.pinned  - {key: ddf_value} map; players that need artificial ddf_value because the dist
#                data has ddf_value=null for all players (data quality: live charts use _adjusted keys).
SET_CURRENT = r"""([current, settings, pins]) => {
  const C = window.TradeValueCurveControls;
  if (!C.__orig2132) { C.__orig2132 = C.getSourceInfo; C.__rows2132 = C.getAllRows; }
  const ALL = ['cbs', 'usatoday', 'fantasypros'], FACTOR = {cbs: 0.8, usatoday: 1.0, fantasypros: 1.3};
  const pinned = (pins && pins.pinned) || {};
  C.getSourceInfo = o => {
    const info = C.__orig2132(o).filter(i => !ALL.includes(i.key));
    return info.concat(ALL.map(key => ({key, available: current.includes(key)})));
  };
  C.getAllRows = o => C.__rows2132(o).map(r => {
    const values = Object.assign({}, r.values), estimated = Object.assign({}, r.estimated || {});
    const pkey = String(r.player_key);
    // Use pinned ddf_value if provided (live dist has ddf_value=null for all players).
    if (Object.prototype.hasOwnProperty.call(pinned, pkey)) {
      values.ddf_value = pinned[pkey];
    }
    const ddf = values.ddf_value;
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

# Read analyst column from the give-picker and get-picker on build.html.
# Returns {give: {key: value_string, ...}, get: {key: value_string, ...}, count_give, count_get}.
READ = r"""() => {
  const fmt = v => (typeof v === 'number' && isFinite(v)) ? v.toFixed(2) : '—';
  const readPicker = id => {
    const rows = {};
    document.querySelectorAll('#' + id + ' tr[data-key]').forEach(tr => {
      if (tr.hidden) return;
      const cells = tr.querySelectorAll('td.number');
      rows[tr.dataset.key] = cells.length >= 2 ? cells[1].textContent.trim() : '—';
    });
    return rows;
  };
  const give = readPicker('give-picker'), get = readPicker('get-picker');
  return {give, get, count_give: Object.keys(give).length, count_get: Object.keys(get).length};
}"""

# Independent oracle: compute expected analyst values from the patched rows.
# Returns {avgs: {key: value_string}} for pinned players (which have known non-null ddf_value).
ORACLE = r"""([current, pins]) => {
  const FACTOR = {cbs: 0.8, usatoday: 1.0, fantasypros: 1.3};
  const finite = v => typeof v === 'number' && isFinite(v);
  const fmt = v => finite(v) ? v.toFixed(2) : '—';
  const pinned = (pins && pins.pinned) || {};
  const avgs = {};
  Object.entries(pinned).forEach(([pkey, ddf]) => {
    if (!finite(ddf)) return;
    const missingKey = pins && pins.missing && pkey === String(pins.missing) ? current[0] : null;
    const vals = current.map(k => (k === missingKey ? null : ddf * FACTOR[k]));
    const complete = vals.every(v => v !== null);
    if (!complete) { avgs[pkey] = '—'; return; }
    const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
    avgs[pkey] = fmt(avg);
  });
  return {avgs};
}"""

BUILD_LIVE = "() => document.body.classList.contains('build-live')"
PICKER_ROWS = "() => document.querySelectorAll('#give-picker tr[data-key]').length"


def _league_keys(league):
    """Extract all player key strings from a seeded_league() dict."""
    keys = []
    for team in (league or {}).get("teams", []):
        for p in team.get("players", []):
            k = p.get("key")
            if k:
                keys.append(str(k))
    return keys


def _session(case, league=None):
    try:
        from playwright.sync_api import sync_playwright, Error as PlaywrightError
    except Exception as exc:  # noqa: BLE001
        raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
    if not (DIST / "build.html").exists():
        raise _render_env.unavailable("dist/build.html is not built")
    league = league or seeded_league()
    keys = _league_keys(league)
    with (serve(DIST, {path: text.encode()
                       for path, text in pinned_documents(DIST).items()}) as base,
          sync_playwright() as pw):
        try:
            browser = _browser(pw)
        except _render_env.UnavailableError:
            raise
        try:
            # Seed the league via ddf.v2.workspaces (localStorage workspace format, same as
            # test_build_offer_render.py). The page auto-detects the workspace and switches to
            # league mode; no ?mode=league in the URL is needed.
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            keys_json = json.dumps(keys)
            page.add_init_script(f"({_SEED_JS})({keys_json})")
            # Use wait_until="load" (not "networkidle"): build.html fetches JSON assets that keep
            # the network busy while the engine loads, so "networkidle" times out.
            page.goto(f"{base}/build.html", wait_until="load", timeout=60000)
            # BUILD_LIVE class is set after the engine + league are ready and the page has rendered.
            page.wait_for_function(BUILD_LIVE, timeout=60000)
            # Wait for picker rows to populate (the page switches to league mode when a workspace is set).
            page.wait_for_function(f"() => ({PICKER_ROWS})() > 0", timeout=20000)
            result = case(page)
            ctx.close()
            return result, errors
        finally:
            browser.close()


def _apply(page, current, pins=None):
    """Patch sources so only `current` charts are available, trigger re-render, read results."""
    page.evaluate(SET_CURRENT, [current, SETTINGS, pins or {}])
    page.wait_for_timeout(300)
    return page.evaluate(READ)


class BuildAnalystColumnsRenderTest(unittest.TestCase):
    """build.html roster picker Analyst column uses the two-of-three rule (JEG-2132)."""

    def test_fewer_than_two_current_shows_dashes(self):
        """With 0 or 1 current charts, every visible Analyst cell is '—'."""
        def case(page):
            return [_apply(page, cur) for cur in ([], ["cbs"])]

        (none, one), errors = _session(case)
        self.assertEqual(errors, [])
        for label, got in (("0-of-3", none), ("1-of-3", one)):
            self.assertGreater(got["count_give"], 0,
                               f"{label}: give-picker is empty (vacuously passes)")
            for key, val in got["give"].items():
                self.assertEqual(val, "—", f"{label} give key={key}: expected dash, got {val!r}")
            for key, val in got["get"].items():
                self.assertEqual(val, "—", f"{label} get key={key}: expected dash, got {val!r}")

    def test_two_or_three_current_shows_correct_average(self):
        """With 2 or 3 current charts, Analyst cell equals the oracle average.

        Also checks:
        - At least one pinned player has a real numeric value (non-dash) in the give-picker.
        - A pinned player whose first current chart is null shows "—" (complete=false rule).
        - For the same player key, give-picker and get-picker show identical values.

        Note: the live dist has ddf_value=null for all players (chart data uses _adjusted keys).
        The patch injects artificial ddf_value for two specific player keys ('pinned') so the
        oracle can compute expected averages. The 'missing' key is one of those pinned players,
        with its first current chart forced to null.
        """
        league = seeded_league()
        # Collect player keys from the workspace "my team" (even-indexed in _league_keys output).
        all_keys = _league_keys(league)
        my_keys = [k for k in all_keys[::2] if k]  # even-indexed → workspace team 'a'
        if len(my_keys) < 2:
            raise _render_env.unavailable("seeded league has fewer than 2 skill players with keys")

        # Pin two players with known DDF values so the oracle can compute expected averages.
        # pin_normal gets a numeric value; pin_missing gets "—" (first current chart → null).
        pin_normal_key = my_keys[0]
        pin_missing_key = my_keys[1]
        PINNED_DDF = {pin_normal_key: 50.0, pin_missing_key: 60.0}
        pins = {"pinned": PINNED_DDF, "missing": pin_missing_key}

        def case(page):
            out = []
            for current in (["cbs", "fantasypros"], ALL):
                got = _apply(page, current, pins)
                oracle = page.evaluate(ORACLE, [current, pins])
                out.append((current, got, oracle))
            return out

        states, errors = _session(case, league)
        self.assertEqual(errors, [])
        for current, got, oracle in states:
            label = f"{len(current)}-of-3"
            self.assertGreater(got["count_give"], 0, f"{label}: give-picker is empty")

            # pin_normal must have a real value (guards against all-dash regressions).
            cell_normal_give = got["give"].get(pin_normal_key)
            self.assertIsNotNone(cell_normal_give,
                                 f"{label}: pin_normal key={pin_normal_key} not in give-picker")
            self.assertNotEqual(cell_normal_give, "—",
                                f"{label}: pin_normal shows '—' — the two-of-three rule is not active")

            # pin_missing must show "—" (null in first current chart → complete=false).
            cell_missing_give = got["give"].get(pin_missing_key)
            if cell_missing_give is not None:
                self.assertEqual(cell_missing_give, "—",
                                 f"{label}: pin_missing (null chart) should show '—' not {cell_missing_give!r}")

            # Every oracle-computed value matches the picker display.
            for key, expected in oracle["avgs"].items():
                cell = got["give"].get(key)
                if cell is None:
                    continue  # player not shown on this side; fine
                self.assertEqual(cell, expected,
                                 f"{label} give key={key}: got {cell!r}, expected {expected!r}")
                # Same player on the get-picker must match (Build a Trade vs Pick players parity).
                cell_get = got["get"].get(key)
                if cell_get is not None:
                    self.assertEqual(cell_get, expected,
                                     f"{label} get key={key}: get-picker shows {cell_get!r}, "
                                     f"give-picker shows {cell!r}; both sides must agree")


if __name__ == "__main__":
    unittest.main()
