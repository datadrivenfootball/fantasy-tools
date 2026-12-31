"""Tests for app/draft/draft-news.js (JEG-1675).

Gate: python3 -m unittest tests.test_draft_news

Tests the pure checkInjuryChange function and the buildMap helper via
Node subprocess, and the loader with a fake fetch. Network is never hit.
"""
from __future__ import annotations

import json
import re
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
        # No Content-Range in the stub (old-style): sequential fallback using
        # firstRows, so 1001 rows = 2 fetches (page 0, page 1).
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

    def test_asks_the_view_for_three_columns_in_order_with_the_key(self):
        r = _run("""
          const fetch = (u, o) => { const x = new URL(u);
            process.stdout.write(JSON.stringify({host: x.host, path: x.pathname,
              q: Object.fromEntries(x.searchParams), key: o.headers.apikey}));
            return Promise.resolve({ok: true, json: () => Promise.resolve([])}); };
          DN.loadInjuryStatus({fetch});
        """)
        self.assertEqual(r["host"], "iskiybsimubiujwuchsl.supabase.co")
        self.assertEqual(r["path"], "/rest/v1/draft_injury_status")
        self.assertEqual(r["q"], {"select": "player_key,snapshot_date,injury_status",
                                  "order": "player_key,snapshot_date", "limit": "1000", "offset": "0"})
        self.assertTrue(r["key"].startswith("sb_publishable_"))

    def test_http_error_rejects(self):
        r = _run("""
          DN.loadInjuryStatus({fetch: () => Promise.resolve({ok: false, status: 401})})
            .catch(e => process.stdout.write(JSON.stringify(e.message)));
        """)
        self.assertIn("401", r)

    def test_single_page_makes_exactly_one_request(self):
        """When Content-Range says total <= 1000 and all rows arrive in page 0,
        exactly one request is made."""
        r = _run("""
          let calls = 0;
          const fetch = (u, opts) => {
            calls++;
            const headers = { get: k => k.toLowerCase() === 'content-range' ? '0-4/5' : null };
            const rows = Array.from({length: 5}, (_, i) => ({player_key: i + 1,
              snapshot_date: '2026-10-10', injury_status: null}));
            return Promise.resolve({ok: true, headers, json: () => Promise.resolve(rows)});
          };
          DN.loadInjuryStatus({fetch}).then(m => process.stdout.write(
            JSON.stringify({size: m.size, calls})));
        """)
        self.assertEqual(r, {"size": 5, "calls": 1})

    def test_parallel_pages_all_fetched_simultaneously(self):
        """Pages at offsets 1000 and 2000 must both be requested before either
        resolves. The test holds their promises open, asserts both are in flight,
        releases them in reverse order (2000 first), and checks the map is complete
        with 2001 entries. A sequential loader would never have both in flight."""
        r = _run("""
          const total = 2001;
          // Resolvers for the two later pages, keyed by offset.
          const resolvers = {};
          const requested = [];
          const fetch = (u, opts) => {
            const off = Number(new URL(u).searchParams.get('offset'));
            requested.push(off);
            const prefer = opts && opts.headers && opts.headers.Prefer;
            const cr = prefer ? ('0-' + Math.min(off + 999, total - 1) + '/' + total) : null;
            const headers = { get: k => k.toLowerCase() === 'content-range' ? cr : null };
            const rows = Array.from({length: Math.min(1000, total - off)},
              (_, i) => ({player_key: off + i + 1, snapshot_date: '2026-10-10', injury_status: null}));
            if (off === 0) {
              return Promise.resolve({ok: true, headers, json: () => Promise.resolve(rows)});
            }
            // Later pages: return a held promise so we can verify both are in flight.
            return new Promise(resolve => {
              resolvers[off] = () => resolve({ok: true, headers, json: () => Promise.resolve(rows)});
            });
          };

          DN.loadInjuryStatus({fetch}).then(m => {
            process.stdout.write(JSON.stringify({size: m.size, requested}));
          });

          // After page 0 resolves (via microtask), both later pages must be in flight.
          // Use setImmediate to let the microtask queue drain.
          setImmediate(() => {
            const bothInFlight = 1000 in resolvers && 2000 in resolvers;
            if (!bothInFlight) {
              process.stdout.write(JSON.stringify({error: 'not both in flight', requested}));
              return;
            }
            // Release in reverse order to confirm ordering does not matter.
            resolvers[2000]();
            resolvers[1000]();
          });
        """)
        self.assertNotIn("error", r), r
        self.assertEqual(r["size"], 2001)
        # Both offsets 1000 and 2000 were requested (in addition to offset 0).
        self.assertIn(1000, r["requested"])
        self.assertIn(2000, r["requested"])

    def test_missing_content_range_falls_back_to_sequential(self):
        """No headers.get: sequential fallback. 2001 rows = 3 sequential fetches."""
        r = _run("""
          const all = Array.from({length: 2001}, (_, i) => ({player_key: i + 1,
            snapshot_date: '2026-10-10', injury_status: null}));
          let calls = 0;
          const fetch = u => {
            calls++;
            const o = Number(new URL(u).searchParams.get('offset'));
            // No headers.get -> sequential fallback
            return Promise.resolve({ok: true, json: () => Promise.resolve(all.slice(o, o + 1000))});
          };
          DN.loadInjuryStatus({fetch}).then(m => process.stdout.write(
            JSON.stringify({size: m.size, calls})));
        """)
        self.assertEqual(r["size"], 2001)
        self.assertEqual(r["calls"], 3)

    def test_count_mismatch_falls_back_to_sequential(self):
        """Content-Range says 1500 rows. The parallel fetch at offset 1000 returns
        only 100 rows (mismatch: 1000+100=1100 != 1500). The loader falls back to
        seqFrom(0,[]) which re-fetches from scratch. The sequential retry at
        offset 1000 returns the remaining 500 rows (a short page, stopping seqFrom).
        Final map has 1500 entries. Exact offsets: [0, 1000, 0, 1000]."""
        r = _run("""
          const TOTAL = 1500;
          const full = Array.from({length: TOTAL}, (_, i) => ({player_key: i + 1,
            snapshot_date: '2026-10-10', injury_status: null}));
          const requested = [];
          let parallelAttempted = false;
          const fetch = (u, opts) => {
            const off = Number(new URL(u).searchParams.get('offset'));
            const prefer = opts && opts.headers && opts.headers.Prefer;
            requested.push(off);
            const cr = prefer ? ('0-999/' + TOTAL) : null;
            const headers = { get: k => k.toLowerCase() === 'content-range' ? cr : null };
            let rows;
            if (off === 0) {
              rows = full.slice(0, 1000);
            } else if (!parallelAttempted) {
              // First fetch of offset 1000 (parallel): deliberately short -> mismatch.
              parallelAttempted = true;
              rows = full.slice(1000, 1100); // only 100 of 500 remaining
            } else {
              // Sequential retry: return exactly what's left at this offset.
              rows = full.slice(off, off + 1000);
            }
            return Promise.resolve({ok: true, headers, json: () => Promise.resolve(rows)});
          };
          DN.loadInjuryStatus({fetch}).then(m => process.stdout.write(
            JSON.stringify({size: m.size, requested})));
        """)
        self.assertEqual(r["size"], 1500)
        self.assertEqual(r["requested"], [0, 1000, 0, 1000])

    def test_http_error_on_later_page_rejects(self):
        """An HTTP error on a parallel page rejects the whole promise."""
        r = _run("""
          let callNum = 0;
          const fetch = (u, opts) => {
            callNum++;
            const off = Number(new URL(u).searchParams.get('offset'));
            const prefer = opts && opts.headers && opts.headers.Prefer;
            const cr = prefer ? '0-999/2000' : null;
            const headers = { get: k => k.toLowerCase() === 'content-range' ? cr : null };
            if (off === 1000) {
              // Second page returns HTTP 503.
              return Promise.resolve({ok: false, status: 503, headers});
            }
            const rows = Array.from({length: 1000}, (_, i) => ({player_key: off + i + 1,
              snapshot_date: '2026-10-10', injury_status: null}));
            return Promise.resolve({ok: true, headers, json: () => Promise.resolve(rows)});
          };
          DN.loadInjuryStatus({fetch})
            .catch(e => process.stdout.write(JSON.stringify(e.message)));
        """)
        self.assertIn("503", r)


