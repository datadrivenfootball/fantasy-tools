"""Tests for app/draft/draft-news.js (JEG-1675).

Gate: python3 -m unittest tests.test_draft_news

Tests the pure checkInjuryChange function and the buildMap helper via
Node subprocess, and the loader with a fake fetch. Network is never hit.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _node():
    node = shutil.which("node")
    if node is None:
        raise unittest.SkipTest("node not installed")
    return node


def _run(js: str) -> object:
    """Run a JS snippet in the repo root, return parsed JSON output."""
    full = (
        "const DN = require('./app/draft/draft-news.js');"
        + js
    )
    result = subprocess.run(
        [_node(), "-e", full],
        capture_output=True, text=True, check=True, cwd=ROOT
    )
    return json.loads(result.stdout)


def _check(rows_json: str, pricing_date: str) -> dict:
    js = (
        "const rows = " + rows_json + ";"
        "process.stdout.write(JSON.stringify(DN.checkInjuryChange(rows, "
        + json.dumps(pricing_date) + ")));"
    )
    return _run(js)


# ---------------------------------------------------------------------------
# checkInjuryChange: edge cases on input
# ---------------------------------------------------------------------------

class CheckInjuryChangeEdge(unittest.TestCase):

    def test_null_rows_returns_unknown(self):
        r = _check("null", "2026-10-15")
        self.assertEqual(r["result"], "unknown")
        self.assertIsNone(r["before"])
        self.assertIsNone(r["after"])
        self.assertIsNone(r["changeDate"])

    def test_empty_rows_returns_unknown(self):
        r = _check("[]", "2026-10-15")
        self.assertEqual(r["result"], "unknown")

    def test_falsy_pricing_date_returns_unknown(self):
        js = (
            "const rows = [{snapshotDate:'2026-10-20',injuryStatus:'Out'}];"
            "process.stdout.write(JSON.stringify(DN.checkInjuryChange(rows, null)));"
        )
        r = _run(js)
        self.assertEqual(r["result"], "unknown")

    def test_empty_string_pricing_date_returns_unknown(self):
        js = (
            "const rows = [{snapshotDate:'2026-10-20',injuryStatus:'Out'}];"
            "process.stdout.write(JSON.stringify(DN.checkInjuryChange(rows, '')));"
        )
        r = _run(js)
        self.assertEqual(r["result"], "unknown")


# ---------------------------------------------------------------------------
# checkInjuryChange: pricing date before history
# ---------------------------------------------------------------------------

class CheckInjuryChangePricingBeforeHistory(unittest.TestCase):
    """Season projections were pulled 2026-09-11; history starts 2026-10-09.
    Any pricingDate before the player's first row must return unknown."""

    def test_pricing_before_first_row_unknown(self):
        rows = '[{"snapshotDate":"2026-10-09","injuryStatus":null},' \
               '{"snapshotDate":"2026-10-10","injuryStatus":"Out"}]'
        r = _check(rows, "2026-09-11")
        self.assertEqual(r["result"], "unknown")

    def test_pricing_equal_first_row_not_unknown(self):
        # pricingDate == firstDate: history covers it, should not be unknown
        rows = '[{"snapshotDate":"2026-10-09","injuryStatus":null},' \
               '{"snapshotDate":"2026-10-10","injuryStatus":"Out"}]'
        r = _check(rows, "2026-10-09")
        # Status at pricing = null; changed to Out on 2026-10-10 -> changed
        self.assertEqual(r["result"], "changed")
        self.assertIsNone(r["before"])
        self.assertEqual(r["after"], "Out")
        self.assertEqual(r["changeDate"], "2026-10-10")


# ---------------------------------------------------------------------------
# checkInjuryChange: same-day policy
# ---------------------------------------------------------------------------

class CheckInjuryChangeSameDay(unittest.TestCase):
    """A row dated the same day as pricingDate counts as BEFORE (not after)."""

    def test_same_day_row_treated_as_before(self):
        # pricingDate=2026-10-15; row on 2026-10-15 is "Questionable" (before).
        # Row on 2026-10-16 is "Out" (after). Should be "changed".
        rows = '[{"snapshotDate":"2026-10-15","injuryStatus":"Questionable"},' \
               '{"snapshotDate":"2026-10-16","injuryStatus":"Out"}]'
        r = _check(rows, "2026-10-15")
        self.assertEqual(r["result"], "changed")
        self.assertEqual(r["before"], "Questionable")
        self.assertEqual(r["after"], "Out")
        self.assertEqual(r["changeDate"], "2026-10-16")

    def test_same_day_row_only_unchanged(self):
        # Only one row, dated same day as pricing. No rows after -> unchanged.
        rows = '[{"snapshotDate":"2026-10-15","injuryStatus":"Questionable"}]'
        r = _check(rows, "2026-10-15")
        self.assertEqual(r["result"], "unchanged")
        self.assertEqual(r["before"], "Questionable")
        self.assertIsNone(r["changeDate"])


