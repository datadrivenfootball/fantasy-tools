"""Tests for keyset pagination in gh_sbclient.get_all (JEG-2047).

get_all() now switches to keyset (id=gt.{last_id}) when the primary sort is
'id', and falls back to offset paging when the caller supplies a non-id sort.

These tests verify:
1. id-ordered calls use id=gt. cursors and no offset=.
2. Non-id-ordered calls still use offset=.
3. The id field is auto-prepended to the select for keyset calls.
4. A single page (< batch) works for both paths.
5. All rows are returned (no skips or duplicates) for the keyset path.
"""
from __future__ import annotations

import sys
import types
import unittest
from unittest import mock

BATCH = 1000


def _rows(n, id_prefix="aaaaaaaa-0000-0000-0000-", extra=None):
    return [
        {"id": f"{id_prefix}{i:012d}", "player_key": i, **(extra or {})}
        for i in range(n)
    ]


def _run_get_all(all_rows, params="", batch=BATCH, non_id_pool=None):
    """Run gh_sbclient.get_all with a fake _request and return (rows, calls)."""
    calls = []

    def fake_request(method, path, params="", body=None, prefer=""):
        calls.append(params)
        # Parse id=gt.X
        last_id = None
        for part in params.lstrip("?").split("&"):
            if part.startswith("id=gt."):
                last_id = part[len("id=gt."):]
        # Parse offset=
        offset = 0
        for part in params.lstrip("?").split("&"):
            if part.startswith("offset="):
                offset = int(part[len("offset="):])

        pool = non_id_pool if non_id_pool is not None else all_rows
        if last_id is not None:
            pool = [r for r in pool if r.get("id", "") > last_id]
            return pool[:batch]
        return pool[offset: offset + batch]

    import pipelines.gh_sbclient as sbc
    with mock.patch.object(sbc, "_request", side_effect=fake_request):
        result = sbc.get_all("some_table", params=params, batch=batch)
    return result, calls


class GetAllKeysetTest(unittest.TestCase):
    """get_all() uses keyset when primary sort is id."""

    def test_id_order_uses_keyset_no_offset(self):
        rows = _rows(2500)
        result, calls = _run_get_all(rows, params="?order=id")
        for p in calls:
            self.assertNotIn("offset=", p, f"offset= in call: {p}")

    def test_id_order_first_page_no_cursor(self):
        rows = _rows(2500)
        _, calls = _run_get_all(rows, params="?order=id")
        self.assertNotIn("id=gt.", calls[0], f"first page has cursor: {calls[0]}")

    def test_id_order_subsequent_page_has_cursor(self):
        rows = _rows(2500)
        _, calls = _run_get_all(rows, params="?order=id")
        self.assertGreaterEqual(len(calls), 3)
        self.assertIn(f"id=gt.{rows[BATCH - 1]['id']}", calls[1])

    def test_id_order_returns_all_rows(self):
        rows = _rows(2500)
        result, _ = _run_get_all(rows, params="?order=id")
        self.assertEqual({r["player_key"] for r in result},
                         {r["player_key"] for r in rows})

    def test_implicit_id_order_uses_keyset(self):
        """get_all with no order= appends order=id and uses keyset."""
        rows = _rows(2500)
        result, calls = _run_get_all(rows, params="")
        for p in calls:
            self.assertNotIn("offset=", p)
        self.assertEqual(len(result), 2500)

    def test_id_prepended_to_select(self):
        """id is prepended to select= so the cursor can be read."""
        rows = _rows(50, extra={"player_key": 0})
        _, calls = _run_get_all(rows, params="?select=player_key&order=id")
        self.assertIn("select=id,player_key", calls[0])

    def test_id_already_in_select_not_duplicated(self):
        rows = _rows(50)
        _, calls = _run_get_all(rows, params="?select=id,player_key&order=id")
        # Should not become select=id,id,player_key
        self.assertNotIn("select=id,id,", calls[0])

    def test_single_page_keyset(self):
        rows = _rows(10)
        result, calls = _run_get_all(rows, params="?order=id")
        self.assertEqual(len(calls), 1)
        self.assertNotIn("offset=", calls[0])
        self.assertNotIn("id=gt.", calls[0])
        self.assertEqual(len(result), 10)


class GetAllOffsetFallbackTest(unittest.TestCase):
    """get_all() falls back to offset for non-id primary sorts."""

    def test_non_id_order_uses_offset(self):
        rows = _rows(2500)
        # Use non_id_pool so the fake_request serves offset slices correctly
        result, calls = _run_get_all([], params="?order=season,week",
                                     non_id_pool=rows)
        for p in calls:
            self.assertNotIn("id=gt.", p, f"keyset cursor in non-id call: {p}")
        # Second call should have offset=1000
        self.assertIn("offset=1000", calls[1])

    def test_non_id_order_returns_all_rows(self):
        rows = _rows(2500)
        result, _ = _run_get_all([], params="?order=season,week",
                                  non_id_pool=rows)
        self.assertEqual(len(result), 2500)


if __name__ == "__main__":
    unittest.main()