class MigrationAccess(unittest.TestCase):

    def test_public_roles_are_cleared_then_given_select_only(self):
        sql = (ROOT / "supabase/migrations/draft_injury_status_20261229.sql").read_text()
        revoke = "revoke all on public.draft_injury_status from public, anon, authenticated;"
        grant = "grant select on public.draft_injury_status to anon, authenticated;"
        self.assertIn(revoke, sql)
        self.assertLess(sql.index(revoke), sql.index(grant))
        code = re.sub(r"--[^\n]*", "", sql)
        self.assertEqual(len(re.findall(r"\bgrant\b", code, re.I)), 1)

    def test_the_view_has_three_columns_and_keeps_its_filters(self):
        """Text checks only: no database runs here."""
        sql = (ROOT / "supabase/migrations/draft_injury_status_20261229.sql").read_text()
        code = " ".join(re.sub(r"--[^\n]*", "", sql).lower().split())
        self.assertIn("where player_key is not null order by player_key, snapshot_date, sleeper_id", code)
        self.assertIn(") select player_key, snapshot_date, injury_status from lagged where rn_asc = 1 or rn_desc = 1 "
                      "or injury_status is distinct from prev_status order by player_key, snapshot_date;", code)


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

    def test_history_that_stops_before_pricing_is_unknown(self):
        # Stalled job, or he left the feed: his status on pricingDate is not known.
        rows = '[{"snapshotDate":"2026-10-10","injuryStatus":"Out"},' \
               '{"snapshotDate":"2026-10-14","injuryStatus":"Out"}]'
        r = _check(rows, "2026-10-15")
        self.assertEqual(r, {"result": "unknown", "before": None, "after": None, "changeDate": None,
                             "asOf": "2026-10-14"})

    def test_as_of_is_the_latest_row(self):
        rows = '[{"snapshotDate":"2026-10-10","injuryStatus":null},' \
               '{"snapshotDate":"2026-10-20","injuryStatus":"Out"}]'
        for pricing in ("2026-10-15", "2026-10-20", "2026-09-11"):
            with self.subTest(pricing=pricing):
                self.assertEqual(_check(rows, pricing)["asOf"], "2026-10-20")
        self.assertIsNone(_check("[]", "2026-10-15")["asOf"])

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
        self.assertEqual(["10"], list(out))   # Number(null) is 0, so a bad guard makes a player 0

    def test_injury_status_null_preserved(self):
        # null injury_status must be kept, not dropped.
        rows = json.dumps([
            {"player_key": 5, "snapshot_date": "2026-10-10", "injury_status": None},
        ])
        out = self._build(rows)
        self.assertIsNone(out["5"]["rows"][0]["injuryStatus"])