# ---------------------------------------------------------------------------
# checkInjuryChange: status changed after pricing
# ---------------------------------------------------------------------------

class CheckInjuryChangeChanged(unittest.TestCase):

    def test_null_to_out_is_changed(self):
        rows = '[{"snapshotDate":"2026-10-10","injuryStatus":null},' \
               '{"snapshotDate":"2026-10-20","injuryStatus":"Out"}]'
        r = _check(rows, "2026-10-15")
        self.assertEqual(r["result"], "changed")
        self.assertIsNone(r["before"])
        self.assertEqual(r["after"], "Out")

    def test_out_to_null_recovery_is_changed(self):
        # A recovery (Out -> null) also counts as a change.
        rows = '[{"snapshotDate":"2026-10-10","injuryStatus":"Out"},' \
               '{"snapshotDate":"2026-10-20","injuryStatus":null}]'
        r = _check(rows, "2026-10-15")
        self.assertEqual(r["result"], "changed")
        self.assertEqual(r["before"], "Out")
        self.assertIsNone(r["after"])
        self.assertEqual(r["changeDate"], "2026-10-20")

    def test_questionable_to_ir_is_changed(self):
        rows = '[{"snapshotDate":"2026-10-10","injuryStatus":"Questionable"},' \
               '{"snapshotDate":"2026-10-20","injuryStatus":"IR"}]'
        r = _check(rows, "2026-10-12")
        self.assertEqual(r["result"], "changed")
        self.assertEqual(r["before"], "Questionable")
        self.assertEqual(r["after"], "IR")

    def test_latest_status_wins_over_first_change(self):
        rows = '[{"snapshotDate":"2026-10-10","injuryStatus":null},' \
               '{"snapshotDate":"2026-10-18","injuryStatus":"Doubtful"},' \
               '{"snapshotDate":"2026-10-25","injuryStatus":"Out"},' \
               '{"snapshotDate":"2026-10-30","injuryStatus":"Out"}]'
        r = _check(rows, "2026-10-15")
        self.assertEqual(r["result"], "changed")
        self.assertIsNone(r["before"])
        self.assertEqual(r["after"], "Out")
        self.assertEqual(r["changeDate"], "2026-10-25")

    def test_hurt_and_recovered_since_pricing_is_unchanged(self):
        rows = '[{"snapshotDate":"2026-10-10","injuryStatus":null},' \
               '{"snapshotDate":"2026-10-18","injuryStatus":"Out"},' \
               '{"snapshotDate":"2026-10-25","injuryStatus":null}]'
        r = _check(rows, "2026-10-15")
        self.assertEqual(r["result"], "unchanged")
        self.assertIsNone(r["after"])
        self.assertIsNone(r["changeDate"])


class Loader(unittest.TestCase):

    def test_reads_every_page(self):
        r = _run("""
          const all = Array.from({length: 1001}, (_, i) => ({player_key: i + 1,
            snapshot_date: '2026-10-10', injury_status: null}));
          let calls = 0;
          const fetch = u => { calls++; const o = Number(new URL(u).searchParams.get('offset'));
            return Promise.resolve({ok: true, json: () => Promise.resolve(all.slice(o, o + 1000))}); };
          DN.loadInjuryStatus({fetch}).then(m => process.stdout.write(
            JSON.stringify({size: m.size, calls})));
        """)
        self.assertEqual(r, {"size": 1001, "calls": 2})

    def test_http_error_rejects(self):
        r = _run("""
          DN.loadInjuryStatus({fetch: () => Promise.resolve({ok: false, status: 401})})
            .catch(e => process.stdout.write(JSON.stringify(e.message)));
        """)
        self.assertIn("401", r)


