"""JEG-1781: superflex/2-QB natives saved as natives_sf in history weeks.

Tests that published_entries_from_rows:
  - saves qb_slots=2 rows as natives_sf alongside the 1-QB natives
  - does not contaminate 1-QB natives with 2-QB values
  - omits natives_sf when there are no qb_slots=2 rows
  - ignores qb_slots=2 rows with no matching 1-QB group
  - validate_week_doc accepts and validates natives_sf

Run: python3 -m unittest tests.test_jeg1781_sf_history
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'pipelines'))
import build_week_history as H  # noqa: E402


def _quiet(*_):
    pass


BASE = {
    "season": H.SEASON,
    "scoring": "ppr",
    "source_content_date": None,
    "week": 5,
    "source": "fantasycalc",
    "bake_id": "fcwk5_2026-10-08t1259_v1",
    "pulled_at": "2026-10-08T12:59:15+00:00",
    "league_teams": 12,
}


class SuperflexHistorySaveTest(unittest.TestCase):

    def test_sf_rows_saved_to_natives_sf(self):
        # 2-QB rows in the same bake as 1-QB go to natives_sf.
        rows = [dict(BASE, player_key=217, native_value=9000.0, qb_slots=1),
                dict(BASE, player_key=217, native_value=7000.0, qb_slots=2),
                dict(BASE, player_key=1, native_value=500.0, qb_slots=2)]
        [entry] = H.published_entries_from_rows(rows)
        self.assertEqual(entry["natives"]["ppr"], {"217": 9000.0})
        self.assertIn("natives_sf", entry)
        self.assertEqual(entry["natives_sf"]["ppr"], {"217": 7000.0, "1": 500.0})

    def test_no_sf_rows_omits_natives_sf_key(self):
        rows = [dict(BASE, player_key=217, native_value=9000.0, qb_slots=1)]
        [entry] = H.published_entries_from_rows(rows)
        self.assertNotIn("natives_sf", entry)

    def test_sf_only_rows_produce_no_entry(self):
        # 2-QB rows with no matching 1-QB bake are dropped entirely.
        rows = [dict(BASE, player_key=217, native_value=7000.0, qb_slots=2)]
        self.assertEqual(H.published_entries_from_rows(rows), [])

    def test_sf_rows_do_not_contaminate_1qb_natives(self):
        # 2-QB value must not appear inside entry["natives"].
        rows = [dict(BASE, player_key=217, native_value=9000.0, qb_slots=1),
                dict(BASE, player_key=217, native_value=7000.0, qb_slots=2)]
        [entry] = H.published_entries_from_rows(rows)
        self.assertEqual(entry["natives"]["ppr"], {"217": 9000.0})

    def test_multiple_scorings_in_natives_sf(self):
        rows = [dict(BASE, player_key=1, native_value=100.0, qb_slots=1, scoring="ppr"),
                dict(BASE, player_key=1, native_value=90.0, qb_slots=1, scoring="half_ppr"),
                dict(BASE, player_key=1, native_value=80.0, qb_slots=1, scoring="standard"),
                dict(BASE, player_key=1, native_value=120.0, qb_slots=2, scoring="ppr"),
                dict(BASE, player_key=1, native_value=110.0, qb_slots=2, scoring="half_ppr")]
        [entry] = H.published_entries_from_rows(rows)
        self.assertIn("ppr", entry["natives_sf"])
        self.assertIn("half_ppr", entry["natives_sf"])
        self.assertNotIn("standard", entry["natives_sf"])

    def test_validate_week_doc_accepts_natives_sf(self):
        rows = [dict(BASE, player_key=217, native_value=9000.0, qb_slots=1),
                dict(BASE, player_key=217, native_value=7000.0, qb_slots=2)]
        entries = H.published_entries_from_rows(rows)
        docs = H.merge({}, entries, content_week=5, log=_quiet)
        H.validate_week_doc(docs[5], expected_week=5)
        self.assertIn("natives_sf", docs[5]["sources"]["fantasycalc"])

    def test_validate_week_doc_rejects_bad_natives_sf(self):
        # Inject a corrupt natives_sf and confirm it is caught.
        rows = [dict(BASE, player_key=217, native_value=9000.0, qb_slots=1),
                dict(BASE, player_key=217, native_value=7000.0, qb_slots=2)]
        entries = H.published_entries_from_rows(rows)
        docs = H.merge({}, entries, content_week=5, log=_quiet)
        docs[5]["sources"]["fantasycalc"]["natives_sf"]["ppr"]["217"] = "NaN_string"
        with self.assertRaises(H.HistoryError):
            H.validate_week_doc(docs[5])


if __name__ == "__main__":
    unittest.main()