# ---------------------------------------------------------------------------
# Display-readiness (Part 2, JEG-1675): what the page layer receives
# ---------------------------------------------------------------------------

class CheckInjuryChangeDisplayReadiness(unittest.TestCase):
    """The pure function returns raw data; the page is responsible for
    HTML-escaping. These tests confirm the shape of the data the display
    layer will receive."""

    def test_hostile_status_returned_raw(self):
        """injury_status may contain arbitrary text; the pure function does
        not escape it. The page (injuryFlagHtml) calls esc() before inserting."""
        rows = json.dumps([
            {"snapshotDate": "2026-10-15", "injuryStatus": None},
            {"snapshotDate": "2026-10-20", "injuryStatus": "<script>alert(1)</script>"},
        ])
        r = _check(rows, "2026-10-15")
        self.assertEqual(r["result"], "changed")
        self.assertEqual(r["after"], "<script>alert(1)</script>")

    def test_recovery_after_is_null(self):
        """A recovery (Out -> null) gives result 'changed' with after: null so
        the page can render 'No longer Out since <date>'."""
        rows = json.dumps([
            {"snapshotDate": "2026-10-15", "injuryStatus": "Out"},
            {"snapshotDate": "2026-10-20", "injuryStatus": None},
        ])
        r = _check(rows, "2026-10-15")
        self.assertEqual(r["result"], "changed")
        self.assertIsNone(r["after"])

    def test_changed_always_has_change_date(self):
        """'changed' always has a non-null changeDate so the page can render
        'since <date>'."""
        rows = json.dumps([
            {"snapshotDate": "2026-10-15", "injuryStatus": None},
            {"snapshotDate": "2026-11-01", "injuryStatus": "Doubtful"},
        ])
        r = _check(rows, "2026-10-15")
        self.assertEqual(r["result"], "changed")
        self.assertEqual(r["changeDate"], "2026-11-01")
        self.assertIsNotNone(r["changeDate"])

    def test_unknown_has_no_change_date(self):
        """'unknown' gives no changeDate and no before/after."""
        r = _check("[]", "2026-10-15")
        self.assertEqual(r["result"], "unknown")
        self.assertIsNone(r["changeDate"])
        self.assertIsNone(r["before"])
        self.assertIsNone(r["after"])

    def test_unchanged_has_no_change_date(self):
        """'unchanged' gives no changeDate."""
        rows = json.dumps([
            {"snapshotDate": "2026-10-15", "injuryStatus": "Questionable"},
            {"snapshotDate": "2026-10-20", "injuryStatus": "Questionable"},
        ])
        r = _check(rows, "2026-10-15")
        self.assertEqual(r["result"], "unchanged")
        self.assertIsNone(r["changeDate"])


if __name__ == "__main__":
    unittest.main()