class MigrationAccess(unittest.TestCase):

    def test_public_roles_are_cleared_then_given_select_only(self):
        sql = (ROOT / "supabase/migrations/draft_injury_status_20261229.sql").read_text()
        revoke = "revoke all on public.draft_injury_status from public, anon, authenticated;"
        grant = "grant select on public.draft_injury_status to anon, authenticated;"
        self.assertIn(revoke, sql)
        self.assertLess(sql.index(revoke), sql.index(grant))
        self.assertEqual(sql.count("\ngrant "), 1)


# ---------------------------------------------------------------------------
# checkInjuryChange: status unchanged after pricing
# ---------------------------------------------------------------------------

class CheckInjuryChangeUnchanged(unittest.TestCase):

    def test_same_status_after_pricing(self):
        rows = '[{"snapshotDate":"2026-10-10","injuryStatus":"Questionable"},' \
               '{"snapshotDate":"2026-10-20","injuryStatus":"Questionable"}]'
        r = _check(rows, "2026-10-15")
        self.assertEqual(r["result"], "unchanged")
        self.assertEqual(r["before"], "Questionable")
        self.assertIsNone(r["changeDate"])

    def test_null_status_unchanged(self):
        # Healthy before and after.
        rows = '[{"snapshotDate":"2026-10-10","injuryStatus":null},' \
               '{"snapshotDate":"2026-10-20","injuryStatus":null}]'
        r = _check(rows, "2026-10-15")
        self.assertEqual(r["result"], "unchanged")
        self.assertIsNone(r["before"])
        self.assertIsNone(r["after"])

    def test_no_rows_after_pricing(self):
        # Only rows before/on pricingDate, nothing after.
        rows = '[{"snapshotDate":"2026-10-10","injuryStatus":"Out"},' \
               '{"snapshotDate":"2026-10-14","injuryStatus":"Out"}]'
        r = _check(rows, "2026-10-15")
        self.assertEqual(r["result"], "unchanged")

    def test_all_rows_on_pricing_date_unchanged(self):
        rows = '[{"snapshotDate":"2026-10-15","injuryStatus":"Out"}]'
        r = _check(rows, "2026-10-15")
        self.assertEqual(r["result"], "unchanged")


# ---------------------------------------------------------------------------
# buildMap: duplicate player_key consolidation
# ---------------------------------------------------------------------------

class BuildMap(unittest.TestCase):
    """Two sleeper_ids may share a player_key; the view resolves to one row per
    (player_key, snapshot_date), so buildMap sees only player_key.
    Verify the map groups rows by player_key and sorts ascending."""

    def _build(self, rows_json: str) -> dict:
        js = (
            "const rows = " + rows_json + ";"
            "const m = DN._buildMap(rows);"
            "const out = {};"
            "m.forEach(function(v, k) { out[k] = v; });"
            "process.stdout.write(JSON.stringify(out));"
        )
        return _run(js)

    def test_groups_by_player_key(self):
        rows = json.dumps([
            {"player_key": 10, "snapshot_date": "2026-10-10", "injury_status": None},
            {"player_key": 10, "snapshot_date": "2026-10-15", "injury_status": "Out"},
            {"player_key": 20, "snapshot_date": "2026-10-10", "injury_status": "IR"},
        ])
        out = self._build(rows)
        self.assertIn("10", out)
        self.assertIn("20", out)
        self.assertEqual(len(out["10"]["rows"]), 2)
        self.assertEqual(len(out["20"]["rows"]), 1)

    def test_rows_sorted_ascending(self):
        rows = json.dumps([
            {"player_key": 10, "snapshot_date": "2026-10-15", "injury_status": "Out"},
            {"player_key": 10, "snapshot_date": "2026-10-10", "injury_status": None},
        ])
        out = self._build(rows)
        dates = [r["snapshotDate"] for r in out["10"]["rows"]]
        self.assertEqual(dates, sorted(dates))

    def test_null_player_key_skipped(self):
        rows = json.dumps([
            {"player_key": None, "snapshot_date": "2026-10-10", "injury_status": "Out"},
            {"player_key": 10,   "snapshot_date": "2026-10-10", "injury_status": None},
        ])
        out = self._build(rows)
        self.assertNotIn("null", out)
        self.assertIn("10", out)

    def test_injury_status_null_preserved(self):
        # null injury_status must be kept, not dropped.
        rows = json.dumps([
            {"player_key": 5, "snapshot_date": "2026-10-10", "injury_status": None},
        ])
        out = self._build(rows)
        self.assertIsNone(out["5"]["rows"][0]["injuryStatus"])


if __name__ == "__main__":
    unittest.main()
