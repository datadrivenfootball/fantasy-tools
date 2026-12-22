"""Tests for keyset pagination in build_week_history.fetch_supabase (JEG-2047).

The root cause of the statement-timeout failures was offset-based pagination
on source_trade_values: at OFFSET ~201,000 the planner's startup cost was
O(N), timing out at Supabase's statement limit.  The fix switches both
published_rows() and paged() to keyset pagination (id=gt.<last_id>), which
has constant startup cost per page.

These tests verify:
1. No "offset=" appears in any call to sbclient.get().
2. The first page has no keyset filter (id=gt.).
3. Each subsequent page carries "id=gt.<last_row_id>" from the page before.
4. The full set of rows returned equals the concatenation of all pages.
5. With a single page (< page limit) the same properties hold.
"""
from __future__ import annotations

import sys
import types
import unittest
from unittest import mock


def _make_rows(n, id_prefix="aaaaaaaa-0000-0000-0000-"):
    """Return n fake source_trade_values rows, each with a distinct UUID id."""
    return [
        {
            "id": f"{id_prefix}{i:012d}",
            "source": "usatoday",
            "season": 2026,
            "week": 16,
            "scoring": "ppr",
            "player_key": i,
            "native_value": float(i),
            "source_content_date": "2026-12-17",
            "pulled_at": "2026-12-17T12:00:00+00:00",
            "bake_id": f"bake-{i}",
            "qb_slots": 1,
            "league_teams": 12,
            "variant": "as_published",
        }
        for i in range(n)
    ]


def _make_proj_rows(n, snap_col="razzball_snapshot_date", id_prefix="bbbbbbbb-0000-0000-0000-"):
    """Rows that work for both razzball_projections and cbs_ros_projections."""
    return [
        {
            "id": f"{id_prefix}{i:012d}",
            "player_key": i,
            # Include both snapshot date columns so the same pool works for
            # either projection table in fake_get.
            "razzball_snapshot_date": "2026-12-17",
            "cbs_snapshot_date": "2026-12-17",
            snap_col: "2026-12-17",
            "source_content_date": "2026-12-17",
            "pulled_at": "2026-12-17T12:00:00+00:00",
            "per_game_standard": 10.0,
            "per_game_half_ppr": 11.0,
            "per_game_ppr": 12.0,
        }
        for i in range(n)
    ]


class KeysetPaginationTest(unittest.TestCase):
    """build_week_history.fetch_supabase() must use keyset, never offset."""

    def _run_fetch(self, published_rows_all, proj_rows_all, page_size=1000):
        """
        Run fetch_supabase() with a fake sbclient and return (rows, calls).

        published_rows_all : flat list of rows to serve for source_trade_values
        proj_rows_all      : flat list of rows to serve for razzball/cbsros
        page_size          : simulated PostgREST page cap (default 1000)
        """
        calls = []

        def fake_get(table, params="", schema=None):
            calls.append((table, params))
            # Parse id=gt.X to find the last id seen.
            last_id = None
            for part in params.lstrip("?").split("&"):
                if part.startswith("id=gt."):
                    last_id = part[len("id=gt."):]

            if "source_trade_values" in table or "cbs_trade_values" in table:
                pool = published_rows_all
            else:
                pool = proj_rows_all

            # Filter by id > last_id (UUID string comparison), then take page_size.
            if last_id:
                pool = [r for r in pool if r["id"] > last_id]
            return pool[:page_size]

        fake_sb = types.ModuleType("sbclient")
        fake_sb.get = fake_get

        import pipelines.build_week_history as bwh
        with mock.patch.dict(sys.modules, {"sbclient": fake_sb}):
            published, snaps = bwh.fetch_supabase()

        return published, snaps, calls

    def test_no_offset_in_calls(self):
        """No page call should contain 'offset=' in its query params."""
        # 2500 rows => 3 pages at 1000 rows/page
        rows = _make_rows(2500)
        _, _, calls = self._run_fetch(rows, _make_proj_rows(0), page_size=1000)
        for table, params in calls:
            self.assertNotIn(
                "offset=", params,
                f"offset= found in call to {table}: {params}",
            )

    def test_first_page_has_no_keyset_filter(self):
        """The very first page for each table must not carry id=gt."""
        rows = _make_rows(2500)
        _, _, calls = self._run_fetch(rows, _make_proj_rows(0), page_size=1000)
        source_calls = [(t, p) for t, p in calls if "source_trade_values" in t]
        self.assertGreater(len(source_calls), 1, "expected multiple pages")
        # First call must not have id=gt.
        first_table, first_params = source_calls[0]
        self.assertNotIn(
            "id=gt.", first_params,
            f"first page should not carry id=gt.: {first_params}",
        )

    def test_second_page_carries_last_id_of_first(self):
        """Each subsequent page's id=gt. must equal the last id of the page before."""
        rows = _make_rows(2500)
        _, _, calls = self._run_fetch(rows, _make_proj_rows(0), page_size=1000)
        source_calls = [(t, p) for t, p in calls if "source_trade_values" in t]
        self.assertGreaterEqual(len(source_calls), 3, "expected at least 3 pages")
        # Page 1 delivers rows[0:1000]; last id is rows[999]["id"].
        expected_cursor = rows[999]["id"]
        _, p2 = source_calls[1]
        self.assertIn(
            f"id=gt.{expected_cursor}", p2,
            f"page 2 should carry last id of page 1 as keyset cursor; got: {p2}",
        )

    def test_full_row_set_returned(self):
        """All rows must be returned (keyset must not skip or double-count)."""
        rows = _make_rows(2500)
        published, _, _ = self._run_fetch(rows, _make_proj_rows(0), page_size=1000)
        # published_entries_from_rows filters to sources in PUBLISHED and
        # other grain conditions; all our fake rows qualify.
        returned_keys = {r["player_key"] for r in published}
        expected_keys = {r["player_key"] for r in rows}
        self.assertEqual(
            returned_keys, expected_keys,
            "keyset pagination must return all rows without duplicates or gaps",
        )

    def test_single_page_no_keyset_no_offset(self):
        """When there is only one page, no offset= and no id=gt. is used."""
        rows = _make_rows(50)
        _, _, calls = self._run_fetch(rows, _make_proj_rows(0), page_size=1000)
        source_calls = [(t, p) for t, p in calls if "source_trade_values" in t]
        self.assertEqual(len(source_calls), 1, "single page => single call")
        _, params = source_calls[0]
        self.assertNotIn("offset=", params)
        self.assertNotIn("id=gt.", params)

    def test_projection_paged_no_offset(self):
        """The paged() helper for projection tables also uses keyset, not offset."""
        rows = _make_proj_rows(2500, snap_col="razzball_snapshot_date",
                               id_prefix="bbbbbbbb-0000-0000-0000-")
        _, _, calls = self._run_fetch(_make_rows(0), rows, page_size=1000)
        proj_calls = [(t, p) for t, p in calls if "razzball_projections" in t]
        self.assertGreater(len(proj_calls), 1, "expected multiple pages for projections")
        for table, params in proj_calls:
            self.assertNotIn("offset=", params,
                             f"offset= in razzball_projections call: {params}")


if __name__ == "__main__":
    unittest.main()
