"""JEG-2104: a short ESPN position is refused, by the puller and by the check before the bake.

ESPN is fetched one position at a time, so one short response used to pass the 100-row total. Every missing player would
then count 0 in DDF Value (JEG-2081). The puller tests run its real main() on stand-in data: no network, no Supabase.
"""
from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.test_espn_pull_team_played_jeg574 import TEAM_IDS, TEAMS, _player, pull

import check_espn_bake_csv as csv_check  # noqa: E402  (pipelines/ is on sys.path after the import above)

FLOORS = csv_check.ROW_FLOORS
HEADER = list(csv_check.REQUIRED_COLUMNS)
DATE = "2026-12-23"


class PullRefusesShortPositionTest(unittest.TestCase):
    def run_pull(self, counts, floors=FLOORS):
        """main()'s exit code, its stderr and whether it wrote the season CSV, with counts[pos] players per position."""
        def fetch(slot, source):
            pos = dict(pull.SLOTS)[slot]
            weeks = [1, 2, 3, 4] if source == 0 else range(1, 19)
            out = []
            for i in range(counts[pos]):
                p = _player(f"{pos}-{i}", TEAM_IDS[i % len(TEAM_IDS)], weeks if source == 0 else [],
                            [] if source == 0 else weeks)
                p["player"]["defaultPositionId"] = pull.POS_IDS[pos]
                out.append(p)
            return out

        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "files").mkdir()
            (d / "hidden").mkdir()
            season = d / "files" / "season.csv"
            patches = {"FILES": d / "files", "HIDDEN": d / "hidden", "LOG": d / "hidden" / "runs.log",
                       "SEASON_CSV": season, "WEEKLY_CSV": d / "files" / "weekly.csv", "META": d / "hidden" / "meta.json",
                       "SIDECAR": d / "hidden" / "side.json", "WEEKLY_OUT": None, "FORCE": True, "ESPN_ROW_FLOORS": floors}
            err = io.StringIO()
            with mock.patch.multiple(pull, **patches), \
                 mock.patch.dict(os.environ, CONTENT_OBSERVATION_LEDGER=str(d / "ledger.sqlite")), \
                 mock.patch.object(pull, "fetch_position", fetch), \
                 mock.patch.object(pull, "load_team_map", lambda problems: dict(TEAMS)), \
                 mock.patch.object(pull, "canonical_registry", lambda problems: None), \
                 mock.patch.object(pull, "resolve_identity", lambda imap, name, pos, *a: (name.lower(), name)), \
                 mock.patch.object(pull.time, "sleep", lambda s: None), \
                 mock.patch.object(pull.final_week, "is_final", lambda *a: False), \
                 contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                rc = pull.main()
            return rc, err.getvalue(), season.exists()

    def test_every_position_at_its_floor_is_written(self):
        rc, err, wrote = self.run_pull(FLOORS)
        self.assertEqual((rc, wrote), (0, True), err)

    def test_one_short_or_empty_position_writes_nothing(self):
        for pos, floor in FLOORS.items():
            for n in (floor - 1, 0):
                with self.subTest(pos=pos, n=n):
                    rc, err, wrote = self.run_pull({**FLOORS, pos: n})
                    self.assertEqual((rc, wrote), (1, False))
                    self.assertIn(f"{pos} only {n} players (floor {floor})", err)

    def test_without_the_floors_a_short_position_was_written(self):
        rc, _, wrote = self.run_pull({**FLOORS, "TE": 5}, floors={})
        self.assertEqual((rc, wrote), (0, True))


class BakeCheckRefusesShortPositionTest(unittest.TestCase):
    def problems(self, counts):
        rows = [{**{c: "1" for c in HEADER}, "pos": pos, "eligible": "True", "espn_snapshot_date": DATE}
                for pos, n in counts.items() for _ in range(n)]
        self.assertGreater(len(rows), csv_check.MIN_ROWS)   # the total check alone lets every case through
        return csv_check.csv_problems(HEADER, rows, DATE)

    def test_every_position_at_its_floor_passes(self):
        self.assertEqual(self.problems(FLOORS), [])

    def test_one_short_or_empty_position_is_refused(self):
        for pos, floor in FLOORS.items():
            for n in (floor - 1, 0):
                with self.subTest(pos=pos, n=n):
                    self.assertEqual(self.problems({**FLOORS, pos: n}), [f"{pos}: only {n} rows (floor {floor})"])


if __name__ == "__main__":
    unittest.main()
